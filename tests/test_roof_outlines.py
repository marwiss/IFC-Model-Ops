# SPDX-License-Identifier: AGPL-3.0-or-later
"""Roofs over outlines with inner corners, and gambrel and mansard roofs over any outline they fit (P-1371, 1.82.0)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None or importlib.util.find_spec("shapely") is None:
    raise unittest.SkipTest("needs IfcOpenShell and Shapely")
from shapely.geometry import Point, Polygon  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

L = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]]
T = [[0, 0], [12, 0], [12, 5], [8, 5], [8, 10], [4, 10], [4, 5], [0, 5]]
U = [[0, 0], [12, 0], [12, 9], [8, 9], [8, 4], [4, 4], [4, 9], [0, 9]]
PLUS = [[4, 0], [7, 0], [7, 4], [11, 4], [11, 7], [7, 7], [7, 11], [4, 11], [4, 7], [0, 7], [0, 4], [4, 4]]
Z = [[0, 0], [8, 0], [8, 4], [14, 4], [14, 8], [4, 8], [4, 4], [0, 4]]
SLANT = [[0, 0], [10, 0], [12, 6], [3, 8]]


def turned(pts, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [[round(x * c - y * s, 6), round(x * s + y * c, 6)] for x, y in pts]


def roof(outline, shape, **more):
    return dict({"tool": "create_roof", "storey": "Plan 1", "shape": shape, "outline": outline, "pitch": 30, "overhang": 0.4, "thickness": 0.2, "base": 3}, **more)


class RoofOutlineTest(unittest.TestCase):
    def faces(self, cs):
        """The underside of each face: [(x, y, z)] in the roof's placement and metres."""
        out = []
        for slab in cs.refs["new-1"].IsDecomposedBy[0].RelatedObjects:
            item = slab.Representation.Representations[0].Items[0]
            M = core._cs_axes(item.Position)
            pts = [[c * cs.scale for c in core._cs_at(M, (q[0], q[1], 0.0))] for q in core._cs_profile_points(item.SweptArea)]
            out.append(pts[:-1] if math.dist(pts[0], pts[-1]) < 1e-9 else pts)
        return out

    def closed(self, cs, outline, overhang):
        """The faces are plane, cover the outline widened by the overhang once, and meet at one height wherever they touch."""
        faces = self.faces(cs)
        plans = [Polygon([p[:2] for p in f]) for f in faces]
        x0, y0 = min(p[0] for p in outline), min(p[1] for p in outline)
        wide = Polygon([(x - x0, y - y0) for x, y in outline]).buffer(overhang, join_style=2, mitre_limit=20)
        self.assertTrue(all(p.is_valid for p in plans))
        self.assertAlmostEqual(sum(p.area for p in plans), wide.area, 3)
        self.assertLess(unary_union([p.buffer(1e-6) for p in plans]).symmetric_difference(wide).area, 1e-3)

        def height(i, x, y):
            a = faces[i][0]
            pairs = [(faces[i][j], faces[i][k]) for j in range(1, len(faces[i])) for k in range(1, j)]
            b, c = max(pairs, key=lambda q: abs((q[0][0] - a[0]) * (q[1][1] - a[1]) - (q[0][1] - a[1]) * (q[1][0] - a[0])))
            n = core._cs_cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
            return a[2] - (n[0] * (x - a[0]) + n[1] * (y - a[1])) / n[2]
        for i, f in enumerate(faces):
            for x, y, z in f:
                self.assertAlmostEqual(height(i, x, y), z, 5)
                for j, p in enumerate(plans):
                    if j != i and p.distance(Point(x, y)) < 1e-5:
                        self.assertAlmostEqual(height(j, x, y), z, 3)
        return faces

    def test_every_shape_closes(self):
        for name, outline in (("L", L), ("T", T), ("U", U), ("plus", PLUS), ("Z", Z), ("a turned L", turned(L, 20)), ("clockwise", L[::-1])):
            for shape in ("gable", "hip", "gambrel", "mansard"):
                for overhang in (0, 0.4):
                    with self.subTest("%s %s %s" % (shape, name, overhang)):
                        model = house("IFC4")
                        self.closed(run(model, roof(outline, shape, overhang=overhang)), outline, overhang)

    def test_gables_at_the_wings_ends(self):
        for name, outline, ends, reach in (("L", L, 2, 2), ("T", T, 3, 2.5), ("U", U, 2, 2), ("plus", PLUS, 4, 1.5), ("Z", Z, 2, 2)):
            with self.subTest(name):
                cs = run(house("IFC4"), roof(outline, "gable", overhang=0))
                self.assertEqual(len(cs.gable_sides(cs.roof_ring([tuple(p) for p in outline]), "gable")), ends)
                self.assertAlmostEqual(max(p[2] for f in self.faces(cs) for p in f), reach * math.tan(math.radians(30)), 4)

    def test_schemas(self):
        for schema in SCHEMAS:
            for shape, kind in (("gable", "GABLE_ROOF"), ("mansard", "MANSARD_ROOF"), ("gambrel", "GAMBREL_ROOF"), ("hip", "HIP_ROOF")):
                with self.subTest("%s %s" % (schema, shape)):
                    model = house(schema)
                    e = run(model, roof(L, shape)).refs["new-1"]
                    self.assertEqual(getattr(e, "ShapeType", None) or e.PredefinedType, kind)
                    self.assertEqual(rule_errors(model), [])

    def test_two_pitches(self):
        """The break lies where it is given, at its height, and the ridge at the upper pitch from there."""
        cs = run(house("IFC4"), roof(SLANT, "mansard", overhang=0, lower_pitch=70, **{"break": 0.8}))
        faces = self.closed(cs, SLANT, 0)
        at = 0.8 * math.tan(math.radians(70))
        self.assertEqual(len(faces), 8)
        self.assertEqual(sum(1 for f in faces if max(p[2] for p in f) < at + 1e-4), 4)
        cs = run(house("IFC4"), roof(turned([[0, 0], [9, 0], [9, 6], [0, 6]], 30), "gambrel", overhang=0, lower_pitch=60, **{"break": 1}))
        self.assertEqual(len(self.faces(cs)), 4)
        self.assertAlmostEqual(max(p[2] for f in self.faces(cs) for p in f), math.tan(math.radians(60)) + 2 * math.tan(math.radians(30)), 4)

    def test_as_over_a_rectangle(self):
        """The way over any outline gives the faces that the rectangle's own way gives."""
        box = [(0.0, 0.0), (9.0, 0.0), (9.0, 6.0), (0.0, 6.0)]
        cs = core.ChangeSet(house("IFC4"))
        plan = lambda c: sorted((round(p[0], 5) + 0.0, round(p[1], 5) + 0.0) for p in c)  # noqa: E731
        for shape, ridge in (("gambrel", None), ("gambrel", "x"), ("gambrel", "y"), ("mansard", None)):
            mine = cs.outline_faces({"break": 0.9}, box, shape, 25.0, 0.4, ridge)
            theirs = [c for _, c, _ in core._cs_roof_tiers(shape, 9.0, 6.0, 0.4, ridge, 0.9)]
            self.assertEqual(sorted(plan(c) for _, c, _ in mine), sorted(plan(c) for c in theirs), "%s %s" % (shape, ridge))

    def test_edited(self):
        model = house("IFC4")
        cs = run(model, roof(L, "gable", overhang=0))
        run(model, {"tool": "edit_element", "id": cs.refs["new-1"].GlobalId, "pitch": 40, "overhang": 0.3})
        self.assertAlmostEqual(max(p[2] for f in self.closed(cs, L, 0.3) for p in f), 2 * math.tan(math.radians(40)), 3)

    def test_new_faces_get_free_numbers(self):
        """A roof whose sides get pitches of their own gets faces more, each named with the next number that is free (P-1988, G410)."""
        model = house("IFC4")
        e = run(model, roof([[0, 0], [9, 0], [9, 6], [0, 6]], "gable", name="Tak")).refs["new-1"]
        names = lambda: sorted(x.Name for r in e.IsDecomposedBy for x in r.RelatedObjects)  # noqa: E731
        self.assertEqual(names(), ["Tak 1", "Tak 2"])
        run(model, {"tool": "edit_element", "id": e.GlobalId, "pitches": [30, 40, 30, 40]})
        self.assertEqual(names(), ["Tak 1", "Tak 2", "Tak 3", "Tak 4"])
        self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model = house("IFC4")
        refused(self, model, "right angles only", roof([[0, 0], [10, 0], [10, 4], [5, 5], [4, 9], [0, 9]], "gable"))
        refused(self, model, "right angles only", roof(SLANT, "gambrel"))
        refused(self, model, "leave ridge and direction null", roof(L, "gable", ridge="x"))
        refused(self, model, "leave ridge and direction null", roof(L, "gable", direction=30))
        refused(self, model, "does not cross itself", roof([[0, 0], [6, 0], [0, 4], [3, -1], [6, 4]], "mansard"))
        refused(self, model, "break must leave", roof(L, "mansard", **{"break": 2.6}))


if __name__ == "__main__":
    unittest.main()
