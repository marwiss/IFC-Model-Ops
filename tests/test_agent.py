# SPDX-License-Identifier: AGPL-3.0-or-later
"""The command line (ifc_model_ops_cli) and the MCP server (ifc_model_ops_mcp) as a script and an agent use them: in
subprocesses, on a small model made with the core's new_model. Checking steps needs the standard library alone; the rest needs
IfcOpenShell and is skipped without it.

    python -I -m unittest discover -s tests
"""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ifc_model_ops as core  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None

STEPS = [
    {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
    {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W1"},
    {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 4], "thickness": 0.2, "height": 3, "name": "W2"},
    {"tool": "delete_elements", "ids": ["new-2"], "confirm": True},
]


def run(*args, stdin=None):
    """The command line in a subprocess with this Python: (exit code, its JSON output or its text)."""
    p = subprocess.run([sys.executable, "-m", "ifc_model_ops_cli", *args], cwd=ROOT, input=stdin, capture_output=True,
                       text=True, encoding="utf-8", timeout=300)
    try:
        return p.returncode, json.loads(p.stdout)
    except ValueError:
        return p.returncode, p.stdout + p.stderr


class CheckTest(unittest.TestCase):
    """check_steps against the catalogue, without a model."""

    def test_examples_are_valid(self):
        for op in cli.catalogue()["operations"]:
            for example in op["examples"]:
                self.assertEqual(cli.check_steps([example["operation"]]), [], op["name"])

    def test_refused_steps_name_code_step_and_field(self):
        bad = [STEPS[0], dict(STEPS[1], start=[0, 0, 1], colour="red"), {"tool": "make_magic"}, "wall"]
        errors = cli.check_steps(bad)
        got = {(e["code"], e["step"], e["field"]) for e in errors}
        self.assertIn(("validation_error", 2, "steps[1].start"), got)
        self.assertIn(("validation_error", 2, "steps[1].colour"), got)
        self.assertIn(("unknown_operation", 3, "steps[2].tool"), got)
        self.assertIn(("validation_error", 4, "steps[3]"), got)
        for e in errors:
            self.assertEqual(sorted(e), ["code", "field", "hint", "message", "step"])
            self.assertTrue(e["hint"])

    @staticmethod
    def source(name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
            return fh.read()

    def test_the_catalogue_lists_every_code(self):
        """Every code the core, the command line and the MCP server raise is in the catalogue's errors with its hint, and no other (P-117)."""
        raised = set()
        for name in ("ifc_model_ops.py", "ifc_model_ops_cli.py", "ifc_model_ops_mcp.py"):
            for node in ast.walk(ast.parse(self.source(name))):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) in ("error", "_merge_refuse") and node.args:
                    raised |= {n.value for n in ast.walk(node.args[0]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
                if name == "ifc_model_ops_cli.py" and isinstance(node, ast.FunctionDef) and node.name == "error_from":
                    for a in (n for n in ast.walk(node) if isinstance(n, ast.Assign)):
                        first, value = a.targets[0], a.value
                        if isinstance(first, ast.Tuple) and getattr(first.elts[0], "id", "") == "code":
                            raised.add(value.elts[0].value)
                        elif getattr(first, "id", "") == "code":
                            raised.add(value.value)
        errors = cli.catalogue()["errors"]
        self.assertEqual(raised, set(errors["codes"]))
        self.assertEqual(cli.ERROR_CODES, {k: v["hint"] for k, v in errors["codes"].items()})
        self.assertEqual(list(cli.error("not_found", "x")), list(errors["form"]))

    def test_missing_argument(self):
        step = dict(STEPS[1])
        del step["height"]
        [e] = cli.check_steps([step])
        self.assertEqual((e["code"], e["field"]), ("validation_error", "steps[0].height"))
        [e] = cli.check_steps([dict(step, height=None)])
        self.assertEqual((e["code"], e["field"]), ("validation_error", "steps[0].height"))
        self.assertEqual(cli.check_steps([{"tool": "create_wall", "like": "new-1", "start": [0, 0], "end": [4, 0]}]), [])
        self.assertEqual([e["field"] for e in cli.check_steps([{"tool": "create_elements", "operation": "create_wall", "items": [{"start": [0, 0], "end": [4, 0]}]}])], ["steps[0].items[0].height"])

    def test_limits(self):
        cat = cli.catalogue()
        max_ids = cat["limits"]["max_ids"]["value"]
        step = {"tool": "delete_elements", "ids": ["new-%d" % (i + 1) for i in range(max_ids + 1)], "confirm": True}
        [e] = cli.check_steps([step])
        self.assertEqual((e["code"], e["field"]), ("limit_exceeded", "steps[0].ids"))
        self.assertIn("max_ids", e["hint"])
        e = cli.check_steps([STEPS[0]] * (cat["limits"]["max_steps"]["value"] + 1))[0]
        self.assertEqual((e["code"], e["field"], e["step"]), ("limit_exceeded", "steps", None))
        self.assertEqual(cli.check_steps({"tool": "create_wall"})[0]["field"], "steps")

    def test_core_errors_mapped(self):
        def mapped(message, steps=None, **attrs):
            exc = core.ModelOpsError(message)
            for k, v in attrs.items():
                setattr(exc, k, v)
            return cli.error_from(exc, steps)
        steps = [STEPS[0], dict(STEPS[1], storey="Plan 9"), {"tool": "create_spaces"}]
        e = mapped("step 2 (create_wall): no storey named 'Plan 9'; the storeys are Plan 1", steps)
        self.assertEqual((e["code"], e["step"], e["field"]), ("not_found", 2, "steps[1].storey"))
        self.assertEqual(e["message"], "step 2 (create_wall): no storey named 'Plan 9'; the storeys are Plan 1")
        e = mapped("step 2 (create_wall): thickness is at most 2 m", steps)
        self.assertEqual((e["code"], e["field"]), ("model_error", "steps[1].thickness"))
        self.assertEqual(mapped("step 3 (create_spaces): at most 500 rooms in one step", steps)["code"], "limit_exceeded")
        self.assertEqual(mapped("step 1: the GlobalId x is in the model already", steps, global_id="x")["code"], "already_applied")
        self.assertEqual(cli.error_from(ValueError("boom"))["code"], "internal_error")

    def test_cli_ops_describe_check(self):
        code, ops = run("ops", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([o["name"] for o in ops], [o["name"] for o in cli.catalogue()["operations"]])
        self.assertEqual(sorted(ops[0]), ["effect", "name", "since", "summary"])
        code, op = run("describe", "create_wall")
        self.assertEqual(code, 0)
        self.assertEqual(op["schema"]["properties"]["tool"], {"const": "create_wall"})
        self.assertTrue(op["examples"])
        self.assertIn("text_length", op["limits"])
        code, out = run("describe", "make_magic")
        self.assertEqual((code, out["errors"][0]["code"]), (2, "unknown_operation"))
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = os.path.join(tmp, "good.json"), os.path.join(tmp, "bad.json")
            with open(good, "w", encoding="utf-8") as f:
                json.dump({"steps": STEPS, "changeset_id": "c1"}, f)
            with open(bad, "w", encoding="utf-8") as f:
                json.dump([dict(STEPS[1], start="here")], f)
            self.assertEqual(run("check", good), (0, {"ok": True, "steps": 4, "errors": []}))
            code, out = run("check", bad)
            self.assertEqual(code, 1)
            self.assertEqual((out["errors"][0]["code"], out["errors"][0]["field"]), ("validation_error", "steps[0].start"))
            code, out = run("check", os.path.join(tmp, "missing.json"))
            self.assertEqual((code, out["errors"][0]["code"]), (2, "file_error"))
        code, text = run("--version")
        self.assertEqual(code, 0)
        self.assertIn("https://github.com/marwiss/IFC-Model-Ops", text)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.path("base.ifc")
        core.new_model().write(self.base)
        self.steps = self.path("steps.json")
        self.write(self.steps, STEPS)

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def write(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_apply_writes_and_reports(self):
        out = self.path("out.ifc")
        code, result = run("apply", self.base, self.steps, "-o", out, "--changeset-id", "cs-1")
        self.assertEqual(code, 0, result)
        self.assertTrue(result["ok"])
        self.assertEqual(result["output"], out)
        self.assertEqual([s["tool"] for s in result["steps"]], [s["tool"] for s in STEPS])
        wall = result["steps"][1]["created"][0]
        self.assertEqual((wall["ifc_class"], wall["name"], wall["ref"]), ("IfcWall", "W1", "new-1"))
        self.assertEqual(wall["global_id"], core.derived_global_id("cs-1", 2, 1))
        self.assertEqual(result["refs"]["new-1"], wall["global_id"])
        self.assertEqual(result["steps"][3]["deleted"][0]["name"], "W2")
        self.assertEqual(result["summary"], {"created": {"IfcBuildingStorey": 1, "IfcWall": 2}, "changed": {}, "deleted": {"IfcWall": 1}})
        self.assertEqual(result["finding_errors"], 0)
        self.assertIsInstance(result["findings"], list)
        self.assertIsInstance(result["notes"], list)
        import ifcopenshell
        model = ifcopenshell.open(out)
        self.assertEqual([w.Name for w in model.by_type("IfcWall")], ["W1"])
        self.assertEqual(model.by_type("IfcWall")[0].GlobalId, wall["global_id"])
        # The same change set id again on the written model is refused: its GlobalIds are there already.
        code, again = run("apply", out, self.steps, "-o", self.path("again.ifc"), "--changeset-id", "cs-1")
        self.assertEqual(code, 1)
        self.assertEqual(again["errors"][0]["code"], "already_applied")
        self.assertFalse(os.path.exists(self.path("again.ifc")))

    def test_letters_written_straight_into_the_file(self):
        """Raw UTF-8, with and without its mark, and Windows-1252 are read as the names they are, and written as STEP writes them."""
        name = "Vägg Å1, 100 €"
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "raw.ifc")
            for codec, mark in (("utf-8", b""), ("utf-8", b"\xef\xbb\xbf"), ("cp1252", b"")):
                with self.subTest(codec=codec, mark=mark):
                    text = core.new_model("IFC4").to_string()
                    project = next(line for line in text.splitlines() if "=IFCPROJECT(" in line)
                    fields = project.split(",")
                    fields[2] = "'%s'" % name
                    with open(path, "wb") as fh:
                        fh.write(mark + text.replace(project, ",".join(fields)).encode(codec))
                    model, err = cli.open_model(path)
                    self.assertIsNone(err)
                    self.assertEqual(model.by_type("IfcProject")[0].Name, name)
                    self.assertIsNone(cli.save_model(model, path))
                    with open(path, "rb") as fh:
                        self.assertTrue(fh.read().isascii())
                    again, _err = cli.open_model(path)  # held: since IfcOpenShell 0.9.1 an instance does not keep its file
                    self.assertEqual(again.by_type("IfcProject")[0].Name, name)

    def test_an_emoji_in_utf16(self):
        """A surrogate pair in \\X2\\, which IfcOpenShell reads as nothing, is read and written on in \\X4\\; a text that only shows such a
        code, and a file without one, are left as they are."""
        pair, wide = b"\\X2\\D83DDE00\\X0\\", b"\\X4\\0001F600\\X0\\"
        self.assertEqual(cli.spf_ascii(b"'a" + pair + b"'"), b"'a" + wide + b"'")
        self.assertEqual(cli.spf_ascii("'\u00e5' '".encode() + pair + b"'"), b"'\\X2\\00E5\\X0\\' '" + wide + b"'")
        self.assertEqual(cli.spf_ascii("'\u00e5\U0001F600'".encode()), b"'\\X4\\000000E50001F600\\X0\\'")
        for same in (b"'\\X2\\00E520AC\\X0\\'", b"'\\\\X2\\\\D83DDE00\\\\X0\\\\'", b"'\\X2\\D83D\\X0\\'", b"'\\X2\\DD83DDE0\\X0\\'", b"'" + wide + b"'"):
            self.assertEqual(cli.spf_ascii(same), same)
        name = "V\u00e5g \u20ac \U0001F600"
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "pair.ifc")
            text = core.new_model("IFC4").to_string()
            project = next(line for line in text.splitlines() if "=IFCPROJECT(" in line)
            fields = project.split(",")
            fields[2] = "'V\\X2\\00E5\\X0\\g \\X2\\20AC\\X0\\ \\X2\\D83DDE00\\X0\\'"
            with open(path, "wb") as fh:
                fh.write(text.replace(project, ",".join(fields)).encode("ascii"))
            model, err = cli.open_model(path)
            self.assertIsNone(err)
            self.assertEqual(model.by_type("IfcProject")[0].Name, name)
            self.assertIsNone(cli.save_model(model, path))
            again, _err = cli.open_model(path)  # held: since IfcOpenShell 0.9.1 an instance does not keep its file
            self.assertEqual(again.by_type("IfcProject")[0].Name, name)

    def test_dry_run_writes_nothing(self):
        out = self.path("out.ifc")
        code, result = run("apply", self.base, self.steps, "-o", out, "--dry-run")
        self.assertEqual(code, 0, result)
        self.assertTrue(result["dry_run"])
        self.assertIsNone(result["output"])
        self.assertFalse(os.path.exists(out))
        self.assertEqual(result["summary"]["created"], {"IfcBuildingStorey": 1, "IfcWall": 2})

    def test_refused_step(self):
        bad = self.path("bad.json")
        self.write(bad, [STEPS[0], dict(STEPS[1], storey="Plan 9")])
        code, result = run("apply", self.base, bad, "--dry-run")
        self.assertEqual(code, 1)
        [e] = result["errors"]
        self.assertEqual((e["code"], e["step"], e["field"]), ("not_found", 2, "steps[1].storey"))
        self.assertIn("Plan 9", e["message"])
        self.assertEqual(result["steps_done"], 1)
        self.write(bad, [dict(STEPS[1], thickness=-1)])
        code, result = run("apply", self.base, bad, "--dry-run")
        self.assertEqual(code, 1)
        self.assertEqual((result["errors"][0]["code"], result["errors"][0]["field"]), ("validation_error", "steps[0].thickness"))

    def test_types_of_a_library_file(self):
        """append_type, update_type and lift_type take a type from an .ifc file given with --library (1.78.0)."""
        lib = self.path("Types.ifc")
        door = {"tool": "define_type", "kind": "door", "name": "D9"}
        model = core.new_model()
        core.ChangeSet(model).apply([door])
        model.write(lib)
        guid = model.by_type("IfcDoorType")[0].GlobalId
        out, again, steps = self.path("out.ifc"), self.path("again.ifc"), self.path("take.json")
        self.write(steps, [{"tool": "append_type", "library": "Types", "type": "D9"}])
        code, result = run("apply", self.base, steps, "-o", out, "--library", lib)
        self.assertEqual(code, 0, result)
        self.assertEqual(result["refs"]["new-1"], guid)
        self.assertEqual(run("apply", self.base, steps, "--dry-run", "--library", "Mine=" + lib)[1]["errors"][0]["code"], "not_found")
        e = run("apply", self.base, steps, "--dry-run")[1]["errors"][0]
        self.assertEqual((e["code"], e["field"]), ("not_found", "steps[0].library"))
        model.by_guid(guid).Description = "Oak"
        model.write(lib)
        self.write(steps, [{"tool": "update_type", "id": guid, "library": "Mine"}])
        code, result = run("apply", out, steps, "-o", again, "--library", "Mine=" + lib)
        self.assertEqual(code, 0, result)
        import ifcopenshell
        taken = ifcopenshell.open(again)  # held: its instances are gone with it
        self.assertEqual(taken.by_guid(guid).Description, "Oak")
        self.write(steps, [{"tool": "lift_type", "library": "Types", "type": guid}])
        code, result = run("apply", self.base, steps, "-o", again, "--library", lib)
        self.assertEqual(code, 0, result)
        taken = ifcopenshell.open(again)
        self.assertEqual(taken.by_guid(guid).HasContext[0].RelatingContext.is_a(), "IfcProjectLibrary")
        for given, code in ((["--library", lib, "--library", lib], "usage_error"), (["--library", self.path("none.ifc")], "file_error"), (["--library", "X=" + self.steps], "invalid_path")):
            got, result = run("apply", self.base, steps, "--dry-run", *given)
            self.assertEqual((got, result["errors"][0]["code"]), (2, code))

    def test_usage_and_file_errors(self):
        code, result = run("apply", self.base, self.steps)
        self.assertEqual((code, result["errors"][0]["code"]), (2, "usage_error"))
        code, result = run("apply", self.path("none.ifc"), self.steps, "--dry-run")
        self.assertEqual((code, result["errors"][0]["code"], result["errors"][0]["field"]), (2, "file_error", "model"))
        code, result = run("apply", self.base, self.steps, "-o", self.path("out.txt"))
        self.assertEqual((code, result["errors"][0]["code"]), (2, "invalid_path"))
        code, _ = run("apply", self.base)
        self.assertEqual(code, 2)


class Mcp:
    """The MCP server in a subprocess, spoken to line by line."""

    def __init__(self):
        self.p = subprocess.Popen([sys.executable, "-m", "ifc_model_ops_mcp"], cwd=ROOT, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        self.n = 0

    def send(self, message):
        self.p.stdin.write(json.dumps(message) + "\n")
        self.p.stdin.flush()

    def request(self, method, params=None):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, **({"params": params} if params is not None else {})})
        reply = json.loads(self.p.stdout.readline())
        assert reply["id"] == self.n, reply
        return reply

    def call(self, tool, **arguments):
        reply = self.request("tools/call", {"name": tool, "arguments": arguments})
        result = reply["result"]
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=60)
        self.p.stdout.close()


class McpTest(unittest.TestCase):
    def setUp(self):
        self.mcp = Mcp()
        self.addCleanup(self.mcp.close)

    def test_protocol(self):
        reply = self.mcp.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                "clientInfo": {"name": "test", "version": "0"}})
        result = reply["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["serverInfo"]["name"], "ifc-model-ops")
        self.assertIn("https://github.com/marwiss/IFC-Model-Ops", result["instructions"])
        self.mcp.send({"jsonrpc": "2.0", "method": "notifications/initialized"})  # no answer
        self.assertEqual(self.mcp.request("ping")["result"], {})
        names = [t["name"] for t in self.mcp.request("tools/list")["result"]["tools"]]
        self.assertEqual(names, ["list_operations", "describe_operation", "open_model", "preview_changeset", "apply_changeset",
                                 "save_model", "model_facts", "find_elements", "read_element", "list_rooms", "suspect_classes", "read_library_information", "read_flat_sources", "compare_versions", "close_model"])
        self.assertEqual(self.mcp.request("no/such")["error"]["code"], -32601)
        bad = self.mcp.request("tools/call", {"name": "no_such_tool", "arguments": {}})["error"]
        self.assertEqual((bad["code"], bad["data"]["code"]), (-32602, "unknown_tool"))
        ops = self.mcp.call("list_operations")["structuredContent"]["operations"]
        self.assertEqual(len(ops), len(cli.catalogue()["operations"]))
        self.assertEqual(self.mcp.call("describe_operation", name="create_wall")["structuredContent"]["name"], "create_wall")
        result = self.mcp.call("describe_operation", name="make_magic")
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"], "unknown_operation")
        result = self.mcp.call("describe_operation")
        self.assertEqual((result["structuredContent"]["error"]["code"], result["structuredContent"]["error"]["field"]),
                         ("validation_error", "name"))
        self.mcp.p.stdin.write("{not json\n")
        self.mcp.p.stdin.flush()
        self.assertEqual(json.loads(self.mcp.p.stdout.readline())["error"]["code"], -32700)

    @unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
    def test_open_preview_apply_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, out = os.path.join(tmp, "base.ifc"), os.path.join(tmp, "out.ifc")
            core.new_model().write(base)
            self.mcp.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
            self.mcp.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            for path, code in ((os.path.join(tmp, "base.txt"), "invalid_path"), (os.path.join(tmp, "none.ifc"), "file_error")):
                error = self.mcp.call("open_model", path=path)["structuredContent"]["error"]
                self.assertEqual((error["code"], error["field"]), (code, "path"))
            opened = self.mcp.call("open_model", path=base)["structuredContent"]
            session = opened["session"]
            self.assertEqual((opened["schema"], opened["storeys"]), ("IFC4X3", []))

            preview = self.mcp.call("preview_changeset", session=session, steps=STEPS, changeset_id="cs-1")
            self.assertFalse(preview["isError"])
            preview = preview["structuredContent"]
            self.assertFalse(preview["applied"])
            self.assertEqual(preview["summary"]["created"], {"IfcBuildingStorey": 1, "IfcWall": 2})
            self.assertEqual(preview["steps"][1]["created"][0]["global_id"], core.derived_global_id("cs-1", 2, 1))
            facts = self.mcp.call("model_facts", session=session)["structuredContent"]
            self.assertEqual(facts["storeys"], [], "a preview leaves the model as it was")

            refused = self.mcp.call("apply_changeset", session=session, steps=[STEPS[0], dict(STEPS[1], storey="Plan 9")])
            self.assertTrue(refused["isError"])
            error = refused["structuredContent"]["error"]
            self.assertEqual((error["code"], error["step"], error["field"]), ("not_found", 2, "steps[1].storey"))
            self.assertEqual(refused["structuredContent"]["steps_done"], 1)
            self.assertEqual(self.mcp.call("model_facts", session=session)["structuredContent"]["storeys"], [],
                             "a refused change set changes nothing")
            refused = self.mcp.call("apply_changeset", session=session, steps=[dict(STEPS[1], start=[0])])["structuredContent"]["error"]
            self.assertEqual((refused["code"], refused["field"]), ("validation_error", "steps[0].start"))

            applied = self.mcp.call("apply_changeset", session=session, steps=STEPS, changeset_id="cs-1")["structuredContent"]
            self.assertTrue(applied["applied"])
            self.assertEqual(applied["refs"]["new-1"], preview["refs"]["new-1"], "the same changeset_id gives the same GlobalIds")
            facts = self.mcp.call("model_facts", session=session)["structuredContent"]
            self.assertEqual(facts["storeys"], [["Plan 1", 0.0]])
            self.assertEqual([e["element"] for e in facts["elements"]], ["IfcWall W1"])

            self.assertEqual(self.mcp.call("save_model", session=session, path=os.path.join(tmp, "out.json"))["structuredContent"]["error"]["code"],
                             "invalid_path")
            self.assertEqual(self.mcp.call("save_model", session=session, path=out)["structuredContent"]["path"], out)
            import ifcopenshell
            self.assertEqual([w.GlobalId for w in ifcopenshell.open(out).by_type("IfcWall")], [applied["refs"]["new-1"]])

            lib = os.path.join(tmp, "types.ifc")
            types = core.new_model()
            core.ChangeSet(types).apply([{"tool": "define_type", "kind": "door", "name": "D9"}])
            types.write(lib)
            take = [{"tool": "append_type", "library": "Types", "type": "D9"}]
            for tool in ("preview_changeset", "apply_changeset"):
                took = self.mcp.call(tool, session=session, steps=take, libraries={"Types": lib})
                self.assertFalse(took["isError"], took)
                self.assertEqual(took["structuredContent"]["refs"]["new-1"], types.by_type("IfcDoorType")[0].GlobalId)
            error = self.mcp.call("apply_changeset", session=session, steps=take, libraries={"Types": out + "x"})["structuredContent"]["error"]
            self.assertEqual((error["code"], error["field"]), ("invalid_path", "libraries.Types"))
            error = self.mcp.call("apply_changeset", session=session, steps=take)["structuredContent"]["error"]
            self.assertEqual((error["code"], error["field"]), ("not_found", "steps[0].library"))

            self.assertTrue(self.mcp.call("close_model", session=session)["structuredContent"]["closed"])
            error = self.mcp.call("model_facts", session=session)["structuredContent"]["error"]
            self.assertEqual((error["code"], error["field"]), ("unknown_session", "session"))


if __name__ == "__main__":
    unittest.main()
