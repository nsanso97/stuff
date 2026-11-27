import sys
from functools import partial, partialmethod
from pathlib import Path
from typing import cast

import pytest
from FormLibrary import FormLibrary
from robot.api.deco import keyword
from robot.running.arguments import DynamicArgumentParser

from crosskw import ANY, DynamicLibrary, action, library, target


@pytest.fixture
def lib():
    return FormLibrary()


def test_cross_product_with_group_filter(lib):
    assert lib.get_keyword_names() == [
        "Get Calls",
        "Select '${color}' in field '${field}'",
        "Type '${text}' in field '${field}'",
        r"Type '${text}' in row ${row:\d+}",
        "Click in field '${field}'",
        r"Click in row ${row:\d+}",
    ]


@pytest.mark.parametrize(
    "name, spec",
    [
        ("Select '${color}' in field '${field}'", ["color", "name", "/", ("index", 0), "*", ("force", False)]),
        ("Type '${text}' in field '${field}'", ["text", "name", "/", ("delay", 0.0), ("index", 0), "*keys"]),
        (r"Click in row ${row:\d+}", ["row", "/", ("button", "left"), ("column", None), "**modifiers"]),
        ("Get Calls", []),
    ],
)
def test_arguments(lib, name, spec):
    assert lib.get_keyword_arguments(name) == spec
    DynamicArgumentParser().parse(spec)  # robot accepts it


def test_types(lib):
    assert lib.get_keyword_types("Select '${color}' in field '${field}'") == {
        "color": str,
        "name": str,
        "index": int,
        "force": bool,
        "return": str,
    }
    assert lib.get_keyword_types(r"Click in row ${row:\d+}")["column"] == (str | None)


def test_tags_from_decorators_and_docstrings(lib):
    assert lib.get_keyword_tags("Click in field '${field}'") == ["mouse", "field"]
    assert lib.get_keyword_tags(r"Click in row ${row:\d+}") == ["mouse", "table"]


def test_doc_combines_both_and_strips_tags(lib):
    doc = lib.get_keyword_documentation(r"Type '${text}' in row ${row:\d+}")
    assert doc.startswith("Type ``text``, then press ``keys``.")
    assert r"*Target:* ``in row ${row:\d+}``" in doc
    assert "Tags:" not in doc
    assert lib.get_keyword_documentation("__intro__").startswith("Fills forms.")
    assert lib.get_keyword_documentation("__init__").startswith("``prefix``")


def test_source_points_to_action_def_line(lib):
    path, line = lib.get_keyword_source("Select '${color}' in field '${field}'").rsplit(":", 1)
    assert path.endswith("FormLibrary.py")
    assert Path(path).read_text().splitlines()[int(line) - 1].strip().startswith("def select_color")


def test_run_keyword_routes_args(lib):
    ret = lib.run_keyword("Select '${color}' in field '${field}'", ["red", "Color"], {"index": 2, "force": True})
    assert ret == "red"
    assert lib.get_calls() == [
        "in_field('Color', index=2)",
        "select_color(Field(name='Color', index=2), 'red', force=True)",
    ]
    lib.run_keyword(r"Click in row ${row:\d+}", [4, "middle"], {"column": "B", "alt": True})
    assert lib.get_calls() == [
        "in_row(4, column='B')",
        "click(Cell(row=4, column='B'), button='middle', modifiers={'alt': True})",
    ]


# --- edge cases on ad-hoc libraries -------------------------------------------


def api(obj: object) -> DynamicLibrary:
    return cast("DynamicLibrary", obj)


def make(*funcs):
    return api(library(type("Lib", (), {f.__name__: f for f in funcs}))())


