# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of delete_elements' contents (1.56.0, catalogue 1.47.0): what a storey, a space, a building or a whole holds is deleted
with it or put in a named or the nearest container without moving, in IFC2X3, IFC4 and IFC 4.3; without a choice a spatial element
with contents is refused, and the calls of before keep working.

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
import ifcopenshell  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def box(name, storey, at, ifc_class="IfcColumn", **fields):
    return {"tool": "create_element", "storey": storey, "ifc_class": ifc_class, "name": name, "at": at, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 1}, **fields}


STEPS = [
    {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}, {"name": "Plan 3", "elevation": 7}], "grid": None},
    {"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "S"},
    {"tool": "create_wall", "storey": "Plan 2", "start": [6, 0], "end": [6, 5], "thickness": 0.2, "height": 3, "name": "E"},
    {"tool": "create_wall", "storey": "Plan 2", "start": [6, 5], "end": [0, 5], "thickness": 0.2, "height": 3, "name": "N"},
    {"tool": "create_wall", "storey": "Plan 2", "start": [0, 5], "end": [0, 0], "thickness": 0.2, "height": 3, "name": "W"},
    {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Window"},
    {"tool": "create_spaces", "storey": "Plan 2", "rooms": [{"at": [3, 2], "name": "101", "long_name": "Room"}]},
    box("C1", "Plan 2", [2, 2]),
    box("C2", "Plan 2", [3, 2]),
    box("C3", "Plan 1", [3, 2]),
]


class ContentsTest(unittest.TestCase):
    def house(self, schema):
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in STEPS])
        # C1 stands in the room, as furniture does
        room, c1 = model.by_type("IfcSpace")[0], self.named(model, "C1")
        core.ChangeSet(model).contain(c1, room)
        return model

    def named(self, model, name):
        return next(e for e in model.by_type("IfcProduct") if e.Name == name)

    def run_step(self, model, ids, **fields):
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "delete_elements", "ids": [self.named(model, n).GlobalId for n in ids], "confirm": True, **fields}])
        self.assertEqual(rule_errors(ifcopenshell.file.from_string(model.to_string())), [])
        for e in model.by_type("IfcElement"):  # nothing hangs in the air
            if not e.is_a("IfcOpeningElement"):
                self.assertIsNotNone(el.get_container(e), e)
        for s in model.by_type("IfcSpace") + model.by_type("IfcBuildingStorey"):
            self.assertIsNotNone(el.get_aggregate(s), s)
        used = {p.id() for x in model.by_type("IfcProduct") for p in self.chain(x.ObjectPlacement)}
        self.assertEqual([p for p in model.by_type("IfcLocalPlacement") if p.id() not in used], [], "no placement left behind")
        return cs

    @staticmethod
    def chain(p):
        while p is not None:
            yield p
            p = p.PlacementRelTo

    @staticmethod
    def places(model):
        return {e.GlobalId: core._cs_placement(e.ObjectPlacement) for e in model.by_type("IfcProduct") if e.ObjectPlacement is not None}

    def kept(self, model, before):
        for g, m in self.places(model).items():
            for u, v in zip(m, before[g]):
                for a, b in zip(u, v):
                    self.assertAlmostEqual(a, b, places=6, msg=g)

    def test_refused_without_a_choice(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.house(schema)
                text = model.to_string()
                for name, holds in (("Plan 2", "4 IfcWall, 1 IfcColumn, 1 IfcSpace, 1 IfcWindow"), ("101", "1 IfcColumn"), ("Plan 1", "1 IfcColumn"),
                                    (model.by_type("IfcBuilding")[0].Name, "3 IfcBuildingStorey")):
                    with self.assertRaisesRegex(core.ModelOpsError, "holds %s, which would be left without a container; give contents: delete" % holds):
                        core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [self.named(model, name).GlobalId], "confirm": True}])
                self.assertEqual(model.to_string(), text, "nothing changed")

    def test_calls_of_before(self):
        """An empty storey, a storey named with all it holds, a room emptied, a wall with its window: no choice is needed."""
        model = self.house("IFC4")
        self.run_step(model, ["Plan 3"])
        self.run_step(model, ["S"])
        self.assertEqual(model.by_type("IfcWindow"), ())
        self.run_step(model, ["101", "C1"])
        self.run_step(model, ["Plan 2", "E", "N", "W", "C2"])
        self.assertEqual([s.Name for s in model.by_type("IfcBuildingStorey")], ["Plan 1"])
        self.assertEqual([e.Name for e in model.by_type("IfcElement")], ["C3"])
        model = self.house("IFC4")  # the window goes with its wall, so the wall is enough
        self.run_step(model, ["Plan 2", "S", "E", "N", "W", "101", "C1", "C2"])
        self.assertEqual(model.by_type("IfcWindow"), ())

    def test_delete_a_storey_with_its_contents(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.house(schema)
                storey = self.named(model, "Plan 2").id()
                cs = self.run_step(model, ["Plan 2"], contents="delete")
                self.assertEqual([e.Name for e in model.by_type("IfcElement")], ["C3"])
                self.assertEqual((len(model.by_type("IfcSpace")), len(model.by_type("IfcBuildingStorey")), len(model.by_type("IfcRelSpaceBoundary"))), (0, 2, 0))
                gone = {r["name"]: r for r in cs.deleted}
                self.assertTrue({"Plan 2", "S", "E", "N", "W", "Window", "101", "C1", "C2"} <= set(gone))
                self.assertEqual(len(cs.deleted), len({r["id"] for r in cs.deleted}), "each once")
                self.assertEqual((gone["S"]["with"], "with" in gone["Plan 2"]), (storey, False))
                self.assertTrue(any("'Plan 2' was deleted with its contents: 4 IfcWall" in n for n in cs.notes), cs.notes)

    def test_delete_a_building(self):
        model = self.house("IFC4X3_ADD2")
        self.run_step(model, [model.by_type("IfcBuilding")[0].Name], contents="delete")
        self.assertEqual([e.is_a() for e in model.by_type("IfcProduct")], ["IfcSite"])

    def test_move_to_the_nearest(self):
        """A room's contents go to its storey, and a storey's to the storey nearest in height: Plan 1 (3 m), not Plan 3 (4 m)."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.house(schema)
                before = self.places(model)
                self.run_step(model, ["101"], contents="move")
                self.assertEqual(el.get_container(self.named(model, "C1")).Name, "Plan 2")
                self.kept(model, before)
                model = self.house(schema)
                before = self.places(model)
                cs = self.run_step(model, ["Plan 2"], contents="move")
                self.kept(model, before)
                one = self.named(model, "Plan 1")
                self.assertEqual(len(one.ContainsElements), 1, "one relationship")
                self.assertEqual(sorted(e.Name for e in one.ContainsElements[0].RelatedElements), ["C2", "C3", "E", "N", "S", "W", "Window"])
                self.assertEqual(el.get_aggregate(self.named(model, "101")), one)
                self.assertEqual(el.get_container(self.named(model, "C1")).Name, "101", "what the room holds stays in it")
                self.assertEqual(self.named(model, "S").ObjectPlacement.PlacementRelTo, one.ObjectPlacement)
                self.assertEqual([r["name"] for r in cs.deleted], ["Plan 2"])
                self.assertIn("S", [r["name"] for r in cs.changed.values()])

    def test_move_to_a_named_container(self):
        model = self.house("IFC4")
        before = self.places(model)
        self.run_step(model, ["Plan 2"], contents="move", container="Plan 3")
        self.kept(model, before)
        self.assertEqual(el.get_container(self.named(model, "S")).Name, "Plan 3")
        self.run_step(model, ["Plan 1", "Plan 3"], contents="delete")
        self.assertEqual(len(model.by_type("IfcElement")), 0)

    def test_a_room_and_its_storey(self):
        """Both deleted, the contents of both to the storey left nearest."""
        model = self.house("IFC2X3")
        before = self.places(model)
        self.run_step(model, ["101", "Plan 2"], contents="move")
        self.kept(model, before)
        self.assertEqual(el.get_container(self.named(model, "C1")).Name, "Plan 1")
        self.assertEqual(model.by_type("IfcSpace"), ())

    def test_storeys_to_another_building(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.house(schema)
                house = model.by_type("IfcBuilding")[0]
                core.ChangeSet(model).apply([{"tool": "create_building", "name": "Annex", "at": [20, 0], "elevation": 1}])
                before = self.places(model)
                with self.assertRaisesRegex(core.ModelOpsError, "IFC does not put IfcBuildingStorey under IfcSite"):
                    core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [house.GlobalId], "confirm": True, "contents": "move"}])
                self.run_step(model, [house.Name], contents="move", container="Annex")
                self.kept(model, before)
                self.assertEqual([el.get_aggregate(s).Name for s in model.by_type("IfcBuildingStorey")], ["Annex"] * 3)
                if schema != "IFC4X3_ADD2":
                    self.assertAlmostEqual(self.named(model, "Plan 2").Elevation, 2.0, msg="above the annex's origin")

    def test_refused_targets(self):
        model = self.house("IFC4")
        core.ChangeSet(model).apply([{"tool": "create_building", "name": "Annex", "at": [20, 0]},
                                     {"tool": "create_storeys_and_grid", "building": "Annex", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}])
        text = model.to_string()
        house = model.by_type("IfcBuilding")[0].Name
        for ids, fields, message in (
                (["Plan 2"], {"contents": "keep"}, "contents is delete"),
                (["Plan 2"], {"container": "Plan 3"}, "container goes with contents: move"),
                (["Plan 2"], {"contents": "delete", "container": "Plan 3"}, "container goes with contents: move"),
                (["Plan 2"], {"contents": "move", "container": "Plan 2"}, "is deleted in the same step"),
                (["Plan 2"], {"contents": "move", "container": "101"}, "or lies in what is"),
                (["Plan 2"], {"contents": "move", "container": "project"}, "IFC contains no elements in IfcProject"),
                (["Plan 2"], {"contents": "move", "container": house}, "IFC does not put IfcSpace under IfcBuilding"),
                ([house], {"contents": "move", "container": "Annex"}, "has a storey named 'Plan 1' already"),
                (["Plan 2"], {"contents": "move", "container": "Plan 9"}, "no spatial element named 'Plan 9'")):
            with self.subTest(message=message):
                with self.assertRaisesRegex(core.ModelOpsError, message):
                    core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [self.named(model, n).GlobalId for n in ids], "confirm": True, **fields}])
                self.assertEqual(model.to_string(), text, "nothing changed")
        with self.assertRaisesRegex(core.ModelOpsError, "is the project"):
            core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [model.by_type("IfcProject")[0].GlobalId], "confirm": True, "contents": "delete"}])

    def test_the_parts_of_a_whole(self):
        """An assembly's parts go with it as before, or are put in its storey, or in the whole it is a part of."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                for contents in (None, "delete", "move"):
                    model = self.house(schema)
                    core.ChangeSet(model).apply([{"tool": "create_assembly", "ids": [self.named(model, "C2").GlobalId, self.named(model, "N").GlobalId], "name": "Frame"}])
                    before = self.places(model)
                    self.run_step(model, ["Frame"], **({"contents": contents} if contents else {}))
                    left = [e.Name for e in model.by_type("IfcElement")]
                    self.assertEqual("C2" in left and "N" in left, contents == "move")
                    if contents == "move":
                        self.kept(model, before)
                        self.assertEqual(el.get_container(self.named(model, "C2"), should_get_direct=True).Name, "Plan 2")
                model = self.house(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_assembly", "ids": [self.named(model, "C2").GlobalId], "name": "Inner"}, {"tool": "create_assembly", "ids": ["new-1"], "name": "Outer"}])
                before = self.places(model)
                self.run_step(model, ["Inner"], contents="move")
                self.kept(model, before)
                self.assertEqual(el.get_aggregate(self.named(model, "C2")).Name, "Outer")

    def test_nested_components(self):
        """A component nested in an element (IfcRelNests) goes with it, where it was left without a container, or is put in the storey."""
        import ifcopenshell.guid
        for contents in (None, "move"):
            model = self.house("IFC4")
            core.ChangeSet(model).apply([box("Bolt", "Plan 2", [2, 2], "IfcMechanicalFastener")])
            bolt, column = self.named(model, "Bolt"), self.named(model, "C2")
            for r in bolt.ContainedInStructure:
                r.RelatedElements = [x for x in r.RelatedElements if x != bolt]
            model.create_entity("IfcRelNests", GlobalId=ifcopenshell.guid.new(), RelatingObject=column, RelatedObjects=[bolt])
            self.run_step(model, ["C2"], **({"contents": contents} if contents else {}))
            self.assertEqual("Bolt" in [e.Name for e in model.by_type("IfcElement")], contents == "move")

    def test_a_drawing_goes_with_its_storey(self):
        model = self.house("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_drawing", "name": "A-40.1", "target_view": "PLAN_VIEW", "storey": "Plan 2", "target_scale": 50, "members": [self.named(model, "S").GlobalId],
                   "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [1, 0, 0]}, "volume": {"width": 20, "height": 15, "near": 0, "far": 1.5},
                   "labels": [{"element": self.named(model, "S").GlobalId, "text": "S", "position": [3, -0.5, 1.2], "extent": [1.2, 0.3]}], "sheet": {"identification": "S-1", "name": "Plans"}}])
        drawing = next(a for a in model.by_type("IfcAnnotation") if a.ObjectType == "DRAWING")
        self.assertEqual(el.get_container(drawing).Name, "Plan 2")
        self.run_step(model, ["Plan 2"], contents="delete")
        self.assertEqual((len(model.by_type("IfcAnnotation")), len(model.by_type("IfcGroup")), len(model.by_type("IfcRelAssociatesDocument"))), (0, 0, 0))

    def test_relationships_left_empty_go(self):
        """A storey's classification and what it references leave no relationship without what IFC requires in it."""
        import ifcopenshell.guid
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.house(schema)
                three, column = self.named(model, "Plan 3"), self.named(model, "C2")
                core.ChangeSet(model).apply([{"tool": "set_classification", "ids": [three.GlobalId], "system": "CoClass", "code": "A", "name": "Storey"}])
                model.create_entity("IfcRelReferencedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=three.OwnerHistory, RelatedElements=[column], RelatingStructure=three)
                self.run_step(model, ["Plan 3"])
                self.assertEqual(len(model.by_type("IfcRelReferencedInSpatialStructure")), 0)
                self.assertEqual([r for r in model.by_type("IfcRelAssociatesClassification") if not r.RelatedObjects], [])


if __name__ == "__main__":
    unittest.main()
