"""End-to-end: robot, libdoc, robocop and the RobotCode language server."""

import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from lsp_client import LspClient
from robot import run
from robot.libdocpkg import LibraryDocumentation
from robot.result import ExecutionResult

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
LINT = ROOT / "tests" / "lint" / "usage.robot"
EXPECTED_LINT = {  # (line, message) planted in usage.robot
    (14, "No keyword with name 'Select 'red' in row 1' found."),
    (15, "No keyword with name 'Click in row abc' found."),
}


@pytest.mark.parametrize(("suite", "count"), [("acceptance.robot", 14), ("components.robot", 10), ("presets.robot", 6)])
def test_robot_acceptance(tmp_path, suite, count):
    with (tmp_path / "out.txt").open("w") as stdout:
        rc = run(
            str(ROOT / "tests" / suite),
            outputdir=str(tmp_path),
            pythonpath=[str(ROOT), str(ROOT / "example")],
            stdout=stdout,
        )
    stats = ExecutionResult(str(tmp_path / "output.xml")).statistics.total
    assert (rc, stats.failed) == (0, 0), (tmp_path / "out.txt").read_text()
    assert stats.passed == count


def test_libdoc():
    doc = LibraryDocumentation(str(ROOT / "example" / "FormLibrary.py"))
    kws = {kw.name: kw for kw in doc.keywords}
    kw = kws["Select '${color}' In Field '${field}'"]
    assert [str(a) for a in kw.args] == ["index: int = 0", "*", "force: bool = False"]
    assert str(kw.args.return_type) == "str"
    assert list(kw.tags) == ["field"]
    assert Path(kw.source).name == "FormLibrary.py" and kw.lineno == 58
    assert kw.short_doc == "Select ``color`` in a field (fields only)."
    assert [str(a) for a in doc.inits[0].args] == ["prefix: str = "]
    assert len(kws) == 6


def test_libdoc_components():
    doc = LibraryDocumentation(str(ROOT / "example" / "WebLib.py") + "::https://example.com")
    assert [str(a) for a in doc.inits[0].args] == ["url: str", "timeout: float = 5.0"]
    assert doc.inits[0].doc == "Open ``url``; ``timeout`` in seconds."
    kws = {kw.name: kw for kw in doc.keywords}
    assert set(kws) == {
        "Get Calls",
        "Row Count",
        "Fill '${text}' In Input '${label}'",
        "Read In Input '${label}'",
        r"Read In Row ${number:\d+}",
        "Delete For User ${user}",
        "Refund For Order ${order}",
        "Audit For User ${user}",
        "Audit For Order ${order}",
    }
    assert (Path(kws["Get Calls"].source).name, Path(kws["Read In Input '${label}'"].source).name) == (
        "WebLib.py",
        "parts.py",
    )
    nested = {kw.name for kw in LibraryDocumentation("NestedLib").keywords}
    assert "Read In Input '${label}'" in nested  # nesting doesn't isolate


def test_libdoc_presets():
    doc = LibraryDocumentation(str(ROOT / "example" / "MouseLib.py"))
    kws = {kw.name: kw for kw in doc.keywords}
    right = kws["Right Click On Button '${label}'"]
    assert [str(a) for a in right.args] == ["*", "button: str = right", "count: int = 1", "modifiers: str = "]
    assert right.short_doc == "Click ``target`` ``count`` times with ``button``, holding ``modifiers``."
    assert Path(right.source).name == "MouseLib.py"
    assert Path(right.source).read_text().splitlines()[right.lineno - 1].strip().startswith("def click")
    enter = kws["Press Enter On Button '${label}'"]
    assert [str(a) for a in enter.args] == ["*", "key: str = ENTER", "times: int", "delay: float = 0.0"]
    log = kws["Log Warning On Page '${title}'"]
    assert [str(a) for a in log.args] == ["*", "level: str = WARN", "message: str = "]
    assert "Click On Page '${title}'" not in kws
    assert len(kws) == 9  # 4 ui actions x 1 ui target + 2 log actions x 2 targets + Get Calls


