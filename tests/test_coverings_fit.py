# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cladding on leaning and curved walls, and insulation and membranes fitted to their slabs by update_coverings (1.78.0)."""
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
from test_parts import near, spans, wall  # noqa: E402
from test_shapes import SCHEMAS, house, measure, quantity, run  # noqa: E402

LEAN = wall([0, 0], [6, 0], thickness=0.3, height=3, slant=15)
ARC = wall([0, 0], [6, 0], thickness=0.3, height=3, through=[3, 3])  # a half circle of radius 3 m
HOLE = {"tool": "create_opening", "wall_id": "new-1", "fill": "window", "offset": 2, "width": 1, "height": 1.2, "sill": 0.9, "type": None}


def clad(side, **more):
    return dict({"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02, "side": side}, **more)


class WallsTest(unittest.TestCase):
    def as_new(self, model, w, c, side, **more):
        """update_coverings leaves the cladding as create_coverings would make it on the wall now."""
        run(model, {"tool": "update_coverings", "ids": [c.GlobalId]})
        fresh = run(model, dict(clad(side), ids=[w.GlobalId], **more)).refs["new-1"]
        near(self, spans(c), spans(fresh))
        self.assertAlmostEqual(measure(c)[0], measure(fresh)[0], 5)
        for name in ("Width", "GrossArea", "NetArea"):
            self.assertAlmostEqual(quantity(c, name), quantity(fresh, name), 5)
        run(model, {"tool": "delete_elements", "ids": [fresh.GlobalId], "confirm": True})
        cs = run(model, {"tool": "update_coverings", "ids": [c.GlobalId]})
        self.assertIn("fitted the wall already", cs.notes[0])

    def test_leaning(self):
        a = math.radians(15)
        for schema in SCHEMAS:
            for side in ("left", "right"):
                with self.subTest("%s %s" % (schema, side)):
                    model = house(schema)
                    cs = run(model, LEAN, HOLE, clad(side))
                    w, c = cs.refs["new-1"], cs.refs["new-3"]
                    self.assertAlmostEqual(measure(c)[0], (6 * 3 / math.cos(a) - 1.2) * 0.02, 5)
                    self.assertAlmostEqual(quantity(c, "NetArea"), 6 * 3 / math.cos(a) - 1.2, 5)
                    low, high = spans(w)[1]
                    t = 0.02 * math.cos(a)
                    near(self, spans(c)[1:2], ((low + 0.3 / math.cos(a), high + t),) if side == "left" else ((low - t, high - 0.3 / math.cos(a)),))
                    for change in ({"height": 2.5}, {"slant": -10}, {"slant": 0}, {"slant": 20, "thickness": 0.25}):
                        run(model, dict({"tool": "edit_element", "id": w.GlobalId}, **change))
                        self.as_new(model, w, c, side)
                    self.assertEqual(rule_errors(model), [])

    def test_leaning_corner_and_band(self):
        """Two leaning walls mitred: the claddings are cut by the mitre; a band keeps its levels."""
        model = house("IFC4")
        cs = run(model, wall([0, 0], [6, 0], thickness=0.3, height=3, slant=-10), wall([6, 0], [6, 5], thickness=0.3, height=3, slant=-10), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"},
                 clad("right", ids=["new-1", "new-2"]), clad("right", base=1, top=2))
        one, two, band = (cs.refs["new-%d" % i] for i in (3, 4, 5))
        near(self, spans(band)[2:], ((1, 2),), 1)
        self.assertAlmostEqual(spans(one)[0][1], spans(two)[0][1], 1, "both reach the corner")
        self.assertAlmostEqual(spans(one)[1][0], spans(two)[1][0], 1)
        run(model, {"tool": "edit_element", "id": cs.refs["new-1"].GlobalId, "slant": -5}, {"tool": "update_coverings", "ids": [band.GlobalId]})
        near(self, spans(band)[2:], ((1, 2),), 1)
        self.assertEqual(rule_errors(model), [])

    def test_curved(self):
        for schema in SCHEMAS:
            for side, inner in (("left", 3.15), ("right", 2.83)):
                with self.subTest("%s %s" % (schema, side)):
                    model = house(schema)
                    cs = run(model, ARC, clad(side))
                    w, c = cs.refs["new-1"], cs.refs["new-2"]
                    area = math.pi / 2 * ((inner + 0.02) ** 2 - inner ** 2)
                    self.assertAlmostEqual(measure(c)[0], area * 3, 2)
                    self.assertAlmostEqual(quantity(c, "GrossArea"), math.pi * (inner + 0.01) * 3, 5)
                    n = len(c.Representation.Representations[0].Items)
                    run(model, dict(HOLE, wall_id=w.GlobalId, offset=4))
                    self.as_new(model, w, c, side)
                    self.assertEqual((n, len(c.Representation.Representations[0].Items)), (1, 4))
                    self.assertAlmostEqual(quantity(c, "GrossArea") - quantity(c, "NetArea"), 1.2, 1)
                    for change in ({"through": [3, 2], "end": [7, 0], "start": [0, 0]}, {"height": 2.6, "thickness": 0.2}):
                        run(model, dict({"tool": "edit_element", "id": w.GlobalId}, **change))
                        self.as_new(model, w, c, side)
                    self.assertEqual(rule_errors(model), [])

    def test_the_wall_s_foot(self):
        """A cladding from the wall's foot goes down with it, one that began above it stays, and from_foot takes any down (P-1470)."""
        for schema in SCHEMAS:
            for w0 in (wall([0, 0], [6, 0], thickness=0.3, height=3), ARC):
                with self.subTest("%s %s" % (schema, "through" in w0)):
                    model = house(schema)
                    cs = run(model, w0, clad("left"), clad("left", base=0.4, top=2.5))
                    w, whole, band = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                    fit = {"tool": "update_coverings", "ids": [w.GlobalId]}
                    run(model, {"tool": "edit_element", "id": w.GlobalId, "base": -0.3}, fit)
                    near(self, [spans(whole)[2], spans(band)[2]], ((-0.3, 3), (0.4, 2.5)))
                    run(model, {"tool": "edit_element", "id": w.GlobalId, "base": 0.2}, fit)
                    near(self, [spans(whole)[2], spans(band)[2]], ((0.2, 3), (0.4, 2.5)))
                    run(model, {"tool": "edit_element", "id": w.GlobalId, "base": -0.5})
                    run(model, fit)
                    near(self, spans(whole)[2:], ((0.2, 3),), 5)
                    run(model, dict(fit, from_foot=True))
                    near(self, [spans(whole)[2], spans(band)[2]], ((-0.5, 3), (-0.5, 2.5)))
                    self.assertEqual(rule_errors(model), [])

    def test_outer_face(self):
        """Without a side the outer face of a room with a curved and a leaning wall is found."""
        model = house("IFC4")
        cs = run(model, ARC, wall([6, 0], [0, 0], thickness=0.3, height=3), clad(None))
        self.assertGreater(spans(cs.refs["new-3"])[1][1], 3.16)


class SlabsTest(unittest.TestCase):
    SLAB = {"tool": "create_slab", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2, "top": 0}

    def test_follow_the_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, self.SLAB, {"tool": "define_type", "kind": "covering", "name": "Wool", "predefined_type": "INSULATION", "layers": [{"material": "Wool", "thickness": 0.1}]},
                         dict(clad("top"), predefined_type="INSULATION", type="new-2", thickness=None), dict(clad("bottom"), predefined_type="MEMBRANE", thickness=0.01))
                slab, wool, film = (cs.refs["new-%d" % i] for i in (1, 3, 4))
                guids = [wool.GlobalId, film.GlobalId]
                cs = run(model, {"tool": "update_coverings", "ids": [slab.GlobalId]})
                self.assertIn("2 coverings fitted the slab already", cs.notes[0])
                self.assertEqual(cs.changed, {})
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "outline": [[0, 0], [8, 0], [8, 4], [0, 4]], "thickness": 0.3},
                    {"tool": "create_slab_opening", "slab_id": slab.GlobalId, "outline": [[1, 1], [2, 1], [2, 2], [1, 2]]}, {"tool": "update_coverings", "ids": [slab.GlobalId]})
                low, high = spans(slab)[2]
                near(self, spans(wool), ((0, 8), (0, 4), (high, high + 0.1)))
                near(self, spans(film), ((0, 8), (0, 4), (low - 0.01, low)))
                self.assertEqual([wool.GlobalId, film.GlobalId], guids)
                self.assertAlmostEqual(quantity(wool, "NetArea"), 31, 5)
                self.assertAlmostEqual(measure(film)[0], 0.31, 5)
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "slope": {"direction": 0, "angle": 10}}, {"tool": "update_coverings", "ids": guids})
                self.assertAlmostEqual(measure(wool)[0], 31 / math.cos(math.radians(10)) * 0.1, 3)
                self.assertGreater(spans(wool)[2][1], spans(slab)[2][1])
                self.assertLess(spans(film)[2][0], spans(slab)[2][0])
                self.assertEqual(rule_errors(model), [])

    @unittest.skipUnless(importlib.util.find_spec("ifc5d"), "needs ifc5d")
    def test_measured(self):
        """compute_quantities takes a curved or leaning cladding's thickness out from its wall, not its height."""
        for wall in (ARC, LEAN):
            model = house("IFC4")
            clad_id = run(model, wall, clad("left")).refs["new-2"].GlobalId
            c = model.by_guid(clad_id)
            was = quantity(c, "NetArea")
            run(model, {"tool": "compute_quantities", "ids": [clad_id]})
            self.assertAlmostEqual(quantity(c, "Width"), 0.02, 6)
            self.assertAlmostEqual(quantity(c, "NetArea") / was, 1.0, 2)


if __name__ == "__main__":
    unittest.main()
