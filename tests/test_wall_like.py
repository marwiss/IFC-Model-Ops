# SPDX-License-Identifier: AGPL-3.0-or-later
"""A wall like another, straight or along an arc, and a straight wall bent (P-1520, 1.83.0)."""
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

LAYERS = [{"material": "Brick", "thickness": 0.12}, {"material": "Wool", "thickness": 0.2}, {"material": "Gypsum", "thickness": 0.03}]


class WallLikeTest(unittest.TestCase):
    def typed(self, schema, *more):
        model = house(schema)
        got = run(model, {"tool": "define_type", "kind": "wall", "name": "Outer", "layers": LAYERS},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [26, 0], "thickness": None, "height": 2.7, "name": "W", "type": "new-1", "load_bearing": True, "status": "EXISTING"},
                  {"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}, *more)
        return model, got.refs["new-2"], got

    def usage(self, e):
        return [r.RelatingMaterial for r in e.HasAssociations if r.is_a("IfcRelAssociatesMaterial")][0]

    def read(self, model, e):
        return core._ChangeSet(model).parameters(e)

    def alike(self, a, b):
        self.assertEqual(el.get_type(a), el.get_type(b))
        self.assertEqual(el.get_psets(b, psets_only=True)["Pset_WallCommon"]["FireRating"], "EI 60")
        ua, ub = self.usage(a), self.usage(b)
        self.assertEqual((ua.ForLayerSet, ua.DirectionSense, ua.OffsetFromReferenceLine), (ub.ForLayerSet, ub.DirectionSense, ub.OffsetFromReferenceLine))

    def test_like(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, w, _ = self.typed(schema)
                e = run(model, {"tool": "create_wall", "like": w.GlobalId, "start": [30, 0], "end": [34, 0], "through": [32, 2]}).refs["new-1"]
                self.alike(w, e)
                self.assertNotEqual(w.GlobalId, e.GlobalId)
                got = self.read(model, e)
                self.assertEqual((got["start"], got["end"], got["height"], got["thickness"], got["radius"]), ([30, 0], [34, 0], 2.7, 0.35, 2.0))
                self.assertEqual(el.get_container(e), el.get_container(w))
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "GrossVolume"), 2 * math.pi * 0.35 * 2.7, 5)
                s = run(model, {"tool": "create_wall", "like": e.GlobalId, "start": [40, 0], "end": [44, 0], "height": 3, "name": "Straight"}).refs["new-1"]
                self.alike(w, s)
                got = self.read(model, s)
                self.assertEqual((got["height"], s.Name, got.get("through")), (3, "Straight", None))
                self.assertEqual(self.read(model, w)["end"], [26, 0])
                self.assertEqual(rule_errors(model), [])

    def test_bent_and_back(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, w, got = self.typed(schema, {"tool": "create_opening", "wall_id": "new-2", "offset": 2.5, "width": 1, "height": 2, "sill": 0, "fill": "door"})
                guid, usage = w.GlobalId, self.usage(w)
                hole = w.HasOpenings[0].RelatedOpeningElement
                run(model, {"tool": "edit_element", "id": guid, "through": [23, 3]})
                self.assertEqual((model.by_guid(guid), self.usage(w)), (w, usage))
                got = self.read(model, w)
                self.assertEqual((got["through"], got["radius"], got["height"]), ([23, 3], 3, 2.7))
                at = self.read(model, hole)
                self.assertAlmostEqual(at["offset"] + 0.5, 1.5 * math.pi, 5)  # its middle halfway along the wall still
                self.assertEqual((at["width"], at["height"], at["sill"]), (1, 2, 0))
                run(model, {"tool": "edit_element", "id": guid, "straight": True})
                self.assertAlmostEqual(self.read(model, hole)["offset"], 2.5, 5)
                self.assertEqual(rule_errors(model), [])

    def test_layers_beside_the_axis_stay_there(self):
        """An untyped wall with its own layers, laid on one side of its axis, keeps both."""
        model = house("IFC4")
        w = run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [26, 0], "thickness": 0.35, "height": 2.7, "name": "W"}).refs["new-1"]
        layers = model.createIfcMaterialLayerSet([model.createIfcMaterialLayer(model.createIfcMaterial("Brick"), 0.35)])
        use = model.createIfcMaterialLayerSetUsage(layers, "AXIS2", "NEGATIVE", 0.35)
        model.createIfcRelAssociatesMaterial(core.ifc_guid() if hasattr(core, "ifc_guid") else __import__("ifcopenshell").guid.new(), None, None, None, [w], use)
        body = next(r for r in w.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
        body.SweptArea.Position.Location.Coordinates = (3.0, 0.175)
        types = len(model.by_type("IfcWallType"))
        e = run(model, {"tool": "create_wall", "like": w.GlobalId, "start": [30, 0], "end": [34, 0], "through": [32, 2]}).refs["new-1"]
        mine = self.usage(e)
        self.assertEqual((mine.DirectionSense, mine.OffsetFromReferenceLine, mine.ForLayerSet), ("NEGATIVE", 0.35, layers))
        self.assertEqual(len(model.by_type("IfcWallType")), types)
        self.assertAlmostEqual(core._ChangeSet(model).arc_frame(e)["off"], 0.175, 6)

    def test_another_storey_and_refusals(self):
        model, w, _ = self.typed("IFC4X3", {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 9", "elevation": 24}], "grid": None})
        e = run(model, {"tool": "create_wall", "like": w.GlobalId, "storey": "Plan 9", "start": [20, 0], "end": [26, 0]}).refs["new-1"]
        self.assertEqual(el.get_container(e).Name, "Plan 9")
        self.assertEqual(self.read(model, e)["base"], 0)
        self.assertEqual(core._cs_placement(e.ObjectPlacement)[3][2], 24)
        slab = run(model, {"tool": "create_slab", "storey": "Plan 1", "outline": [[50, 0], [54, 0], [54, 4]], "thickness": 0.2, "name": "S"}).refs["new-1"]
        refused(self, model, "like must name a wall", {"tool": "create_wall", "like": slab.GlobalId, "start": [0, 0], "end": [1, 0]})
        refused(self, model, "stands upright", {"tool": "edit_element", "id": w.GlobalId, "through": [23, 3], "slant": 5})


if __name__ == "__main__":
    unittest.main()
