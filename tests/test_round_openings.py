# SPDX-License-Identifier: AGPL-3.0-or-later
"""Round openings and recesses in walls and slabs: diameter (P-1699, 1.87.0)."""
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
import ifcopenshell.guid  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 3, "name": "V"}
HOLE = {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "sill": 2, "diameter": 0.4, "fill": None}
SLAB = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2}
AREA = math.pi * 0.04


def body(e):
    return e.Representation.Representations[0].Items[0]


def read(model, e):
    return core._ChangeSet(model).parameters(e)


def world(e):
    """The circle's middle at both ends of the body, in the world, and its radius."""
    item = body(e)
    m = core._cs_compose(core._cs_placement(e.ObjectPlacement), core._cs_axes(item.Position))
    p = core._cs_axes(item.SweptArea.Position)[3]
    return [tuple(round(c, 6) + 0.0 for c in core._cs_at(m, (p[0], p[1], h))) for h in (0.0, item.Depth)], item.SweptArea.Radius


class RoundOpeningTest(unittest.TestCase):
    def test_through_a_wall(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                got = run(model, WALL, HOLE)
                wall, o = got.refs["new-1"], got.refs["new-2"]
                self.assertEqual((o.is_a(), body(o).SweptArea.is_a()), ("IfcOpeningElement", "IfcCircleProfileDef"))
                self.assertEqual(world(o), ([(1.2, 0.12, 2.2), (1.2, -0.12, 2.2)], 0.2))
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(wall, "NetSideArea"), 15 - AREA, 6)
                    self.assertAlmostEqual(quantity(wall, "NetVolume"), 3 - AREA * 0.2, 6)
                p = read(model, o)
                self.assertEqual((p["offset"], p["sill"], p["diameter"], p["width"], p["height"]), (1, 2, 0.4, None, None))
                run(model, {"tool": "edit_element", "id": o.GlobalId, "diameter": 0.6})
                self.assertEqual(world(o), ([(1.2, 0.12, 2.2), (1.2, -0.12, 2.2)], 0.3), "about its centre")
                run(model, {"tool": "edit_element", "id": o.GlobalId, "offset": 2, "sill": 1, "diameter": 0.4})
                self.assertEqual(world(o)[0][0], (2.2, 0.12, 1.2))
                run(model, {"tool": "edit_element", "id": wall.GlobalId, "thickness": 0.3})
                self.assertEqual(world(o)[0], [(2.2, 0.17, 1.2), (2.2, -0.17, 1.2)], "through the thicker wall")
                run(model, {"tool": "edit_element", "id": wall.GlobalId, "start": [0, 1], "end": [0, 6]})
                self.assertEqual(world(o)[0], [(-0.17, 3.2, 1.2), (0.17, 3.2, 1.2)], "along with the wall")
                self.assertEqual(rule_errors(model), [])

    def test_a_window_in_it_goes_by_the_diameter(self):
        """What a window in a round opening says of its own size counts for nothing: the diameter is the opening's (1.174.0)."""
        model = house("IFC4")
        o = run(model, WALL, HOLE).refs["new-2"]
        w = model.create_entity("IfcWindow", GlobalId=ifcopenshell.guid.new(), Name="F", ObjectPlacement=o.ObjectPlacement, OverallWidth=0.3, OverallHeight=0.3)
        model.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), RelatingOpeningElement=o, RelatedBuildingElement=w)
        p, cs = read(model, w), core._ChangeSet(model)
        self.assertEqual((p["diameter"], p["width"], p["height"]), (0.4, None, None))
        self.assertEqual(cs.fill_slack(w, cs.opening_frame(w)), {"width": 0.0, "height": 0.0})

    def test_recess(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                got = run(model, WALL, dict(HOLE, depth=0.05, side="right"))
                wall, o = got.refs["new-1"], got.refs["new-2"]
                self.assertEqual(world(o)[0], [(1.2, -0.05, 2.2), (1.2, -0.12, 2.2)])
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(wall, "NetSideArea"), 15, 6)
                    self.assertAlmostEqual(quantity(wall, "NetVolume"), 3 - AREA * 0.05, 6)
                run(model, {"tool": "edit_element", "id": o.GlobalId, "depth": 0.1})
                self.assertEqual(world(o)[0], [(1.2, 0.0, 2.2), (1.2, -0.12, 2.2)])
                self.assertEqual((read(model, o)["depth"], read(model, o)["side"]), (0.1, "right"))

    def test_a_wall_that_leans_bends_and_is_straight_again(self):
        model = house("IFC4X3_ADD2")
        got = run(model, WALL, HOLE)
        wall, o = got.refs["new-1"], got.refs["new-2"]
        run(model, {"tool": "edit_element", "id": wall.GlobalId, "slant": 10})
        self.assertAlmostEqual(read(model, o)["diameter"], 0.4, 6)
        self.assertAlmostEqual(quantity(wall, "NetSideArea"), quantity(wall, "GrossSideArea") - AREA, 5)
        run(model, {"tool": "edit_element", "id": wall.GlobalId, "slant": 0})
        run(model, {"tool": "edit_element", "id": wall.GlobalId, "through": [2.5, 1]})
        self.assertAlmostEqual(read(model, o)["diameter"], 0.4, 6)
        gone = quantity(wall, "GrossVolume") - quantity(wall, "NetVolume")
        self.assertTrue(AREA * 0.2 < gone < AREA * 0.2 * 1.01, "a little more than straight through: %r" % gone)
        run(model, {"tool": "edit_element", "id": wall.GlobalId, "straight": True})
        self.assertAlmostEqual(quantity(wall, "NetSideArea"), 15 - AREA, 5)
        self.assertEqual(rule_errors(model), [])

    def test_moved_to_another_wall_and_clad(self):
        model = house("IFC4X3_ADD2")
        got = run(model, WALL, HOLE, dict(WALL, start=[0, 5], end=[5, 5], thickness=0.4, name="B"), {"tool": "move_opening", "id": "new-2", "wall_id": "new-3", "offset": 3, "sill": None},
                  {"tool": "create_coverings", "ids": ["new-3"], "predefined_type": "CLADDING", "thickness": 0.02, "side": "left"})
        o = got.refs["new-2"]
        self.assertEqual(world(o)[0], [(3.2, 5.22, 2.2), (3.2, 4.78, 2.2)])
        self.assertAlmostEqual(quantity(got.refs["new-1"], "NetSideArea"), 15, 6)
        self.assertAlmostEqual(quantity(got.refs["new-4"], "GrossArea") - quantity(got.refs["new-4"], "NetArea"), AREA, 4)

    def test_in_a_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                hole = {"tool": "create_slab_opening", "slab_id": "new-1", "at": [2, 1], "diameter": 0.4}
                got = run(model, SLAB, hole, dict(hole, at=[4, 1], depth=0.05))
                slab, o, pocket = (got.refs["new-%d" % n] for n in (1, 2, 3))
                self.assertEqual([body(x).SweptArea.is_a() for x in (o, pocket)], ["IfcCircleProfileDef"] * 2)
                self.assertEqual((world(o)[0][0][:2], world(o)[1]), ((2.0, 1.0), 0.2))
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(slab, "NetArea"), 24 - AREA, 5)
                    self.assertAlmostEqual(quantity(slab, "NetVolume"), (24 - AREA) * 0.2 - AREA * 0.05, 5)
                p = read(model, o)
                self.assertEqual((p["at"], p["diameter"]), ([2, 1], 0.4))
                run(model, {"tool": "edit_element", "id": o.GlobalId, "diameter": 0.2}, {"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.3})
                self.assertEqual((world(o)[0][0][:2], world(o)[1], body(o).Depth), ((2.0, 1.0), 0.1, 0.34))
                run(model, {"tool": "mirror_elements", "ids": [slab.GlobalId], "start": [3, 0], "end": [3, 4]})
                self.assertEqual((body(o).SweptArea.is_a(), world(o)[0][0][:2]), ("IfcCircleProfileDef", (4.0, 1.0)))
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        refused(self, model, "not both", WALL, dict(HOLE, width=1))
        refused(self, model, "holds no door or window", WALL, dict(HOLE, fill="door"))
        refused(self, model, "at, its centre", SLAB, {"tool": "create_slab_opening", "slab_id": "new-1", "diameter": 0.4})
        refused(self, model, "is round: give diameter", WALL, HOLE, {"tool": "edit_element", "id": "new-2", "width": 0.5})
        refused(self, model, "is not round", WALL, dict(HOLE, diameter=None, width=1, height=1), {"tool": "edit_element", "id": "new-2", "diameter": 0.5})


if __name__ == "__main__":
    unittest.main()
