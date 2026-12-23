# SPDX-License-Identifier: AGPL-3.0-or-later
"""True arcs in the outlines of slabs, flat roofs and openings in slabs (P-1521, 1.83.0)."""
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
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

H = math.sqrt(0.5)
BAY = [[0, 0], [4, 0, 6, 2], [4, 4], [0, 4]]  # a square of 4 m with a half circle of 2 m on its east side
BAY_AREA = 16 + 2 * math.pi


def circle(x, y, r):
    """A circle as three arcs."""
    at = lambda d: [x + r * math.cos(math.radians(d)), y + r * math.sin(math.radians(d))]  # noqa: E731
    return [at(d) + at(d + 60) for d in (0, 120, 240)]


def slab(outline=BAY, **more):
    return dict({"tool": "create_slab", "storey": "Plan 1", "outline": outline, "thickness": 0.2, "name": "S"}, **more)


def curve(e):
    return e.Representation.Representations[0].Items[0].SweptArea.OuterCurve


class ArcTest(unittest.TestCase):
    def read(self, model, e, key="outline"):
        return core._ChangeSet(model).parameters(e)[key]

    def near(self, a, b, places=5):
        self.assertEqual([len(p) for p in a], [len(p) for p in b])
        for p, q in zip(a, b):
            for v, w in zip(p, q):
                self.assertAlmostEqual(v, w, places)

    def test_an_elements_own_profile(self):
        """create_element's and edit_element's polygon with arcs (P-1466, 1.96.0)."""
        make = lambda outline, **more: {"tool": "create_element", "storey": "Plan 1", "ifc_class": more.pop("cls", "IfcPlate"), "name": "P", "shape": dict({"profile": "polygon", "outline": outline, "depth": 0.1}, **more)}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, make(BAY)).refs["new-1"]
                self.assertTrue(curve(e).is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                self.near(self.read(model, e), BAY)
                self.assertAlmostEqual(quantity(e, "GrossVolume"), BAY_AREA * 0.1, 2)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": circle(2, 2, 1), "base": 0.5})
                self.near(self.read(model, e), circle(2, 2, 1))
                self.assertAlmostEqual(quantity(e, "GrossVolume"), math.pi * 0.1, 2)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "shape": {"depth": 0.2}})
                self.near(self.read(model, e), circle(2, 2, 1))
                # a skirting with a rounded top round a corner, its outline given clockwise
                s = run(model, make([[0, 0], [0, 0.08, 0.02 * (1 - H), 0.08 + 0.02 * H], [0.02, 0.1], [0.02, 0]], cls="IfcCovering", path=[[0, 0, 0], [3, 0, 0], [3, 2, 0]], depth=None)).refs["new-1"]
                self.assertEqual(len(s.Representation.Representations[0].Items), 2)
                self.assertAlmostEqual(measure(s)[0], (0.02 * 0.08 + math.pi * 0.02 ** 2 / 4) * 5, 3)
                refused(self, model, "crosses itself", make([[0, 0], [4, 0, -0.5, 2], [4, 4], [0, 4]]))
                self.assertEqual(rule_errors(model), [])

    def test_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, slab()).refs["new-1"]
                self.assertTrue(curve(e).is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                self.near(self.read(model, e), BAY)
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "GrossArea"), BAY_AREA, 6)
                    self.assertAlmostEqual(quantity(e, "GrossVolume"), BAY_AREA * 0.2, 6)
                    self.assertAlmostEqual(quantity(e, "Perimeter"), 12 + 2 * math.pi, 6)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "thickness": 0.3})
                self.near(self.read(model, e), BAY)
                other = [[0, 0], [4, 0, 5, 2], [4, 4], [0, 4]]
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": other})
                self.near(self.read(model, e), other)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": [p[:2] for p in BAY]})
                self.assertTrue(curve(e).is_a("IfcPolyline"))
                self.assertEqual(rule_errors(model), [])

    def test_openings(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                got = run(model, slab(), {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(2, 2, 1)},
                          {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(4, 2, 0.5), "depth": 0.05, "side": "top"})
                e, hole = got.refs["new-1"], got.refs["new-2"]
                self.near(self.read(model, hole), circle(2, 2, 1))
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "NetArea"), BAY_AREA - math.pi, 4)
                    self.assertAlmostEqual(quantity(e, "NetVolume"), (BAY_AREA - math.pi) * 0.2 - math.pi * 0.25 * 0.05, 4)
                run(model, {"tool": "edit_element", "id": hole.GlobalId, "outline": circle(1.5, 2, 0.5)})
                run(model, {"tool": "edit_element", "id": e.GlobalId, "thickness": 0.3})
                self.near(self.read(model, hole), circle(1.5, 2, 0.5))
                self.assertEqual(rule_errors(model), [])

    def test_mirrored_and_moved(self):
        model = house("IFC4")
        got = run(model, slab(), {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(2, 2, 1)})
        e, hole = got.refs["new-1"], got.refs["new-2"]
        run(model, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [0, 1]})
        self.assertIn([-6, 2], [p[2:] for p in self.read(model, e)])
        self.assertAlmostEqual(quantity(e, "GrossArea"), BAY_AREA, 6)
        self.assertAlmostEqual(quantity(e, "NetArea"), BAY_AREA - math.pi, 4)
        self.assertEqual({len(p) for p in self.read(model, hole)}, {4})

    def test_straight_pieces_are_noted(self):
        model = house("IFC4")
        got = run(model, slab(slope={"direction": 0, "angle": 2}))
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        self.assertTrue(curve(got.refs["new-1"]).is_a("IfcPolyline"))
        got = run(model, slab(slope={"direction": 0, "angle": 2}, name="T", outline=[[20, 0], [24, 0], [24, 4], [20, 4]]),
                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(22, 2, 1)})
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        e = run(model, slab(name="U")).refs["new-1"]
        got = run(model, {"tool": "split_slab", "id": e.GlobalId, "line": [[2, -1], [2, 5]]})
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        e = run(model, slab(name="V")).refs["new-1"]
        run(model, {"tool": "edit_element", "id": e.GlobalId, "falls": {"drains": [[2, 2]], "fall": 1, "depth": None, "underside": "level"}})
        run(model, {"tool": "edit_element", "id": e.GlobalId, "level": True, "outline": BAY})
        self.near(self.read(model, e), BAY)

    def test_roof(self):
        roof = lambda **more: dict({"tool": "create_roof", "storey": "Plan 1", "shape": "flat", "outline": [[2 * p for p in c] for c in BAY], "pitch": 0, "overhang": 0.5, "thickness": 0.2, "ridge": None, "base": 3, "name": "R"}, **more)  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, roof()).refs["new-1"]
                got = core._ChangeSet(model).parameters(e)
                self.near(got["outline"], roof()["outline"])
                self.assertEqual((got["overhang"], got["shape"], got["base"]), (0.5, "flat", 3))
                run(model, {"tool": "edit_element", "id": e.GlobalId, "overhang": 0})
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "GrossArea"), 4 * BAY_AREA, 5)
                self.near(self.read(model, e), roof()["outline"])
                self.assertEqual(rule_errors(model), [])
        got = run(model, roof(shape="shed", pitch=5))
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        refused(self, model, "flat or a shed roof", roof(shape="hip", pitch=30))

    def test_refused(self):
        model = house("IFC4")
        for outline, why in (([[0, 0, 1], [4, 0], [4, 4]], "[x, y, tx, ty]"), ([[0, 0, 0, 0], [4, 0], [4, 4]], "three different points"), ([[0, 0, 2, 4.5], [4, 0], [4, 4], [0, 4]], "crosses itself")):
            refused(self, model, why, slab(outline))


if __name__ == "__main__":
    unittest.main()
