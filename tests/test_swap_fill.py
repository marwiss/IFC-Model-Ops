# SPDX-License-Identifier: AGPL-3.0-or-later
"""swap_fill: a door made a window and back in its opening, or given another type, 1.67.0, catalogue 1.58.0."""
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
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_parts import BOX, near, spans  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402

DOOR = {"tool": "define_type", "kind": "door", "name": "D1", "operation": "SINGLE_SWING_LEFT", "width": 1, "height": 2.1}
WIDE = dict(DOOR, name="D2", width=0.8)
WINDOW = {"tool": "define_type", "kind": "window", "name": "W1", "partitioning": "SINGLE_PANEL", "width": 1.4, "height": 1.2}


class SwapFillTest(unittest.TestCase):
    def kept(self, model, guid, opening, cls):
        e = model.by_guid(guid)
        self.assertEqual((e.is_a(), e.FillsVoids[0].RelatingOpeningElement.GlobalId), (cls, opening))
        self.assertEqual(rule_errors(model), [])
        wall = e.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement
        self.assertAlmostEqual(measure(wall)[0], quantity(wall, "NetVolume"), 4)
        return e

    def test_plain(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, *BOX, {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                         {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.7})
                door = cs.refs["new-5"]
                guid, step, opening, roots = door.GlobalId, door.id(), door.FillsVoids[0].RelatingOpeningElement.GlobalId, len(model.by_type("IfcRoot"))
                run(model, {"tool": "set_properties", "ids": [guid], "pset": "Pset_DoorCommon", "properties": {"FireRating": "EI30"}})
                cs = run(model, {"tool": "swap_fill", "id": guid, "sill": 0.9})
                window = self.kept(model, guid, opening, "IfcWindow")
                self.assertEqual((window.id(), window.Name, window.OverallHeight * cs.scale), (step, "D", 1.2))
                near(self, (spans(window)[0], spans(window)[2]), ((2, 3), (0.9, 2.1)))
                self.assertEqual((el.get_pset(window, "Pset_DoorCommon"), el.get_pset(window, "Pset_WindowCommon", "FireRating"), el.get_pset(window, "Pset_WindowCommon", "IsExternal")), (None, "EI30", True))
                self.assertEqual((el.get_container(window).Name, len(window.ProvidesBoundaries)), ("Plan 1", 1))
                if schema != "IFC2X3":
                    self.assertEqual(window.PredefinedType, "WINDOW")
                # Back by its opening: down to the floor, the top where it was.
                run(model, {"tool": "swap_fill", "id": opening, "name": "D again"})
                door = self.kept(model, guid, opening, "IfcDoor")
                near(self, (spans(door)[0], spans(door)[2]), ((2, 3), (0, 2.1)))
                self.assertEqual((door.Name, el.get_pset(door, "Pset_DoorCommon", "FireRating")), ("D again", "EI30"))
                self.assertLessEqual(len(model.by_type("IfcRoot")), roots + 2)

    def test_types(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, *BOX, DOOR, WINDOW, WIDE, {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "type": "new-5", "side": "right"},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "type": "new-5"}, {"tool": "create_plan_symbols"})
                door, other, d1, w1, d2 = (cs.refs["new-%d" % n].GlobalId for n in (8, 9, 5, 6, 7))
                opening = model.by_guid(door).FillsVoids[0].RelatingOpeningElement.GlobalId
                before = spans(model.by_guid(door))
                run(model, {"tool": "swap_fill", "id": door, "type": w1, "width": 1.4, "height": 1.2})
                window = self.kept(model, door, opening, "IfcWindow")
                self.assertEqual(el.get_type(window).GlobalId, w1)
                near(self, (spans(window)[0], spans(window)[2]), ((1.8, 3.2), (0.9, 2.1)))
                self.assertGreaterEqual(sum(abs(p[1] + 0.1) < 1e-4 for p in measure(window)[1]), 4, "flush with the right face as the door was")
                self.assertEqual([o.GlobalId for o in el.get_types(model.by_guid(d1))], [other], "the other door keeps its type")
                run(model, {"tool": "swap_fill", "id": door, "type": d1})
                near(self, spans(self.kept(model, door, opening, "IfcDoor")), before)
                cs = run(model, {"tool": "swap_fill", "id": door, "type": d2, "width": 0.8, "height": 2.1, "side": "left"})  # another type of its own kind
                again = self.kept(model, door, opening, "IfcDoor")
                self.assertEqual(el.get_type(again).Name, "D2")
                near(self, spans(again)[:1], ((2.1, 2.9),))
                self.assertGreaterEqual(sum(abs(p[1] - 0.1) < 1e-4 for p in measure(again)[1]), 4)

    def test_refused(self):
        model = house("IFC4")
        cs = run(model, *BOX, DOOR, {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "type": "new-5"},
                 {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "width": 1, "height": 1, "sill": 1, "fill": None})
        door, empty, text = cs.refs["new-6"].GlobalId, cs.refs["new-7"].GlobalId, model.to_string()
        for op, why in (({"fill": "door"}, "is a door already"), ({"type": cs.refs["new-5"].GlobalId}, "of that type already"), ({"id": empty}, "holds nothing"), ({"id": cs.refs["new-1"].GlobalId}, "fills no opening"),
                        ({"width": 9}, "reach beyond"), ({"sill": 2.5}, "give height too"), ({"fill": "gate"}, "door, window or null"), ({"side": "up"}, "left or right"), ({"fill": "window", "type": cs.refs["new-5"].GlobalId}, "is a door type")):
            with self.assertRaisesRegex(core.DataspatiumError, why, msg=op):
                run(model, dict({"tool": "swap_fill", "id": door}, **op))
        self.assertEqual(sorted(model.to_string().splitlines()), sorted(text.splitlines()), "a refused step leaves the model as it was")


if __name__ == "__main__":
    unittest.main()
