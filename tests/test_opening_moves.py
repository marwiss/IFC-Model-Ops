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

    def test_a_wall_bent_in_the_same_change(self):
        """A window that moves while its wall is bent a little, in either order, bounds the room it then stands in, also when the rooms keep their outlines."""
        for schema in SCHEMAS:
            for how, first, then, room in self.CASES:
                for faces in (False, True):
                    for turn in (1, -1):
                        with self.subTest(schema=schema, how=how, then=then, faces=faces, turn=turn):
                            model = two_rooms(schema, first)
                            window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                            placed_elsewhere(model, how)
                            if faces:
                                rooms_as_faces(model)
                            run(model, *[{"tool": "edit_element", "id": wall.GlobalId, "through": [4, -0.08]}, {"tool": "edit_element", "id": window.GlobalId, "offset": then}][::turn])
                            self.assertEqual(rooms_of(model, window), [room])
                            self.assertEqual(rule_errors(model), [])

    def test_a_wall_changed_before(self):
        """A window that moves in a later change than its wall, which was bent or moved a little, bounds the room it then stands in and no other (P-2628)."""
        changes = ({"through": [4, -0.08]}, {"start": [0, -0.04], "end": [8, -0.04]})
        for schema in SCHEMAS:
            for how, first, then, room in self.CASES + (("middle", 1, 5.5, 2), ("middle", 5.5, 2.92, 1)):
                for change in changes:
                    with self.subTest(schema=schema, how=how, then=then, change=change):
                        model = two_rooms(schema, first)
                        window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                        placed_elsewhere(model, how)
                        rooms_as_faces(model)
                        run(model, dict(change, tool="edit_element", id=wall.GlobalId))
                        run(model, {"tool": "edit_element", "id": window.GlobalId, "offset": then})
                        self.assertEqual(rooms_of(model, window), [room])
                        self.assertEqual(rule_errors(model), [])

    def test_a_wall_that_left_its_rooms(self):
        """A wall moved so far that the rooms' boundaries to it went: a window that then moves on is not left in the room it stood in (P-2628)."""
        for schema in SCHEMAS:
            for then, rooms in ((5.5, []), (1.5, [1])):
                with self.subTest(schema=schema, then=then):
                    model = two_rooms(schema, 1)
                    window, wall = model.by_type("IfcWindow")[0], model.by_type("IfcWall")[0]
                    rooms_as_faces(model)
                    run(model, {"tool": "edit_element", "id": wall.GlobalId, "start": [0, -0.09], "end": [8, -0.09]})
                    self.assertEqual([rooms_of(model, wall), rooms_of(model, window)], [[], [1]])
                    run(model, {"tool": "edit_element", "id": window.GlobalId, "offset": then})
                    self.assertEqual(rooms_of(model, window), rooms)