def test_duplicate_embedded_names_are_renamed():
    @action("Set '${value}'", group="g")
    def set_(self, target, value):
        return (target, value)

    @target("in '${value}'", group="g")
    def in_(self, value):
        return f"<{value}>"

    lib = make(set_, in_)
    [name] = lib.get_keyword_names()
    assert name == "Set '${value}' in '${value_2}'"
    assert lib.get_keyword_arguments(name) == ["value", "value_2", "/"]
    assert lib.run_keyword(name, ["a", "b"], {}) == ("<b>", "a")


def test_target_positionals_become_named_only_when_needed():
    @action("Do", group="g")
    def do(self, target, a=1):
        return target, a

    @target("at ${x}", group="g")
    def at(self, x, required):
        return x, required

    lib = make(do, at)
    assert lib.get_keyword_arguments("Do at ${x}") == ["x", "/", ("a", 1), "*", "required"]
    assert lib.run_keyword("Do at ${x}", ["X", 5], {"required": "r"}) == (("X", "r"), 5)


def test_positional_only_extras():
    @action("Do", group="g")
    def do(self, target, a, /, b):
        return target, a, b

    @target("at ${x}", group="g")
    def at(self, x, /, c):
        return x, c

    lib = make(do, at)
    assert lib.get_keyword_arguments("Do at ${x}") == ["x", "a", "/", "b", "c"]
    assert lib.run_keyword("Do at ${x}", ["X", 1, 2], {"c": 3}) == (("X", 3), 1, 2)


def test_static_and_class_methods():
    class Lib:
        @staticmethod
        @target("here", group="g")
        def here():
            return "H"

        @classmethod
        @action("Poke", group="g")
        def poke(cls, target, n: int = 1):
            return cls.__name__, target, n

    lib = api(library(Lib)())
    assert lib.run_keyword("Poke here", [], {"n": 3}) == ("Lib", "H", 3)


def test_plain_keyword_with_embedded_args():
    @keyword("Add ${n} items")
    def add(self, n: int, *, to="cart"):
        return n, to

    lib = make(add)
    assert lib.get_keyword_arguments("Add ${n} items") == ["n", "/", "*", ("to", "cart")]
    assert lib.run_keyword("Add ${n} items", [2], {"to": "bag"}) == (2, "bag")


def _err(*funcs):
    with pytest.raises(TypeError) as exc:
        make(*funcs).get_keyword_names()
    return str(exc.value)


def test_error_duplicate_normal_arg():
    @action("Do", group="g")
    def do(self, target, timeout=1): ...

    @target("there", group="g")
    def there(self, timeout=2): ...

    assert "argument 'timeout' defined more than once" in _err(do, there)


def test_error_both_var_positional():
    @action("Do", group="g")
    def do(self, target, *a): ...

    @target("there", group="g")
    def there(self, *b): ...

    assert "both action and target accept variadic positional" in _err(do, there)


def test_error_both_var_keyword():
    @action("Do", group="g")
    def do(self, target, **a): ...

    @target("there", group="g")
    def there(self, **b): ...

    assert "both action and target accept variadic keyword" in _err(do, there)


def test_error_unmergeable_positional_only():
    @action("Do", group="g")
    def do(self, target, a=1, /): ...

    @target("there", group="g")
    def there(self, b, /): ...

    assert "cannot merge arguments: required positional argument 'b' follows one with a default" in _err(do, there)


def test_error_missing_embedded_params():
    @action("Do ${a} ${b}", group="g")
    def do(self, target, a): ...

    @target("there", group="g")
    def there(self): ...

    assert "needs target + 2 leading positional" in _err(do, there)


def test_error_clash_with_existing_api():
    class Lib:
        def get_keyword_names(self):
            return []

    with pytest.raises(TypeError, match="already defines get_keyword_names"):
        library(Lib)


def test_plain_keyword_types_override():
    @keyword(types={"n": int})
    def by_dict(self, n): ...

    @keyword(types=[float])
    def by_list(self, a, b: int): ...

    @keyword(types=None)
    def disabled(self, n: int) -> int: ...

    lib = make(by_dict, by_list, disabled)
    assert lib.get_keyword_types("By Dict") == {"n": int}
    assert lib.get_keyword_types("By List") == {"a": float, "b": int}
    assert lib.get_keyword_types("Disabled") == {}


