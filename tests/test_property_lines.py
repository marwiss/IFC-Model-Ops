# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the plot's lines (1.77.0): an easement, a setback line worked out of its boundary's distances, and edit_property_line, which
works it out anew when the boundary changes, in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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

    def test_no_side_is_forgotten_and_no_spike_left(self):
        """Some 300 made-up plots, always the same: every side keeps its distance, also across a notch of the plot, and no thin spike
        runs along a side without a distance (1.103.0)."""
        import random
        from shapely.geometry import LineString, Polygon
        (_, cs), rnd, plots = made([dict(LINE, outline=PLOT)]), random.Random(2047), []
        plots.append(([[35.304, 2.799], [10.473, 26.848], [-35.002, 27.345], [-18.522, -4.181], [-9.427, -21.347], [24.8, -40.043]], [5.9, 0.6, 7.9, 0, 3.3]))
        while len(plots) < 300:
            turns = sorted(rnd.uniform(0, 2 * math.pi) for _ in range(rnd.randint(4, 8)))
            ring = [[round(rnd.uniform(15, 45) * math.cos(a), 3), round(rnd.uniform(15, 45) * math.sin(a), 3)] for a in turns]
            plot = Polygon(ring)
            if plot.is_valid and plot.area > 300 and plot.exterior.is_ccw:
                same = round(rnd.uniform(0.3, 9), 1)
                plots.append((ring, [same if len(plots) % 5 == 0 else rnd.choice([0, round(rnd.uniform(0.3, 9), 1)]) for _ in cs.boundary_sides(ring)]))
        for ring, distances in plots:
            with self.subTest(ring=ring, distances=distances):
                sides = cs.boundary_sides(ring)
                for out in cs.setback_rings(ring, distances):
                    area = Polygon(out)
                    self.assertTrue(area.is_valid)
                    self.assertGreater(min(area.distance(LineString(s)) - d for s, d in zip(sides, distances)), -0.002)
                    for a, p, b in zip(out[-1:] + out[:-1], out, out[1:] + out[:1]):
                        if min(math.dist(p, q) for q in ring) > 0.01:
                            turn = abs(math.atan2((a[0] - p[0]) * (b[1] - p[1]) - (a[1] - p[1]) * (b[0] - p[0]), (a[0] - p[0]) * (b[0] - p[0]) + (a[1] - p[1]) * (b[1] - p[1])))
                            self.assertGreater(turn, math.radians(0.5), p)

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

    def test_several_areas(self):
        """A plot with a waist: one line round both areas, which follows the boundary and may be drawn anew in place (1.81.0)."""
        waist = lambda x: [[0, 0], [20, 0], [20, 9], [x, 9], [x, 11], [20, 11], [20, 20], [0, 20], [0, 11], [8, 11], [8, 9], [0, 9]]  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([dict(LINE, outline=waist(12)), dict(SETBACK, distances=[3])], schema)
                a, line = cs.refs["new-1"], cs.refs["new-2"]
                self.assertEqual(rule_errors(model), [])
                boxes = lambda: sorted(tuple(f(p[i] for p in r) for f in (min, max) for i in (0, 1)) for r in core.ChangeSet(model).property_rings(line)[0])  # noqa: E731
                self.assertEqual(boxes(), [(3, 3, 17, 6), (3, 14, 17, 17)])
                guid = line.GlobalId
                self.apply(model, {"tool": "edit_property_line", "id": a.GlobalId, "outline": [[p[0], p[1] + (1 if p[1] > 15 else 0)] for p in waist(12)]})
                self.assertEqual(boxes(), [(3, 3, 17, 6), (3, 14, 17, 18)], "both follow, by the distance of the nearest")
                self.apply(model, {"tool": "edit_property_line", "id": a.GlobalId, "outline": [[0, 0], [20, 0], [20, 20], [0, 20]]})
                self.assertEqual((boxes(), line.GlobalId), ([(3, 3, 17, 17)], guid), "one area again")
                self.apply(model, {"tool": "edit_property_line", "id": guid, "distances": [1, 2, 3, 4]})
                self.assertEqual(boxes(), [(4, 1, 18, 17)])
                self.apply(model, {"tool": "edit_property_line", "id": guid, "outline": [[1, 1], [5, 1], [5, 5], [1, 5]], "further_outlines": [[[7, 7], [9, 7], [9, 9], [7, 9]]], "boundary": ""})
                self.apply(model, {"tool": "edit_property_line", "id": a.GlobalId, "outline": waist(12)})
                self.assertEqual((boxes(), len(model.by_type("IfcRelAssignsToProduct"))), ([(1, 1, 5, 5), (7, 7, 9, 9)], 0), "it follows no boundary now")
                self.apply(model, {"tool": "edit_property_line", "id": guid, "boundary": a.GlobalId, "distances": [3]})
                self.assertEqual(boxes(), [(3, 3, 17, 6), (3, 14, 17, 17)])
                for op, words in (({"id": guid, "outline": [[0, 0], [5, 0], [5, 5]], "further_outlines": [[[1, 0], [5, 0], [5, 5]]]}, "lie on each other"), ({"id": a.GlobalId, "distances": [1]}, "are a setback line's"),
                                  ({"id": a.GlobalId, "outline": [[0, 0], [5, 0], [5, 5]], "further_outlines": [[[7, 0], [9, 0], [9, 5]]]}, "areas of a setback line"), ({"id": guid, "boundary": "", "distances": [1]}, "give boundary")):
                    with self.assertRaisesRegex(core.DataspatiumError, words):
                        core.ChangeSet(model).apply([dict(op, tool="edit_property_line")])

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
