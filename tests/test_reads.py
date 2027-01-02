# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the catalogue says of the functions that only read a model (reads, 1.146.0): that Python, the command line and the MCP server have
each under the same name with the same arguments, that the examples can be asked, and that the answers have the form it gives.

    python -I -m unittest discover -s tests
"""

import copy
import importlib.util
import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
import ifc_model_ops as core  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
import ifc_model_ops_mcp as mcp  # noqa: E402

_spec = importlib.util.spec_from_file_location("check_catalogue", os.path.join(ROOT, "tools", "check_catalogue.py"))
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)
READS = {r["name"]: r for r in core.catalogue()["reads"]}
HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None


def wrong(name, answer):
    """What of an answer is not as the catalogue's schema says, as JSON has it."""
    return checker.validate(READS[name]["returns"], json.loads(json.dumps(answer)))


def provhuset(folder):
    """start.ifc and house.ifc in a folder: the reference house's base, and the house after its steps."""
    with open(os.path.join(ROOT, "conformance", "provhuset.json"), encoding="utf-8") as f:
        case = json.load(f)
    model = core.new_model(**case["base"])
    start, house = (os.path.join(folder, n) for n in ("start.ifc", "house.ifc"))
    model.write(start)
    core.ChangeSet(model, changeset_id=case["changeset_id"]).apply(case["steps"])
    model.write(house)
    return start, house