def test_merge_by_inheritance_crosses_classes():
    @library
    class Actions:
        @action("Poke", group="g")
        def poke(self, target):
            return f"poke {target}"

    @library
    class Targets:
        @target("at ${x}", group="g")
        def at(self, x):
            return f"<{x}>"

    class Merged(Actions, Targets):
        pass

    lib = api(Merged())
    assert lib.get_keyword_names() == ["Poke at ${x}"]
    assert lib.run_keyword("Poke at ${x}", ["1"], {}) == "poke <1>"


# --- components: one flat pool ----------------------------------------------------


class _Acts:
    @action("Poke", group="g")
    def poke(self, target):
        return f"poke {target}"


class _Tgts:
    @target("there", group="g")
    def there(self):
        return "T"


def test_components_pool_includes_owner():
    @library(components=["acts", "tgts"])
    class Owner:
        def __init__(self):
            self.acts, self.tgts = _Acts(), _Tgts()

        @target("here", group="g")
        def here(self):
            return "H"

    lib = api(Owner())
    assert lib.get_keyword_names() == ["Poke here", "Poke there"]
    assert lib.run_keyword("Poke there", [], {}) == "poke T"


def test_nesting_is_flat():
    @library(components=["tgts"])
    class Inner:
        def __init__(self):
            self.tgts = _Tgts()

    @library(components=["acts", "inner"])
    class Nested:
        def __init__(self):
            self.acts, self.inner = _Acts(), Inner()

    @library(components=["acts", "tgts"])
    class Flat:
        def __init__(self):
            self.acts, self.tgts = _Acts(), _Tgts()

    nested, flat = api(Nested()), api(Flat())
    assert nested.get_keyword_names() == flat.get_keyword_names() == ["Poke there"]
    assert nested.run_keyword("Poke there", [], {}) == "poke T"


def test_component_not_set_reports_path():
    @library(components=["leaf"])
    class Mid:
        leaf = None

    @library(components=["mid"])
    class Root:
        def __init__(self):
            self.mid = Mid()

    with pytest.raises(TypeError, match=r"Root\.mid: component 'leaf' is not set"):
        api(Root()).get_keyword_names()


def test_same_object_twice_counts_once():
    @library(components=["a", "b", "c"])
    class Twice:
        def __init__(self):
            self.a = self.b = _Tgts()
            self.c = _Acts()

    assert api(Twice()).get_keyword_names() == ["Poke there"]


def test_cycle_is_harmless():
    @library(components=["me", "acts"])
    class Loop:
        def __init__(self):
            self.me, self.acts = self, _Acts()

        @target("loop", group="g")
        def loop(self):
            return "L"

    assert api(Loop()).get_keyword_names() == ["Poke loop"]


def test_two_instances_of_same_class_are_an_error():
    @library(components=["a", "b", "acts"])
    class Two:
        def __init__(self):
            self.a, self.b, self.acts = _Tgts(), _Tgts(), _Acts()

    with pytest.raises(TypeError) as exc:
        api(Two()).get_keyword_names()
    assert str(exc.value) == (
        "Duplicate keyword 'Poke there': Two.a and Two.b are two different _Tgts instances. "
        "Share one instance or remove one."
    )


def test_same_name_from_different_classes_is_an_error():
    class OtherTgts:
        @target("there", group="g")
        def there(self):
            return "other"

    @library(components=["a", "b", "acts"])
    class Clash:
        def __init__(self):
            self.a, self.b, self.acts = _Tgts(), OtherTgts(), _Acts()

    with pytest.raises(TypeError, match=r"^Duplicate keyword 'Poke there': from Clash\.a and Clash\.b$"):
        api(Clash()).get_keyword_names()


# --- groups ------------------------------------------------------------------------


