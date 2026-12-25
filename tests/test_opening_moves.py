# SPDX-License-Identifier: AGPL-3.0-or-later
"""Doors and windows that move: the room each then bounds, wherever its file places it in its opening (P-2580), and along a curved wall (P-2581; 1.130.0)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_shapes import house, run  # noqa: E402

SCHEMAS = ("IFC4", "IFC4X3_ADD2")
WALL = {"tool": "create_wall", "storey": "Plan 1", "thickness": 0.2, "height": 2.7}
BENT = dict(WALL, start=[0, 0], through=[4, 1.5], end=[8, 0])
WINDOW = {"tool": "create_opening", "wall_id": "new-1", "fill": "window", "offset": 3, "width": 1, "height": 1.2, "sill": 0.9}


def two_rooms(schema, offset):
    """A house of two rooms with a partition at x = 4 and a window 1 m wide in the wall along y = 0."""
    model = house(schema)
    corners = [[0, 0], [8, 0], [8, 4], [0, 4]]
    run(model, *[dict(WALL, start=a, end=b) for a, b in zip(corners, corners[1:] + corners[:1])], dict(WALL, start=[4, 0], end=[4, 4], thickness=0.1),
        dict(WINDOW, offset=offset), {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.5})
    return model


def placed_elsewhere(model, how):
    """The window placed as other programs place it: in the middle of its opening, or turned round with its shape drawn backwards."""
    window, s = model.by_type("IfcWindow")[0], 1.0 / core._ChangeSet(model).scale
    at = {"middle": (0.5 * s, -0.5 * s, 1.0), "turned": (0.0, -1.0 * s, -1.0)}[how]
    spot = window.ObjectPlacement.RelativePlacement
    x, y, z = (list(spot.Location.Coordinates) + [0.0])[:3]
    spot.Location = model.createIfcCartesianPoint((x + at[0], y, z))
    spot.Axis, spot.RefDirection = model.createIfcDirection((0.0, 0.0, 1.0)), model.createIfcDirection((at[2], 0.0, 0.0))
    for r in window.Representation.Representations:
        for i in r.Items:
            if i.is_a("IfcMappedItem"):
                i.MappingTarget.LocalOrigin = model.createIfcCartesianPoint((at[1], 0.0, 0.0))


def rooms_of(model, e):
    """The rooms that an element bounds: 1 for the one left of the partition, 2 for the one right of it."""
    cs = core._ChangeSet(model)
    return sorted(1 if cs.space_outline(b.RelatingSpace).centroid.x < 4 else 2 for b in e.ProvidesBoundaries)


def rooms_as_faces(model):
    """The rooms' bodies as face sets, as many programs write them, which the core reads the outline of but not the faces that boundaries are made from."""
    for space in model.by_type("IfcSpace"):
        rep = space.Representation.Representations[0]
        points = core._cs_item_points(rep.Items[0])
        n = len(points) // 2
        rep.Items = [model.createIfcPolygonalFaceSet(model.createIfcCartesianPointList3D([[float(c) for c in p] for p in points]), True, [
            model.createIfcIndexedPolygonalFace([2 * k + 1, 2 * ((k + 1) % n) + 1, 2 * ((k + 1) % n) + 2, 2 * k + 2]) for k in range(n)] + [
            model.createIfcIndexedPolygonalFace([2 * k + 1 for k in range(n)][::-1]), model.createIfcIndexedPolygonalFace([2 * k + 2 for k in range(n)])], None)]
        rep.RepresentationType = "Tessellation"


