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


if __name__ == "__main__":
    unittest.main()