def _pairs(*funcs):
    return sorted(make(*funcs).get_keyword_names())


def test_groups_pair_only_when_shared():
    @action("Pick", group="a")
    def pick(self, target): ...

    @action("Both", group=["a", "b"])
    def both(self, target): ...

    @action("Other", group="c")
    def other(self, target): ...

    @target("ta", group="a")
    def ta(self): ...

    @target("tb", group=("b",))
    def tb(self): ...

    assert _pairs(pick, both, other, ta, tb) == ["Both ta", "Both tb", "Pick ta"]


def test_star_group_pairs_with_everything():
    @action("Log", group="*")
    def log(self, target): ...

    @action("Pick", group="a")
    def pick(self, target): ...

    @target("ta", group="a")
    def ta(self): ...

    @target("tb", group="b")
    def tb(self): ...

    @target("anywhere", group=ANY)
    def anywhere(self): ...

    assert _pairs(log, pick, ta, tb, anywhere) == ["Log anywhere", "Log ta", "Log tb", "Pick anywhere", "Pick ta"]


@pytest.mark.parametrize("group", [None, [], "", ["a", None]])
def test_bad_group_is_an_error(group):
    with pytest.raises((TypeError, ValueError), match="group"):
        action("X", group=group)


def test_group_is_required():
    with pytest.raises(TypeError, match="group"):
        action("X")  # pyright: ignore[reportCallIssue]


def test_annotations_dont_affect_pairing():
    class A: ...

    class B: ...

    @action("Use", group="g")
    def use(self, target: B): ...

    @target("a", group="g")
    def a(self) -> A: ...

    assert _pairs(use, a) == ["Use a"]


def test_string_tags_are_one_tag():
    @action("Act", tags="mouse", group="g")
    def act(self, target): ...

    @target("t", tags=("a", "b"), group="g")
    def t(self): ...

    assert make(act, t).get_keyword_tags("Act t") == ["mouse", "a", "b"]


# --- duplicates as Robot sees them ------------------------------------------------


def test_names_differing_in_case_and_spaces_are_duplicates():
    @action("Click", group="g")
    def click(self, target): ...

    @target("in field", group="g")
    def f(self): ...

    @target("in_Field", group="g")
    def g(self): ...

    assert "Duplicate keyword 'Click in_Field' (same as 'Click in field' for Robot)" in _err(click, f, g)


def test_embedded_names_differing_only_in_variable_are_duplicates():
    @keyword("Set ${a}")
    def one(self, a): ...

    @keyword("set ${b}")
    def two(self, b): ...

    assert "same as 'Set ${a}' for Robot" in _err(one, two)


def test_different_embedded_regex_is_not_a_duplicate():
    @keyword(r"Set ${a:\d+}")
    def one(self, a): ...

    @keyword(r"Set ${a:[a-z]+}")
    def two(self, a): ...

    assert len(make(one, two).get_keyword_names()) == 2


# --- decorating external callables -------------------------------------------------


class Ext:
    """Not a crosskw class: its methods are made actions/targets by whoever uses it."""

    def __init__(self, name="ext"):
        self.name = name

    def log(self, target, msg: str = "hi") -> str:
        """Log ``msg`` about the target."""
        return f"{self.name} log {target} {msg}"

    def here(self) -> str:
        return f"{self.name} here"


def shout(lib, target, times: int = 1):
    """Shout at the target."""
    return f"{type(lib).__name__} shouts {target} x{times}"


def test_bound_method_set_in_init():
    @library
    class Lib:
        def __init__(self, ext):
            self.ext = ext
            self.log = action("Log", group="*")(ext.log)
            self.here = target("here", group="g")(ext.here)

    lib = api(Lib(Ext()))
    assert lib.get_keyword_names() == ["Log here"]
    assert lib.get_keyword_arguments("Log here") == [("msg", "hi")]
    assert lib.get_keyword_types("Log here") == {"msg": str, "return": str}
    assert lib.get_keyword_documentation("Log here").startswith("Log ``msg`` about the target.")
    path, line = cast("str", lib.get_keyword_source("Log here")).rsplit(":", 1)
    assert Path(path).read_text().splitlines()[int(line) - 1].strip().startswith("def log")
    assert lib.run_keyword("Log here", [], {"msg": "yo"}) == "ext log ext here yo"


