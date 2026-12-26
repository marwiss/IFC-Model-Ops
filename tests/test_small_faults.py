# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small faults mended together: why a volume could not be counted, copies that a later step moves, a wall type's deprecated kinds, and a cost item of a
whole with its parts (P-2653, P-2664, P-2656)."""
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
from test_core import rule_errors  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402

LIE = "the copies lie where"


def post(name, x):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcMember", "name": name, "at": [x, 2], "z": 0, "shape": {"profile": "rectangle", "x": 0.1, "y": 0.1, "depth": 3}}


class SmallFaultsTest(unittest.TestCase):
    def test_why_a_volume_could_not_be_counted(self):
        model = house("IFC4X3")
        w = run(model, wall((0, 0), (4, 0))).refs["new-1"]
        with self.assertNoLogs("ifc_model_ops"):
            self.assertIsNotNone(core.ChangeSet.solid_volume(w))
        w.Representation = None
        with self.assertLogs("ifc_model_ops", "WARNING") as log:
            self.assertIsNone(core.ChangeSet.solid_volume(w))
        self.assertIn("the volume of IfcWall #%d could not be counted: " % w.id(), log.output[0])

    def test_copies_that_are_moved_next(self):
        copy = {"tool": "copy_elements", "ids": ["new-1"]}
        for more, said in ((), True), (({"tool": "transform_elements", "ids": ["new-2"], "dx": 3, "dy": 0, "dz": 0},), False), (({"tool": "delete_elements", "ids": ["new-2"], "confirm": True},), False), \
                (({"tool": "transform_elements", "ids": ["new-1"], "dx": 3, "dy": 0, "dz": 0},), False):
            with self.subTest([x["tool"] for x in more]):
                cs = run(house("IFC4X3"), post("Post", 1), copy, *more)
                self.assertEqual(any(LIE in n for n in cs.notes), said, cs.notes)

    def test_the_kinds_of_a_wall_type(self):
        kinds = {s: core._cs_type_values(house(s), "IfcWallType", None) for s in ("IFC2X3", "IFC4", "IFC4X3")}
        self.assertNotIn("ELEMENTEDWALL", kinds["IFC4"])
        for s in ("IFC4", "IFC4X3"):
            self.assertFalse({"STANDARD", "POLYGONAL"} & set(kinds[s]))
            self.assertIn("SOLIDWALL", kinds[s])
        self.assertIn("STANDARD", kinds["IFC2X3"])

    def test_a_wall_type_takes_no_deprecated_kind(self):
        """ELEMENTEDWALL, which IFC4 deprecates (IFC102), is refused for a type that is made and for one that is changed, and IFC4X3 takes it (P-2675)."""
        make = {"tool": "create_type", "ifc_class": "IfcWallType", "name": "T", "predefined_type": "ELEMENTEDWALL"}
        layered = {"tool": "define_type", "kind": "wall", "name": "T", "predefined_type": "ELEMENTEDWALL", "layers": [{"material": "Wood", "thickness": 0.2}]}
        change = {"tool": "edit_type", "id": "new-1", "predefined_type": "ELEMENTEDWALL"}
        for schema, takes in (("IFC4", False), ("IFC4X3", True)):
            self.assertEqual("ELEMENTEDWALL" in core._cs_type_values(house(schema), "IfcWallType", None), takes)
            for steps in ([make], [layered], [dict(layered, predefined_type="SOLIDWALL"), change]):
                with self.subTest(schema=schema, steps=[x["tool"] for x in steps]):
                    if takes:
                        self.assertEqual(run(house(schema), *steps).refs["new-1"].PredefinedType, "ELEMENTEDWALL")
                    else:
                        with self.assertRaisesRegex(core.ModelOpsError, "ELEMENTEDWALL"):
                            run(house(schema), *steps)

    # The cases of the app's own test of the rule (data/counted-once, object-parts.test.js), so that the two answer alike.
    def test_the_rule_of_the_app(self):
        def e(i, cls, parent, volume=None, body=True):
            return {"id": i, "cls": cls, "parent": parent, "body": body, "volume": volume}
        for rows, want, unsure in (([e(1, "IfcBeam", None, 1), e(2, "IfcReinforcingBar", 1, 0.01)], {}, set()),
                                   ([e(1, "IfcWall", None, 2), e(2, "IfcElementAssembly", 1, body=False), e(3, "IfcMember", 2, 0.3)], {2: [3]}, set()),
                                   ([e(1, "IfcWallStandardCase", None, 2), e(2, "IfcElementAssembly", 1, body=False), e(3, "IfcSlab", 2, 1.9)], {1: [2], 2: [3]}, set()),
                                   ([e(1, "IfcCurtainWall", None, body=False), e(2, "IfcPlate", 1, 1)], {1: [2]}, set()),
                                   ([e(1, "IfcCurtainWall", None), e(2, "IfcPlate", 1, 1)], {1: [2]}, {1}),
                                   ([e(1, "IfcWall", None, 2), e(2, "IfcPlate", 1, body=False)], {}, set()),
                                   ([e(1, "IfcDoor", None, body=False), e(2, "IfcDiscreteAccessory", 1, 0.1)], {1: [2]}, set())):
            self.assertEqual(core._counted_in_parts(rows), (want, unsure))
        self.assertEqual([sorted(core._left_out(ids, {1: [2, 3]})) for ids in ([1, 2, 3], [1, 2], [2, 3], [1])], [[1], [2], [], []])
        self.assertEqual([sorted(core._left_out(ids, {1: [2], 2: [3, 4]})) for ids in ([1, 3, 4], [1, 2, 3, 4], [1, 3])], [[1], [1, 2], [3]])

    def cost(self, schema, steps, *assigned, name="NetVolume"):
        """A cost item given elements in turn: what it counts, sorted, the elements it covers, and the notes."""
        model = house(schema)
        cs = run(model, *steps, {"tool": "create_cost_schedule", "name": "Costs"}, {"tool": "create_cost_item", "name": "Work"},
                 *(dict({"tool": "assign_cost", "item": "Work", "ids": ids}, **({"quantity_name": name} if name else {}), **more) for ids, name, more in
                   ((a, name, {}) if isinstance(a, list) else (a["ids"], None, {"remove": True}) for a in assigned)))
        item, = model.by_type("IfcCostItem")
        self.assertEqual(rule_errors(model), [])
        return sorted(round(q[3], 4) for q in item.CostQuantities or ()), len({o.id() for r in item.Controls for o in r.RelatedObjects}), " | ".join(n for n in cs.notes if "cost item" in n)

    @staticmethod
    def part(name, cls, y, thick, **more):
        return {"tool": "create_element", "storey": None, "ifc_class": cls, "name": name, "at": [2, y], "z": 0, "part_of": "new-1", "shape": {"profile": "rectangle", "x": 4, "y": thick, "depth": 2.5}, **more}

    @staticmethod
    def volumes(*values):
        return [{"tool": "set_quantities", "ids": ["new-%d" % i], "qto": "Own_Volumes", "method": "said", "quantities": {"Volume": {"kind": "volume", "value": v}}} for i, v in values]

    def test_a_cost_of_a_wall_and_its_parts(self):
        """A wall 4 x 0.2 x 2.5, 2 m3, with two parts that fill it and a cladding beside them."""
        steps = [dict(wall((0, 0), (4, 0)), height=2.5), self.part("A", "IfcBuildingElementPart", -0.05, 0.1), self.part("B", "IfcBuildingElementPart", 0.05, 0.1), self.part("Cladding", "IfcCovering", 0.11, 0.02, predefined_type="CLADDING")]
        steps += self.volumes((1, 2), (2, 1.1), (3, 0.85), (4, 0.2))
        every = ["new-1", "new-2", "new-3", "new-4"]
        for schema in ("IFC4", "IFC4X3"):
            for turns in ([every], [["new-1"], every[1:]], [every[1:], ["new-1"]], [["new-1", "new-2"], every[2:]]):
                with self.subTest(schema, turns=turns):
                    got, n, said = self.cost(schema, steps, *turns, name="Volume")
                    self.assertEqual((got, n), ([0.2, 0.85, 1.1], 4), said)
                    self.assertIn("by the parts that make it up", said)
        got, n, said = self.cost("IFC4X3", steps, ["new-1", "new-2", "new-4"], name="Volume")
        self.assertEqual((got, n), ([0.2, 2.0], 3), "one part of two, and the cladding")
        self.assertIn("not the parts of it that are there", said)
        got, n, said = self.cost("IFC4X3", steps, every, {"ids": ["new-3"]}, name="Volume")
        self.assertEqual((got, n), ([0.2, 2.0], 3), "a part taken off the item gives the wall back")
        self.assertEqual(self.cost("IFC4X3", steps, every[1:], name="Volume"), ([0.2, 0.85, 1.1], 3, ""), "parts without their whole count each, and nothing is said")

    def test_parts_that_are_added(self):
        steps = [dict(wall((0, 0), (4, 0)), height=2.5), self.part("Panel", "IfcPlate", 0.11, 0.02), self.part("Bar", "IfcDiscreteAccessory", 0, 0.01)] + self.volumes((1, 2), (2, 0.2), (3, 0.1))
        self.assertEqual(self.cost("IFC4X3", steps, ["new-1", "new-2", "new-3"], name="Volume"), ([0.1, 0.2, 2.0], 3, ""), "a plate that is a tenth of the wall is no wall")

    def test_an_assembly_is_its_parts(self):
        weigh = [{"tool": "set_quantities", "ids": ["new-%d" % i], "qto": "Own_Weights", "method": "weighed", "quantities": {"Weight": {"kind": "weight", "value": v}}} for i, v in ((1, 10), (2, 20), (3, 31))]
        steps = [post("A", 1), post("B", 2), {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "Frame"}, *weigh]
        got, n, said = self.cost("IFC4", steps, ["new-3"], ["new-1", "new-2"], name="Weight")
        self.assertEqual((got, n), ([10.0, 20.0], 3), said)
        self.assertNotIn("not known", said)

    def test_what_cannot_be_told(self):
        """Without a volume to compare the parts are taken for the wall, as in the app, and the report says so."""
        model = house("IFC4X3")
        cs = run(model, dict(wall((0, 0), (4, 0)), height=2.5), self.part("A", "IfcBuildingElementPart", 0, 0.1), *self.volumes((2, 0.1)),
                 *({"tool": "set_quantities", "ids": ["new-%d" % i], "qto": "Own_Weights", "method": "weighed", "quantities": {"Weight": {"kind": "weight", "value": i}}} for i in (1, 2)))
        w = cs.refs["new-1"]
        for r in [r for r in w.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.Name == "Qto_WallBaseQuantities"]:
            r.RelatingPropertyDefinition.Quantities = [q for q in r.RelatingPropertyDefinition.Quantities if not q.is_a("IfcQuantityVolume")]
        for r in w.Representation.Representations:
            if r.RepresentationIdentifier == "Body":
                r.Items = [model.createIfcFacetedBrep(model.createIfcClosedShell([model.createIfcFace([model.createIfcFaceOuterBound(model.createIfcPolyLoop([model.createIfcCartesianPoint(p) for p in ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))]), True)])]))]
        self.assertIsNone(core.ChangeSet(model).own_volume(w))
        cs = run(model, {"tool": "create_cost_schedule", "name": "Costs"}, {"tool": "create_cost_item", "name": "Work"},
                 {"tool": "assign_cost", "item": "Work", "ids": [w.GlobalId, w.IsDecomposedBy[0].RelatedObjects[0].GlobalId], "quantity_name": "Weight"})
        self.assertEqual([q[3] for q in model.by_type("IfcCostItem")[0].CostQuantities], [2.0], cs.notes)
        self.assertTrue(any("is not known, so its parts were taken to be all of it" in n for n in cs.notes), cs.notes)

    def later(self, steps, ids, name, *more):
        """A model with a cost item that counts ids, then a change set of its own: what the item counts, and the notes of the later one."""
        model = house("IFC4X3")
        cs = run(model, *steps, {"tool": "create_cost_schedule", "name": "Costs"}, {"tool": "create_cost_item", "name": "Work"}, {"tool": "assign_cost", "item": "Work", "ids": ids, "quantity_name": name})
        guid = {r: e.GlobalId for r, e in cs.refs.items()}
        notes = run(model, *({k: [guid[i] for i in v] if k == "ids" else guid.get(v, v) if isinstance(v, str) else v for k, v in m.items()} for m in more)).notes
        self.assertEqual(rule_errors(model), [])
        return sorted(round(q[3], 4) for q in model.by_type("IfcCostItem")[0].CostQuantities or ()), " | ".join(n for n in notes if "cost item" in n)

    def test_a_cost_of_what_is_deleted(self):
        """P-2676: what a deleted element was counted in or for is counted itself, and the report says that the item changed."""
        gone = lambda *ids: {"tool": "delete_elements", "ids": list(ids), "confirm": True}  # noqa: E731
        steps = [dict(wall((0, 0), (4, 0)), height=2.5), self.part("A", "IfcBuildingElementPart", -0.05, 0.1), self.part("B", "IfcBuildingElementPart", 0.05, 0.1)] + self.volumes((1, 2), (2, 1.1), (3, 0.85))
        every = ["new-1", "new-2", "new-3"]
        for away, want in ((("new-2",), [0.85]), (("new-2", "new-3"), [2.0])):
            got, said = self.later(steps, every, "Volume", gone(*away))
            self.assertEqual(got, want, said)
            self.assertIn("counted without what was deleted", said)
        got, said = self.later([post("A", 1)] + self.volumes((1, 2)), ["new-1"], "Volume", gone("new-1"))
        self.assertEqual(got, [])
        self.assertIn("has no quantity left", said)

    def test_a_cost_of_a_new_shape(self):
        """A quantity the core measures follows the shape; one of a person's own is told to be of the old shape, and not when only the name changes."""
        steps = [dict(wall((0, 0), (4, 0)), height=2.5)] + self.volumes((1, 2))
        higher = {"tool": "edit_element", "id": "new-1", "height": 3.0}
        self.assertEqual(self.later(steps, ["new-1"], "NetVolume", higher), ([2.4], ""))
        got, said = self.later(steps, ["new-1"], "Volume", higher)
        self.assertEqual(got, [2.0])
        self.assertIn("by quantities of the old shape (Volume)", said)
        for same in ({"tool": "edit_element", "id": "new-1", "name": "Other"}, {"tool": "transform_elements", "ids": ["new-1"], "dx": 1, "dy": 0, "dz": 0}):
            self.assertEqual(self.later(steps, ["new-1"], "Volume", same), ([2.0], ""))
        again = self.volumes((1, 2.4))[0]
        self.assertEqual(self.later(steps, ["new-1"], "Volume", higher, again), ([2.4], ""))


if __name__ == "__main__":
    unittest.main()
