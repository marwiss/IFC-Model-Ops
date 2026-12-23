# SPDX-License-Identifier: AGPL-3.0-or-later
"""A handrail along a wall as one form (P-1523, 1.83.0): drawn, read and changed."""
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


def rail(path, wall=None, **more):
    keep = {k: more.pop(k) for k in ("height", "rail", "spacing") if k in more}
    return dict({"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRailing", "railing": dict({"path": path, "wall": wall or {"side": "left"}}, **keep)}, **more)


def change(e, **railing):
    return {"tool": "edit_element", "id": e.GlobalId, "railing": railing}


class HandrailTest(unittest.TestCase):
    def box(self, e):
        """The mesh's lowest and highest corners in the model, metres."""
        import ifcopenshell.geom
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, e)
        v = shape.geometry.verts
        return [[round(f(v[k::3]), 3) + 0.0 for k in range(3)] for f in (min, max)]

    def read(self, model, e):
        return core._ChangeSet(model).parameters(e)["railing"]

    def test_drawn_read_and_changed(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, rail([[0, 0], [4, 0], [4, 3]], {"side": "left", "start": "wall", "end": "floor"}, name="Rail")).refs["new-1"]
                self.assertEqual(e.PredefinedType, "HANDRAIL")
                got = self.read(model, e)
                self.assertEqual(got["path"], [[0, 0], [4, 0], [4, 3]])
                self.assertEqual((got["height"], got["rail"], got["wall"]), (0.9, 0.04, {"side": "left", "distance": 0.05, "start": "wall", "end": "floor", "rise": 0}))
                self.assertLessEqual(got["spacing"], 1.0)
                low, high = self.box(e)
                self.assertEqual((low[0], low[1], low[2]), (-0.02, 0.0, 0.0))  # round the end that turns in, at the wall, down to the floor
                self.assertEqual((high[1], high[2]), (3.02, 0.9))
                self.assertEqual(rule_errors(model), [])
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "Length"), 7 - 2 * 0.07, 5)
                n = len(e.Representation.Representations[1].Items)
                guid = e.GlobalId
                run(model, change(e, height=1.0, spacing=0.5, wall={"distance": 0.1, "end": "open"}))
                now = self.read(model, e)
                self.assertEqual((e.GlobalId, now["path"], now["height"], now["wall"]), (guid, got["path"], 1.0, dict(got["wall"], distance=0.1, end="open")))
                self.assertGreater(len(next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body").Items), n + 5)
                self.assertEqual(rule_errors(model), [])
                run(model, change(e, wall={"side": "right"}))
                self.assertEqual(self.read(model, e), dict(now, wall=dict(now["wall"], side="right"), spacing=self.read(model, e)["spacing"]))

    def test_along_a_curved_wall_and_a_ramp(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, r = house(schema), 2.0
                path = [[0, 0], [3, 0, 3 + r * math.sin(math.pi / 4), r - r * math.cos(math.pi / 4)], [5, 2], [5, 5]]
                cs = run(model, rail(path, {"side": "left"}), rail(path, {"side": "right", "rise": 0.5}))
                e, up = cs.refs["new-1"], cs.refs["new-2"]
                got = self.read(model, e)["path"]
                self.assertEqual([len(p) for p in got], [2, 4, 2, 2])
                for a, b in zip(got, path):
                    self.assertLess(math.dist(a, b), 2e-5)
                curve = e.Representation.Representations[1].Items[0].Directrix
                self.assertTrue(curve.is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                length = 3 + 3 + (r - 0.07) * math.pi / 2
                self.assertAlmostEqual(core._ChangeSet(model).qto_railing(e)["Length"][1], length, 5)
                area = math.pi * 0.02 ** 2
                volume = measure(e)[0]
                self.assertGreater(volume, area * length * 0.9)
                self.assertLess(volume, area * (length + 1.5))
                self.assertAlmostEqual(self.read(model, up)["wall"]["rise"], 0.5, 6)
                self.assertTrue(any("rises round a curve" in n for n in cs.notes), cs.notes)
                self.assertEqual(self.box(up)[1][2], 1.4)
                self.assertEqual(rule_errors(model), [])

    def test_moved_turned_and_mirrored(self):
        model = house("IFC4")
        e = run(model, rail([[0, 0], [4, 0]], {"side": "left", "end": "open"}, z=0.2)).refs["new-1"]
        run(model, {"tool": "transform_elements", "ids": [e.GlobalId], "dx": 1, "dy": 1, "dz": 0}, {"tool": "rotate_elements", "ids": [e.GlobalId], "angle": 90, "about": [1, 1]})
        run(model, change(e, height=0.8))
        self.assertEqual(self.read(model, e)["path"], [[1, 1], [1, 5]])
        self.assertEqual(self.box(e)[1], [1.0, 5.0, 1.0])
        run(model, change(e, path=[[2, 1], [2, 3]]))
        self.assertEqual((self.read(model, e)["path"], self.box(e)[1]), ([[2, 1], [2, 3]], [2.0, 3.0, 1.0]))
        run(model, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [3, 0], "end": [3, 1]})
        got = self.read(model, e)
        self.assertEqual((got["path"], got["wall"]["side"], self.box(e)[0][0]), ([[4, 1], [4, 3]], "right", 4.0))
        self.assertEqual(rule_errors(model), [])

    def test_round_a_column(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, rail([[1, 0, 0, 1], [-1, 0, 0, -1], [1, 0]], {"side": "right"})).refs["new-1"]
                got = self.read(model, e)
                self.assertEqual((got["wall"]["start"], got["path"][0][:2], got["path"][-1]), ("open", [1, 0], [1, 0]))
                self.assertAlmostEqual(core._ChangeSet(model).qto_railing(e)["Length"][1], 2 * math.pi * 1.07, 5)
                run(model, change(e, height=1.1))
                self.assertEqual((self.read(model, e)["height"], self.read(model, e)["path"]), (1.1, got["path"]))
                self.assertEqual(rule_errors(model), [])

    def test_the_spacing_read_gives_the_same_brackets(self):
        """What is read is the space there is, at most what was asked for, and given back it adds no bracket (1.85.0)."""
        for long in (3.1, 5.69, 6.0, 6.43, 6.8):
            with self.subTest(long):
                model = house("IFC4")
                e = run(model, rail([[0, 0], [long, 0]], spacing=1)).refs["new-1"]
                was = self.read(model, e)["spacing"]
                run(model, change(e, spacing=was, height=1.0))
                self.assertAlmostEqual(self.read(model, e)["spacing"], was, 5)

    def test_neither_bracket_nor_end(self):
        model = house("IFC4")
        e = run(model, rail([[0, 0], [4, 0]], {"start": "open", "end": "open"}, spacing=0)).refs["new-1"]
        self.assertIsNone(self.read(model, e)["wall"]["distance"])
        was = self.box(e)
        run(model, change(e, height=1.0))
        self.assertEqual(self.box(e), [was[0][:2] + [round(was[0][2] + 0.1, 3)], was[1][:2] + [1.0]])
        refused(self, model, "where the wall is is not known", change(e, spacing=1))
        run(model, change(e, spacing=1, path=[[0, 0], [4, 0]]))
        self.assertEqual(self.read(model, e)["wall"]["distance"], 0.05)

    def test_refused(self):
        model = house("IFC4")
        for words, op in (("panel is for a railing along an edge", dict(rail([[0, 0], [1, 0]]), railing={"path": [[0, 0], [1, 0]], "panel": 0.01, "wall": {}})),
                          ("must be left or right", rail([[0, 0], [1, 0]], {"side": "up"})), ("needs railing.path", rail(None)),
                          ("too tight", rail([[0, 0, 0.05, 0.05], [0.1, 0]], {"side": "right"})), ("cannot rise", rail([[1, 0], [2, 0], [2, 1], [1, 0]], {"side": "right", "rise": 1}))):
            refused(self, model, words, op)
        edge = run(model, dict(rail([[0, 0], [3, 0]]), railing={"path": [[0, 0], [3, 0]]})).refs["new-1"]
        refused(self, model, "takes only name", change(edge, height=1))


if __name__ == "__main__":
    unittest.main()
