"""Cross-product keywords for Robot Framework.

Decorate *actions* and *targets* on a plain class and apply ``@library``.
Every ``action x target`` pair sharing a group becomes one keyword through the
dynamic library API::

    @library
    class Form:
        @target("in field '${field}'", group="field")
        def in_field(self, name: str, index: int = 0) -> Field: ...

        @action("Select '${color}'", group="field")
        def select_color(self, target: Field, color: str, *, force=False): ...

    # -> keyword  Select '${color}' in field '${field}'    index=0    force=False

Rules:

- Embedded arguments fill the first parameters positionally (like RF's own
  ``@keyword("...")``); for actions, the first parameter is the target.
- The rest are normal arguments, grouped by kind like a Python signature
  (positional-only, positional, ``*args``, named-only, ``**kwargs``), with
  action's before target's in each group. If the target's positional args
  can't follow the action's (a default followed by a required one), the
  target's become named-only.
- Pairing is driven by groups: ``@action("Click", group=["field", "row"])``.
  ``group`` is required and takes one name or several. An action and a
  target pair if they share a group; ``"*"`` (``ANY``) pairs with every
  group, e.g. for a logging action that works on any target.
- Annotations only feed RF's argument conversion. Type aliases
  (``type X = int``, or ``typing_extensions.TypeAliasType``) are unwrapped,
  as RF can't convert them.
- ``robot.api.deco.keyword`` methods are exposed as normal keywords.
- The decorators wrap, they never modify what they decorate, so anything
  callable can be decorated any number of times, and it binds at class
  level exactly as it would undecorated (functions become methods, bound
  methods stay bound). Decorated callables are also found on the instance,
  so ``self.log = action("Log", group="*")(ext.log)`` in ``__init__`` works.
  To preset arguments use ``functools.partial`` on a bound method, or
  ``functools.partialmethod`` at class level (``partial`` only binds like a
  method from Python 3.14).
- ``@library(components=["fields", "tables"])`` also collects from those
  attributes (set them in ``__init__``), recursively. Nesting is only
  packaging: all reachable objects form one flat pool (the same object
  counts once), and two keywords Robot would see as the same name (case,
  spaces and underscores ignored) are an error.
"""

from __future__ import annotations

import inspect
import types
import typing
from dataclasses import dataclass, field
from functools import cached_property, partial, partialmethod, update_wrapper, wraps
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, overload

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from robot.variables.search import VariableMatch

from robot.utils import normalize, printable_name
from robot.variables.search import VariableMatches

__all__ = ["ANY", "DynamicLibrary", "action", "library", "target"]

ANY = "*"  # group that pairs with every group

_MARK = "__crosskw__"
_CACHE = "_crosskw_keywords"
_CONFIG = "__crosskw_config__"
P = inspect.Parameter


@dataclass(frozen=True)
class _Mark:
    kind: str
    pattern: str
    tags: tuple[str, ...] = ()
    groups: frozenset[str] = frozenset()


def _names(value: str | Iterable[str]) -> tuple[str, ...]:
    """One name or several; a bare string is one name, not its characters."""
    return (value,) if isinstance(value, str) else tuple(value)


def _decorator(kind: str):
    def factory(pattern: str, *, group: str | Iterable[str], tags: str | Iterable[str] = ()):
        if group is None:
            raise TypeError(f"{kind} '{pattern}': group is required (use \"*\" to pair with everything)")
        groups = frozenset(_names(group))
        if not groups or not all(isinstance(g, str) and g for g in groups):
            raise ValueError(f"{kind} '{pattern}': group must be one or more non-empty names, got {group!r}")

        mark = _Mark(kind, pattern, _names(tags), groups)

        def deco(func: F) -> F:
            return typing.cast("F", _wrap(func, mark))

        return deco

    factory.__name__ = kind
    return factory


F = TypeVar("F", bound="Callable[..., Any]")


