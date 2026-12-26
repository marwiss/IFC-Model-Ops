# SPDX-License-Identifier: AGPL-3.0-or-later
"""Openings moved to another wall, doors flipped, coverings fitted to their rooms, material constituents and shape aspects, 1.60.0,
catalogue 1.51.0."""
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
import ifcopenshell.util.placement as place  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, edit, house, quantity, run  # noqa: E402


def wall(start, end, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": start, "end": end, "thickness": 0.2, "height": 2.7}, **more)


BOX = [wall([0, 0], [6, 0]), wall([6, 0], [6, 4]), wall([6, 4], [0, 4]), wall([0, 4], [0, 0])]


def spans(e):
    pts = measure(e)[1]
    return tuple((min(p[k] for p in pts), max(p[k] for p in pts)) for k in range(3))


def near(test, got, want, places=3):
    for a, b in zip(got, want):
        for x, y in zip(a, b):
            test.assertAlmostEqual(x, y, places, "%s is not %s" % (got, want))


class MoveOpeningTest(unittest.TestCase):
    def test_to_another_wall(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, *BOX, wall([3, 0], [3, 4], thickness=0.1, name="Inner"),
                         {"tool": "define_type", "kind": "door", "name": "D1", "operation": "SINGLE_SWING_LEFT", "width": 0.9, "height": 2.1},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-6"},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"},
                         {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.7})
                door, window, outer, inner = (cs.refs["new-%d" % n] for n in (7, 8, 1, 5))
                opening, guids = door.FillsVoids[0].RelatingOpeningElement, (door.GlobalId, door.FillsVoids[0].RelatingOpeningElement.GlobalId)
                self.assertEqual(el.get_pset(door, "Pset_DoorCommon", "IsExternal"), True)
                n, volume = len(model.by_type("IfcRoot")), quantity(outer, "NetVolume")
                cs = run(model, {"tool": "move_opening", "id": door.GlobalId, "wall_id": inner.GlobalId, "offset": 1.5, "sill": None})
                self.assertEqual((door.GlobalId, opening.GlobalId, el.get_type(door).Name, door.FillsVoids[0].RelatingOpeningElement), guids + ("D1", opening))
                self.assertEqual(opening.VoidsElements[0].RelatingBuildingElement, inner)
                self.assertEqual(el.get_pset(door, "Pset_DoorCommon", "IsExternal"), False)
                self.assertAlmostEqual(quantity(outer, "NetVolume") - volume, 0.9 * 2.1 * 0.2, 6)
                self.assertAlmostEqual(measure(inner)[0], quantity(inner, "NetVolume"), 4)
                x, y, z = spans(door)
                near(self, (y, z), ((1.5, 2.4), (0, 2.1)))
                self.assertTrue(sum(abs(p[0] - 2.95) < 1e-4 for p in measure(door)[1]) >= 4 and x[1] <= 3.05, "flush with the wall's left face, as before")
                self.assertEqual({b.RelatingSpace.Name for b in door.ProvidesBoundaries}, {s.Name for s in model.by_type("IfcSpace")}, "it bounds the rooms on both sides")
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "move_opening", "id": door.GlobalId, "wall_id": inner.GlobalId, "offset": 2})
                near(self, spans(door)[1:], ((2, 2.9), (0, 2.1)))
                # Back again, and the window with an opening named instead.
                run(model, {"tool": "move_opening", "id": door.GlobalId, "wall_id": outer.GlobalId, "offset": 1},
                    {"tool": "move_opening", "id": window.FillsVoids[0].RelatingOpeningElement.GlobalId, "wall_id": cs.m.by_type("IfcWall")[1].GlobalId, "offset": 1, "sill": 1})
                self.assertAlmostEqual(quantity(outer, "NetVolume"), volume + 1.2 * 1.2 * 0.2, 6)
                near(self, (spans(window)[1], spans(window)[2]), ((1, 2.2), (1, 2.2)))
                self.assertAlmostEqual(sum(spans(window)[0]) / 2, 6, 3, msg="in the middle of the wall, as before")
                self.assertEqual((len(model.by_type("IfcRoot")), len(window.ProvidesBoundaries), len(door.ProvidesBoundaries)), (n, 1, 1), "nothing left behind")
                for bad, why in (({"offset": 5.5}, "does not fit"), ({"offset": None, "sill": 2}, "does not fit"), ({"wall_id": door.GlobalId}, "must name a wall")):
                    with self.assertRaisesRegex(core.DataspatiumError, why):
                        run(model, dict({"tool": "move_opening", "id": door.GlobalId, "wall_id": inner.GlobalId}, **bad))

    def test_storey_and_millimetres(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "set_units", "length": "mm"}, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 2", "elevation": 3}], "grid": None},
                         wall([0, 0], [6, 0]), wall([6, 4], [0, 4], storey="Plan 2", thickness=0.4),
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"},
                         {"tool": "move_opening", "id": "new-3", "wall_id": "new-2"})
                window = cs.refs["new-3"]
                self.assertEqual(el.get_container(window).Name, "Plan 2")
                near(self, spans(window)[::2], ((3.8, 5), (3.9, 5.1)))
                self.assertAlmostEqual(measure(cs.refs["new-2"])[0], 6 * 0.4 * 2.7 - 1.2 * 1.2 * 0.4, 5)
                self.assertEqual(rule_errors(model), [])

    def test_leaning_curved_and_recess(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, wall([0, 0], [6, 0]), wall([0, 5], [6, 5], thickness=0.3, slant=15), wall([0, 9], [6, 9], through=[3, 10.5]),
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 1.2, "sill": 0.8, "fill": "window"},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 0.5, "height": 0.5, "sill": 1, "depth": 0.08, "side": "right"})
                window, recess = cs.refs["new-4"], cs.refs["new-5"]
                walls = [cs.refs["new-%d" % n] for n in (1, 2, 3)]
                for w in (walls[1], walls[2], walls[0]):
                    run(model, {"tool": "move_opening", "id": window.GlobalId, "wall_id": w.GlobalId, "offset": 2})
                    got = core._ChangeSet(model).opening_frame(window)
                    self.assertEqual([round(got[k], 4) for k in ("offset", "width", "sill", "height")], [2, 1, 0.8, 1.2])
                    self.assertAlmostEqual(measure(w)[0], quantity(w, "NetVolume"), 3)
                self.assertEqual(rule_errors(model), [])
                with self.assertRaisesRegex(core.DataspatiumError, "recess"):
                    run(model, {"tool": "move_opening", "id": recess.GlobalId, "wall_id": walls[1].GlobalId})
                cs = run(model, wall([0, 14], [6, 14], thickness=0.3), wall([0, 16], [6, 16], thickness=0.05),
                         {"tool": "move_opening", "id": recess.GlobalId, "wall_id": "new-1"})
                w = cs.refs["new-1"]
                self.assertAlmostEqual(measure(w)[0], 6 * 0.3 * 2.7 - 0.5 * 0.5 * 0.08, 4)
                self.assertIn((3.0, 13.93, 1.0), measure(w)[1], "as deep from the right face as before")
                with self.assertRaisesRegex(core.DataspatiumError, "does not stop inside"):
                    run(model, {"tool": "move_opening", "id": recess.GlobalId, "wall_id": cs.refs["new-2"].GlobalId})