class MiddleTest(unittest.TestCase):
    CASES = (("middle", 1, 2.95, 1), ("turned", 5.5, 4.05, 2), ("turned", 1, 5.5, 2), ("middle", 6, 1, 1))

    def test_the_room_it_bounds(self):
        """A window that moves along its wall bounds the room it then stands in, also where its placement lies in the middle of the opening or is turned."""
        for schema in SCHEMAS:
            for how, first, then, room in self.CASES:
                with self.subTest(schema=schema, how=how, then=then):
                    model = two_rooms(schema, first)
                    window = model.by_type("IfcWindow")[0]
                    placed_elsewhere(model, how)
                    rooms_as_faces(model)
                    run(model, {"tool": "edit_element", "id": window.GlobalId, "offset": then})
                    self.assertEqual(rooms_of(model, window), [room])

    def test_a_wall_that_changes(self):
        """Windows of a wall that gets thicker keep the rooms they stand in."""
        for schema in SCHEMAS:
            for how, _, stands, room in self.CASES:
                with self.subTest(schema=schema, how=how, stands=stands):
                    model = two_rooms(schema, stands)
                    window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                    placed_elsewhere(model, how)
                    rooms_as_faces(model)
                    run(model, {"tool": "edit_element", "id": wall.GlobalId, "thickness": 0.24})
                    self.assertEqual(rooms_of(model, window), [room])

    def test_its_boundary_keeps_its_globalid(self):
        """Rooms the core draws get their boundaries from their faces, and a window that stays in its room keeps its own."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = two_rooms(schema, 5.5)
                window = model.by_type("IfcWindow")[0]
                placed_elsewhere(model, "turned")
                was = [b.GlobalId for b in window.ProvidesBoundaries]
                run(model, {"tool": "edit_element", "id": window.GlobalId, "offset": 4.05})
                self.assertEqual([b.GlobalId for b in window.ProvidesBoundaries], was)
                self.assertEqual(rooms_of(model, window), [2])


class AlongAnArcTest(unittest.TestCase):
    def spot(self, model, window):
        """(how far off its wall's line the middle of the window's opening lies, how it is turned against the line there in degrees, its offset), in metres."""
        cs = core._ChangeSet(model)
        opening = window.FillsVoids[0].RelatingOpeningElement
        wall = opening.VoidsElements[0].RelatingBuildingElement
        arc, hole = cs.wall_form(wall)["arc"], cs.hole(opening)
        rel = core._cs_compose(core._cs_invert(core._cs_placement(wall.ObjectPlacement)), core._cs_placement(opening.ObjectPlacement))
        p = core._cs_at(rel, (sum(hole["x"]) / 2.0, 0.0, 0.0))
        a = math.atan2(p[1] - arc["c"][1], p[0] - arc["c"][0])
        along = (-math.sin(a) * arc["sign"], math.cos(a) * arc["sign"])
        turn = math.degrees(math.atan2(along[0] * rel[0][1] - along[1] * rel[0][0], along[0] * rel[0][0] + along[1] * rel[0][1]))
        return (math.dist(p[:2], arc["c"]) - arc["r"]) * cs.scale, turn, cs.opening_box(opening, wall)[0] * cs.scale

    def move(self, schema, offset, to):
        """The displacement (dx, dy) of the window's middle when move_opening takes it from offset to `to`, and the model before it."""
        ends = []
        for o in (offset, to):
            model = house(schema)
            run(model, BENT, dict(WINDOW, offset=o))
            w = model.by_type("IfcWindow")[0]
            ends.append(core._ChangeSet(model).fill_middle(w))
        model = house(schema)
        run(model, BENT, dict(WINDOW, offset=offset))
        return model, [b - a for a, b in zip(*ends)]

    def test_a_move_follows_the_wall(self):
        for schema in SCHEMAS:
            for tool in ("transform_elements", "copy_elements"):
                for to in (5.5, 0.5):
                    with self.subTest(schema=schema, tool=tool, to=to):
                        model, (dx, dy) = self.move(schema, 3, to)
                        first = model.by_type("IfcWindow")[0]
                        run(model, {"tool": tool, "ids": [first.GlobalId], "dx": round(dx, 4), "dy": round(dy, 4), "dz": 0.1})
                        there = model.by_type("IfcWindow")[-1]
                        off, turn, offset = self.spot(model, there)
                        self.assertAlmostEqual(off, 0, 3)
                        self.assertLess(abs(turn), 0.01)
                        self.assertAlmostEqual(offset, to, 3)
                        self.assertEqual(rule_errors(model), [])

    def test_a_lift_leaves_it_as_it_was(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                run(model, BENT, WINDOW)
                window = model.by_type("IfcWindow")[0]
                pl = window.FillsVoids[0].RelatingOpeningElement.ObjectPlacement
                was = core._cs_placement(pl)
                run(model, {"tool": "transform_elements", "ids": [window.GlobalId], "dx": 0, "dy": 0, "dz": 0.1})
                now = core._cs_placement(pl)
                self.assertEqual(was[:3], now[:3])
                self.assertEqual(was[3][:2], now[3][:2])

    def test_out_of_the_wall_is_refused(self):
        """Nothing is guessed when the middle leaves the wall: the refusal says how far off it is and which offset lies nearest."""
        for schema in SCHEMAS:
            for tool in ("transform_elements", "copy_elements"):
                with self.subTest(schema=schema, tool=tool):
                    model = house(schema)
                    run(model, BENT, WINDOW)
                    window = model.by_type("IfcWindow")[0]
                    with self.assertRaises(core.ModelOpsError) as caught:
                        run(model, {"tool": tool, "ids": [window.GlobalId], "dx": 1, "dy": 1, "dz": 0})
                    self.assertRegex(str(caught.exception), r"off the line of the curved wall .*move_opening with offset")
                    offset = float(str(caught.exception).split("with offset ")[1].split()[0])
                    if tool == "transform_elements":
                        model = house(schema)
                        run(model, BENT, WINDOW)
                        window = model.by_type("IfcWindow")[0]
                        run(model, {"tool": "move_opening", "id": window.GlobalId, "wall_id": model.by_type("IfcWall")[0].GlobalId, "offset": offset})
                        self.assertAlmostEqual(self.spot(model, window)[2], offset, 3)

    def test_turned(self):
        """Turned about the arc's centre it goes along the wall; turned half round where it stands it looks the other way and still goes through the wall; across the wall is refused."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                run(model, BENT, WINDOW)
                window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                cs = core._ChangeSet(model)
                arc = cs.wall_form(wall)["arc"]
                centre = [c * cs.scale for c in core._cs_at(core._cs_placement(wall.ObjectPlacement), (arc["c"][0], arc["c"][1], 0.0))[:2]]
                step = {"tool": "rotate_elements", "ids": [window.GlobalId]}
                run(model, dict(step, about=centre, angle=-10))
                off, turn, offset = self.spot(model, window)
                self.assertAlmostEqual(off, 0, 3)
                self.assertLess(abs(turn), 0.01)
                self.assertAlmostEqual(offset, 3 + math.radians(10) * arc["r"] * cs.scale, 3)
                middle = core._ChangeSet(model).fill_middle(window)
                run(model, dict(step, about=list(middle), angle=180))
                off, turn, again = self.spot(model, window)
                self.assertAlmostEqual(off, 0, 3)
                self.assertLess(abs(abs(turn) - 180), 0.01)
                self.assertAlmostEqual(again, offset, 3)
                with self.assertRaises(core.ModelOpsError):
                    run(model, dict(step, about=list(middle), angle=90))

    def test_it_goes_with_its_wall(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                run(model, BENT, WINDOW)
                window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                run(model, {"tool": "transform_elements", "ids": [wall.GlobalId], "dx": 1, "dy": 1, "dz": 0}, {"tool": "copy_elements", "ids": [wall.GlobalId], "dx": 0, "dy": 5, "dz": 0})
                for w in model.by_type("IfcWindow"):
                    off, turn, offset = self.spot(model, w)
                    self.assertAlmostEqual(off, 0, 3)
                    self.assertLess(abs(turn), 0.01)
                    self.assertAlmostEqual(offset, 3, 3)


if __name__ == "__main__":
    unittest.main()
