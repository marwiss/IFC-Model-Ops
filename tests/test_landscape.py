# SPDX-License-Identifier: AGPL-3.0-or-later
"""Roads, water, trees and the like (create_geographic_element), 1.59.0, catalogue 1.50.0."""
import importlib.util
import math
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
from test_geometry import measure  # noqa: E402

LATER = ("IFC4", "IFC4X3_ADD2")


def element(schema="IFC4X3_ADD2", **fields):
    model = base_model(schema)
    cs = core.ChangeSet(model)
    cs.apply([{"tool": "create_site", "name": "Lot", "at": [100, 50], "elevation": 5, "rotation": 30}] if not model.by_type("IfcSite") else [])
    cs.apply([dict({"tool": "create_geographic_element"}, **fields)])
    return model, model.by_type("IfcGeographicElement")[-1]


def area(e):
    """The surface's area seen from above, from its points and triangles."""
    item, = e.Representation.Representations[0].Items
    p = item.Coordinates.CoordList
    return sum(((p[b - 1][0] - p[a - 1][0]) * (p[c - 1][1] - p[a - 1][1]) - (p[b - 1][1] - p[a - 1][1]) * (p[c - 1][0] - p[a - 1][0])) / 2 for a, b, c in item.CoordIndex)


class GeographicElementTest(unittest.TestCase):
    def test_road(self):
        for schema in LATER:
            with self.subTest(schema):
                model, e = element(schema, name="Mill Road", object_type="ROAD", path=[[0, 0, 1], [10, 0, 2], [10, 10, 2]], width=4)
                self.assertEqual((e.Name, e.ObjectType, e.PredefinedType), ("Mill Road", "ROAD", "USERDEFINED"))
                self.assertTrue(e.ContainedInStructure[0].RelatingStructure.is_a("IfcSite"))
                self.assertAlmostEqual(area(e) * core._ChangeSet(model).scale ** 2, 80, 6)
                self.assertEqual(measure(e)[1], {(0, 2, 1), (0, -2, 1), (8, 2, 2), (12, -2, 2), (8, 10, 2), (12, 10, 2)})
                self.assertEqual(rule_errors(model), [])

    def test_water_and_a_laid_surface(self):
        for schema in LATER:
            with self.subTest(schema):
                _, e = element(schema, object_type="WATER", outline=[[0, 0, 1], [0, 5, 1], [3, 2, 1], [5, 5, 1], [5, 0, 1], [0, 0, 1]])
                self.assertAlmostEqual(area(e), 25 - 7.5, 6)
                model, e = element(schema, points=[[0, 0, 0], [4, 0, 1], [0, 4, 2]], triangles=[[0, 2, 1]])
                self.assertEqual((e.PredefinedType, area(e)), ("NOTDEFINED", 8.0))
                self.assertEqual(rule_errors(model), [])

    def test_tree(self):
        for schema in LATER:
            with self.subTest(schema):
                kind = {"object_type": "VEGETATION"} if schema == "IFC4" else {"predefined_type": "VEGETATION"}
                model, e = element(schema, tree={"at": [3, 4, 2], "height": 12, "crown": 6, "trunk": 0.5}, **kind)
                _, points = measure(e)
                self.assertEqual((min(p[2] for p in points), max(p[2] for p in points)), (2.0, 14.0))
                self.assertAlmostEqual(max(p[0] for p in points), 6.0, 1)
                self.assertEqual(rule_errors(model), [])
                _, e = element(schema, tree={"at": [0, 0, 0], "height": 4, "crown": 4, "trunk": None})
                self.assertAlmostEqual(measure(e)[0], math.pi * 32 / 3, delta=4)  # inscribed in the ellipsoid
                self.assertEqual(len(e.Representation.Representations[0].Items[0].Coordinates.CoordList), 62, "a tree is light, since a site has many")

    def test_many_trees_in_one_step(self):
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_elements", "operation": "create_geographic_element", "common": {"object_type": "VEGETATION"},
                   "items": [{"name": "T%d" % i, "tree": {"at": [i * 8, 0, 0], "height": 10, "crown": 5}} for i in range(20)]}])
        self.assertEqual((len(model.by_type("IfcGeographicElement")), cs.refs["new-20"].Name), (20, "T19"))

    def test_refusals(self):
        tree = {"at": [0, 0, 0], "height": 4, "crown": 4}
        for schema, fields, text in (("IFC2X3", {"tree": tree}, "IFC2X3 has no IfcGeographicElement"), ("IFC4", {"tree": tree, "predefined_type": "VEGETATION"}, "came with IFC 4.3"),
                                     ("IFC4", {}, "not none"), ("IFC4", {"tree": tree, "width": 2}, "width goes with path"), ("IFC4", {"tree": tree, "predefined_type": "TERRAIN"}, "create_terrain's"),
                                     ("IFC4", {"path": [[0, 0, 0], [10, 0, 0], [10, 1, 0], [0, 1, 0]], "width": 6}, "bends too sharply"), ("IFC4", {"path": [[0, 0, 0], [5, 0, 0], [1, 0, 0]], "width": 1}, "turns back"),
                                     ("IFC4", {"outline": [[0, 0, 0], [2, 2, 0], [2, 0, 0], [0, 2, 0]]}, "crosses"), ("IFC4", {"tree": dict(tree, trunk=5)}, "less than the crown's")):
            with self.subTest(text), self.assertRaises(core.ModelOpsError) as caught:
                element(schema, **fields)
            self.assertIn(text, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
