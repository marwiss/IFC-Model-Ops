# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of parts and wholes in several levels (1.71.0, catalogue 1.62.0): remove_from_assembly, add_to_assembly's move, assemblies
inside a whole, assemblies over several storeys and update_alike_assemblies."""

import unittest

from test_core import base_model, core

STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}, {"name": "Plan 1", "elevation": 3}, {"name": "Plan 2", "elevation": 6}], "grid": None}


def column(name, at, storey="Plan 0", size=0.2, **more):
    return dict({"tool": "create_element", "storey": storey, "ifc_class": "IfcColumn", "name": name, "at": at,
                 "shape": {"profile": "rectangle", "x": size, "y": size, "depth": 2.5}}, **more)


def beam(name, at, storey="Plan 0", z=2.5):
    return {"tool": "create_element", "storey": storey, "ifc_class": "IfcBeam", "name": name, "at": at, "z": z,
            "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "depth": 3, "along": "x"}}


class Wholes(unittest.TestCase):
    def start(self, *steps, changeset_id=None):
        model = base_model()
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([STOREYS] + list(steps))
        return model, cs

    def sound(self, cs):
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))

    @staticmethod
    def world(e):
        return [round(c, 6) + 0.0 for c in core._cs_placement(e.ObjectPlacement)[3]]

    @staticmethod
    def parts(e):
        return [p.Name for p in core._ChangeSet.direct_parts(e)]

    @staticmethod
    def whole(e):
        return next((r.RelatingObject.Name for r in e.Decomposes), None)

    def frame(self):
        """Columns A, B, C and a beam in the assembly Frame (new-5), and a column L outside (new-6)."""
        return self.start(column("A", [1, 1]), column("B", [4, 1]), column("C", [7, 1]), beam("R", [1, 1]),
                          {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4"], "name": "Frame", "type_name": "F"}, column("L", [9, 9]))


class PartsTest(Wholes):
    def test_out_of_a_whole(self):
        model, cs = self.frame()
        b, frame = cs.refs["new-2"], cs.refs["new-5"]
        was = self.world(b)
        cs.apply([{"tool": "remove_from_assembly", "ids": ["new-2"], "to": None}])
        self.assertEqual((self.parts(frame), b.Decomposes, cs.container(b).Name, self.world(b)), (["A", "C", "R"], (), "Plan 0", was))
        self.assertEqual(b.ObjectPlacement.PlacementRelTo, cs.storey("Plan 0").ObjectPlacement)
        self.sound(cs)
        self.refused(cs, {"tool": "remove_from_assembly", "ids": ["new-2"]}, "part of no whole")
        self.refused(cs, {"tool": "remove_from_assembly", "ids": ["new-1"], "to": "whole"}, "none above it")
        self.refused(cs, {"tool": "remove_from_assembly", "ids": ["new-1"], "to": "Plan 0"}, "to is storey")
        # The last ones out take the assembly with them, and its type stays.
        cs.apply([{"tool": "remove_from_assembly", "ids": ["new-1", "new-3", "new-4"]}])
        self.assertEqual((len(model.by_type("IfcElementAssembly")), len(model.by_type("IfcRelAggregates")), len(model.by_type("IfcElementAssemblyType"))), (0, 3, 1))
        self.assertTrue(any("had no parts left and is removed" in n for n in cs.notes), cs.notes)
        self.assertEqual([d["ifc_class"] for d in cs.deleted], ["IfcElementAssembly"])
        self.assertEqual([self.world(cs.refs["new-%d" % n]) for n in (1, 3, 4)], [[1, 1, 0], [7, 1, 0], [1, 1, 2.5]])
        self.sound(cs)

    def test_straight_to_another_whole(self):
        model, cs = self.frame()
        cs.apply([{"tool": "create_assembly", "ids": ["new-6"], "name": "Other"}])
        b, other = cs.refs["new-2"], cs.refs["new-7"]
        move = {"tool": "add_to_assembly", "whole": "new-7", "ids": ["new-2"]}
        self.refused(cs, move, "move: true")
        was = self.world(b)
        cs.apply([dict(move, move=True)])
        self.assertEqual((self.parts(cs.refs["new-5"]), self.parts(other), self.world(b), b.ContainedInStructure), (["A", "C", "R"], ["L", "B"], was, ()))
        self.assertEqual(b.ObjectPlacement.PlacementRelTo, other.ObjectPlacement)
        self.refused(cs, dict(move, move=True), "already")
        cs.apply([{"tool": "add_to_assembly", "whole": "new-5", "ids": ["new-2", "new-6"], "move": True}])
        self.assertEqual((self.parts(cs.refs["new-5"]), len(model.by_type("IfcElementAssembly"))), (["A", "C", "R", "B", "L"], 1), "the emptied one is gone")
        self.sound(cs)

    def test_a_whole_by_nature(self):
        model, cs = self.start({"tool": "create_roof", "storey": "Plan 1", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "shape": "gable", "pitch": 30, "overhang": 0, "thickness": 0.2, "name": "Roof"})
        roof = model.by_type("IfcRoof")[0]
        slabs = core._ChangeSet.direct_parts(roof)
        self.assertGreater(len(slabs), 1)
        was = self.world(slabs[0])
        self.refused(cs, {"tool": "remove_from_assembly", "ids": [s.GlobalId for s in slabs]}, "neither parts nor a shape")
        self.assertEqual(len(core._ChangeSet.direct_parts(roof)), len(slabs), "a refused step moves nothing")
        cs.apply([{"tool": "remove_from_assembly", "ids": [slabs[0].GlobalId]}])
        self.assertEqual((cs.container(slabs[0]).Name, self.world(slabs[0]), len(core._ChangeSet.direct_parts(roof))), ("Plan 1", was, len(slabs) - 1))
        self.sound(cs)


class LevelsTest(Wholes):
    def test_group_inside_and_dissolve(self):
        model, cs = self.frame()
        frame, b, c = cs.refs["new-5"], cs.refs["new-2"], cs.refs["new-3"]
        was = [self.world(b), self.world(c)]
        cs.apply([{"tool": "create_assembly", "ids": ["new-2", "new-3"], "name": "Pair"}])
        pair = cs.refs["new-7"]
        self.assertEqual((self.parts(frame), self.parts(pair), pair.ContainedInStructure, cs.container(b).Name), (["A", "Pair", "R"], ["B", "C"], (), "Plan 0"))
        self.assertEqual(([self.world(b), self.world(c)], pair.ObjectPlacement.PlacementRelTo), (was, frame.ObjectPlacement))
        self.sound(cs)
        self.refused(cs, {"tool": "create_assembly", "ids": ["new-2", "new-6"], "name": "Mixed"}, "is a part of the IfcElementAssembly 'Pair'")
        # More goes into the inner one, from the storey and from the whole above it; no circles.
        cs.apply([{"tool": "add_to_assembly", "whole": "new-7", "ids": ["new-6"]}, {"tool": "add_to_assembly", "whole": "new-7", "ids": ["new-1"], "move": True}])
        self.assertEqual((self.parts(frame), self.parts(pair)), (["Pair", "R"], ["B", "C", "L", "A"]))
        self.refused(cs, {"tool": "add_to_assembly", "whole": "new-7", "ids": ["new-5"], "move": True}, "a whole it is a part of")
        # One level up, and the inner one dissolved in its place.
        cs.apply([{"tool": "remove_from_assembly", "ids": ["new-6"], "to": "whole"}])
        self.assertEqual((self.parts(frame), self.world(cs.refs["new-6"])), (["Pair", "R", "L"], [9, 9, 0]))
        cs.apply([{"tool": "remove_assembly", "ids": ["new-7"]}])
        self.assertEqual((self.parts(frame), [self.world(b), self.world(c)]), (["B", "C", "A", "R", "L"], was))
        self.assertEqual((len(model.by_type("IfcElementAssembly")), b.ObjectPlacement.PlacementRelTo), (1, frame.ObjectPlacement))
        self.sound(cs)

    def test_an_emptied_inner_takes_the_outer(self):
        model, cs = self.start(column("A", [1, 1]), {"tool": "create_assembly", "ids": ["new-1"], "name": "In"}, {"tool": "create_assembly", "ids": ["new-2"], "name": "Out"})
        cs.apply([{"tool": "remove_from_assembly", "ids": ["new-1"]}])
        self.assertEqual((len(model.by_type("IfcElementAssembly")), cs.container(cs.refs["new-1"]).Name, self.world(cs.refs["new-1"])), (0, "Plan 0", [1, 1, 0]))
        self.sound(cs)

    def test_over_storeys(self):
        model, cs = self.start(column("A", [1, 1], "Plan 1"), column("B", [1, 1]), column("C", [1, 1], "Plan 2"),
                               {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                               {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4"], "name": "Tower"})
        tower, parts = cs.refs["new-5"], [cs.refs["new-%d" % n] for n in (1, 2, 3, 4)]
        self.assertEqual(cs.container(tower).Name, "Plan 0", "contained in the lowest")
        self.assertEqual([cs.container(p).Name for p in parts], ["Plan 1", "Plan 0", "Plan 2", "Plan 1"], "each part in its own storey still")
        self.assertEqual([[r.RelatingStructure.Name for r in p.ReferencedInStructures] for p in parts], [["Plan 1"], [], ["Plan 2"], ["Plan 1"]])
        self.assertEqual([p.ContainedInStructure for p in parts], [()] * 4)
        self.assertEqual([[w.Name for w in core._storey_walls(cs.storey(s))] for s in ("Plan 0", "Plan 1")], [[], ["W"]], "a wall of the storey it stands in")
        self.sound(cs)
        cs.apply([{"tool": "remove_from_assembly", "ids": ["new-3"]}])
        self.assertEqual((parts[2].ContainedInStructure[0].RelatingStructure.Name, parts[2].ReferencedInStructures, self.world(parts[2])), ("Plan 2", (), [1, 1, 6]))
        cs.apply([{"tool": "remove_assembly", "ids": ["new-5"]}])
        self.assertEqual([p.ContainedInStructure[0].RelatingStructure.Name for p in parts], ["Plan 1", "Plan 0", "Plan 2", "Plan 1"])
        self.assertEqual(len(model.by_type("IfcRelReferencedInSpatialStructure")), 0)
        self.assertEqual([self.world(p)[2] for p in parts], [3, 0, 6, 3])
        self.sound(cs)
        cs.apply([{"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "Named", "storey": "Plan 1"}])
        self.assertEqual((cs.container(cs.refs["new-6"]).Name, [cs.container(p).Name for p in parts[:2]]), ("Plan 1", ["Plan 1", "Plan 0"]))
        self.sound(cs)

    def test_a_column_through_storeys_stays_in_the_lower(self):
        model, cs = self.start(column("A", [1, 1]), {"tool": "create_assembly", "ids": ["new-1"], "name": "One"})
        cs.refer_to(cs.storey("Plan 1"), [cs.refs["new-1"]])  # as another program references what goes through
        self.assertEqual(cs.container(cs.refs["new-1"]).Name, "Plan 0")
        self.assertEqual([[e.Name for e in core._storey_elements(cs.storey(s))] for s in ("Plan 0", "Plan 1")], [["One", "A"], []])


class AlikeTest(Wholes):
    def alike(self, *steps):
        """Frame (new-5) of A, B, C and the beam R, its copy 10 m north (new-7) and one turned a quarter about [20, 0] (new-8)."""
        model, cs = self.frame()
        cs.apply([{"tool": "copy_elements", "ids": ["new-5"], "dx": 0, "dy": 10, "dz": 0},
                  {"tool": "copy_elements", "ids": ["new-5"], "dx": 0, "dy": 0, "dz": 0, "angle": 90, "about": [20, 0]}] + list(steps))
        return model, cs, [cs.refs["new-5"], cs.refs["new-7"], cs.refs["new-8"]]

    def guids(self, whole):
        return {p.GlobalId for p in core._ChangeSet.direct_parts(whole)}

    def spots(self, whole):
        """Where a whole's parts lie in it, in the first one's plane."""
        m = core._cs_invert(core._cs_placement(whole.ObjectPlacement))
        return sorted((p.Name,) + tuple(round(c, 5) + 0.0 for c in core._cs_at(m, core._cs_placement(p.ObjectPlacement)[3])) for p in core._ChangeSet.direct_parts(whole))

    def test_parts_added_removed_moved(self):
        model, cs, (a, b, c) = self.alike()
        places, before = [self.world(x) for x in (b, c)], [self.guids(b), self.guids(c)]
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-5"}])
        self.assertIn("0 of the 2 other", cs.notes[-1])
        cs.apply([{"tool": "transform_elements", "ids": ["new-3"], "dx": 1.5, "dy": 0, "dz": 0}, {"tool": "delete_elements", "ids": ["new-2"], "confirm": True},
                  {"tool": "add_to_assembly", "whole": "new-5", "ids": ["new-6"]}])
        self.refused(cs, {"tool": "update_alike_assemblies", "id": "new-5"}, "2 parts that")
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-5", "confirm": True}])
        self.assertIn("2 of the 2 other assemblies of the type 'F' were made like", cs.notes[-1])
        self.assertIn("2 parts added, 2 removed, 2 moved and 0 changed", cs.notes[-1])
        self.assertEqual([self.world(x) for x in (b, c)], places, "each stays where it stands")
        self.assertEqual([self.spots(b), self.spots(c)], [self.spots(a)] * 2)
        for whole, had in ((b, before[0]), (c, before[1])):
            self.assertEqual((len(self.guids(whole) & had), len(self.guids(whole))), (3, 4), "A, C and R keep their GlobalIds")
        self.assertEqual(len(a.IsDecomposedBy[0].RelatedObjects), 4, "the one they are made like is as it was")
        self.sound(cs)

    def test_shape_and_one_alone(self):
        model, cs, (a, b, c) = self.alike()
        first = cs.refs["new-1"]
        body = first.Representation.Representations[0].Items[0]
        body.Depth = 3.1
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-5", "ids": ["new-7"]}])
        self.assertIn("0 parts added, 0 removed, 0 moved and 1 changed", cs.notes[-1])
        depth = lambda w: next(p for p in core._ChangeSet.direct_parts(w) if p.Name == "A").Representation.Representations[0].Items[0].Depth  # noqa: E731
        self.assertEqual((depth(b), depth(c)), (3.1, 2.5))
        # Let go of the type, it is left alone, with the kind it had.
        cs.apply([{"tool": "release_assemblies", "ids": ["new-8"]}])
        self.assertEqual((c.IsTypedBy, len(a.IsTypedBy[0].RelatedObjects)), ((), 2))
        self.refused(cs, {"tool": "update_alike_assemblies", "id": "new-8"}, "has no type")
        self.refused(cs, {"tool": "update_alike_assemblies", "id": "new-5", "ids": ["new-8"]}, "is not another assembly")
        self.refused(cs, {"tool": "release_assemblies", "ids": ["new-8"]}, "no type to let go of")
        self.sound(cs)

    def test_made_by_hand_from_another_part(self):
        """Two rows grouped by themselves, the second with its last column named first: the parts say how they lie, not the placements."""
        model, cs = self.start(*([column("K", [i, 0]) for i in range(4)] + [column("K", [i, 5]) for i in range(4)] + [beam("R", [0, 0]), beam("R", [0, 5])]
                                 + [{"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4", "new-9"], "name": "One", "type_name": "Row"},
                                    {"tool": "create_assembly", "ids": ["new-8", "new-5", "new-6", "new-7", "new-10"], "name": "Two", "type_name": "Row"}]))
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-11"}])
        self.assertIn("0 of the 1 other", cs.notes[-1])
        cs.apply([{"tool": "delete_elements", "ids": ["new-3"], "confirm": True}, {"tool": "update_alike_assemblies", "id": "new-11", "confirm": True}])
        self.assertEqual(sorted(self.world(p)[0] for p in core._ChangeSet.direct_parts(cs.refs["new-12"]) if p.Name == "K"), [0, 1, 3])
        self.sound(cs)

    def test_a_wall_with_a_door(self):
        model, cs = self.start({"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                               {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                               column("P", [3, 1]), {"tool": "create_assembly", "ids": ["new-1", "new-3"], "name": "Unit", "type_name": "U"},
                               {"tool": "copy_elements", "ids": ["new-4"], "dx": 0, "dy": 8, "dz": 0})
        other = cs.refs["new-5"]
        wall = next(p for p in core._ChangeSet.direct_parts(other) if p.is_a("IfcWall"))
        door = wall.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement
        cs.apply([{"tool": "edit_element", "id": "new-2", "offset": 2.5}, {"tool": "create_opening", "wall_id": "new-1", "offset": 4.5, "width": 1, "height": 1.2, "sill": 0.9, "fill": "window", "name": "F"},
                  {"tool": "update_alike_assemblies", "id": "new-4"}])
        self.assertIn("0 parts added, 0 removed, 0 moved and 1 changed", cs.notes[-1])
        fills = {o.RelatedOpeningElement.HasFillings[0].RelatedBuildingElement.is_a(): o.RelatedOpeningElement.HasFillings[0].RelatedBuildingElement for o in wall.HasOpenings}
        self.assertEqual((sorted(fills), fills["IfcDoor"].GlobalId), (["IfcDoor", "IfcWindow"], door.GlobalId))
        self.assertEqual((self.world(fills["IfcDoor"])[:2], cs.container(fills["IfcWindow"]).Name), ([self.world(cs.refs["new-2"])[0], self.world(cs.refs["new-2"])[1] + 8], "Plan 0"))
        self.sound(cs)
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-4"}])
        self.assertIn("0 of the 1 other", cs.notes[-1], "alike now")

    def test_mirrored_wholes(self):
        """An assembly given to mirror_elements is mirrored part by part, with the assembly in it, and known as mirrored (1.80.0)."""
        import ifcopenshell.geom
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)

        def corners(e):
            v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
            return sorted({(round(v[i], 3) + 0.0, round(v[i + 1], 3) + 0.0, round(v[i + 2], 3) + 0.0) for i in range(0, len(v), 3)})
        model, cs = self.start({"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                               {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                               {"tool": "create_wall_framing", "id": "new-1", "name": "Frame"}, column("C", [7, 3], size=0.3), column("E", [2, 1]),
                               {"tool": "create_assembly", "ids": ["new-1", "new-3", "new-4", "new-5"], "name": "F", "type_name": "F"},
                               {"tool": "copy_elements", "ids": ["new-6"], "dx": 0, "dy": 0, "dz": 0})
        first, other = cs.refs["new-6"], cs.refs["new-7"]

        def leaves(whole):
            return [x for p in core._ChangeSet.direct_parts(whole) for x in (leaves(p) if p.is_a("IfcElementAssembly") else [p])]
        want = sorted((p.Name, sorted((x, -4 - y + 0.0, z) for x, y, z in corners(p))) for p in leaves(first))
        cs.apply([{"tool": "mirror_elements", "ids": [other.id()], "start": [0, -2], "end": [1, -2]}])
        got = sorted((p.Name, corners(p)) for p in leaves(other))
        self.assertEqual([n for n, _ in got], [n for n, _ in want])
        for (n, a), (_, b) in zip(got, want):
            self.assertLess(max(min(max(abs(p[k] - q[k]) for k in range(3)) for q in b) for p in a), 0.003, n)
        self.assertTrue(any("their own shapes are not mirrored" in n for n in cs.notes), cs.notes)
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-6"}])
        self.assertIn("0 of the 1 other", cs.notes[-1])
        self.assertIn("1 is mirrored", cs.notes[-1])
        self.assertEqual(sorted((p.Name, corners(p)) for p in leaves(other)), got)
        cs.apply([{"tool": "transform_elements", "ids": ["new-4"], "dx": 1, "dy": 1, "dz": 0}, {"tool": "update_alike_assemblies", "id": "new-6"}])
        self.assertEqual(next(self.world(p) for p in leaves(other) if p.Name == "C"), [8, -8, 0])
        self.sound(cs)

    def test_mirrored(self):
        """A copy whose parts were mirrored is made the mirror image again, not a turned copy (1.78.0)."""
        model, cs = self.start(column("A", [1, 1]), column("B", [4, 1]), column("C", [7, 3], size=0.3),
                               {"tool": "create_wall", "storey": "Plan 0", "start": [1, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                               {"tool": "create_opening", "wall_id": "new-4", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                               {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4"], "name": "F", "type_name": "F"},
                               {"tool": "copy_elements", "ids": ["new-6"], "dx": 0, "dy": 0, "dz": 0})
        other = cs.refs["new-7"]
        cs.apply([{"tool": "mirror_elements", "ids": [p.id() for p in core._ChangeSet.direct_parts(other)], "start": [0, -2], "end": [1, -2]}])
        lie = lambda: {p.Name: self.world(p) for p in core._ChangeSet.direct_parts(other)}  # noqa: E731
        was, guids = lie(), self.guids(other)
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-6"}])
        self.assertIn("0 of the 1 other", cs.notes[-1])
        self.assertIn("1 is mirrored", cs.notes[-1])
        self.assertEqual(lie(), was)
        cs.apply([{"tool": "transform_elements", "ids": ["new-3"], "dx": 1, "dy": 1, "dz": 0}, column("X", [3, 2]), {"tool": "add_to_assembly", "whole": "new-6", "ids": ["new-8"]},
                  {"tool": "edit_element", "id": "new-5", "offset": 2}, {"tool": "update_alike_assemblies", "id": "new-6"}])
        self.assertEqual(lie(), dict(was, C=[8, -8, 0], X=[3, -6, 0]))
        self.assertTrue(guids < self.guids(other))
        doors = sorted((d for d in model.by_type("IfcDoor")), key=lambda d: d.id())
        self.assertEqual([self.world(d)[1] for d in doors], [0, -4])
        middle = [sum(p[0] for p in cs.corners_in(d, core._cs_axes(None))) / len(cs.corners_in(d, core._cs_axes(None))) for d in doors]
        self.assertAlmostEqual(middle[0], middle[1], 2)
        self.sound(cs)

    def test_mirrored_flat(self):
        """The two inner walls of a flat, copied and mirrored: when the first is changed its walls lie as well on a moved copy as on a mirror
        image, and the way they run tells that it is one. A door that states its hand itself opens the other way in it (1.127.0)."""
        def wall(name, start, end):
            return {"tool": "create_wall", "storey": "Plan 0", "start": start, "end": end, "thickness": 0.1, "height": 2.7, "name": name}

        def door(wall_id, offset, name, operation=None):
            return {"tool": "create_opening", "wall_id": wall_id, "offset": offset, "width": 0.8, "height": 2.1, "sill": 0, "fill": "door", "name": name, "operation": operation}
        model, cs = self.start(wall("Long", [5, 0], [5, 6]), wall("Short", [5, 3], [8, 3]), door("new-1", 0.5, "D", "SINGLE_SWING_LEFT"), door("new-2", 1, "E"),
                               {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "Flat 1", "type_name": "Flat"},
                               {"tool": "copy_elements", "ids": ["new-5"], "dx": 0, "dy": 0, "dz": 0},
                               {"tool": "mirror_elements", "ids": ["new-6"], "start": [8, 0], "end": [8, 6]})
        other = cs.refs["new-6"]
        inside = lambda e: core._ChangeSet.direct_parts(e) + [f.RelatedBuildingElement for p in core._ChangeSet.direct_parts(e) for r in p.HasOpenings for f in r.RelatedOpeningElement.HasFillings]  # noqa: E731
        by = lambda e: {x.Name: x for x in inside(e)}  # noqa: E731
        self.assertEqual([by(x)["D"].OperationType for x in (cs.refs["new-5"], other)], ["SINGLE_SWING_LEFT", "SINGLE_SWING_RIGHT"])
        cs.apply([{"tool": "update_alike_assemblies", "id": "new-5"}])
        self.assertIn("0 of the 1 other", cs.notes[-1], "alike as they are")
        cs.apply([{"tool": "transform_elements", "ids": ["new-2"], "dx": 0, "dy": 0.5, "dz": 0}, {"tool": "update_alike_assemblies", "id": "new-5"}])
        self.assertIn("1 is mirrored", cs.notes[-1])

        def spots(whole, flip):
            out = {}
            for name, e in by(whole).items():
                pts = cs.corners_in(e, core._cs_axes(None))
                xs = [16 - p[0] if flip else p[0] for p in pts]
                out[name] = [round(v, 3) for v in (min(xs), max(xs), min(p[1] for p in pts), max(p[1] for p in pts))]
            return out
        self.assertEqual(spots(other, True), spots(cs.refs["new-5"], False))
        self.assertEqual(by(other)["D"].OperationType, "SINGLE_SWING_RIGHT")
        self.sound(cs)

    def test_own_doors(self):
        """A door or window that only a copy has goes with its opening when the copy is made alike, moved or mirrored, is counted as removed
        and needs confirm; an opening of its own without one just goes (1.127.1)."""
        wall = {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"}

        def door(wall_id, offset, name, fill="door"):
            return {"tool": "create_opening", "wall_id": wall_id, "offset": offset, "width": 0.8, "height": 1.2, "sill": 0.6 if fill == "window" else 0, "fill": fill, "name": name}
        for mirrored in (False, True):
            model, cs = self.start(wall, door("new-1", 1, "D"), column("P", [2, 1]), {"tool": "create_assembly", "ids": ["new-1", "new-3"], "name": "A", "type_name": "U"},
                                   {"tool": "copy_elements", "ids": ["new-4"], "dx": 0, "dy": 8, "dz": 0})
            other = cs.refs["new-5"]
            if mirrored:
                cs.apply([{"tool": "mirror_elements", "ids": ["new-5"], "start": [0, 6], "end": [6, 6]}])
            own = lambda: next(p for p in core._ChangeSet.direct_parts(other) if p.is_a("IfcWall"))  # noqa: E731
            was = self.guids(other)
            cs.apply([door(own().id(), 3, "Own door"), door(own().id(), 4.5, "Own window", "window")])
            with self.assertRaisesRegex(core.DataspatiumError, "2 parts that .* does not have would be deleted"):
                cs.apply([{"tool": "update_alike_assemblies", "id": "new-4"}])
            cs.apply([{"tool": "update_alike_assemblies", "id": "new-4", "confirm": True}])
            self.assertIn("0 parts added, 2 removed, 0 moved and 1 changed", cs.notes[-1])
            self.assertEqual("mirrored" in cs.notes[-1], mirrored)
            self.assertEqual({d["name"] for d in cs.deleted} & {"Own door", "Own window"}, {"Own door", "Own window"})
            self.assertEqual([(d.Name, len(d.FillsVoids)) for d in model.by_type("IfcDoor") + model.by_type("IfcWindow")], [("D", 1), ("D", 1)])
            self.assertEqual((len(model.by_type("IfcOpeningElement")), self.guids(other)), (2, was))
            cs.apply([door(own().id(), 3, "Hole", None), {"tool": "update_alike_assemblies", "id": "new-4"}])
            self.assertIn("0 removed, 0 moved and 1 changed", cs.notes[-1], "an empty opening is no part")
            self.assertEqual((len(own().HasOpenings), len(model.by_type("IfcOpeningElement"))), (1, 2))
            self.sound(cs)

    def test_deleted_with_doors(self):
        """An assembly deleted takes the doors in its walls, and an opening deleted itself what fills it; parts that are kept keep theirs (1.127.1)."""
        wall = {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"}
        door = {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.8, "height": 2.1, "sill": 0, "fill": "door", "name": "D"}
        left = lambda m: [len(m.by_type(c)) for c in ("IfcWall", "IfcOpeningElement", "IfcDoor")]  # noqa: E731
        for contents, want in ((None, [0, 0, 0]), ("delete", [0, 0, 0]), ("move", [1, 1, 1])):
            model, cs = self.start(wall, door, {"tool": "create_assembly", "ids": ["new-1"], "name": "A", "type_name": "U"}, {"tool": "delete_elements", "ids": ["new-3"], "confirm": True, "contents": contents})
            self.assertEqual(left(model), want, contents)
            self.sound(cs)
        model, cs = self.start(wall, door)
        opening = cs.refs["new-2"].FillsVoids[0].RelatingOpeningElement
        cs.apply([{"tool": "delete_elements", "ids": [opening.id()], "confirm": True}])
        self.assertEqual(left(model), [1, 0, 0])
        self.sound(cs)

    def test_copy_to_storeys(self):
        """An assembly over two storeys copied to another: each part stands as far from the whole's storey as the original (1.78.0)."""
        model, cs = self.start({"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 3", "elevation": 9}], "grid": None}, column("A", [1, 1]), column("B", [1, 1], "Plan 1"),
                               {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                               {"tool": "create_opening", "wall_id": "new-3", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                               {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3"], "name": "Tower"},
                               {"tool": "copy_elements", "ids": ["new-5"], "dx": 0, "dy": 0, "dz": 0, "storeys": ["Plan 2", "Plan 3"]})
        homes = lambda ref: {p.Name: cs.container(p).Name for p in core._ChangeSet.direct_parts(cs.refs[ref])}  # noqa: E731
        self.assertEqual(homes("new-5"), {"A": "Plan 0", "B": "Plan 1", "W": "Plan 1"})
        self.assertEqual(homes("new-6"), {"A": "Plan 2", "B": "Plan 3", "W": "Plan 3"})
        self.assertEqual(homes("new-7"), {"A": "Plan 3", "B": "Plan 3", "W": "Plan 3"})
        self.assertEqual(sorted(cs.container(d).Name for d in model.by_type("IfcDoor")), ["Plan 1", "Plan 3", "Plan 3"])
        self.assertTrue(any("no storey lies 3 m over" in n for n in cs.notes), cs.notes)
        self.sound(cs)


if __name__ == "__main__":
    unittest.main()
