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
from test_parts import BOX, near, spans, wall  # noqa: E402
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

class OperationTest(unittest.TestCase):
    """operation: how a door without a type opens (G447, 1.103.0)."""

    def leaf(self, model, e):
        """The plan symbol's points of e in the wall's plan (it lies along x), rounded."""
        import ifcopenshell.util.placement as up
        m = (getattr(up, "get_local_placement", None) or up.get_placement)(e.ObjectPlacement)
        reps = [r for r in e.Representation.Representations if r.RepresentationIdentifier == "Annotation"]
        return [tuple(round(float(v), 3) for v in (m @ [*p[:2], 0, 1])[:2]) for r in reps for i in r.Items for c in i.Elements for p in core._cs_curve_points(c)]

    def test_a_door_says_how_it_opens(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for side, up in ((None, 1), ("left", 1), ("right", -1)):
                with self.subTest(schema, side=side):
                    model = house(schema)
                    cs = run(model, wall((0, 0), (6, 0), name="W"),
                             {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D", "side": side, "operation": "single_swing_left"},
                             {"tool": "create_plan_symbols", "ids": ["new-2"]})
                    door = cs.refs["new-2"]
                    self.assertEqual((door.OperationType, door.PredefinedType), ("SINGLE_SWING_LEFT", "DOOR"))
                    pts = self.leaf(model, door)
                    self.assertGreater(max(p[1] * up for p in pts), 0.8, "it opens toward the side")
                    hinge = 2 if up > 0 else 3
                    tip = max(pts, key=lambda p: p[1] * up)
                    self.assertLess(abs(tip[0] - hinge), 0.2, "its hinges are to the left, looking the way it opens")
                    guid = door.GlobalId
                    cs = run(model, {"tool": "swap_fill", "id": guid, "operation": "SINGLE_SWING_RIGHT"})
                    door = model.by_guid(guid)
                    self.assertEqual((door.OperationType, door.Name), ("SINGLE_SWING_RIGHT", "D"))
                    tip = max(self.leaf(model, door), key=lambda p: p[1] * up)
                    self.assertLess(abs(tip[0] - (5 - hinge)), 0.2, "the symbol follows")
                    run(model, {"tool": "swap_fill", "id": guid, "fill": "window", "sill": 0.9})
                    run(model, {"tool": "swap_fill", "id": guid, "operation": "SLIDING_TO_LEFT"})
                    door = model.by_guid(guid)
                    self.assertEqual((door.is_a(), door.OperationType), ("IfcDoor", "SLIDING_TO_LEFT"))
                    self.assertEqual(rule_errors(model), [])

    def test_with_a_type(self):
        """A type that says how its doors open goes before them; one that does not leaves it to the door."""
        model = house("IFC4X3_ADD2")
        door = {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": None, "height": None, "sill": 0, "fill": "door", "name": "D", "type": "new-2"}
        cs = run(model, wall((0, 0), (6, 0)), {"tool": "define_type", "kind": "door", "name": "T", "width": 0.9, "height": 2.1, "operation": "SINGLE_SWING_LEFT"}, dict(door, operation="SINGLE_SWING_LEFT"))
        self.assertIsNone(cs.refs["new-3"].OperationType)
        with self.assertRaisesRegex(core.ModelOpsError, "opens as SINGLE_SWING_LEFT, which goes for its doors"):
            run(model, {"tool": "swap_fill", "id": cs.refs["new-3"].GlobalId, "operation": "SINGLE_SWING_RIGHT"})
        cs.refs["new-2"].OperationType = "NOTDEFINED"
        run(model, {"tool": "swap_fill", "id": cs.refs["new-3"].GlobalId, "operation": "SINGLE_SWING_RIGHT"})
        self.assertEqual(cs.refs["new-3"].OperationType, "SINGLE_SWING_RIGHT")

    def test_refused(self):
        for schema, more, words in (("IFC4", {"fill": "window"}, "this holds a window"), ("IFC4", {"fill": None}, "neither door nor window"), ("IFC4", {"operation": "UP"}, "it takes SINGLE_SWING_LEFT"),
                                    ("IFC4", {"operation": "USERDEFINED"}, "it takes"), ("IFC4", {"side": "up"}, "side must be"), ("IFC2X3", {}, "make a door type with define_type")):
            with self.subTest(schema, **more):
                model = house(schema)
                w = run(model, wall((0, 0), (6, 0))).refs["new-1"].GlobalId
                before = model.to_string()
                with self.assertRaisesRegex(core.ModelOpsError, words):
                    run(model, {"tool": "create_opening", "wall_id": w, "offset": 2, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": None, "operation": "SINGLE_SWING_LEFT", **more})
                self.assertEqual(model.to_string(), before)
        model = house("IFC4")
        door = {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": None, "operation": "SINGLE_SWING_LEFT"}
        guid = run(model, wall((0, 0), (6, 0)), door).refs["new-2"].GlobalId
        for more, words in (({"operation": "SINGLE_SWING_LEFT"}, "already"), ({"operation": "SINGLE_SWING_RIGHT", "width": 1.2}, "operation alone"), ({"operation": "SINGLE_SWING_LEFT", "fill": "window"}, "holds a window")):
            with self.subTest(**more), self.assertRaisesRegex(core.ModelOpsError, words):
                run(model, dict({"tool": "swap_fill", "id": guid}, **more))


if __name__ == "__main__":
    unittest.main()