class SeveralFillsTest(unittest.TestCase):
    """An opening with several windows, each placed as some program places it: at its left end, in its middle, at its right end, or there and turned round."""

    PLACES = {"left": (0.0, 1.0), "middle": (0.5, 1.0), "right": (1.0, 1.0), "turned": (1.0, -1.0)}

    def fill(self, model, spans, how):
        """The windows of the model's opening, each with its body from a to b metres along the opening."""
        import ifcopenshell.guid
        first, s = model.by_type("IfcWindow")[0], 1.0 / core._ChangeSet(model).scale
        opening, out = first.FillsVoids[0].RelatingOpeningElement, [first]
        for _ in spans[1:]:
            w = model.create_entity("IfcWindow", GlobalId=ifcopenshell.guid.new(), Name="Window %d" % len(out), PredefinedType="WINDOW")
            model.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), RelatingOpeningElement=opening, RelatedBuildingElement=w)
            rel = first.ContainedInStructure[0]
            rel.RelatedElements = list(rel.RelatedElements) + [w]
            out.append(w)
        share, way = self.PLACES[how]
        point, turn = lambda *c: model.createIfcCartesianPoint([float(x) for x in c]), lambda *c: model.createIfcDirection([float(x) for x in c])
        context = opening.Representation.Representations[0].ContextOfItems
        for w, (a, b) in zip(out, spans):
            at = a + share * (b - a)
            w.ObjectPlacement = model.createIfcLocalPlacement(opening.ObjectPlacement, model.createIfcAxis2Placement3D(point(at * s, 0, 0), turn(0, 0, 1), turn(way, 0, 0)))
            x = way * ((a + b) / 2.0 - at) * s
            box = model.createIfcExtrudedAreaSolid(model.createIfcRectangleProfileDef("AREA", None, model.createIfcAxis2Placement2D(point(x, 0), None), (b - a) * s, 0.1 * s),
                                                   None, turn(0, 0, 1), 1.2 * s)
            w.Representation = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(context, "Body", "SweptSolid", [box])])
            w.OverallWidth, w.OverallHeight = (b - a) * s, 1.2 * s
        return out

    def test_each_bounds_its_own_room(self):
        """The partition stands at x = 4 behind an opening from 1 to 7 m."""
        for schema in SCHEMAS:
            for how in self.PLACES:
                with self.subTest(schema=schema, how=how):
                    model = two_rooms(schema, 1)
                    run(model, {"tool": "edit_element", "id": model.by_type("IfcWindow")[0].GlobalId, "width": 6})
                    fills = self.fill(model, [(0, 2.9), (3.1, 6)], how)
                    cs = core._ChangeSet(model)
                    self.assertEqual([[round(c, 4) + 0.0 for c in cs.fill_middle(w)] for w in fills], [[2.45, 0], [5.55, 0]])
                    run(model, {"tool": "edit_element", "id": model.by_type("IfcWall")[0].GlobalId, "thickness": 0.24})
                    self.assertEqual([rooms_of(model, w) for w in fills], [[1], [2]])

    def test_they_go_together_along_an_arc(self):
        for schema in SCHEMAS:
            for how in self.PLACES:
                with self.subTest(schema=schema, how=how):
                    model = house(schema)
                    run(model, BENT, dict(WINDOW, width=2))
                    fills = self.fill(model, [(0, 0.9), (1.1, 2)], how)
                    apart = lambda: [core._ChangeSet(model).fill_middle(w) for w in fills]  # noqa: E731
                    was = apart()
                    wall = model.by_type("IfcWall")[0]
                    cs = core._ChangeSet(model)
                    arc = cs.wall_form(wall)["arc"]
                    centre = [c * cs.scale for c in core._cs_at(core._cs_placement(wall.ObjectPlacement), (arc["c"][0], arc["c"][1], 0.0))[:2]]
                    a = math.radians(-8)
                    there = [[centre[0] + math.cos(a) * (p[0] - centre[0]) - math.sin(a) * (p[1] - centre[1]), centre[1] + math.sin(a) * (p[0] - centre[0]) + math.cos(a) * (p[1] - centre[1])] for p in was]
                    dx, dy = [sum(q[i] - p[i] for p, q in zip(was, there)) / 2.0 for i in (0, 1)]
                    run(model, {"tool": "transform_elements", "ids": [fills[0].GlobalId], "dx": dx, "dy": dy, "dz": 0})
                    for p, q in zip(apart(), there):
                        self.assertLess(math.dist(p, q), 0.005)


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

    def test_other_forms_of_opening(self):
        """An opening another program drew, as faces or from a polygon with its place in its middle or its corner, goes along the wall as one of our own does."""
        for schema in SCHEMAS:
            for form in ("faces", "polygon"):
                for shift in (0.0, 0.5):
                    with self.subTest(schema=schema, form=form, shift=shift):
                        model, (dx, dy) = self.move(schema, 3, 5.5)
                        window = model.by_type("IfcWindow")[0]
                        cs, opening = core._ChangeSet(model), window.FillsVoids[0].RelatingOpeningElement
                        s, wall = 1.0 / cs.scale, model.by_type("IfcWall")[0]
                        hole = cs.hole(opening)
                        (x0, x1), (y0, y1) = hole["x"], hole["y"]
                        spot, k = opening.ObjectPlacement.RelativePlacement, shift * s
                        d = [float(c) for c in spot.RefDirection.DirectionRatios]
                        spot.Location.Coordinates = [float(c) + k * e for c, e in zip(spot.Location.Coordinates, d)]
                        inner = window.ObjectPlacement.RelativePlacement.Location
                        inner.Coordinates = [float(inner.Coordinates[0]) - k] + [float(c) for c in inner.Coordinates[1:]]
                        ring = [(x0 - k, y0), (x1 - k, y0), (x1 - k, y1), (x0 - k, y1)]
                        h = 1.2 * s
                        if form == "polygon":
                            line = model.createIfcPolyline([model.createIfcCartesianPoint([float(c) for c in p]) for p in ring + ring[:1]])
                            item = model.createIfcExtrudedAreaSolid(model.createIfcArbitraryClosedProfileDef("AREA", None, line), None, model.createIfcDirection((0.0, 0.0, 1.0)), h)
                        else:
                            points = model.createIfcCartesianPointList3D([[float(x), float(y), z] for z in (0.0, h) for x, y in ring])
                            item = model.createIfcPolygonalFaceSet(points, True, [model.createIfcIndexedPolygonalFace(f) for f in (
                                (4, 3, 2, 1), (5, 6, 7, 8), (1, 2, 6, 5), (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8))], None)
                        rep = opening.Representation.Representations[0]
                        rep.Items, rep.RepresentationType = [item], "SweptSolid" if form == "polygon" else "Tessellation"
                        was = core._ChangeSet(model).fill_middle(window)
                        run(model, {"tool": "transform_elements", "ids": [window.GlobalId], "dx": dx, "dy": dy, "dz": 0})
                        now, O = core._ChangeSet(model).fill_middle(window), core._cs_placement(opening.ObjectPlacement)
                        self.assertLess(math.dist(now, (was[0] + dx, was[1] + dy)), 0.005)
                        arc, W = cs.wall_form(wall)["arc"], core._cs_placement(wall.ObjectPlacement)
                        c = core._cs_at(W, (arc["c"][0], arc["c"][1], 0.0))
                        out = [now[i] * s - c[i] for i in (0, 1)]
                        self.assertLess(abs(sum(p * q for p, q in zip(out, O[0]))) / math.hypot(*out), 1e-3, "it lies along the wall")
                        self.assertEqual(rule_errors(model), [])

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