class _Marked:
    """Marked callable that binds at class level exactly like the one it wraps (or doesn't)."""

    __wrapped__: Callable

    def __init__(self, func: Callable, mark: _Mark):
        update_wrapper(self, func)
        setattr(self, _MARK, mark)

    def __call__(self, *args, **kwargs):
        return self.__wrapped__(*args, **kwargs)

    def __get__(self, obj, objtype=None):
        get = getattr(type(self.__wrapped__), "__get__", None)
        if obj is None or get is None:
            return self
        bound = get(self.__wrapped__, obj, objtype)
        return self if bound is self.__wrapped__ else _Marked(bound, getattr(self, _MARK))

    def __repr__(self):
        return f"<{_MARK} {getattr(self, _MARK).pattern!r} for {self.__wrapped__!r}>"


def _wrap(func: Any, mark: _Mark) -> Any:
    if isinstance(func, (staticmethod, classmethod)):
        return type(func)(_wrap(func.__func__, mark))
    if isinstance(func, partialmethod):
        return _wrap(_from_partialmethod(func), mark)
    if not callable(func):
        raise TypeError(f"{mark.kind} '{mark.pattern}': {func!r} is not callable")
    if not isinstance(func, types.FunctionType):
        return _Marked(func, mark)

    @wraps(func)
    def method(*args, **kwargs):  # a function, so it binds like the one it wraps
        return func(*args, **kwargs)

    setattr(method, _MARK, mark)
    return method


def _from_partialmethod(pm: partialmethod) -> Callable:
    """A plain function (so it binds) with the signature the partialmethod has once bound."""

    @wraps(pm.func)
    def method(self, /, *args, **kwargs):
        return pm.func(self, *pm.args, *args, **{**pm.keywords, **kwargs})

    bound = inspect.signature(partial(pm.func, None, *pm.args, **pm.keywords))
    signature = bound.replace(parameters=[P("self", P.POSITIONAL_ONLY), *bound.parameters.values()])
    setattr(method, "__signature__", signature)  # noqa: B010 - not a declared attribute of functions
    return method


def _mark_of(obj: object) -> _Mark | None:
    """Outermost mark along the ``__wrapped__`` chain; only real attributes, so mocks don't count."""
    seen = set()
    while obj is not None and id(obj) not in seen:
        seen.add(id(obj))
        mark = getattr(obj, "__dict__", {}).get(_MARK)
        if isinstance(mark, _Mark):
            return mark
        obj = getattr(obj, "__wrapped__", None)
    return None


def _plain(obj: Any) -> Any:
    """The plain function behind a callable (wrappers, methods, partials), for source, docs and hints."""
    while True:
        obj = inspect.unwrap(obj)
        if isinstance(obj, types.MethodType):
            obj = obj.__func__
        elif isinstance(obj, (partial, partialmethod)):
            obj = obj.func
        else:
            return obj


action = _decorator("action")
target = _decorator("target")


# --- parts: one decorated function -------------------------------------------


@dataclass
class _Part:
    pattern: str
    tags: tuple[str, ...]
    func: Callable  # bound
    raw: Callable  # plain function, for source/hints
    signature: inspect.Signature  # of the bound func
    target_param: P | None  # action's first parameter
    embedded: list[P]
    extras: list[P]
    hints: dict[str, Any]
    groups: frozenset[str] = frozenset()
    owner: object = None  # object the method is bound to
    label: str = ""  # path of the owner, for error messages

    @classmethod
    def create(cls, func, raw, pattern, tags, has_target, groups=frozenset()):
        signature = inspect.signature(func)
        params = list(signature.parameters.values())
        n_emb = len(_tokens(pattern))
        n_lead = n_emb + has_target
        lead = params[:n_lead]
        if len(lead) < n_lead or any(p.kind not in (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD) for p in lead):
            what = "target + " if has_target else ""
            raise TypeError(f"{raw.__qualname__}: needs {what}{n_emb} leading positional parameter(s) for '{pattern}'")
        try:
            hints = typing.get_type_hints(raw)
        except Exception:  # noqa: BLE001 - evaluating string annotations can raise anything
            hints = {p.name: p.annotation for p in params if p.annotation is not P.empty}
        hints = {name: _unalias(hint) for name, hint in hints.items()}
        return cls(
            pattern,
            tags,
            func,
            raw,
            signature,
            params[0] if has_target else None,
            params[has_target:n_lead],
            params[n_lead:],
            hints,
            groups,
        )

    @cached_property
    def doc(self) -> tuple[str, list[str]]:
        return _split_tags(inspect.getdoc(self.raw) or "")

    def call(self, values: dict[str, Any]):
        bound = inspect.BoundArguments(self.signature, values)
        return self.func(*bound.args, **bound.kwargs)


