# SPDX-License-Identifier: AGPL-3.0-or-later
"""A classification system put into the model with nothing classified (add_classification), 1.70.0, catalogue 1.61.0."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import base_model, rule_errors  # noqa: E402
from test_shapes import SCHEMAS, run  # noqa: E402
from test_stairs import refused  # noqa: E402

ADDRESS = "https://example.org/uri/test/building/1.0"
SYSTEM = {"tool": "add_classification", "system": "Building", "edition": "1.0", "source": "Example publisher", "dictionary_uri": ADDRESS,
          "system_description": "Free to use"}


class AddClassificationTest(unittest.TestCase):
    def test_the_system_with_its_facts_related_to_the_project(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = base_model(schema)
                before = len(rule_errors(model))
                cs = run(model, SYSTEM)
                [c] = model.by_type("IfcClassification")
                self.assertEqual((c.Name, c.Edition, c.Source), ("Building", "1.0", "Example publisher"))
                self.assertEqual(cs.refs["new-1"], c)
                self.assertEqual([r["id"] for r in cs.created], [c.id()])
                self.assertFalse(model.by_type("IfcClassificationReference"))
                related = [o.is_a() for r in model.by_type("IfcRelAssociatesClassification") if r.RelatingClassification == c for o in r.RelatedObjects]
                if schema == "IFC2X3":
                    self.assertEqual(related, [])
                    self.assertTrue(any("relates no classification system" in n for n in cs.notes), cs.notes)
                else:
                    self.assertEqual(related, ["IfcProject"])
                    self.assertEqual((c.Specification if schema.startswith("IFC4X3") else c.Location, c.Description), (ADDRESS, "Free to use"))
                self.assertEqual(len(rule_errors(model)), before)

    def test_never_twice_and_the_one_there_gets_what_it_lacks(self):
        model = base_model()
        run(model, {"tool": "add_classification", "system": "Building"})
        [c] = model.by_type("IfcClassification")
        cs = run(model, SYSTEM)
        self.assertEqual(list(model.by_type("IfcClassification")), [c])
        self.assertEqual((c.Edition, c.Source, c.Specification), ("1.0", "Example publisher", ADDRESS))
        self.assertEqual(cs.refs["new-1"], c)
        self.assertEqual(cs.created, [])
        self.assertTrue(any("already (#%d)" % c.id() in n for n in cs.notes), cs.notes)
        cs = run(model, SYSTEM)
        self.assertEqual((cs.created, list(cs.changed)), ([], []), "the same once more changes nothing")
        run(model, dict(SYSTEM, edition="2.0", dictionary_uri=ADDRESS[:-3] + "2.0"))
        self.assertEqual([x.Edition for x in model.by_type("IfcClassification")], ["1.0", "2.0"], "another edition is another system")

    def test_a_class_of_the_system_hangs_under_it(self):
        model = base_model()
        run(model, SYSTEM, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
            {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3},
            {"tool": "set_classification", "ids": ["new-2"], "system": "Building", "code": "W", "name": "Wall", "uri": ADDRESS + "/class/W",
             "edition": "1.0", "source": "Example publisher", "dictionary_uri": ADDRESS})
        [c] = model.by_type("IfcClassification")
        [r] = model.by_type("IfcClassificationReference")
        self.assertEqual((r.ReferencedSource, r.Location), (c, ADDRESS + "/class/W"))

    def test_a_system_without_a_name_is_refused(self):
        model = base_model()
        refused(self, model, "system", {"tool": "add_classification", "system": " "})
        self.assertFalse(model.by_type("IfcClassification"))


if __name__ == "__main__":
    unittest.main()
