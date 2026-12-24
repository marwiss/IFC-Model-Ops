# SPDX-License-Identifier: AGPL-3.0-or-later
"""create_element in an IFC 4.3 facility or a facility's part (1.62.0, catalogue 1.53.0): a road model without storeys takes elements."""

import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
BOX = {"profile": "rectangle", "x": 0.4, "y": 0.6, "radius": None, "outline": None, "depth": 1.2, "along": "z"}
ROAD = {"tool": "create_spatial", "ifc_class": "IfcRoad", "parent": "Site", "name": "Access road", "at": [100, 50], "elevation": 2, "rotation": 90}
LANE = {"tool": "create_spatial", "ifc_class": "IfcRoadPart", "parent": "Access road", "name": "Carriageway"}
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}


def element(storey, cls="IfcSign", **more):
    return {"tool": "create_element", "storey": storey, "ifc_class": cls, "predefined_type": None, "object_type": None, "name": "Sign", "at": [10, 0], "z": 0.5,
            "rotation": 0, "type": None, "shape": BOX, "stair": None, "part_of": None, "host": None, **more}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class FacilityTest(unittest.TestCase):
    def made(self, *steps, schema="IFC4X3_ADD2"):
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply(list(steps))
        return model, cs

    def refused(self, cs, op, *words):
        with self.assertRaises(core.ModelOpsError, msg=op) as caught:
            cs.apply([op])
        for w in words:
            self.assertIn(w, str(caught.exception))

    def home(self, e):
        return e.ContainedInStructure[0].RelatingStructure

    def test_named(self):
        """By name in any case, GlobalId and ref; placed in the facility's plane and contained in it."""
        model, cs = self.made(ROAD, LANE)
        road, lane = cs.refs["new-1"], cs.refs["new-2"]
        cs.apply([element("Access road"), element("carriageway"), element(lane.GlobalId), element("new-2"), element(None)])
        for ref, home in (("new-3", road), ("new-4", lane), ("new-5", lane), ("new-6", lane), ("new-7", road)):
            e = cs.refs[ref]
            self.assertEqual((self.home(e), e.ObjectPlacement.PlacementRelTo), (home, home.ObjectPlacement))
            self.assertEqual([round(c, 6) for c in core._cs_placement(e.ObjectPlacement)[3]], [100.0, 60.0, 2.5])
        self.assertEqual(cs.created[2]["storey"], "Access road")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_railway_and_bridge(self):
        """A model without storeys whose only facility is a railway or a bridge takes elements, bars and stirrups, also in its part (1.102.0)."""
        bar = {"tool": "create_reinforcing_bar", "diameter": 0.016, "path": [[0, 0, 0], [2, 0, 0]]}
        for cls, part in (("IfcRailway", "IfcRailwayPart"), ("IfcBridge", "IfcBridgePart")):
            with self.subTest(cls):
                model, cs = self.made(dict(ROAD, ifc_class=cls), dict(LANE, ifc_class=part))
                whole, piece = cs.refs["new-1"], cs.refs["new-2"]
                beam = element("Carriageway", "IfcBeam", shape=dict(BOX, x=0.4, y=0.6, depth=5, along="x"))
                cs.apply([beam, element(None, "IfcPile"), dict(bar, storey="Carriageway"), dict(bar, part_of="new-3"),
                          {"tool": "create_stirrups", "id": "new-3", "diameter": 0.01, "spacing": 0.2, "part_of": "new-3"}])
                self.assertEqual([self.home(cs.refs[r]) for r in ("new-3", "new-4", "new-5")], [piece, whole, piece])
                self.assertEqual([cs.refs[r].Decomposes[0].RelatingObject for r in ("new-6", "new-7")], [cs.refs["new-3"]] * 2)
                self.assertEqual([round(c, 6) for c in core._cs_placement(cs.refs["new-5"].ObjectPlacement)[3]], [100.0, 50.0, 2.0])
                self.assertEqual(rule_errors(model), [])

    def test_walls_slabs_and_roofs(self):
        """create_wall, create_slab and create_roof in a road, a railway and a bridge without storeys, and what is done with them then (1.105.0)."""
        for cls, part in (("IfcRoad", "IfcRoadPart"), ("IfcRailway", "IfcRailwayPart"), ("IfcBridge", "IfcBridgePart")):
            with self.subTest(cls):
                model, cs = self.made(dict(ROAD, ifc_class=cls), dict(LANE, ifc_class=part))
                whole, piece = cs.refs["new-1"], cs.refs["new-2"]
                wall = {"tool": "create_wall", "storey": "Carriageway", "thickness": 0.2, "height": 3}
                cs.apply([dict(wall, name="A", start=[0, 0], end=[5, 0]), dict(wall, name="B", start=[5, 0], end=[5, 4]),
                          {"tool": "create_opening", "wall_id": "new-3", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                          {"tool": "create_slab", "storey": None, "outline": [[0, 0], [5, 0], [5, 4], [0, 4]], "thickness": 0.2, "name": "S"},
                          {"tool": "create_roof", "storey": "Carriageway", "shape": "gable", "outline": None, "name": "R"},
                          {"tool": "create_wall", "like": "new-3", "storey": whole.GlobalId, "start": [0, 4], "end": [5, 4], "name": "C"}])
                a, b, door, slab, roof, c = (cs.refs["new-%d" % k] for k in range(3, 9))
                self.assertEqual([self.home(e) for e in (a, b, door, slab, roof, c)], [piece, piece, piece, whole, piece, whole])
                self.assertEqual([round(v, 6) for v in core._cs_placement(b.ObjectPlacement)[3]], [100.0, 55.0, 2.0])
                self.assertEqual(round(core._cs_placement(roof.ObjectPlacement)[3][2], 6), 5.0)  # on the walls of the part
                self.assertTrue(model.by_type("IfcRelConnectsPathElements"))
                self.assertEqual(rule_errors(model), [])
                run2 = core.ChangeSet(model)
                run2.apply([{"tool": "edit_element", "id": a.GlobalId, "height": 3.5}, {"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.3},
                            {"tool": "edit_element", "id": roof.GlobalId, "pitch": 20}, {"tool": "delete_elements", "ids": [door.GlobalId], "confirm": True},
                          {"tool": "create_slab", "storey": None, "part_of": roof.GlobalId, "outline": [[0, 0], [1, 0], [1, 1]], "thickness": 0.1, "name": "P"}])
                self.assertEqual(run2.refs["new-1"].Decomposes[0].RelatingObject, roof)
                self.assertEqual(rule_errors(model), [])
        model, cs = self.made(STOREY, ROAD)
        cs.apply([{"tool": "create_wall", "storey": None, "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 3, "name": "A"}])
        self.assertTrue(self.home(cs.refs["new-2"] if "new-2" in cs.refs and cs.refs["new-2"].is_a("IfcWall") else model.by_type("IfcWall")[0]).is_a("IfcBuildingStorey"))

    def test_from_a_library(self):
        """An element of another file is copied into the road's part (1.102.0)."""
        lib, made = self.made(ROAD, element(None))
        model, there = self.made(ROAD, LANE)
        cs = core.ChangeSet(model, libraries={"Lib": {"file": lib, "name": "Lib", "uri": "https://example.com/lib.ifc"}})
        cs.apply([{"tool": "append_element", "library": "Lib", "element": made.refs["new-2"].GlobalId, "storey": "Carriageway", "at": [3, 0], "z": 1}])
        sign = cs.refs["new-1"]
        self.assertEqual(self.home(sign), there.refs["new-2"])
        self.assertEqual([round(c, 6) for c in core._cs_placement(sign.ObjectPlacement)[3]], [100.0, 53.0, 3.0])
        self.assertEqual(rule_errors(model), [])

    def test_forms(self):
        """What create_element makes in other ways: along a path, a stair and its railing, a ramp, a façade, a part, a component."""
        stair = {"risers": 5, "riser_height": 0.15, "tread_length": 0.3, "width": 1.2, "thickness": None, "landing": None}
        path = dict(BOX, x=0.1, y=0.3, depth=None, along=None, path=[[0, 0], [8, 0], [8, 4]])
        model, cs = self.made(
            ROAD, LANE, element("Carriageway", "IfcKerb", at=None, z=None, rotation=None, shape=path),
            element("Carriageway", "IfcStair", shape=None, stair=stair),
            element("Carriageway", "IfcRamp", at=[20, 0], shape=None, ramp={"length": 6, "rise": 0.5, "width": 1.5, "thickness": 0.2, "landing": None}),
            element("Carriageway", "IfcElementAssembly", shape=None), element(None, part_of="new-6"), element(None, nested_in="new-7"),
            element("Carriageway", "IfcCurtainWall", at=None, z=None, rotation=None, shape=None,
                    curtain={"start": [0, 9], "end": [6, 9], "height": 2, "base": 0, "bays": 3, "bay_width": None, "rows": 1, "row_height": None}),
            element(None, "IfcRailing", at=None, rotation=None, z=None, shape=None, part_of="new-4",
                    railing={"path": None, "height": 1.1, "rail": None, "spacing": None, "panel": None, "sides": None, "inset": None}))
        self.assertTrue({"IfcKerb", "IfcStair", "IfcRamp", "IfcElementAssembly", "IfcCurtainWall"} <= {e.is_a() for r in cs.refs["new-2"].ContainsElements for e in r.RelatedElements})
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.refused(cs, element("Carriageway", "IfcStair", shape=None, stair=dict(stair, risers=None, riser_height=None)), "no storey above; give stair.rise")

    def test_along_an_alignment(self):
        """A profile swept along an alignment lies, without a storey given, in the model's only facility too."""
        line = {"tool": "create_alignment", "name": "Line", "start": [0, 0], "direction": 0, "horizontal": [{"type": "line", "length": 30}]}
        heights = {"start_height": 10, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.02}]}
        shape = dict(BOX, depth=None, alignment={"id": "Line", "from": 0, "to": 20})
        model, cs = self.made(ROAD, dict(line, **heights), element(None, "IfcKerb", at=None, z=None, rotation=None, shape=shape))
        self.assertEqual(self.home(next(iter(model.by_type("IfcKerb")))), cs.refs["new-1"])
        self.assertEqual(rule_errors(model), [])
        _model, cs = self.made(ROAD, line)
        self.refused(cs, element(None, "IfcKerb", at=None, z=None, rotation=None, shape=shape), "has no heights")

    def test_changed_after(self):
        """An element in a road is moved, copied and deleted as one in a storey."""
        model, cs = self.made(ROAD, element("Access road"))
        sign = cs.refs["new-2"].GlobalId
        cs.apply([{"tool": "transform_elements", "ids": [sign], "dx": 1, "dy": 0, "dz": 0}, {"tool": "copy_elements", "ids": [sign], "dx": 0, "dy": 3, "dz": 0}])
        at = [[round(c, 6) for c in core._cs_placement(cs.refs[r].ObjectPlacement)[3]] for r in ("new-2", "new-3")]
        self.assertEqual(at, [[100.0, 61.0, 2.5], [97.0, 61.0, 2.5]], "in the road's plane, turned a quarter")
        self.assertEqual(self.home(cs.refs["new-3"]), cs.refs["new-1"])
        self.assertEqual(rule_errors(model), [])

    def test_choice(self):
        """A storey goes before a facility; two of one name, two facilities and no name, and an unknown one are refused."""
        model, cs = self.made(ROAD, LANE, dict(ROAD, name="Path"), dict(LANE, parent="Path"))
        self.refused(cs, element(None), "2 facilities", "Path (IfcRoad)")
        self.refused(cs, element("Carriageway"), "all named 'Carriageway'", cs.refs["new-2"].GlobalId)
        self.refused(cs, element("Plan 9"), "no storey named 'Plan 9'", "Access road (IfcRoad)")
        self.refused(cs, element("Building"), "no storey named 'Building'")
        cs.apply([STOREY, element(None)])
        self.assertTrue(self.home(cs.refs["new-%d" % cs.n_created]).is_a("IfcBuildingStorey"))
        cs.apply([dict(ROAD, name="Plan 1"), element("Plan 1")])
        self.assertTrue(self.home(cs.refs["new-%d" % cs.n_created]).is_a("IfcBuildingStorey"))
        self.refused(cs, element("new-%d" % cs.n_created), "storey must name a storey, a facility or a facility's part")

    def test_without_facilities(self):
        """The older schemas and a model with neither storey nor facility answer as before."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                _model, cs = self.made(schema=schema)
                self.refused(cs, element(None, "IfcColumn"), "the model has no storey")

    def test_walls_in_a_part_take_is_external_from_its_topology(self):
        """1.115.0: four walls round a room and one across it, in a bridge's part without a storey; a wall in the site is named in a note."""
        import ifcopenshell.util.element as el

        def wall(name, storey, at, rotation, length=6.0):
            return element(storey, "IfcWall", name=name, at=at, z=0, rotation=rotation, shape=dict(BOX, x=length, y=0.2, depth=3))
        bridge = {"tool": "create_spatial", "ifc_class": "IfcBridge", "parent": "Site", "name": "Bridge", "at": [0, 0], "elevation": 0, "rotation": 0}
        part = {"tool": "create_spatial", "ifc_class": "IfcBridgePart", "parent": "Bridge", "name": "Tower"}
        model, cs = self.made(bridge, part, wall("S", "Tower", [3, 0], 0), wall("N", "Tower", [3, 4], 0), wall("W", "Tower", [0, 2], 90, 4.0), wall("E", "Tower", [6, 2], 90, 4.0),
                              wall("Across", "Tower", [3, 2], 90, 4.0), wall("Loose", "Bridge", [20, 0], 0))
        value = {w.Name: el.get_pset(w, "Pset_WallCommon", "IsExternal") for w in model.by_type("IfcWall")}
        self.assertEqual(value, {"S": True, "N": True, "W": True, "E": True, "Across": False, "Loose": None})
        self.assertTrue([n for n in cs.notes if n.startswith("IsExternal was left out on the walls of IfcBridge Bridge")], cs.notes)
        loose = next(w for w in model.by_type("IfcWall") if w.Name == "Loose")
        loose.ContainedInStructure[0].RelatingStructure = model.by_type("IfcSite")[0]
        cs.apply([{"tool": "transform_elements", "ids": [loose.GlobalId], "dx": 1, "dy": 0, "dz": 0}])
        self.assertTrue([n for n in cs.notes if "Loose" in n and "stand in no storey" in n], cs.notes)
        self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
