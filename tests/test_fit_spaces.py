# SPDX-License-Identifier: AGPL-3.0-or-later
"""A room fitted to the walls round it as they stand (fit_spaces), 1.166.0, catalogue 1.140.0."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifc_model_ops as core  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_room_parts import SCHEMAS, facts, house, one, wall  # noqa: E402
from test_shapes import house as plain, run  # noqa: E402
from test_stairs import refused  # noqa: E402


def fit(*rooms):
    return {"tool": "fit_spaces", "ids": [r.GlobalId for r in rooms]}


def stale(model, room, *ops):
    """The steps, and the room put back as it was drawn and measured before them, as a merge leaves it that took it from another side."""
    item = core.ChangeSet(model).body_item(room)[1]
    old = el.copy_deep(model, item.SweptArea)
    was = {k: v for k, v in el.get_pset(room, "Qto_SpaceBaseQuantities").items() if k != "id"}
    run(model, *ops)
    room = model.by_guid(room.GlobalId)
    core.ChangeSet(model).body_item(room)[1].SweptArea = old
    qto = model.by_id(el.get_pset(room, "Qto_SpaceBaseQuantities")["id"])
    ifcopenshell.api.pset.edit_qto(model, qto=qto, properties=was)
    return room


def shift(n, start, end):
    return lambda model: {"tool": "edit_element", "id": model.by_type("IfcWall")[n].GlobalId, "start": start, "end": end}


# the wall x = 10 moved out to x = 12, with the two that meet it
WIDER = (shift(0, [0, 0], [12, 0]), shift(1, [12, 0], [12, 8]), shift(2, [12, 8], [0, 8]))


class FitSpacesTest(unittest.TestCase):
    def test_a_room_whose_walls_moved_without_it(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                before = set(rule_errors(model))
                room = one(model, "101")
                kept = (room.GlobalId, room.Name, room.LongName, room.Description, core.ChangeSet(model).prism_of(room)[1:], [r.RelatingGroup.Name for r in room.HasAssignments])
                room = stale(model, room, *[f(model) for f in WIDER])
                self.assertEqual(facts(model, room)[:2], (76.44, 76.44))
                cs = run(model, fit(room))
                self.assertTrue(any("92.04 m² where it had 76.44 m², 15.60 m² more" in n for n in cs.notes), cs.notes)
                self.assertTrue(any("update_coverings" in n for n in cs.notes), cs.notes)
                room = one(model, "101")
                self.assertEqual((room.GlobalId, room.Name, room.LongName, room.Description, core.ChangeSet(model).prism_of(room)[1:], [r.RelatingGroup.Name for r in room.HasAssignments]), kept)
                area, measured, bounds, _, furniture = facts(model, room)
                self.assertEqual((area, measured, furniture), (92.04, 92.04, ["Far", "Near"]))
                self.assertEqual(round(el.get_pset(room, "Qto_SpaceBaseQuantities", "NetVolume"), 2), 276.12)
                # as create_spaces makes it in a house drawn so from the beginning
                fresh = house(schema)
                run(fresh, *[f(fresh) for f in WIDER])
                self.assertEqual(bounds, facts(fresh, one(fresh, "101"))[2])
                self.assertEqual(set(rule_errors(model)) - before, set())
                text = model.to_string()
                again = run(model, fit(room))
                self.assertTrue(any("fitted the walls already" in n for n in again.notes), again.notes)
                self.assertEqual(model.to_string().split("DATA;")[1], text.split("DATA;")[1], "nothing is written again")

    def test_walls_moved_in_the_same_steps_and_coverings_after(self):
        model = house("IFC4")
        guid = one(model, "101").GlobalId
        run(model, *[f(model) for f in WIDER], {"tool": "fit_spaces", "ids": [guid]}, {"tool": "update_coverings", "ids": [guid]})
        area, measured, _, coverings, _ = facts(model, one(model, "101"))
        self.assertEqual((area, measured), (92.04, 92.04))
        self.assertAlmostEqual(coverings["FLOORING"][0], 92.04, delta=0.7)

    def test_quantities_that_are_not_the_outlines(self):
        model = house("IFC4")
        room = one(model, "101")
        ifcopenshell.api.pset.edit_qto(model, qto=model.by_id(el.get_pset(room, "Qto_SpaceBaseQuantities")["id"]), properties={"NetFloorArea": 12.0})
        cs = run(model, fit(room))
        self.assertTrue(any("measured anew" in n for n in cs.notes), cs.notes)
        self.assertEqual(facts(model, one(model, "101"))[:2], (76.44, 76.44))

    def test_refused_when_the_room_cannot_be_told(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                room = one(model, "101")
                refused(self, model, "is not a space", {"tool": "fit_spaces", "ids": [model.by_type("IfcWall")[0].GlobalId]})
                # parted into two that no space has
                run(model, wall([7, 0], [7, 8], name="Party"))
                refused(self, model, "part it into 2 rooms", fit(room))
                run(model, {"tool": "split_space", "id": room.GlobalId, "rooms": None})
                self.assertTrue(any("2 spaces fitted" in n for n in run(model, fit(*model.by_type("IfcSpace"))).notes))
                # the wall between them gone: two in one
                run(model, {"tool": "delete_elements", "ids": [next(w for w in model.by_type("IfcWall") if w.Name == "Party").GlobalId], "confirm": True})
                refused(self, model, "one room of it and space", fit(one(model, "101")))

    def test_refused_when_the_walls_do_not_close(self):
        model = house("IFC4")
        room = one(model, "101")
        gone = model.by_type("IfcWall")[1].GlobalId
        run(model, {"tool": "delete_elements", "ids": [gone], "confirm": True})
        was = facts(model, one(model, "101"))[:2]
        refused(self, model, "do not close a room; wall ends stand open at (10.00, ", fit(room))
        self.assertEqual(facts(model, one(model, "101"))[:2], was)

    def test_a_gross_area_is_no_room(self):
        model = plain("IFC4X3")
        run(model, *[wall(a, b) for a, b in zip([[0, 0], [4, 0], [4, 4], [0, 4]], [[4, 0], [4, 4], [0, 4], [0, 0]])], {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 3})
        room = model.by_type("IfcSpace")[0]
        run(model, {"tool": "create_spaces", "storey": "Plan 1", "height": 3, "rooms": [{"at": None, "index": None, "name": "Whole", "long_name": None, "outline": [[49.9, -0.1], [54.1, -0.1], [54.1, 4.1], [49.9, 4.1]]}]})
        whole = one(model, "Whole")  # drawn beside the house, since the app draws no space over another, and put over it as other programs have it
        at = whole.ObjectPlacement.RelativePlacement
        at.Location = model.create_entity("IfcCartesianPoint", (at.Location.Coordinates[0] - 50.0, *at.Location.Coordinates[1:]))
        refused(self, model, "one room of it and space", fit(room))
        whole.PredefinedType = "GFA"
        self.assertTrue(any("fitted the walls already" in n for n in run(model, fit(room)).notes))
        refused(self, model, "gross area", fit(whole))

    def test_a_room_with_arcs_that_fits_keeps_them(self):
        r, h = 2.9, math.sqrt(0.5)
        x = math.sqrt(r * r - 0.01)
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = plain(schema)
                run(model, wall([33, 0], [27, 0], through=[30, 3]), wall([27, 0], [33, 0]), {"tool": "create_spaces", "storey": "Plan 1", "height": 3, "rooms": [
                    {"at": None, "index": None, "name": "Apse", "long_name": None, "outline": [[30 - x, 0.1], [30 + x, 0.1, 30 + r * h, r * h], [30, r, 30 - r * h, r * h]]}]})
                room, measured = one(model, "Apse"), el.get_pset(one(model, "Apse"), "Qto_SpaceBaseQuantities")
                self.assertTrue(any("fitted the walls already" in n for n in run(model, fit(room)).notes))
                self.assertTrue(core.ChangeSet(model).arced(room))
                self.assertEqual(el.get_pset(room, "Qto_SpaceBaseQuantities"), measured)
                run(model, {"tool": "edit_element", "id": model.by_type("IfcWall")[1].GlobalId, "start": [27, -0.5], "end": [33, -0.5]}, wall([27, 0], [27, -0.5]), wall([33, -0.5], [33, 0]))
                self.assertTrue(any("straight pieces" in n for n in run(model, fit(room)).notes))
                self.assertGreater(core.ChangeSet(model).prism_of(room)[0].area, measured["NetFloorArea"] + 2)
                self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