class FlipTest(unittest.TestCase):
    def model(self, schema, kind="door", **more):
        model = house(schema)
        cs = run(model, wall([0, 0], [6, 0], thickness=0.3), dict({"tool": "define_type", "kind": kind, "name": "D1", "width": 0.9, "height": 2.1}, **more),
                 {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-2"}, {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "type": "new-2"})
        return model, model.by_id(cs.refs["new-3"].id())

    @staticmethod
    def corners(e, x=1.0, y=1.0):
        """Its corners about the middle of its opening, mirrored along (x) and across the wall (y)."""
        return {(round((p[0] - 1.45) * x, 3) + 0.0, round(p[1] * y, 3) + 0.0, round(p[2], 3)) for p in measure(e, 6)[1]}

    def test_typed_door(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, door = self.model(schema, operation="SINGLE_SWING_LEFT")
                other = [d for d in model.by_type("IfcDoor") if d != door][0]
                guid, was, theirs = door.GlobalId, self.corners(door), measure(other)
                at = (getattr(place, "get_local_placement", None) or place.get_placement)(door.ObjectPlacement)
                for flip, x, y, hand in (("side", 1, -1, "RIGHT"), ("side", 1, 1, "LEFT"), ("hand", -1, 1, "RIGHT"), ("both", 1, -1, "RIGHT"), ("side", 1, 1, "LEFT")):
                    run(model, {"tool": "flip_fill", "ids": [guid], "flip": flip})
                    self.assertEqual(el.get_type(door).OperationType, "SINGLE_SWING_" + hand, flip)
                    self.assertEqual(self.corners(door), {(round(a * x, 3) + 0.0, round(b * y, 3) + 0.0, c) for a, b, c in was}, flip)
                self.assertTrue((abs((getattr(place, "get_local_placement", None) or place.get_placement)(door.ObjectPlacement) - at) < 1e-6).all(), "it stands as it did")
                self.assertEqual((door.GlobalId, len(model.by_type(el.get_type(door).is_a())), measure(other)), (guid, 2, theirs), "one type of the other hand, and the other door as it was")
                self.assertEqual(rule_errors(model), [])

    def test_window_plain_door_and_refusals(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, window = self.model(schema, "window", partitioning="SINGLE_PANEL")
                was, items = self.corners(window), len(model.by_type("IfcMappedItem"))
                run(model, {"tool": "flip_fill", "ids": [window.FillsVoids[0].RelatingOpeningElement.GlobalId], "flip": "side"})
                self.assertEqual(self.corners(window), {(a, round(-b, 3) + 0.0, c) for a, b, c in was})
                self.assertEqual((len(model.by_type("IfcMappedItem")), len(model.by_type(el.get_type(window).is_a()))), (items, 1), "its own mirror image: the type's shape stays")
                cs = run(model, wall([0, 5], [6, 5]), {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "fill": "door"})
                door = cs.refs["new-2"]
                if schema != "IFC2X3":
                    door.OperationType = "SINGLE_SWING_LEFT"
                before = measure(door)
                run(model, {"tool": "flip_fill", "ids": [door.GlobalId], "flip": "hand"})
                self.assertEqual(measure(door), before)
                if schema != "IFC2X3":
                    self.assertEqual(door.OperationType, "SINGLE_SWING_RIGHT")
                self.assertEqual(rule_errors(model), [])
                for ids, flip, why in (([cs.refs["new-1"].GlobalId], "side", "not a door"), ([door.GlobalId], "up", "flip must be")):
                    with self.assertRaisesRegex(core.DataspatiumError, why):
                        run(model, {"tool": "flip_fill", "ids": ids, "flip": flip})


class CoveringTest(unittest.TestCase):
    def rooms(self, schema):
        model = house(schema)
        cs = run(model, *BOX, {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.7},
                 {"tool": "define_type", "kind": "covering", "name": "Oak 22", "predefined_type": "FLOORING", "layers": [{"material": "Oak", "thickness": 0.022}]})
        space, kind = model.by_type("IfcSpace")[0], model.by_type("IfcCoveringType")[0]
        run(model, {"tool": "create_coverings", "ids": [space.GlobalId], "type": kind.GlobalId},
            {"tool": "create_coverings", "ids": [space.GlobalId], "predefined_type": "CEILING", "thickness": 0.013, "height": 2.4})
        floor, ceiling = sorted(model.by_type("IfcCovering"), key=lambda c: spans(c)[2])
        return model, cs.refs["new-2"], space, floor, ceiling

    def test_follows_the_room(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, wall_2, space, floor, ceiling = self.rooms(schema)
                near(self, spans(floor), ((0.1, 5.9), (0.1, 3.9), (0, 0.022)))
                guids, n = (floor.GlobalId, ceiling.GlobalId), len(list(model))
                # The wall moves and the coverings follow in the same change set, after the room.
                cs = run(model, {"tool": "edit_element", "id": wall_2.GlobalId, "start": [8, 0], "end": [8, 4]},
                         {"tool": "edit_element", "id": model.by_type("IfcWall")[0].GlobalId, "end": [8, 0]}, {"tool": "edit_element", "id": model.by_type("IfcWall")[2].GlobalId, "start": [8, 4]},
                         {"tool": "update_coverings", "ids": [space.GlobalId]})
                near(self, spans(floor), ((0.1, 7.9), (0.1, 3.9), (0, 0.022)))
                near(self, spans(ceiling), ((0.1, 7.9), (0.1, 3.9), (2.4, 2.413)))
                self.assertEqual((floor.GlobalId, ceiling.GlobalId, len(model.by_type("IfcCovering"))), guids + (2,))
                self.assertAlmostEqual(quantity(floor, "NetArea"), 7.8 * 3.8, 5)
                self.assertTrue({floor.id(), ceiling.id()} <= set(cs.changed))
                self.assertLessEqual(len(list(model)) - n, 4, "nothing is left behind")
                self.assertEqual(rule_errors(model), [])
                cs = run(model, {"tool": "update_coverings", "ids": [floor.GlobalId, ceiling.GlobalId]})
                self.assertEqual((cs.changed, "fitted the room already" in cs.notes[0]), ({}, True))
                run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId], "height": 2.3})
                near(self, spans(ceiling)[2:], ((2.3, 2.313),))
                run(model, {"tool": "create_slab", "outline": [[0, 0], [8, 0], [8, 4], [0, 4]], "thickness": 0.2, "top": 2.2})
                cs = run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId]})
                near(self, spans(ceiling)[2:], ((1.987, 2.0),))
                self.assertIn("lowered", cs.notes[0])
                run(model, {"tool": "delete_elements", "ids": [model.by_type("IfcSlab")[0].GlobalId], "confirm": True}, {"tool": "update_coverings", "ids": [space.GlobalId], "under_slab": True})
                near(self, spans(ceiling)[2:], ((2.687, 2.7),))

    def test_refused(self):
        model, wall_2, space, floor, ceiling = self.rooms("IFC4")
        run(model, {"tool": "create_slab", "outline": [[20, 0], [22, 0], [22, 2], [20, 2]], "thickness": 0.2}, {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "INSULATION", "thickness": 0.1})
        run(model, {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"name": "Out", "outline": [[20, 0], [22, 0], [22, 2], [20, 2]]}], "height": 2.7})
        other = [s for s in model.by_type("IfcSpace") if s != space][0]
        for op, why in (({"ids": [wall_2.GlobalId]}, "no cladding to update"), ({"ids": [other.GlobalId]}, "no flooring, ceiling or wall finish"), ({"ids": [floor.GlobalId], "height": 2}, "for ceilings"),
                        ({"ids": [ceiling.GlobalId], "height": 2, "under_slab": True}, "not both")):
            with self.assertRaisesRegex(core.DataspatiumError, why):
                run(model, dict({"tool": "update_coverings"}, **op))

    def test_pieces_and_styles(self):
        """A wall across the room makes two pieces of a flooring: the solid that was there keeps its style, and so does the new one."""
        model, _, space, floor, _ = self.rooms("IFC4")
        item = floor.Representation.Representations[0].Items[0]
        style = model.createIfcStyledItem(item, [model.createIfcSurfaceStyle("Red", "BOTH", [model.createIfcSurfaceStyleShading(model.createIfcColourRgb(None, 1.0, 0.0, 0.0))])], None)
        cs = run(model, wall([3, 0], [3, 4], thickness=0.1), {"tool": "update_coverings", "ids": [floor.GlobalId]})
        items = floor.Representation.Representations[0].Items
        self.assertEqual((len(items), style.Item in items, len(model.by_type("IfcStyledItem"))), (2, True, 2))
        self.assertAlmostEqual(quantity(floor, "NetArea"), 5.7 * 3.8, 5)
        run(model, {"tool": "delete_elements", "ids": [cs.refs["new-1"].GlobalId], "confirm": True}, {"tool": "update_coverings", "ids": [floor.GlobalId]})
        self.assertEqual((len(floor.Representation.Representations[0].Items), len(model.by_type("IfcStyledItem")), rule_errors(model)), (1, 1, []))