def _split_tags(doc: str) -> tuple[str, list[str]]:
    """Split a trailing ``Tags: a, b`` line off ``doc``, like RF does for library keywords."""
    doc = doc.rstrip()
    lines = doc.splitlines()
    if not lines or not lines[-1].strip().upper().startswith("TAGS:"):
        return doc, []
    tags = [tag.strip() for tag in lines[-1].split(":", 1)[1].split(",")]
    return "\n".join(lines[:-1]).rstrip(), tags


def _tokens(pattern: str) -> list[VariableMatch]:
    return list(VariableMatches(pattern, identifiers="$"))


def _base(match: VariableMatch) -> str:
    return match.base or ""  # never None for found matches


def _rename_tokens(pattern: str, taken: set[str]) -> str:
    out, rest = [], pattern
    for m in _tokens(pattern):
        name, sep, regex = _base(m).partition(":")
        new = _fresh(name, taken)
        taken.add(new)
        out.append(f"{m.before}${{{new}{sep}{regex}}}")
        rest = m.after
    return "".join(out) + rest if out else pattern


def _fresh(name: str, taken: set[str]) -> str:
    new, i = name, 2
    while new in taken:
        new, i = f"{name}_{i}", i + 1
    return new


# --- keywords ------------------------------------------------------------------


@dataclass
class _Arg:
    name: str  # name in the keyword
    part: _Part
    param: P  # original parameter
    kind: inspect._ParameterKind


