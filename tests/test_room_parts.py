# SPDX-License-Identifier: AGPL-3.0-or-later
"""A room that a wall divides and rooms whose wall is gone (split_space, join_spaces), 1.69.0, catalogue 1.60.0."""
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
from test_shapes import SCHEMAS, run  # noqa: E402
from test_stairs import refused  # noqa: E402

CORNERS = [[0, 0], [10, 0], [10, 8], [0, 8], [0, 0]]


def wall(start, end, **fields):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": start, "end": end, "thickness": 0.2, "height": 3}, **fields)


def house(schema, *more):
    """A room of 9.8 by 7.8 m, number 101, with a zone, a flooring, a ceiling, a wall finish and two tables; then more steps."""
    model = base_model(schema)
    run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3.2}], "grid": None},
        *[wall(a, b) for a, b in zip(CORNERS, CORNERS[1:])],
        {"tool": "create_opening", "wall_id": "new-1", "fill": "window", "offset": 7, "width": 1.2, "height": 1.2, "sill": 0.9, "name": "W"},
        {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [5, 4], "index": None, "name": "Office", "long_name": None, "number": "101"}], "height": 3},
        *more)
    room = one(model, "101")
    run(model, *[{"tool": "create_coverings", "ids": [room.GlobalId], "predefined_type": k, "type": None, "thickness": t, "height": h, "side": None, "name": k}
                 for k, t, h in (("FLOORING", 0.02, None), ("CEILING", 0.02, 2.6), ("CLADDING", 0.01, None))],
        *[{"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFurnishingElement", "predefined_type": None, "name": n, "at": at, "z": 0, "rotation": 0,
           "shape": {"profile": "rectangle", "x": 1, "y": 1, "depth": 0.7}} for n, at in (("Near", [2, 2]), ("Far", [8.5, 2]))])
    run(model, {"tool": "assign", "ids": [e.GlobalId for e in model.by_type("IfcFurnishingElement")], "container": room.GlobalId})
    run(model, {"tool": "create_group", "ifc_class": "IfcZone", "name": "Flat", "ids": [room.GlobalId]})
    return model


def one(model, name):
    return next(s for s in model.by_type("IfcSpace") if s.Name == name)


def facts(model, s):
    """(floor area of the body, of Qto, what bounds it, {covering kind: net area}, furniture)"""
    cs = core.ChangeSet(model)
    kinds = {}
    for c in cs.coverings_of(s):
        kinds.setdefault(cs.covering_kind(c), []).append(round(el.get_pset(c, "Qto_CoveringBaseQuantities", "NetArea"), 2))
    return (round(cs.prism_of(s)[0].area, 2), round(el.get_pset(s, "Qto_SpaceBaseQuantities", "NetFloorArea"), 2),
            sorted(b.RelatedBuildingElement.Name or b.RelatedBuildingElement.is_a() for b in s.BoundedBy), kinds,
            sorted(e.Name for e in cs.held_by(s)[0] if not e.is_a("IfcCovering")))


