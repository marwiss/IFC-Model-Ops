# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of tools/check_catalogue.py: the real catalogue is clean, and broken copies of it are not.

Run from the repository's root: python -I -m unittest discover -s tests
"""

import ast
import copy
import contextlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_catalogue", ROOT / "tools" / "check_catalogue.py")
check_catalogue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_catalogue)


class CatalogueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = check_catalogue.load(ROOT / "model-ops.json")

    def op(self, catalogue, name):
        return next(o for o in catalogue["operations"] if o["name"] == name)

    def test_real_catalogue_is_clean(self):
        self.assertEqual(check_catalogue.check(self.catalogue), [])

    def test_every_operation_counted_each_with_an_example(self):
        ops = self.catalogue["operations"]
        self.assertEqual(len(ops), 199)
        self.assertTrue(all(o["examples"] for o in ops))

    def test_no_method_is_defined_twice(self):
        """Two branches that each give a class a method of the same name merge without a conflict, and the later one silently wins."""
        for node in ast.walk(ast.parse((ROOT / "ifc_model_ops.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.ClassDef):
                names = [f.name for f in node.body if isinstance(f, ast.FunctionDef)
                         and not any(isinstance(d, ast.Attribute) and d.attr in ("setter", "deleter") for d in f.decorator_list)]
                self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [], node.name)

    def test_missing_required_key(self):
        broken = copy.deepcopy(self.catalogue)
        del self.op(broken, "create_wall")["summary"]
        problems = check_catalogue.check(broken)
        self.assertTrue(any("create_wall" in p or "operations[2]" in p for p in problems), problems)
        self.assertTrue(any("missing summary" in p for p in problems), problems)

    def test_example_that_breaks_its_schema(self):
        broken = copy.deepcopy(self.catalogue)
        example = self.op(broken, "create_wall")["examples"][0]["operation"]
        example["height"] = -1  # a wall's height is more than 0
        del example["start"]  # and start is required
        problems = check_catalogue.check(broken)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(all("operation create_wall: examples[0].operation" in p for p in problems), problems)

    def test_example_refs(self):
        """A ref in an example names what an earlier example of the change set made, of the kind its field takes."""
        ex = self.op(self.catalogue, "cut_terrain")["examples"][0]["operation"]
        self.assertEqual(ex["id"], "new-35", "the first terrain, counted without the examples of another model")
        for ref, problem in (("new-34", "names what create_separation_line made, of kind element, not terrain"), ("new-14", "names what an earlier example deleted"),
                             ("new-99", "names nothing")):
            broken = copy.deepcopy(self.catalogue)
            self.op(broken, "cut_terrain")["examples"][0]["operation"]["id"] = ref
            self.assertTrue(any(problem in p for p in check_catalogue.check(broken)), (ref, check_catalogue.check(broken)))
        broken = copy.deepcopy(self.catalogue)
        self.op(broken, "create_opening")["examples"][1]["operation"]["type"] = "new-4"
        self.assertIn("operation create_opening: examples[1]: type new-4 names what create_wall made, of kind element, not type", check_catalogue.check(broken))
        broken = copy.deepcopy(self.catalogue)
        self.op(broken, "assign_phase")["examples"][0]["operation"]["phase"] = "new-39"
        self.assertIn("operation assign_phase: examples[0]: phase new-39 names what create_existing_building made, of kind element, not phase", check_catalogue.check(broken))
        broken = copy.deepcopy(self.catalogue)
        self.op(broken, "edit_type")["examples"][0]["operation"]["id"] = "new-4"
        self.assertIn("operation edit_type: examples[0]: id new-4 names what create_wall made, of kind element, not type", check_catalogue.check(broken))
        self.assertFalse(check_catalogue.in_change_set({"tool": "copy_elements", "ids": ["2Wq7Hn0xK4vBc9Ls1Df3gT"]}))
        self.assertEqual(check_catalogue.refs_made({"tool": "array_elements", "ids": ["new-1", "new-2"], "count": 3}, "per_item"), 4)

    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as printed:
            good, bad = Path(folder) / "good.json", Path(folder) / "bad.json"
            good.write_text(json.dumps(self.catalogue), encoding="utf-8")
            broken = copy.deepcopy(self.catalogue)
            self.op(broken, "delete_elements")["examples"][0]["operation"]["confirm"] = False
            bad.write_text(json.dumps(broken), encoding="utf-8")
            self.assertEqual(check_catalogue.main([str(good)]), 0)
            self.assertEqual(check_catalogue.main([str(bad)]), 1)
        self.assertIn("delete_elements", printed.getvalue())


class ValidatorTest(unittest.TestCase):
    def test_integer_and_boolean(self):
        schema = {"type": "integer", "minimum": 1}
        self.assertEqual(check_catalogue.validate(schema, 2.0), [])
        self.assertTrue(check_catalogue.validate(schema, True))
        self.assertTrue(check_catalogue.validate(schema, 0))

    def test_pattern_dollar_is_the_end(self):
        schema = {"type": "string", "pattern": "^new-[1-9][0-9]*$"}
        self.assertEqual(check_catalogue.validate(schema, "new-12"), [])
        self.assertTrue(check_catalogue.validate(schema, "new-12\n"))

    def test_const_true_is_not_one(self):
        self.assertTrue(check_catalogue.validate({"const": True}, 1))

    def test_unsupported_keyword(self):
        problems = check_catalogue.check_schema({"type": "string", "minLength": 1}, "x", {})
        self.assertEqual(problems, ["x: unsupported keyword minLength"])



class PackageTest(unittest.TestCase):
    """The package (1.7.1): the module reads its catalogue, and pyproject.toml installs both under the names the module looks for."""

    def test_catalogue_beside_the_module(self):
        spec = importlib.util.spec_from_file_location("ifc_model_ops_for_test", ROOT / "ifc_model_ops.py")
        core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core)
        got = core.catalogue()
        self.assertEqual(got, json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8")))
        self.assertIn("catalogue", core.__all__)
        with tempfile.TemporaryDirectory() as tmp:
            lone = Path(tmp) / "ifc_model_ops.py"
            lone.write_text((ROOT / "ifc_model_ops.py").read_text(encoding="utf-8"), encoding="utf-8")
            spec = importlib.util.spec_from_file_location("ifc_model_ops_lone", lone)
            alone = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(alone)
            with self.assertRaises(FileNotFoundError):
                alone.catalogue()
            (Path(tmp) / "ifc_model_ops.json").write_text(json.dumps({"catalogue": "x"}), encoding="utf-8")
            self.assertEqual(alone.catalogue(), {"catalogue": "x"}, "the installed name first")

    def test_pyproject(self):
        import tomllib
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        meta = project["project"]
        self.assertEqual([meta["name"], meta["license"], meta["requires-python"], meta["dynamic"], meta.get("dependencies", [])],
                         ["ifc-model-ops", "AGPL-3.0-or-later", ">=3.11", ["version"], []])
        self.assertEqual(set(meta["license-files"]), {"LICENSE", "NOTICE"})
        hatch = project["tool"]["hatch"]
        self.assertEqual(hatch["version"]["path"], "ifc_model_ops.py")
        modules = ["ifc_model_ops.py", "ifc_model_ops_cli.py", "ifc_model_ops_mcp.py"]  # the core, and since 1.40.0 the command line and MCP server
        self.assertEqual(hatch["build"]["targets"]["wheel"]["only-include"], modules)
        self.assertEqual(hatch["build"]["targets"]["wheel"]["force-include"], {"model-ops.json": "ifc_model_ops.json"})
        self.assertTrue(set(modules) <= set(hatch["build"]["targets"]["sdist"]["only-include"]))
        self.assertEqual(meta["scripts"], {"ifc-model-ops": "ifc_model_ops_cli:main", "ifc-model-ops-mcp": "ifc_model_ops_mcp:main"})

    def test_the_readme_installs_this_version(self):
        """The README's lines to install the core name the version it has."""
        named = re.findall(r"(?i:ifc-model-ops)(?:\.git)?@v([0-9.]+[0-9])", (ROOT / "README.md").read_text(encoding="utf-8"))
        version = re.search(r'^__version__ = "(.+)"', (ROOT / "ifc_model_ops.py").read_text(encoding="utf-8"), re.M).group(1)
        self.assertGreaterEqual(len(named), 3)
        self.assertEqual(set(named), {version})


if __name__ == "__main__":
    unittest.main()