class CladdingTest(unittest.TestCase):
    """update_coverings on a wall's cladding (1.76.0, catalogue 1.66.0)."""

    def house(self, schema):
        model = house(schema)
        cs = run(model, *BOX, {"tool": "define_type", "kind": "covering", "name": "Boards", "predefined_type": "CLADDING", "layers": [{"material": "Pine", "thickness": 0.022}]},
                 {"tool": "create_coverings", "ids": ["new-1", "new-2", "new-3", "new-4"], "type": "new-5"})
        return model, [cs.refs["new-%d" % n] for n in range(1, 5)], [cs.refs["new-%d" % n] for n in range(6, 10)]

    def as_new(self, model, walls, clads, **more):
        """Each cladding is as create_coverings would make it on its wall now: where it lies and its quantities."""
        for w, c in zip(walls, clads):
            fresh = run(model, dict({"tool": "create_coverings", "ids": [w.GlobalId], "predefined_type": "CLADDING", "thickness": 0.022}, **more)).refs["new-1"]
            near(self, spans(c), spans(fresh))
            self.assertAlmostEqual(measure(c)[0], measure(fresh)[0], 5)
            for name in ("Width", "GrossArea", "NetArea"):
                self.assertAlmostEqual(quantity(c, name), quantity(fresh, name), 5)
            run(model, {"tool": "delete_elements", "ids": [fresh.GlobalId], "confirm": True})

    def test_follows_the_wall(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, walls, clads = self.house(schema)
                near(self, spans(clads[1]), ((6.1, 6.122), (-0.1, 4.122), (0, 2.7)))
                guids, n = [c.GlobalId for c in clads], len(list(model))
                cs = run(model, {"tool": "update_coverings", "ids": [w.GlobalId for w in walls]})
                self.assertEqual((cs.changed, "4 coverings fitted the wall already" in cs.notes[0], len(list(model))), ({}, True, n))
                cs = run(model, {"tool": "edit_element", "id": walls[1].GlobalId, "start": [8, 0], "end": [8, 4]}, {"tool": "edit_element", "id": walls[0].GlobalId, "end": [8, 0]},
                         {"tool": "edit_element", "id": walls[2].GlobalId, "start": [8, 4]}, {"tool": "update_coverings", "ids": [c.GlobalId for c in clads[:3]]})
                near(self, spans(clads[1]), ((8.1, 8.122), (-0.1, 4.122), (0, 2.7)))
                self.as_new(model, walls, clads)
                self.assertEqual(([c.GlobalId for c in clads], len(model.by_type("IfcCovering"))), (guids, 4))
                self.assertTrue({c.id() for c in clads[:3]} <= set(cs.changed))
                self.assertLessEqual(len(list(model)) - n, 4, "nothing is left behind")
                usage = el.get_material(clads[1], should_inherit=False)
                self.assertEqual((usage.is_a(), usage.DirectionSense), ("IfcMaterialLayerSetUsage", "POSITIVE"))
                self.assertEqual(rule_errors(model), [])

    def test_openings_thickness_and_height(self):
        for schema in ("IFC2X3", "IFC4"):
            with self.subTest(schema):
                model, walls, clads = self.house(schema)
                run(model, {"tool": "create_opening", "wall_id": walls[0].GlobalId, "offset": 1, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"},
                    {"tool": "edit_element", "id": walls[0].GlobalId, "thickness": 0.3}, {"tool": "update_coverings", "ids": [walls[0].GlobalId]})
                near(self, spans(clads[0]), ((-0.1, 6.122), (-0.172, -0.15), (0, 2.7)))
                self.as_new(model, walls[:1], clads[:1])
                run(model, {"tool": "edit_element", "id": walls[0].GlobalId, "height": 3.2}, {"tool": "update_coverings", "ids": [clads[0].GlobalId]})
                near(self, spans(clads[0])[2:], ((0, 2.7),))
                run(model, {"tool": "update_coverings", "ids": [clads[0].GlobalId], "under_slab": True})
                near(self, spans(clads[0])[2:], ((0, 3.2),))
                run(model, {"tool": "edit_element", "id": walls[0].GlobalId, "height": 2.4}, {"tool": "update_coverings", "ids": [clads[0].GlobalId]})
                near(self, spans(clads[0])[2:], ((0, 2.4),))
                self.as_new(model, walls[:1], clads[:1])
                self.assertEqual(rule_errors(model), [])
                with self.assertRaisesRegex(core.DataspatiumError, "for ceilings"):
                    run(model, {"tool": "update_coverings", "ids": [clads[0].GlobalId], "height": 2})

    def test_bands_and_inner_side(self):
        """A plinth keeps its edges, and what lies on the wall's inside stays there."""
        model = house("IFC4")
        cs = run(model, *BOX, {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.03, "base": 0.1, "top": 0.5},
                 {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.013, "side": "left"})
        w, plinth, board = (cs.refs["new-%d" % n] for n in (1, 5, 6))
        run(model, {"tool": "edit_element", "id": w.GlobalId, "start": [-1, -1], "end": [6, -1], "thickness": 0.25}, {"tool": "edit_element", "id": cs.refs["new-2"].GlobalId, "start": [6, -1]},
            {"tool": "edit_element", "id": cs.refs["new-4"].GlobalId, "start": [-1, 4], "end": [-1, -1]}, {"tool": "edit_element", "id": cs.refs["new-3"].GlobalId, "end": [-1, 4]},
            {"tool": "update_coverings", "ids": [w.GlobalId]})
        near(self, spans(plinth)[1:], ((-1.155, -1.125), (0.1, 0.5)))
        near(self, spans(board), ((-0.9, 5.9), (-0.875, -0.862), (0, 2.7)))
        self.assertEqual(rule_errors(model), [])

    def test_under_a_roof(self):
        """A gable's cladding follows the roof once it reaches it, and keeps following when the gable is moved."""
        model, walls, clads = self.house("IFC4")
        cs = run(model, {"tool": "create_roof", "shape": "gable", "storey": "Plan 1", "outline": [[-0.1, -0.1], [6.1, -0.1], [6.1, 4.1], [-0.1, 4.1]], "pitch": 30, "base": 2.7, "thickness": 0.2, "overhang": 0.4})
        roof = cs.refs["new-1"]
        fit = {"tool": "extend_walls", "ids": [w.GlobalId for w in walls], "to": roof.GlobalId}
        run(model, fit, {"tool": "update_coverings", "ids": [walls[1].GlobalId], "under_slab": True})
        self.as_new(model, walls[1:2], clads[1:2])
        top = spans(clads[1])[2][1]
        self.assertGreater(top, 3.5)
        run(model, {"tool": "edit_element", "id": walls[1].GlobalId, "start": [7, 0], "end": [7, 4]}, {"tool": "edit_element", "id": walls[0].GlobalId, "end": [7, 0]},
            {"tool": "edit_element", "id": walls[2].GlobalId, "start": [7, 4]}, {"tool": "edit_element", "id": roof.GlobalId, "outline": [[-0.1, -0.1], [7.1, -0.1], [7.1, 4.1], [-0.1, 4.1]]},
            fit, {"tool": "update_coverings", "ids": [walls[1].GlobalId]})
        self.as_new(model, walls[1:2], clads[1:2])
        near(self, spans(clads[1]), ((7.1, 7.122), (-0.1, 4.122), (0, top)))
        self.assertEqual(rule_errors(model), [])


class ConstituentTest(unittest.TestCase):
    SET = {"tool": "set_constituents", "name": "Window", "constituents": [{"name": "Framing", "material": "Pine", "fraction": 0.3}, {"name": "Glazing", "material": "Glass", "category": "glass"}]}

    def test_set(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, wall([0, 0], [6, 0]), {"tool": "define_type", "kind": "window", "name": "W1", "material": "Oak", "width": 1.2, "height": 1.2},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-2"}, dict(self.SET, ids=["new-2"]))
                typ, window = cs.refs["new-2"], cs.refs["new-3"]
                s = el.get_material(typ)
                self.assertEqual((s.is_a(), s.Name, [(c.Name, c.Material.Name, c.Fraction) for c in s.MaterialConstituents]),
                                 ("IfcMaterialConstituentSet", "Window", [("Framing", "Pine", 0.3), ("Glazing", "Glass", None)]))
                self.assertEqual((el.get_material(window), len(typ.HasAssociations)), (s, 1))
                frame = s.MaterialConstituents[0]
                run(model, {"tool": "set_constituents", "set": "Window", "name": "Window A", "description": "Triple", "ids": [window.GlobalId],
                            "constituents": [{"name": "Lining", "material": "Aluminium"}, {"name": "Framing", "material": "Oak", "description": "Oiled"}]})
                self.assertEqual((s.Name, s.Description, [(c.Name, c.Material.Name) for c in s.MaterialConstituents]), ("Window A", "Triple", [("Lining", "Aluminium"), ("Framing", "Oak")]))
                self.assertEqual((s.MaterialConstituents[1], frame.Fraction, len(model.by_type("IfcMaterialConstituent")), len(window.HasAssociations)), (frame, None, 2, 1))
                self.assertEqual(rule_errors(model), [])
                for op, why in ((self.SET, None), (self.SET, "already"), ({"name": "X"}, "needs name and constituents"), ({"set": "Nothing"}, "no constituent set"),
                                ({"set": s.id()}, "nothing to change"),
                                ({"name": "X", "constituents": [{"material": "A"}, {"material": "A"}]}, "two constituents"),
                                ({"name": "X", "constituents": [{"material": "A", "fraction": 0.7}, {"material": "B", "fraction": 0.7}]}, "add up"),
                                ({"name": "X", "constituents": [{"name": "A"}]}, "needs material")):
                    if why is None:
                        run(model, op)
                        continue
                    n = len(list(model))
                    with self.assertRaisesRegex(core.DataspatiumError, why):
                        run(model, dict({"tool": "set_constituents"}, **op))
                    self.assertEqual(len(list(model)), n)
        with self.assertRaisesRegex(core.DataspatiumError, "IFC2X3"):
            run(house("IFC2X3"), self.SET)

    def test_shape_aspect(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, wall([0, 0], [6, 0]), {"tool": "define_type", "kind": "window", "name": "W1", "width": 1.2, "height": 1.2},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-2"},
                         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRailing", "railing": {"path": [[0, 3], [3, 3]], "height": 1, "panel": 0.02}})
                typ, window, railing = (cs.refs["new-%d" % n] for n in (2, 3, 4))
                e = typ if schema != "IFC2X3" else railing
                reader = core._ChangeSet(model)
                parts = reader.shape_parts(e)
                self.assertGreater(len(parts["items"]), 1)
                self.assertEqual((parts["aspects"], parts["mapped"], reader.shape_parts(window)["mapped"]), ([], False, True))
                every = list(range(1, len(parts["items"]) + 1))
                run(model, {"tool": "set_shape_aspect", "id": e.GlobalId, "name": "Framing"})
                cs = run(model, {"tool": "set_shape_aspect", "id": e.GlobalId, "name": "Glazing", "description": "Pane", "items": every[-1:]})
                self.assertIn("goes from", cs.notes[0])
                self.assertEqual(reader.shape_parts(e)["aspects"], [{"name": "Framing", "description": None, "items": every[:-1]}, {"name": "Glazing", "description": "Pane", "items": every[-1:]}])
                self.assertEqual(rule_errors(model), [])
                measured = measure(window)
                run(model, {"tool": "set_shape_aspect", "id": e.GlobalId, "name": "Glazing", "items": every})
                self.assertEqual([a["name"] for a in reader.shape_parts(e)["aspects"]], ["Glazing"])
                run(model, {"tool": "set_shape_aspect", "id": e.GlobalId, "name": "Glazing", "remove": True})
                self.assertEqual((list(model.by_type("IfcShapeAspect")), measure(window)), ([], measured))
                for op, why in (({"id": window.GlobalId, "name": "A"}, "type"), ({"id": e.GlobalId, "name": "A", "items": [99]}, "places"), ({"id": e.GlobalId, "name": "A", "remove": True}, "no shape aspect"),
                                ({"id": e.GlobalId}, "name is required")):
                    with self.assertRaisesRegex(core.DataspatiumError, why):
                        run(model, dict({"tool": "set_shape_aspect"}, **op))
                run(model, {"tool": "set_shape_aspect", "id": railing.GlobalId, "name": "Rail", "items": [1]}, {"tool": "delete_elements", "ids": [railing.GlobalId], "confirm": True})
                self.assertEqual((list(model.by_type("IfcShapeAspect")), rule_errors(model)), ([], []))
                if schema != "IFC2X3":
                    run(model, {"tool": "set_shape_aspect", "id": typ.GlobalId, "name": "Framing", "items": [1]})
                    cs = run(model, {"tool": "edit_fill_type", "type": typ.GlobalId, "partitioning": "DOUBLE_PANEL_VERTICAL"})
                    self.assertEqual((list(model.by_type("IfcShapeAspect")), any("made anew" in x for x in cs.notes), rule_errors(model)), ([], True, []))


if __name__ == "__main__":
    unittest.main()