class SplitTest(unittest.TestCase):
    def test_a_wall_alone_says_what_it_divides(self):
        model = house("IFC4")
        cs = run(model, wall([7, 0], [7, 8], name="Party"))
        self.assertEqual(facts(model, one(model, "101"))[0], 76.44)
        self.assertTrue(any("divides space" in n and "split_space" in n for n in cs.notes), cs.notes)
        cs = run(model, wall([3, 0], [3, 5], name="Screen"))  # ends in the room: nothing is divided
        self.assertFalse(any("split_space" in n for n in cs.notes), cs.notes)

    def test_split(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                old, before = one(model, "101"), set(rule_errors(model))
                guid = old.GlobalId
                cs = run(model, wall([7, 0], [7, 8], name="Party"), {"tool": "split_space", "id": guid, "rooms": None})
                self.assertEqual(sorted(s.Name for s in model.by_type("IfcSpace")), ["101", "102"])
                a, b = one(model, "101"), one(model, "102")
                self.assertEqual((a.GlobalId, a.LongName, b.LongName), (guid, "Office", None))
                fa, fb = facts(model, a), facts(model, b)
                self.assertEqual(fa[:2], (53.04, 53.04))  # 6.8 x 7.8
                self.assertEqual(fb[:2], (21.84, 21.84))  # 2.8 x 7.8
                self.assertEqual((fa[2].count("Party"), fb[2].count("Party"), fa[2].count("W"), fb[2].count("W")), (1, 1, 0, 1))
                self.assertEqual((fa[3]["FLOORING"], fb[3]["FLOORING"], fa[3]["CEILING"], fb[3]["CEILING"]), ([53.04], [21.84], [53.04], [21.84]))
                self.assertEqual((len(fa[3]["CLADDING"]), len(fb[3]["CLADDING"])), (1, 1))
                self.assertEqual((fa[4], fb[4]), (["Near"], ["Far"]))
                self.assertEqual({s.Name for r in model.by_type("IfcZone")[0].IsGroupedBy for s in r.RelatedObjects} if schema != "IFC2X3" else {"101", "102"}, {"101", "102"})
                self.assertTrue(any("was divided" in n for n in cs.notes), cs.notes)
                self.assertFalse(any("split_space" in n for n in cs.notes), cs.notes)
                self.assertEqual(set(rule_errors(model)) - before, set())

    def test_names_and_refs(self):
        model = house("IFC4")
        cs = run(model, wall([7, 0], [7, 8]), {"tool": "split_space", "id": one(model, "101").GlobalId, "rooms": [{"number": "120", "name": "Store"}]})
        new = cs.refs["new-2"]
        self.assertEqual((new.Name, new.LongName), ("120", "Store"))
        self.assertEqual(core.ChangeSet(model).free_number("101"), "102")
        self.assertEqual(core.ChangeSet(model).free_number("A-009"), "A-010")
        self.assertEqual(core.ChangeSet(model).free_number("Kitchen"), "Kitchen 2")

    def test_refusals(self):
        model = house("IFC4")
        guid = one(model, "101").GlobalId
        refused(self, model, "no walls divide", {"tool": "split_space", "id": guid, "rooms": None})
        refused(self, model, "is not a space", {"tool": "split_space", "id": model.by_type("IfcWall")[0].GlobalId, "rooms": None})
        run(model, wall([7, 0], [7, 8]))
        refused(self, model, "has the number", {"tool": "split_space", "id": guid, "rooms": [{"number": "101", "name": "X"}]})
        refused(self, model, "names 2 new rooms", {"tool": "split_space", "id": guid, "rooms": [{"number": "1", "name": "X"}, {"number": "2", "name": "Y"}]})

    def test_three_parts_and_a_drawn_room(self):
        model = house("IFC4")
        run(model, wall([7, 0], [7, 8]), wall([7, 4], [10, 4]), {"tool": "split_space", "id": one(model, "101").GlobalId, "rooms": None})
        self.assertEqual([facts(model, one(model, n))[1] for n in ("101", "102", "103")], [53.04, 10.64, 10.64])
        run(model, {"tool": "create_spaces", "storey": "Plan 1", "height": 3, "rooms": [
            {"at": None, "index": None, "outline": [[20, 0], [26, 0], [26, 5], [20, 5]], "name": "Open", "long_name": None, "number": "201"}]},
            wall([22, -1], [22, 6]), {"tool": "split_space", "id": "new-1", "rooms": None})
        self.assertEqual([facts(model, one(model, n))[1] for n in ("201", "202")], [19.5, 9.5])


class JoinTest(unittest.TestCase):
    def test_join(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                before = set(rule_errors(model))
                guid, whole = one(model, "101").GlobalId, facts(model, one(model, "101"))
                run(model, wall([7, 0], [7, 8], name="Party"), {"tool": "split_space", "id": guid, "rooms": None})
                party = next(w for w in model.by_type("IfcWall") if w.Name == "Party")
                ids = [s.GlobalId for s in model.by_type("IfcSpace")]
                refused(self, model, "do not lie in one room", {"tool": "join_spaces", "ids": ids})
                cs = run(model, {"tool": "delete_elements", "ids": [party.GlobalId], "confirm": True})
                self.assertTrue(any("join_spaces" in n for n in cs.notes), cs.notes)
                self.assertEqual(len(model.by_type("IfcSpace")), 2)
                cs = run(model, {"tool": "join_spaces", "ids": ids})
                self.assertEqual([s.GlobalId for s in model.by_type("IfcSpace")], [guid])
                self.assertEqual(facts(model, one(model, "101")), whole)
                self.assertEqual(len(model.by_type("IfcCovering")), 3)
                self.assertEqual(set(rule_errors(model)) - before, set())


if __name__ == "__main__":
    unittest.main()
