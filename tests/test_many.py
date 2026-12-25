# SPDX-License-Identifier: AGPL-3.0-or-later
"""Many elements in one step (create_elements) and rooms drawn by an outline (create_spaces), 1.59.0, catalogue 1.50.0."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import base_model, rule_errors  # noqa: E402
from test_geometry import SCHEMAS, STOREY, made, quantities, wall  # noqa: E402


def many(operation, items, common=None):
    return {"tool": "create_elements", "operation": operation, "common": common, "items": items}


class CreateElementsTest(unittest.TestCase):
    def test_the_same_as_a_step_each(self):
        """Walls, openings, columns and slabs of one step each are those of as many single steps, with the refs in the items' order."""
        walls = [{"start": [0, 0], "end": [6, 0], "name": "A"}, {"start": [6, 0], "end": [6, 4], "name": "B", "thickness": 0.1}, {"start": [6, 4], "end": [0, 4], "name": "C"}]
        common = {"storey": "Plan 1", "thickness": 0.2, "height": 3}
        doors = [{"wall_id": "new-1", "offset": 1}, {"wall_id": "new-3", "offset": 2, "width": 1.2}]
        door = {"width": 0.9, "height": 2.1, "sill": 0, "fill": "door"}
        columns = [{"at": [x, 2], "name": "C%d" % x} for x in (1, 3, 5)]
        column = {"storey": "Plan 1", "ifc_class": "IfcColumn", "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}
        slabs = [{"outline": [[0, 0], [3, 0], [3, 4], [0, 4]]}, {"outline": [[3, 0], [6, 0], [6, 4], [3, 4]]}]
        for schema in SCHEMAS:
            with self.subTest(schema):
                one, cs = made([many("create_wall", walls, common), many("create_opening", doors, door), many("create_element", columns, column), many("create_slab", slabs, {"storey": "Plan 1", "thickness": 0.2})], schema)
                each, _ = made([{"tool": t, **c, **i} for t, items, c in (("create_wall", walls, common), ("create_opening", doors, door), ("create_element", columns, column), ("create_slab", slabs, {"storey": "Plan 1", "thickness": 0.2})) for i in items], schema)
                self.assertEqual(core.facts(one), core.facts(each))
                self.assertEqual([cs.refs["new-%d" % n].Name for n in (1, 2, 3)], ["A", "B", "C"])
                self.assertEqual([cs.refs["new-%d" % n].Name for n in (6, 7, 8)], ["C1", "C3", "C5"])
                self.assertEqual(rule_errors(one), [])

    def test_an_item_names_an_earlier_one(self):
        model, cs = made([many("create_element", [{"ifc_class": "IfcRailing", "at": [0, 0], "name": "Whole"}, {"ifc_class": "IfcMember", "part_of": "new-1", "storey": None, "at": [0, 0], "name": "Part"}],
                               {"storey": "Plan 1", "shape": {"profile": "circle", "radius": 0.02, "depth": 1}})])
        self.assertEqual(cs.refs["new-2"].Decomposes[0].RelatingObject, cs.refs["new-1"])

    def test_surveyed_points_with_a_name_each(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([many("create_annotation", [{"name": "P1", "points": [[1, 2, 0.1]]}, {"name": "P2", "points": [[3, 2, 0.2]]}], {"kind": "survey"})], schema)
                cs.finish()
                self.assertEqual([cs.refs["new-%d" % n].Name for n in (1, 2)], ["P1", "P2"])
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        w = {"storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}
        for step, text in ((many("create_wall", [w, {**w, "end": [0, 0]}]), "step 2 (create_elements): items[1]: start and end must be"),
                           (many("create_wall", [w, {**w, "colour": "red"}]), "items[1]: create_wall takes no field colour"),
                           (many("create_wall", [w] * 501), "at most 500 items"), (many("delete_elements", [{"ids": [1]}]), "operation is one of"),
                           (many("create_wall", []), "at least one"), (many("create_wall", [{**w, "tool": "create_slab"}]), "without tool")):
            with self.subTest(text), self.assertRaises(core.ModelOpsError) as caught:
                made([step])
            self.assertIn(text, str(caught.exception))

    def test_a_client_checks_the_items(self):
        w = {"start": [0, 0], "end": [4, 0]}
        self.assertEqual(cli.check_steps([many("create_wall", [w], {"height": 3})]), [])
        self.assertEqual([(e["code"], e["field"]) for e in cli.check_steps([many("create_wall", [w, {**w, "end": [1]}], {"height": 3})])], [("validation_error", "steps[0].items[1].end")])


class DrawnRoomTest(unittest.TestCase):
    ROOM = {"at": None, "index": None, "name": "Open", "long_name": None, "number": "101", "outline": [[0.1, 0.1], [3.9, 0.1], [3.9, 2.9], [0.1, 2.9]]}

    def spaces(self, rooms, before=(), schema="IFC4X3_ADD2"):
        return made(list(before) + [{"tool": "create_spaces", "storey": "Plan 1", "rooms": rooms, "height": 2.5, "default_name": None}], schema)

    def test_without_walls_and_with_an_open_side(self):
        for schema in SCHEMAS:
            for before in ((), (wall([0, 0], [4, 0], name="S"), wall([4, 0], [4, 3], name="E"))):
                with self.subTest((schema, len(before))):
                    model, cs = self.spaces([self.ROOM], before, schema)
                    space, = model.by_type("IfcSpace")
                    self.assertEqual((space.Name, space.LongName), ("101", "Open"))
                    self.assertAlmostEqual(quantities(space)["GrossFloorArea"], 3.8 * 2.8, 6)
                    self.assertEqual(sorted(b.RelatedBuildingElement.Name for b in space.BoundedBy), ["E", "S"] if before else [])
                    self.assertEqual(rule_errors(model), [])

    def test_beside_a_closed_room(self):
        square = [wall([10, 0], [14, 0]), wall([14, 0], [14, 3]), wall([14, 3], [10, 3]), wall([10, 3], [10, 0])]
        model, _ = self.spaces([self.ROOM, {"at": [12, 1], "index": None, "name": "Closed", "long_name": None}], square)
        self.assertEqual(sorted(s.Name for s in model.by_type("IfcSpace")), ["101", "Closed"])

    def test_refusals(self):
        r = self.ROOM
        for rooms, text in (([dict(r, at=[1, 1])], "leave at and index null"), ([dict(r, outline=[[0, 0], [2, 2], [2, 0], [0, 2]])], "crosses"),
                            ([dict(r, outline=[[0, 0], [0.5, 0], [0, 0.5]])], "less than"), ([r, dict(r, number="102")], "rooms 1 and 2 overlap")):
            with self.subTest(text), self.assertRaises(core.ModelOpsError) as caught:
                self.spaces(rooms)
            self.assertIn(text, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            self.spaces([dict(r, number="102")], [{"tool": "create_spaces", "storey": "Plan 1", "rooms": [r], "height": 2.5, "default_name": None}])
        self.assertIn("overlaps the space '101'", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
