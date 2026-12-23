# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the plot's lines (1.77.0): an easement, a setback line worked out of its boundary's distances, and edit_property_line, which
works it out anew when the boundary changes, in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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
from test_core import rule_errors  # noqa: E402
from test_geometry import SCHEMAS, made  # noqa: E402

PLOT = [[0, 0], [20, 0], [20, 30], [0, 30]]
LINE = {"tool": "create_property_line"}
SETBACK = {"tool": "create_property_line", "kind": "setback", "boundary": "new-1"}


class PropertyLineTest(unittest.TestCase):
    def apply(self, model, *ops):
        cs = core.ChangeSet(model)
        cs.apply(list(ops))
        self.assertEqual(rule_errors(model), [])
        return cs

    @staticmethod
    def corners(cs, e):
        return cs.property_corners(e)[0]

    def test_a_setback_line_follows(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([dict(LINE, outline=PLOT), dict(SETBACK, distances=[4.5]), dict(SETBACK, outline=[[6, 6], [19, 6], [19, 28], [6, 28]]),
                                  dict(LINE, outline=[[2, 0], [4, 0], [4, 30], [2, 30]], kind="easement", name="Right of way")], schema)
                e = [cs.refs["new-%d" % i] for i in range(1, 5)]
                self.assertEqual([x.ObjectType for x in e], ["PROPERTYLINE", "SETBACK", "SETBACK", "EASEMENT"])
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(self.corners(cs, e[1]), [(4.5, 4.5), (15.5, 4.5), (15.5, 25.5), (4.5, 25.5)])
                guids = [x.GlobalId for x in e]
                cs = self.apply(model, {"tool": "edit_property_line", "id": guids[0], "outline": [[0, 0], [24, 0], [24, 30], [0, 30]], "name": "Plot 1"})
                self.assertEqual([x.GlobalId for x in e], guids)
                self.assertEqual((e[0].Name, self.corners(cs, e[1])), ("Plot 1", [(4.5, 4.5), (19.5, 4.5), (19.5, 25.5), (4.5, 25.5)]))
                self.assertEqual(self.corners(cs, e[2]), [(6, 6), (23, 6), (23, 28), (6, 28)], "each side its own distance, though the line was drawn")
                self.assertEqual(self.corners(cs, e[3])[0], (2, 0), "an easement stays")
                cs = self.apply(model, {"tool": "transform_elements", "ids": [guids[0]], "dx": 1, "dy": 2, "dz": 0})
                self.assertEqual((self.corners(cs, e[0])[0], self.corners(cs, e[1])[0]), ((1, 2), (5.5, 6.5)), "moved together")
                cs = self.apply(model, {"tool": "edit_property_line", "id": guids[0], "outline": [[0, 0], [30, 0], [0, 30]]})
                self.assertEqual(len(self.corners(cs, e[1])), 3, "one distance for all goes with any number of sides")
                self.assertTrue(any("with distances of their own" in n for n in cs.notes), cs.notes)

    def test_corners(self):
        """An inward corner: the parallels are carried on until they meet, and between two distances the larger goes round it."""
        ell = [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]]
        _, cs = made([dict(LINE, outline=ell), dict(SETBACK, distances=[2]), dict(SETBACK, distances=[0, 0, 3, 1, 0, 0])])
        self.assertEqual(self.corners(cs, cs.refs["new-2"]), [(2, 2), (18, 2), (18, 8), (8, 8), (8, 18), (2, 18)])
        from shapely.geometry import LineString, Polygon
        inner = Polygon(self.corners(cs, cs.refs["new-3"]))
        self.assertAlmostEqual(inner.distance(LineString([(20, 10), (10, 10)])), 3, 2)
        self.assertAlmostEqual(inner.distance(LineString([(10, 10), (10, 20)])), 1, 2)

    def test_refused(self):
        model, cs = made([dict(LINE, outline=PLOT), dict(SETBACK, distances=[4.5]), dict(LINE, points=[[0, 0], [5, 0]])])
        for op, words in ((dict(SETBACK, distances=[1, 2]), "one for each of its 4 sides"), (dict(SETBACK, distances=[11]), "leave nothing"), (dict(SETBACK, distances=[0]), "at least one is above 0"),
                          (dict(LINE, kind="setback", distances=[4]), "give boundary"), (dict(LINE, outline=PLOT, boundary="new-1"), "keeps its distances to"),
                          (dict(SETBACK, boundary="new-2", distances=[1]), "must name a line"), (dict(SETBACK, boundary="new-3", distances=[1]), "not a closed line"),
                          ({"tool": "edit_property_line", "id": "new-1"}, "give outline, points or name"),
                          ({"tool": "edit_property_line", "id": "new-1", "outline": [[0, 0], [5, 0], [5, 5], [0, 5]]}, "leave nothing inside the new boundary")):
            with self.subTest(words):
                with self.assertRaisesRegex(core.DataspatiumError, words):
                    cs.apply([op])


if __name__ == "__main__":
    unittest.main()
