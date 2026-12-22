# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of courtyards in the topology (catalogue 1.48.0, P-411): a closed area inside the building with nothing above it, or with
an external space in it, is no room, and the walls and doors along it are external; in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell (the EXPRESS rules need pytest too):
    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def ring(storey, low, high, name, thickness=0.3):
    corners = [[low, low], [high, low], [high, high], [low, high]]
    return [{"tool": "create_wall", "storey": storey, "start": corners[i], "end": corners[(i + 1) % 4], "thickness": thickness, "height": 3, "name": "%s%d" % (name, i)} for i in range(4)]


SQUARE = [[0, 0], [12, 0], [12, 12], [0, 12]]
HOLE = [[4, 4], [8, 4], [8, 8], [4, 8]]
BASE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Tak", "elevation": 3}], "grid": None}]
WALLS = ring("Plan 1", 0, 12, "Outer") + ring("Plan 1", 4, 8, "Inner") + [
    {"tool": "create_wall", "storey": "Plan 1", "start": [0, 6], "end": [4, 6], "thickness": 0.1, "height": 3, "name": "Between"},
    {"tool": "create_wall", "storey": "Plan 1", "start": [8, 6], "end": [12, 6], "thickness": 0.1, "height": 3, "name": "Between 2"},
    {"tool": "create_opening", "wall_id": "new-5", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "To the yard"}]
ROOF = [{"tool": "create_slab", "storey": "Tak", "outline": SQUARE, "thickness": 0.2, "name": "Roof"}]


class CourtyardTest(unittest.TestCase):
    def apply(self, model, *steps):
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in steps])
        return cs

    def named(self, model, name):
        return next(e for e in model.by_type("IfcProduct") if e.Name == name)

    def external(self, model, name):
        e = self.named(model, name)
        return el.get_pset(e, "Pset_%sCommon" % ("Door" if e.is_a("IfcDoor") else "Wall"), "IsExternal")

    def plan(self, model):
        return next(t for t in core.topology(model) if t["storey"] == "Plan 1")

    def test_open_above(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, *BASE, *WALLS, *ROOF, {"tool": "create_slab_opening", "slab_id": "new-12", "outline": HOLE, "name": "Hole"})
                t = self.plan(model)
                self.assertEqual([len(t["rooms"]), [(c["reason"], c["area"]) for c in t["courtyards"]]], [2, [("open above", 16.0)]])
                self.assertEqual([self.external(model, n) for n in ("Outer0", "Inner0", "Between", "To the yard")], [True, True, False, True])
                facing = {x["name"]: x["facing"] for x in t["external"]}
                self.assertEqual([facing["Outer0"], facing["Inner0"]], ["S", "N"])  # out of the rooms: the yard lies north of Inner0
                cs = self.apply(model, {"tool": "create_spaces", "storey": None, "rooms": None, "height": None, "default_name": "Room {n}"})
                self.assertEqual(len(model.by_type("IfcSpace")), 2)
                self.assertTrue(any("1 courtyard (16 m²)" in n for n in cs.notes), cs.notes)
                inner = self.named(model, "Inner0")
                self.assertEqual({b.InternalOrExternalBoundary for b in inner.ProvidesBoundaries}, {"EXTERNAL"})
                self.assertEqual(rule_errors(model), [])

    def test_a_room_without_evidence(self):
        model = base_model("IFC4")
        self.apply(model, *BASE, *WALLS)  # no slab yet: the model does not tell, so the area stays a room
        self.assertEqual([len(self.plan(model)["rooms"]), self.plan(model)["courtyards"], self.external(model, "Inner0")], [3, [], False])
        self.apply(model, *ROOF)  # covered: a room in the middle of the house
        self.assertEqual([len(self.plan(model)["rooms"]), self.plan(model)["courtyards"]], [3, []])
        model = base_model("IFC4")  # a room somebody made a space of is a room, whatever covers it
        self.apply(model, *BASE, *WALLS, {"tool": "create_spaces", "storey": None, "rooms": None, "height": None, "default_name": "Room {n}"}, *ROOF)
        slab = self.named(model, "Roof")
        self.apply(model, {"tool": "create_slab_opening", "slab_id": slab.id(), "outline": HOLE, "name": "Hole"})
        self.assertEqual([len(self.plan(model)["rooms"]), self.plan(model)["courtyards"]], [3, []])

    def test_an_outdoor_space(self):
        yard = {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [6, 6], "index": None, "name": "Yard", "long_name": None, "external": True}, {"at": [2, 2], "index": None, "name": "Hall", "long_name": None}], "height": None, "default_name": None}
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, *BASE, *WALLS, yard)
                space, hall = self.named(model, "Yard"), self.named(model, "Hall")
                if schema == "IFC4X3_ADD2":
                    self.assertEqual([el.get_pset(s, "Pset_SpaceCommon", "IsExternal") for s in (space, hall)], [True, False])
                else:
                    self.assertEqual([getattr(s, "InteriorOrExteriorSpace" if schema == "IFC2X3" else "PredefinedType") for s in (space, hall)], ["EXTERNAL", "INTERNAL"])
                t = self.plan(model)
                self.assertEqual([len(t["rooms"]), [c["reason"] for c in t["courtyards"]]], [2, ["external space"]])
                self.assertEqual([self.external(model, n) for n in ("Outer0", "Inner0", "Between", "To the yard")], [True, True, False, True])
                self.assertEqual({b.InternalOrExternalBoundary for b in space.BoundedBy}, {"EXTERNAL"})
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = base_model("IFC4")
        self.apply(model, *BASE, *WALLS, *ROOF, {"tool": "create_slab_opening", "slab_id": "new-12", "outline": HOLE, "name": "Hole"})
        rooms = [{"at": [6, 6], "index": None, "name": "Yard", "long_name": None}]
        step = {"tool": "create_spaces", "storey": "Plan 1", "rooms": rooms, "height": None, "default_name": None}
        with self.assertRaisesRegex(core.ModelOpsError, "lies in a courtyard"):
            self.apply(model, step)
        self.apply(model, {**step, "rooms": [{**rooms[0], "external": True}]})
        self.assertEqual(self.named(model, "Yard").PredefinedType, "EXTERNAL")


if __name__ == "__main__":
    unittest.main()