@dataclass
class _Keyword:
    action: _Part
    target: _Part | None
    name: str = field(init=False)
    args: list[_Arg] = field(init=False)
    signature: inspect.Signature = field(init=False)

    def __post_init__(self):
        a, t = self.action, self.target
        if t is None:
            self.name = a.pattern
        else:
            taken = {_base(m).partition(":")[0] for m in _tokens(a.pattern)}
            self.name = f"{a.pattern} {_rename_tokens(t.pattern, taken)}"
        self.signature, self.args = self._merge()

    def _merge(self) -> tuple[inspect.Signature, list[_Arg]]:
        # normal args keep their names (they're user-facing), embedded ones get renamed
        taken: set[str] = set()
        extras = [_Arg(p.name, part, p, p.kind) for part in self.parts for p in part.extras]
        for kind in (P.VAR_POSITIONAL, P.VAR_KEYWORD):
            if sum(x.kind == kind for x in extras) > 1:
                raise TypeError(f"Keyword '{self.name}': both action and target accept {kind.description}")
        for arg in extras:
            if arg.name in taken:
                raise TypeError(f"Keyword '{self.name}': argument '{arg.name}' defined more than once")
            taken.add(arg.name)
        emb = []
        for part in self.parts:
            for p in part.embedded:
                new = _fresh(p.name, taken)
                taken.add(new)
                emb.append(_Arg(new, part, p, P.POSITIONAL_ONLY))
        if _misordered(extras):
            # target positionals can't follow the action's: make them named-only
            for x in extras:
                if x.part is self.target and x.kind is P.POSITIONAL_OR_KEYWORD:
                    x.kind = P.KEYWORD_ONLY
            bad = _misordered(extras)
            if bad:
                raise TypeError(
                    f"Keyword '{self.name}': cannot merge arguments: "
                    f"required positional argument '{bad.name}' follows one with a default"
                )
        kinds = [P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD, P.VAR_POSITIONAL, P.KEYWORD_ONLY, P.VAR_KEYWORD]
        args = emb + [x for kind in kinds for x in extras if x.kind == kind]
        params = [P(x.name, P.POSITIONAL_ONLY) for x in emb]
        params += [x.param.replace(name=x.name, kind=x.kind) for x in args[len(emb) :]]
        return inspect.Signature(params), args

    @property
    def parts(self) -> list[_Part]:
        return [self.action] if self.target is None else [self.action, self.target]

    # dynamic API pieces

    def arguments(self) -> list:
        spec, posonly, star = [], False, False
        for name, p in self.signature.parameters.items():
            if p.kind is P.POSITIONAL_ONLY:
                posonly = True
            elif posonly:
                spec.append("/")
                posonly = False
            if p.kind is P.VAR_POSITIONAL:
                spec.append(f"*{name}")
                star = True
            elif p.kind is P.KEYWORD_ONLY and not star:
                spec.append("*")
                star = True
            if p.kind is P.VAR_KEYWORD:
                spec.append(f"**{name}")
            elif p.kind is not P.VAR_POSITIONAL:
                spec.append(name if p.default is P.empty else (name, p.default))
        if posonly:
            spec.append("/")
        return spec

    def types(self) -> dict[str, Any]:
        result = {x.name: x.part.hints[x.param.name] for x in self.args if x.param.name in x.part.hints}
        if "return" in self.action.hints:
            result["return"] = self.action.hints["return"]
        return result

    def doc(self) -> str:
        adoc, _ = self.action.doc
        if self.target is None:
            return adoc
        tdoc, _ = self.target.doc
        return f"{adoc}\n\n*Target:* ``{self.target.pattern}``\n\n{tdoc}".strip()

    def tags(self) -> list[str]:
        tags = [t for p in self.parts for t in (*p.tags, *p.doc[1])]
        return list(dict.fromkeys(tags))

    def source(self) -> str | None:
        raw = self.action.raw
        try:
            path = inspect.getsourcefile(raw)
            lines, lineno = inspect.getsourcelines(raw)
        except (OSError, TypeError):
            return None
        offset = next((i for i, line in enumerate(lines) if line.lstrip().startswith(("def ", "async def "))), 0)
        return f"{path}:{lineno + offset}"

    def run(self, args, named):
        bound = self.signature.bind(*args, **named).arguments
        values: dict[int, dict[str, Any]] = {id(self.action): {}, id(self.target): {}}
        for x in self.args:
            if x.name in bound:
                values[id(x.part)][x.param.name] = bound[x.name]
        if self.target is None:
            return self.action.call(values[id(self.action)])
        found = self.target.call(values[id(self.target)])
        param = typing.cast("P", self.action.target_param)  # always set for actions
        return self.action.call({param.name: found, **values[id(self.action)]})


def _misordered(extras: list[_Arg]) -> _Arg | None:
    """First required positional that would follow a defaulted one, in merged order."""
    positional = [x for kind in (P.POSITIONAL_ONLY, P.POSITIONAL_OR_KEYWORD) for x in extras if x.kind == kind]
    defaulted = False
    for x in positional:
        if x.param.default is not P.empty:
            defaulted = True
        elif defaulted:
            return x
    return None


# --- annotations, for RF conversion ------------------------------------------


def _is_alias(hint: object) -> bool:
    # typing.TypeAliasType (3.12+, ``type X = ...``) or the typing_extensions backport
    return type(hint).__name__ == "TypeAliasType" and hasattr(hint, "__value__")


def _unalias(hint: Any) -> Any:
    """Replace type aliases with their value, also inside unions and generics.

    RF can't convert arguments annotated with aliases. Generic aliases
    (``type Pair[T] = ...``) are left as they are.
    """
    while _is_alias(hint):
        hint = hint.__value__
    origin, args = typing.get_origin(hint), typing.get_args(hint)
    if not args or origin is None or _is_alias(origin):
        return hint
    resolved = tuple(_unalias(a) for a in args)
    if resolved == args:
        return hint
    if origin in (typing.Union, getattr(types, "UnionType", None)):
        return typing.Union[resolved]  # noqa: UP007 - members are only known at runtime
    if isinstance(hint, types.GenericAlias):
        return types.GenericAlias(origin, resolved)
    copy_with = getattr(hint, "copy_with", None)  # typing.List[...] and friends
    return copy_with(resolved) if copy_with else hint