class CatalogueTest(unittest.TestCase):
    def test_one_name_and_the_same_arguments_everywhere(self):
        self.assertEqual(list(READS), ["find_elements", "read_element", "list_rooms", "suspect_classes", "read_library_information", "read_flat_sources", "compare_versions"])
        tools = {t["name"]: t for t in mcp.TOOLS}
        commands = cli.parser()._subparsers._group_actions[0].choices
        for name, read in READS.items():
            with self.subTest(name):
                given = read["tool"]["properties"]
                parameters = inspect.signature(getattr(core, name)).parameters
                own = set(parameters) - {"model", "ref", "progress"}  # ref: the older name of read_element's id; progress: a function, for a program in Python alone
                self.assertEqual(own, set(given))
                for k, s in given.items():
                    default = "null" in s["type"]
                    self.assertEqual(default, parameters[k].default is not inspect.Parameter.empty and (name, k) != ("read_element", "id"), k)
                self.assertEqual(set(tools[name]["inputSchema"]["properties"]) - {"session"}, set(given))
                self.assertEqual(tools[name]["annotations"], {"readOnlyHint": True})
                self.assertEqual({a.dest for a in commands[name]._actions} - {"help", "model"}, {{"rules": "rule", "libraries": "library"}.get(k, k) for k in given})
                self.assertEqual(cli.describe_operation(name)["schema"], read["tool"])

    def test_the_numbers(self):
        self.assertEqual(READS["suspect_classes"]["tool"]["properties"]["rules"]["items"]["enum"], list(core.SUSPECT_RULES))
        self.assertEqual({READS[n]["tool"]["properties"]["limit"]["maximum"] for n in ("find_elements", "list_rooms")}, {core.READ_MOST})
        self.assertEqual(READS["compare_versions"]["tool"]["properties"]["entries"]["maximum"], core.VERSION_ENTRIES)

    def test_they_are_no_operations(self):
        """No reader of operations takes them for something that changes a model."""
        cat = core.catalogue()
        self.assertFalse(set(READS) & {o["name"] for o in cat["operations"] + cat["tools"]})
        self.assertFalse(set(READS) & {o["name"] for o in cli.list_operations()})
        self.assertEqual([r["name"] for r in cli.list_reads()], list(READS))
        for name in READS:
            self.assertEqual(cli.check_steps([{"tool": name}])[0]["code"], "unknown_operation")

    def test_what_the_checker_refuses(self):
        def problems(change):
            cat = copy.deepcopy(core.catalogue())
            change(cat["reads"][0], cat)
            return checker.check(cat)
        self.assertEqual(problems(lambda r, c: None), [])
        for change in (lambda r, c: r.update(effect="change"), lambda r, c: r.update(takes="all"), lambda r, c: r.update(name="create_wall"), lambda r, c: r["tool"]["required"].pop(),
                       lambda r, c: r["tool"]["properties"].update(note={"type": "string"}), lambda r, c: r["returns"].pop("additionalProperties"), lambda r, c: r.update(examples=[]),
                       lambda r, c: r["examples"][0]["tool"].update(limit=-1), lambda r, c: r["returns"]["properties"]["elements"]["items"].pop("required")):
            self.assertTrue(problems(change))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class AnswerTest(unittest.TestCase):
    maxDiff = 3000

    def test_the_examples(self):
        """Each example gives the same answer in Python, on the command line and through the MCP server, in the form the catalogue gives."""
        import ifcopenshell
        with tempfile.TemporaryDirectory() as folder:
            start, house = provhuset(folder)
            files = {"start.ifc": start, "house.ifc": house}
            model, server = ifcopenshell.open(house), mcp.Server()
            session = server.tool_open_model({"path": house})["session"]
            for name, read in READS.items():
                for example in read["examples"]:
                    args = {k: files.get(v, v) if k in ("a", "b") else v for k, v in example["tool"].items()}
                    with self.subTest(name, args=args):
                        of_model = read["takes"] == "model"
                        answer = getattr(core, name)(*([model] if of_model else []), **args)
                        self.assertEqual(wrong(name, answer), [])
                        words = [house] if of_model else []
                        for k, v in args.items():
                            flag = "--" + k.replace("_", "-")
                            if k in ("id", "a", "b"):
                                words.append(str(v))
                            elif isinstance(v, list):
                                words += [w for x in v for w in (flag, x)]
                            elif v is not None:
                                words += [flag] if v is True else [flag, str(v)]
                        p = subprocess.run([sys.executable, "-m", "ifc_model_ops_cli", name, *words], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
                        self.assertEqual(json.loads(p.stdout), {"ok": True, **json.loads(json.dumps(answer))}, p.stderr)
                        said = server.call_tool({"name": name, "arguments": {**({"session": session} if of_model else {}), **args}})
                        self.assertFalse(said["isError"], said)
                        self.assertEqual(wrong(name, said["structuredContent"]), [])
                        if of_model:
                            self.assertEqual(said["structuredContent"], json.loads(json.dumps(answer)))
            self.assertEqual(core.find_elements(model, **READS["find_elements"]["examples"][0]["tool"])["count"], 2)
            self.assertEqual(core.read_element(model, ref=READS["read_element"]["examples"][0]["tool"]["id"])["name"], "Plan 1 S")
            self.assertGreater(len(core.compare_versions(start, house)["added"]), 40)
            with self.assertRaises(core.ModelOpsError):
                core.read_element(model)

    def test_a_session_against_its_file(self):
        """The MCP server compares a session's model, as the steps have left it, with the file it came from, and says what it cannot read."""
        with tempfile.TemporaryDirectory() as folder:
            _start, house = provhuset(folder)
            server = mcp.Server()
            session = server.tool_open_model({"path": house})["session"]

            def call(name, **args):
                got = server.call_tool({"name": name, "arguments": args})
                return got["isError"], got["structuredContent"]
            self.assertEqual([call("compare_versions", a=house, b=session)[1][k] for k in ("added", "removed", "changed")], [[], [], []])
            wall = READS["read_element"]["examples"][0]["tool"]["id"]
            self.assertFalse(call("apply_changeset", session=session, steps=[{"tool": "transform_elements", "ids": [wall], "dx": 0, "dy": -0.5, "dz": 0}])[0])
            failed, said = call("compare_versions", a=house, b=session)
            self.assertFalse(failed, said)
            self.assertEqual(wrong("compare_versions", said), [])
            self.assertEqual({x["guid"]: x for x in said["changed"]}[wall]["moved"]["vector"], [0, -0.5, 0])
            text = os.path.join(folder, "text.ifc")
            with open(text, "w", encoding="utf-8") as f:
                f.write("no model")
            for b, code in ((os.path.join(folder, "gone.ifc"), "file_error"), (os.path.join(folder, "house.txt"), "invalid_path"), (text, "file_error")):
                failed, said = call("compare_versions", a=house, b=b)
                self.assertEqual((failed, said["error"]["code"]), (True, code))
                self.assertEqual(cli.main(["compare_versions", house, b]), 2)


if __name__ == "__main__":
    unittest.main()
