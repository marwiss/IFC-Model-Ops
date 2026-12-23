# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests that a step which moves an element names what goes with it among what changed (1.73.0): the openings, doors and windows in
a wall, the openings in a slab, and the parts of a whole with theirs. Nothing whose place in the world is another is left unnamed."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import ifc_model_ops as core  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class CarriedTest(unittest.TestCase):
    def house(self, schema):
        """A house as another change set left it, read anew: {name: element id} of two walls with a door each and a window, and a slab with a hole."""
        import ifcopenshell
        import test_core
        cs, ids = core.ChangeSet(test_core.base_model(schema)), {}
        steps = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
                 {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [8, 0], "thickness": 0.2, "height": 2.6, "name": "A"},
                 {"tool": "create_wall", "storey": "Plan 1", "start": [0, 5], "end": [8, 5], "thickness": 0.2, "height": 2.6, "name": "B"},
                 {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, -3], [10, -3], [10, -9], [0, -9]], "thickness": 0.2, "name": "S", "type": None}]
        cs.apply(steps)
        for wall, offset, fill, name in (("A", 1, "door", "DA"), ("A", 4, "window", "FA"), ("B", 2, "door", "DB")):
            cs.apply([{"tool": "create_opening", "wall_id": self.named(cs.m, "IfcWall", wall).GlobalId, "offset": offset, "sill": 0 if fill == "door" else 0.9, "width": 0.9, "height": 1.2,
                       "fill": fill, "name": name}])
        cs.apply([{"tool": "create_slab_opening", "slab_id": self.named(cs.m, "IfcSlab", "S").GlobalId, "outline": None, "at": [8, -6], "width": 1, "length": 1, "depth": None, "side": None, "name": "H"}])
        model = ifcopenshell.file.from_string(cs.m.to_string())
        for name, ifc_class in (("A", "IfcWall"), ("B", "IfcWall"), ("S", "IfcSlab")):
            ids[name] = self.named(model, ifc_class, name).id()
        return model, ids

    @staticmethod
    def named(model, ifc_class, name):
        return next(e for e in model.by_type(ifc_class) if e.Name == name)

    @staticmethod
    def places(model):
        got = {e.id(): core._cs_placement(e.ObjectPlacement) for e in model.by_type("IfcProduct") if e.ObjectPlacement is not None}
        return {k: [[round(c, 6) + 0.0 for c in r] for r in p] for k, p in got.items()}

    def test_every_step_that_moves(self):
        whole = {"tool": "create_assembly", "storey": "Plan 1", "name": "W", "predefined_type": None, "object_type": None, "type_name": None}
        cases = {
            "transform_elements": lambda i: [{"tool": "transform_elements", "ids": [i["A"], i["S"]], "dx": 0, "dy": 1, "dz": 0}],
            "rotate_elements": lambda i: [{"tool": "rotate_elements", "ids": [i["B"], i["S"]], "angle": 30, "about": [0, 5]}],
            "mirror_elements": lambda i: [{"tool": "mirror_elements", "ids": [i["B"], i["S"]], "start": [0, 9], "end": [1, 9]}],
            "edit_element": lambda i: [{"tool": "edit_element", "id": i["B"], "start": [1, 6], "end": [8, 6]}],
            "align_walls": lambda i: [{"tool": "align_walls", "ids": [i["B"]], "to": i["A"], "side": "left"}],
            "edit_storey": lambda i: [{"tool": "edit_storey", "storey": "Plan 1", "elevation": 0.5, "contents": "move"}],
            "move_spatial": lambda i: [{"tool": "create_spatial", "ifc_class": "IfcBuilding", "parent": None, "name": "Other", "at": [50, 0]},
                                       {"tool": "move_spatial", "id": "Plan 1", "parent": "new-1", "keep_place": False}],
            "a whole": lambda i: [dict(whole, ids=[i["B"]]), {"tool": "transform_elements", "ids": ["new-1"], "dx": 1, "dy": 0, "dz": 0}],
            "a whole mirrored": lambda i: [dict(whole, ids=[i["B"]]), {"tool": "mirror_elements", "ids": ["new-1"], "start": [0, 9], "end": [1, 9]}],
        }
        for schema in ("IFC4X3_ADD2", "IFC2X3"):
            for what, steps in cases.items():
                with self.subTest(what, schema=schema):
                    model, ids = self.house(schema)
                    cs, before = core.ChangeSet(model), self.places(model)
                    cs.apply(steps(ids))
                    now = self.places(model)
                    moved = {k for k in before if now[k] != before[k]}
                    self.assertGreater(len(moved), 2)
                    said = set(cs.changed) | {r["id"] for r in cs.created}
                    self.assertEqual([model.by_id(k).is_a() + " " + str(model.by_id(k).Name) for k in moved - said], [])

    def test_a_storey_put_elsewhere_where_it_stands(self):
        """move_spatial with keep_place names the storey and its buildings alone, since nothing in it stands elsewhere."""
        model, _ids = self.house("IFC4")
        cs, before = core.ChangeSet(model), self.places(model)
        cs.apply([{"tool": "create_spatial", "ifc_class": "IfcBuilding", "parent": None, "name": "Other", "at": [50, 0]},
                  {"tool": "move_spatial", "id": "Plan 1", "parent": "new-1", "keep_place": None}])
        now = self.places(model)
        self.assertEqual({k for k in before if now[k] != before[k]}, set())
        self.assertEqual({model.by_id(k).is_a() for k in cs.changed}, {"IfcBuilding", "IfcBuildingStorey"})

    def test_rebased(self):
        """rebase_coordinates names what has a placement of its own, relative to nothing, and not what follows it."""
        model, ids = self.house("IFC4")
        wall = model.by_id(ids["B"])
        at = core._cs_placement(wall.ObjectPlacement)
        wall.ObjectPlacement = model.createIfcLocalPlacement(None, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(at[3]), None, None))
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "rebase_coordinates", "point": [100, 200, 3], "conversion": None, "crs": "EPSG:3006", "confirm": True}])
        self.assertIn(ids["B"], cs.changed)
        self.assertNotIn(ids["A"], cs.changed)

    def test_alike_assemblies(self):
        """update_alike_assemblies names the door in the wall it moves in another assembly."""
        import ifcopenshell
        model, ids = self.house("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_assembly", "storey": "Plan 1", "name": "W", "predefined_type": None, "object_type": None, "type_name": "T", "ids": [ids["A"], ids["B"]]},
                  {"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 30, "dz": 0}])
        first, second = (cs.refs[k].GlobalId for k in ("new-1", "new-2"))
        model = ifcopenshell.file.from_string(model.to_string())
        part = lambda whole, name: next(p for p in core._ChangeSet.direct_parts(model.by_guid(whole)) if p.Name == name)  # noqa: E731
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "transform_elements", "ids": [part(first, "B").id()], "dx": 0, "dy": 1, "dz": 0}])
        before, held = self.places(model), set(cs.changed)
        cs.apply([{"tool": "update_alike_assemblies", "id": first}])
        door = next(r.RelatedBuildingElement for v in part(second, "B").HasOpenings for r in v.RelatedOpeningElement.HasFillings)
        self.assertNotIn(door.id(), held)
        now = self.places(model)
        self.assertNotEqual(now[door.id()], before[door.id()])
        self.assertEqual({k for k in before if now[k] != before[k]} - set(cs.changed), set())


if __name__ == "__main__":
    unittest.main()