# --- library ------------------------------------------------------------------


def _apply_robot_types(part: _Part, robot_types: object) -> None:
    """Honor ``@keyword(types=...)`` like RF: None disables conversion, dict/list override annotations."""
    if robot_types is None:
        part.hints = {}
    elif isinstance(robot_types, dict):
        part.hints.update({name: _unalias(hint) for name, hint in robot_types.items()})
    elif isinstance(robot_types, (list, tuple)):
        names = [p.name for p in (*part.embedded, *part.extras)]
        part.hints.update(zip(names, map(_unalias, robot_types), strict=False))


@dataclass
class _Scan:
    actions: list[_Part] = field(default_factory=list)
    targets: list[_Part] = field(default_factory=list)
    plain: list[_Part] = field(default_factory=list)


def _members(obj: object) -> Iterable[tuple[str, Any, bool]]:
    """``(name, value, on_instance)``; instance attributes shadow class ones, like attribute lookup."""
    seen = set()
    for attr, value in getattr(obj, "__dict__", {}).items():
        seen.add(attr)
        yield attr, value, True
    for klass in type(obj).__mro__:
        for attr, value in vars(klass).items():
            if attr not in seen:
                seen.add(attr)
                yield attr, value, False


def _scan(obj: object, label: str) -> _Scan:
    found = _Scan()
    for attr, value, on_instance in _members(obj):
        inner = value.__func__ if isinstance(value, (staticmethod, classmethod)) else value
        mark = _mark_of(inner)
        # robot's @keyword only counts on the class, like in RF
        if mark is None and (on_instance or getattr(inspect.unwrap(inner), "robot_name", False) is False):
            continue
        raw = _plain(inner)
        func = getattr(obj, attr)
        if mark is None:
            name = raw.robot_name or printable_name(raw.__name__, code_style=True)
            part = _Part.create(func, raw, name, tuple(getattr(raw, "robot_tags", ())), False)
            _apply_robot_types(part, getattr(raw, "robot_types", ()))
            found.plain.append(part)
        elif mark.kind == "action":
            found.actions.append(_Part.create(func, raw, mark.pattern, mark.tags, True, mark.groups))
        else:
            found.targets.append(_Part.create(func, raw, mark.pattern, mark.tags, False, mark.groups))
    for part in (*found.actions, *found.targets, *found.plain):
        part.owner, part.label = obj, label
    return found


def _walk(obj: object, label: str, found: list[tuple[object, str]], seen: set[int]) -> None:
    """Collect every object reachable through ``components``; the same object counts once."""
    if id(obj) in seen:
        return
    seen.add(id(obj))
    found.append((obj, label))
    config: _Config = getattr(type(obj), _CONFIG, _Config())
    for name in config.components:
        component = getattr(obj, name, None)
        if component is None:
            raise TypeError(f"{label}: component '{name}' is not set (assign it in __init__)")
        _walk(component, f"{label}.{name}", found, seen)


def _match_key(name: str) -> str:
    """What Robot matches on: case, spaces and underscores ignored, embedded names don't matter."""
    out, rest = [], name
    for m in _tokens(name):
        out.append(f"{m.before}${{:{_base(m).partition(':')[2]}}}")
        rest = m.after
    return normalize("".join(out) + rest, ignore="_")


def _duplicate(new: _Keyword, old: _Keyword) -> str:
    message = f"Duplicate keyword '{new.name}'"
    if new.name != old.name:
        message += f" (same as '{old.name}' for Robot)"
    for a, b in zip(old.parts, new.parts):
        if a.owner is not b.owner:
            if type(a.owner) is type(b.owner):
                cls = type(a.owner).__name__
                return f"{message}: {a.label} and {b.label} are two different {cls} instances. Share one instance or remove one."
            return f"{message}: from {a.label} and {b.label}"
    return message