def test_same_callable_decorated_twice():
    @library
    class Lib:
        def __init__(self, ext):
            self.a = action("A", group="x")(ext.log)
            self.b = action("B", group="y")(ext.log)
            self.tx = target("tx", group="x")(ext.here)
            self.ty = target("ty", group="y")(ext.here)

    lib = api(Lib(Ext()))
    assert sorted(lib.get_keyword_names()) == ["A tx", "B ty"]
    assert lib.run_keyword("B ty", ["!"], {}) == "ext log ext here !"


def test_class_level_function_reused_without_collision():
    @library
    class One:
        loud = action("Shout", group="g")(shout)
        quiet = action("Whisper", group="g")(shout)

        @target("t", group="g")
        def t(self):
            return "T"

    @library
    class Two:
        yell = action("Yell", group="g")(shout)

        @target("t", group="g")
        def t(self):
            return "T"

    assert sorted(api(One()).get_keyword_names()) == ["Shout t", "Whisper t"]
    assert api(Two()).get_keyword_names() == ["Yell t"]
    assert api(Two()).run_keyword("Yell t", [3], {}) == "Two shouts T x3"  # binds like a method
    assert not hasattr(shout, "__crosskw__")  # the original is untouched


def test_class_level_bound_method_is_not_bound_again():
    ext = Ext("shared")

    @library
    class Lib:
        log = action("Log", group="g")(ext.log)
        here = target("here", group="g")(ext.here)

    assert api(Lib()).run_keyword("Log here", [], {}) == "shared log shared here hi"


def test_instance_attribute_shadows_class_attribute():
    @library
    class Lib:
        @target("t", group="g")
        def t(self):
            return "T"

        @action("Old", group="g")
        def log(self, target): ...

        def __init__(self):
            self.log = action("New", group="g")(Ext().log)

    assert api(Lib()).get_keyword_names() == ["New t"]


def test_static_and_class_methods_in_either_order():
    class Lib:
        @action("Poke", group="g")
        @staticmethod
        def poke(target):
            return f"poke {target}"

        @target("here", group="g")
        @classmethod
        def here(cls):
            return cls.__name__

    assert api(library(Lib)()).run_keyword("Poke here", [], {}) == "poke Lib"


def test_mocks_and_other_attributes_are_ignored():
    from unittest.mock import MagicMock

    @library
    class Lib:
        def __init__(self):
            self.driver = MagicMock()
            self.log = action("Log", group="g")(Ext().log)
            self.here = target("here", group="g")(Ext().here)

    assert api(Lib()).get_keyword_names() == ["Log here"]


def test_decorating_a_non_callable_is_an_error():
    with pytest.raises(TypeError, match="is not callable"):
        action("X", group="g")(42)  # pyright: ignore[reportArgumentType]


def test_component_with_actions_set_in_init():
    class Wrapper:
        def __init__(self, ext):
            self.log = action("Log", group="g")(ext.log)

    @library(components=["wrapper"])
    class Lib:
        def __init__(self):
            self.wrapper = Wrapper(Ext())

        @target("t", group="g")
        def t(self):
            return "T"

    assert api(Lib()).run_keyword("Log t", [], {}) == "ext log T hi"


def click(lib, target, btn: str = "left", count: int = 1) -> str:
    """Click the target."""
    return f"{type(lib).__name__} {btn} click {target} x{count}"


class Mouse:
    def click(self, target, btn: str = "left", count: int = 1) -> str:
        """Click the target."""
        return f"mouse {btn} click {target} x{count}"