@pytest.mark.parametrize("mode", ["--no-library-workers", "--library-workers"])
def test_robocop_project_rules(mode):
    out = subprocess.run(
        [
            BIN / "robocop",
            "check",
            "--root",
            ROOT / "tests" / "lint",
            "-P",
            ROOT,
            "-P",
            ROOT / "example",
            *[a for r in ("KW05", "KW06", "ARG08", "ARG09", "IMP06") for a in ("--select", r)],
            "--no-cache",
            mode,
            ROOT / "tests" / "lint",
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout
    found = set(re.findall(r"(\w+)\.robot:(\d+):\d+ (\w+) (.*)", out))
    assert found == {
        ("usage", "14", "KW05", "Keyword 'Select 'red' in row 1' not found"),
        ("usage", "15", "KW05", "Keyword 'Click in row abc' not found"),
        ("usage", "16", "ARG08", "Keyword 'Get Calls' expects 0 arguments but 1 provided"),
        ("components", "14", "KW05", "Keyword 'WebLib.Delete for order 3' not found"),
        ("components", "15", "ARG08", "Keyword 'WebLib.Row Count' expects 0 arguments but 1 provided"),
        ("components", "16", "KW05", "Keyword 'NestedLib.Fill 'x' in row 1' not found"),
    }, out


def test_robotcode_analyze():
    out = subprocess.run(
        [BIN / "robotcode", "analyze", "code", LINT], check=False, capture_output=True, text=True, cwd=ROOT
    ).stdout
    found = {(int(l), m) for l, m in re.findall(r"usage\.robot:(\d+):\d+: \[ERROR\] \w+: (.*)", out)}
    assert found == EXPECTED_LINT | {(16, "Keyword 'FormLibrary.Get Calls' expected 0 arguments, got 1.")}, out


def test_robotcode_analyze_components():
    lint = ROOT / "tests" / "lint" / "components.robot"
    out = subprocess.run(
        [BIN / "robotcode", "analyze", "code", lint], check=False, capture_output=True, text=True, cwd=ROOT
    ).stdout
    found = {(int(l), m) for l, m in re.findall(r"components\.robot:(\d+):\d+: \[ERROR\] \w+: (.*)", out)}
    assert found == {
        (14, "No keyword with name 'WebLib.Delete for order 3' found."),
        (15, "Keyword 'WebLib.Row Count' expected 0 arguments, got 1."),
        (16, "No keyword with name 'NestedLib.Fill 'x' in row 1' found."),
    }, out


# --- language server ------------------------------------------------------------

PROBE = """\
*** Settings ***
Library     FormLibrary


*** Test Cases ***
Probe
    Select 'red' in field 'Color'    force=${True}    index=1
    Sel
    Click in field 'OK'
    Type 'x' in row 3    0.5    column=A
"""
#   line 6: full call; line 7: partial name; line 8: trailing args slot; line 9: second action/target


@dataclass
class Probe:
    client: LspClient
    doc: Path
    diags: list = field(default_factory=list)

    def at(self, method: str, line: int, char: int, **extra):
        return self.client.at(method, self.doc, line, char, **extra)


@pytest.fixture(scope="module")
def lsp():
    doc = ROOT / "tests" / "lint" / "_lsp_probe.robot"
    doc.write_text(PROBE)
    probe = Probe(LspClient(ROOT), doc)
    probe.client.open(doc, PROBE)
    # robotcode and robocop results arrive in separate publishes, in any order
    sources = set()
    while sources != {"robotcode", "robocop"}:
        batch = probe.client.diagnostics(doc)
        probe.diags += batch
        sources |= {d["source"] for d in batch}
    yield probe
    probe.client.close()
    doc.unlink()


def _items(result):
    return result["items"] if isinstance(result, dict) else result


def test_lsp_diagnostics(lsp):
    own = {(d["range"]["start"]["line"], d["message"]) for d in lsp.diags if d["source"] == "robotcode"}
    assert own == {(7, "No keyword with name 'Sel' found.")}
    # robocop also runs inside the LSP; default NAME18 wants "In Field" (each_word_capitalized)
    assert {d["range"]["start"]["line"] for d in lsp.diags if d.get("code", "").startswith("NAME18")} == {6, 8, 9}


def test_lsp_hover(lsp):
    md = lsp.at("hover", 6, 6)["contents"]["value"]
    for part in (
        "Select '${color}' In Field '${field}'",
        "`index`",
        "`int`",
        "force",
        "`bool`",
        "**Return Type**: `str`",
        "- field",
        "Select `color` in a field",
        "**Target:** `in field '${field}'`",
        "Field with label `name`",
    ):
        assert part in md, part


def test_lsp_definition(lsp):
    for line, col, def_line in ((6, 6, "def select_color"), (9, 6, "def type_text")):
        [found] = lsp.at("definition", line, col)
        path = Path(found["uri"].removeprefix("file://"))
        assert path.name == "FormLibrary.py"
        assert path.read_text().splitlines()[found["range"]["start"]["line"]].strip().startswith(def_line)


def test_lsp_signature_help(lsp):
    sig = lsp.at("signatureHelp", 6, 40, context={"triggerKind": 1, "isRetrigger": False})
    [s] = sig["signatures"]
    labels = [p["label"].replace("\u200d", "") for p in s["parameters"]]
    assert labels[0] == "index: int = ${0}" and labels[1].endswith(
        "force: bool = ${False}"
    )  # prefixed with a named-only icon
    sig = lsp.at("signatureHelp", 9, 30, context={"triggerKind": 1, "isRetrigger": False})
    assert [p["label"].replace("\u200d", "") for p in sig["signatures"][0]["parameters"]] == [
        "delay: float = ${0.0}",
        "column: str | None = ${None}",
        "*keys: str",
    ]


def test_lsp_keyword_completion(lsp):
    labels = {i["label"] for i in _items(lsp.at("completion", 7, 7, context={"triggerKind": 1}))}
    assert {
        "Select '${color}' In Field '${field}'",
        "Type '${text}' In Field '${field}'",
        r"Type '${text}' In Row ${row:\d+}",
        "Click In Field '${field}'",
        r"Click In Row ${row:\d+}",
        "Get Calls",
    } <= labels
    assert not any("helper" in l.lower() for l in labels)


def test_lsp_named_arg_completion(lsp):
    labels = [i["label"] for i in _items(lsp.at("completion", 8, 27, context={"triggerKind": 1}))]
    assert {"button=", "index="} <= set(labels)


def test_lsp_references(lsp):
    refs = lsp.at("references", 6, 6, context={"includeDeclaration": False})
    assert {(Path(r["uri"]).name, r["range"]["start"]["line"]) for r in refs} >= {("_lsp_probe.robot", 6)}


COMPONENTS_PROBE = """\
*** Settings ***
Library     WebLib    https://example.com
Library     NestedLib


*** Test Cases ***
Probe
    WebLib.Read in input 'Name'    strip=${True}
    WebLib.Delete for user 3
    NestedLib.Fill 'a' in dialog 'Login'
"""


def test_lsp_components(lsp):
    doc = ROOT / "tests" / "lint" / "_lsp_components.robot"
    doc.write_text(COMPONENTS_PROBE)
    try:
        lsp.client.open(doc, COMPONENTS_PROBE)
        diags = lsp.client.diagnostics(doc)
        assert not [d for d in diags if d["source"] == "robotcode"]
        # keyword from a component: definition lands in parts.py
        [found] = lsp.client.at("definition", doc, 7, 12)
        path = Path(found["uri"].removeprefix("file://"))
        assert path.name == "parts.py"
        assert path.read_text().splitlines()[found["range"]["start"]["line"]].strip().startswith("def read")
        md = lsp.client.at("hover", doc, 7, 12)["contents"]["value"]
        assert "Read the text of the target." in md and "**Target:** `in input '${label}'`" in md
        # nested component keyword (action two levels down, target on the root)
        [found] = lsp.client.at("definition", doc, 9, 16)
        path = Path(found["uri"].removeprefix("file://"))
        assert path.name == "parts.py"
        assert path.read_text().splitlines()[found["range"]["start"]["line"]].strip().startswith("def fill")
        md = lsp.client.at("hover", doc, 9, 16)["contents"]["value"]
        assert "Fill `text`" in md and "**Target:** `in dialog '${name}'`" in md
        # group blocking is visible in completion: users can be deleted, orders can't
        items = lsp.client.at("completion", doc, 8, 11, context={"triggerKind": 1})
        labels = {i["label"] for i in (items["items"] if isinstance(items, dict) else items)}
        assert {"Delete For User ${user}", "Audit For Order ${order}"} <= labels
        assert "Delete For Order ${order}" not in labels
        # library import: hover shows the owner's __init__ args and doc
        md = lsp.client.at("hover", doc, 1, 14)["contents"]["value"]
        assert "url" in md and "timeout" in md and "Open `url`" in md
    finally:
        doc.unlink()