def _pairs(act: _Part, tgt: _Part) -> bool:
    return bool(act.groups & tgt.groups) or ANY in act.groups or ANY in tgt.groups


def _collect(instance: object) -> dict[str, _Keyword]:
    objects: list[tuple[object, str]] = []
    _walk(instance, type(instance).__name__, objects, set())
    scans = [_scan(obj, label) for obj, label in objects]
    actions = [a for s in scans for a in s.actions]
    targets = [t for s in scans for t in s.targets]
    keywords = [_Keyword(p, None) for s in scans for p in s.plain]
    keywords += [_Keyword(a, t) for a in actions for t in targets if _pairs(a, t)]
    seen: dict[str, _Keyword] = {}
    for kw in keywords:
        key = _match_key(kw.name)
        if key in seen:
            raise TypeError(_duplicate(kw, seen[key]))
        seen[key] = kw
    return {kw.name: kw for kw in keywords}


def _keywords(self) -> dict[str, _Keyword]:
    cache = self.__dict__.get(_CACHE)
    if cache is None:
        cache = self.__dict__[_CACHE] = _collect(self)
    return cache


def get_keyword_names(self):
    return list(_keywords(self))


def run_keyword(self, name, args, named=None):
    return _keywords(self)[name].run(args, named or {})


def get_keyword_documentation(self, name):
    if name == "__intro__":
        return inspect.getdoc(type(self)) or ""
    if name == "__init__":
        init = type(self).__init__
        return "" if init is object.__init__ else inspect.getdoc(init) or ""
    return _keywords(self)[name].doc()


def get_keyword_arguments(self, name):
    return _keywords(self)[name].arguments()


def get_keyword_types(self, name):
    return _keywords(self)[name].types()


def get_keyword_tags(self, name):
    return _keywords(self)[name].tags()


def get_keyword_source(self, name):
    if name in ("__intro__", "__init__"):
        return None
    return _keywords(self)[name].source()


class DynamicLibrary(Protocol):
    """What ``@library`` adds; ``typing.cast`` to it to call the API from Python."""

    def get_keyword_names(self) -> list[str]: ...
    def run_keyword(self, name: str, args: Sequence[Any], named: dict[str, Any] | None = None) -> Any: ...
    def get_keyword_documentation(self, name: str) -> str: ...
    def get_keyword_arguments(self, name: str) -> list: ...
    def get_keyword_types(self, name: str) -> dict[str, Any]: ...
    def get_keyword_tags(self, name: str) -> list[str]: ...
    def get_keyword_source(self, name: str) -> str | None: ...


_API = {
    f.__name__: f
    for f in (
        get_keyword_names,
        run_keyword,
        get_keyword_documentation,
        get_keyword_arguments,
        get_keyword_types,
        get_keyword_tags,
        get_keyword_source,
    )
}


@dataclass(frozen=True)
class _Config:
    components: tuple[str, ...] = ()


T = TypeVar("T", bound=type)


@overload
def library(cls: T, /) -> T: ...
@overload
def library(*, components: Iterable[str] = ()) -> Callable[[T], T]: ...
def library(cls: T | None = None, /, *, components: Iterable[str] = ()) -> T | Callable[[T], T]:
    """Add the dynamic library API to a class (no base class needed).

    ``components`` names attributes, set in ``__init__``, holding more objects
    with actions, targets and keywords. Components may have components; every
    reachable object (the same object counts once) joins one flat pool, where
    every action pairs with every target sharing one of its groups.
    """
    config = _Config(tuple(components))

    def decorate(klass: T) -> T:
        clash = sorted(set(_API) & set(vars(klass)))
        if clash:
            raise TypeError(f"{klass.__name__} already defines {', '.join(clash)}")
        for name, func in _API.items():
            setattr(klass, name, func)
        setattr(klass, _CONFIG, config)
        return klass

    return decorate if cls is None else decorate(cls)