def test_partial_of_bound_method_in_init():
    @library
    class Lib:
        def __init__(self, mouse):
            self.left = action("Click", group="g")(partial(mouse.click, btn="left"))
            self.right = action("Right Click", group="g")(partial(mouse.click, btn="right"))
            self.double = action("Double Click", group="g")(partial(mouse.click, count=2))
            self.here = target("here", group="g")(lambda: "H")

    lib = api(Lib(Mouse()))
    assert lib.run_keyword("Right Click here", [], {}) == "mouse right click H x1"
    assert lib.run_keyword("Double Click here", [], {}) == "mouse left click H x2"
    assert lib.get_keyword_arguments("Right Click here") == ["*", ("btn", "right"), ("count", 1)]
    assert lib.get_keyword_types("Right Click here") == {"btn": str, "count": int, "return": str}
    assert lib.get_keyword_documentation("Right Click here").startswith("Click the target.")
    path, line = cast("str", lib.get_keyword_source("Right Click here")).rsplit(":", 1)
    assert Path(path).read_text().splitlines()[int(line) - 1].strip().startswith("def click")


def test_partialmethod_at_class_level():
    @library
    class Lib:
        left = action("Click", group="g")(partialmethod(click, btn="left"))
        right = action("Right Click", group="g")(partialmethod(click, btn="right"))

        @target("here", group="g")
        def here(self):
            return "H"

    lib = api(Lib())
    assert lib.run_keyword("Right Click here", [], {"count": 3}) == "Lib right click H x3"
    assert lib.get_keyword_arguments("Click here") == ["*", ("btn", "left"), ("count", 1)]
    assert lib.get_keyword_types("Click here")["count"] is int


@pytest.mark.skipif(sys.version_info < (3, 14), reason="partial binds like a method from 3.14")
def test_partial_at_class_level_binds_like_python():
    @library
    class Lib:
        right = action("Right Click", group="g")(partial(click, btn="right"))

        @target("here", group="g")
        def here(self):
            return "H"

    assert api(Lib()).run_keyword("Right Click here", [], {}) == "Lib right click H x1"


class Keys:
    def press(self, target, key, count, delay: float = 0.0):  # key and count are required positionals
        return f"press {key} on {target} x{count} delay={delay}"

    def type(self, target, text, mode):
        return f"type {text!r} {mode} into {target}"


def test_partial_presets_required_positional_by_keyword():
    @library
    class Lib:
        def __init__(self, keys):
            self.enter = action("Press Enter", group="g")(partial(keys.press, key="ENTER"))
            self.at = target("at ${x}", group="g")(lambda x: f"<{x}>")

    lib = api(Lib(Keys()))
    # like Python: a parameter preset by keyword, and every one after it, becomes named-only
    assert lib.get_keyword_arguments("Press Enter at ${x}") == [
        "x",
        "/",
        "*",
        ("key", "ENTER"),
        "count",
        ("delay", 0.0),
    ]
    assert lib.run_keyword("Press Enter at ${x}", ["A"], {"count": 2}) == "press ENTER on <A> x2 delay=0.0"


def test_partial_preset_after_embedded_param():
    @library
    class Lib:
        def __init__(self, keys):
            self.fast = action("Type '${text}'", group="g")(partial(keys.type, mode="fast"))
            self.at = target("at ${x}", group="g")(lambda x: f"<{x}>")

    assert api(Lib(Keys())).run_keyword("Type '${text}' at ${x}", ["hi", "A"], {}) == "type 'hi' fast into <A>"


def test_partial_preset_of_embedded_param_is_an_error():
    @library
    class Lib:
        def __init__(self, keys):
            self.bad = action("Type '${mode}'", group="g")(partial(keys.type, text="x"))  # mode is now named-only

    with pytest.raises(TypeError, match=r"Keys\.type: needs target \+ 1 leading positional"):
        api(Lib(Keys())).get_keyword_names()
