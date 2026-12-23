# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of nest_elements and move_spatial (catalogue 1.48.0) in IFC2X3, IFC4 and IFC 4.3.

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
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def wall(storey, name, y=0):
    return {"tool": "create_wall", "storey": storey, "start": [0, y], "end": [6, y], "thickness": 0.2, "height": 3, "name": name}


def at(e):
    return [round(c, 6) for c in core._cs_placement(e.ObjectPlacement)[3]]


class TreeTest(unittest.TestCase):
    def apply(self, model, *steps):
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in steps])
        return cs

    def refused(self, model, why, step):
        before = model.to_string()
        with self.assertRaisesRegex(core.ModelOpsError, why):
            self.apply(model, step)
        self.assertEqual(model.to_string(), before)

    def named(self, model, name):
        return next(e for e in model.by_type("IfcProduct") if e.Name == name)

    def test_nest(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 1}], "grid": None}, *[wall("Plan 1", n, 5 * i) for i, n in enumerate("ABCD")])
                a, b, c, d = (self.named(model, n) for n in "ABCD")
                where = {n: at(self.named(model, n)) for n in "ABCD"}
                nest = {"tool": "nest_elements", "ids": [c.id(), b.id()], "host": a.id()}
                self.apply(model, nest)
                rel, = a.IsNestedBy
                self.assertEqual([x.Name for x in rel.RelatedObjects], ["C", "B"])
                self.assertEqual([b.ContainedInStructure[0].RelatingStructure.Name, b.ObjectPlacement.PlacementRelTo], ["Plan 1", a.ObjectPlacement])
                self.assertEqual({n: at(self.named(model, n)) for n in "ABCD"}, where)
                self.assertEqual(rule_errors(model), [])
                self.refused(model, "nested in IfcWall", nest)
                self.refused(model, "the host or what the host belongs to", {**nest, "ids": [a.id()], "host": b.id()})
                self.refused(model, "nested in no element", {**nest, "ids": [d.id()], "host": None})
                cs = self.apply(model, {"tool": "copy_elements", "ids": [a.id()], "dx": 0, "dy": 30})
                twin = next(e for e in model.by_type("IfcWall") if at(e) == [0, 30, 1])
                self.assertEqual([len(model.by_type("IfcWall")), [x.Name[:1] for x in twin.IsNestedBy[0].RelatedObjects], [at(x)[1] for x in twin.IsNestedBy[0].RelatedObjects]], [7, ["C", "B"], [40, 35]], cs.notes)
                self.assertEqual(len(a.IsNestedBy[0].RelatedObjects), 2)
                self.apply(model, {**nest, "ids": [c.id()], "host": d.id()}, {**nest, "ids": [b.id()], "host": None})
                self.assertEqual([len(a.IsNestedBy), d.IsNestedBy[0].RelatedObjects, b.ContainedInStructure[0].RelatingStructure.Name, at(b)], [0, (c,), "Plan 1", where["B"]])
                self.assertEqual(rule_errors(model), [])
                self.apply(model, {"tool": "delete_elements", "ids": [d.id()], "confirm": True})
                self.assertNotIn("C", [w.Name for w in model.by_type("IfcWall") if at(w)[1] < 30])
                self.assertEqual(rule_errors(model), [])

    def test_nested_in_a_storey(self):
        """An element is in the spatial structure unless it is a part of a whole (SPS007), also when it is nested, moved with its host, copied
        to another storey, or left when a storey goes; one that an earlier version took out of it is put back."""
        for schema in SCHEMAS[1:]:
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}, *[wall("Plan 1", n, 5 * i) for i, n in enumerate("ABC")])
                a, b, c = (self.named(model, n) for n in "ABC")
                where = lambda *es: [e.ContainedInStructure[0].RelatingStructure.Name if e.ContainedInStructure else None for e in es]  # noqa: E731
                nest = {"tool": "nest_elements", "ids": [b.id()], "host": a.id()}
                self.apply(model, nest, {**nest, "ids": [c.id()], "host": b.id()})
                self.assertEqual(where(a, b, c), ["Plan 1"] * 3)
                self.apply(model, {"tool": "assign", "ids": [a.id()], "storey": None, "container": "Plan 2", "material": None})
                self.assertEqual(where(a, b, c), ["Plan 2"] * 3)
                self.apply(model, {"tool": "copy_elements", "ids": [a.id()], "dx": 0, "dy": 30, "dz": 0, "storeys": ["Plan 1"]})
                self.assertEqual(sorted(where(*model.by_type("IfcWall"))), ["Plan 1"] * 3 + ["Plan 2"] * 3)
                self.apply(model, {"tool": "delete_elements", "ids": [next(s for s in model.by_type("IfcBuildingStorey") if s.Name == "Plan 1").id()], "confirm": True, "contents": "move", "container": "Plan 2"})
                self.assertEqual(where(*model.by_type("IfcWall")), ["Plan 2"] * 6)
                self.assertEqual(sorted(len(e.Nests) for e in model.by_type("IfcWall")), [0, 0, 1, 1, 1, 1])
                rel = b.ContainedInStructure[0]
                rel.RelatedElements = [x for x in rel.RelatedElements if x not in (b, c)]
                cs = self.apply(model, nest)
                self.assertEqual((where(a, b, c), sum("was in no storey" in n for n in cs.notes)), (["Plan 2"] * 3, 1), cs.notes)
                self.refused(model, "nested in IfcWall", nest)
                self.apply(model, {**nest, "host": None})
                self.assertEqual((where(b, c), len(b.Nests), len(c.Nests)), (["Plan 2"] * 2, 0, 1))
                self.assertEqual(rule_errors(model), [])

    def test_nest_ifc2x3(self):
        model = base_model("IFC2X3")
        self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, wall("Plan 1", "A"), wall("Plan 1", "B", 5))
        self.refused(model, "create_assembly", {"tool": "nest_elements", "ids": [self.named(model, "B").id()], "host": self.named(model, "A").id()})

    def village(self, schema):
        model = base_model(schema)
        steps = [{"tool": "create_site", "name": "Plot 2", "at": [100, 0], "elevation": None, "rotation": None}] if schema != "IFC2X3" else []
        self.apply(model, *steps, {"tool": "create_building", "name": "East", "site": None, "at": [50, 0], "elevation": 2, "rotation": 90},
                   {"tool": "create_storeys_and_grid", "building": "East", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 9", "elevation": 27}], "grid": None},
                   {"tool": "create_building", "name": "West", "site": None, "at": [0, 0], "elevation": 0, "rotation": 0},
                   {"tool": "create_storeys_and_grid", "building": "West", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, wall("East/Plan 9", "W"), wall("East/Plan 9", "L"))
        loose = self.named(model, "L")
        core.ChangeSet(model).reparent(loose, self.named(model, "East").ObjectPlacement)  # as another program may place it
        return model

    def test_move_storey(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.village(schema)
                step, guid, w = {"tool": "move_spatial", "id": "East/Plan 9", "parent": "West"}, self.named(model, "Plan 9").GlobalId, at(self.named(model, "W"))
                self.refused(model, "a storey named 'Plan 1' already", {**step, "id": "East/Plan 1"})
                self.refused(model, "does not put IfcBuildingStorey under IfcProject", {**step, "parent": None})
                self.refused(model, "in it", {"tool": "move_spatial", "id": "East", "parent": "East/Plan 1"})
                self.refused(model, "already", {**step, "parent": "East"})
                self.apply(model, step)
                storey = self.named(model, "Plan 9")
                self.assertEqual([storey.GlobalId, storey.Decomposes[0].RelatingObject.Name, at(storey)[2], at(self.named(model, "W")), at(self.named(model, "L"))], [guid, "West", 29, w, w])
                if schema != "IFC4X3_ADD2":
                    self.assertAlmostEqual(storey.Elevation, 29.0)
                self.assertEqual(rule_errors(model), [])
                model = self.village(schema)
                cs = self.apply(model, {**step, "keep_place": False})
                self.assertEqual([at(self.named(model, n)) for n in ("Plan 9", "W", "L")], [[0, 0, 27]] * 3, cs.notes)
                self.assertEqual(core._cs_placement(self.named(model, "L").ObjectPlacement)[0], core._cs_placement(self.named(model, "W").ObjectPlacement)[0])
                self.assertEqual(rule_errors(model), [])

    def test_move_building_and_site(self):
        model = self.village("IFC4")
        first = next(s for s in model.by_type("IfcSite") if s.Name != "Plot 2")
        self.apply(model, {"tool": "move_spatial", "id": "East", "parent": "Plot 2", "keep_place": False}, {"tool": "move_spatial", "id": "Plot 2", "parent": first.GlobalId},
                   {"tool": "move_spatial", "id": "West", "parent": "East"})
        east, west = self.named(model, "East"), self.named(model, "West")
        self.assertEqual([at(east), at(west), west.CompositionType, self.named(model, "Plot 2").CompositionType], [[150, 0, 2], [0, 0, 0], "PARTIAL", "PARTIAL"])
        self.assertEqual(rule_errors(model), [])
        self.apply(model, {"tool": "move_spatial", "id": "West", "parent": "project"})
        self.assertEqual([west.CompositionType, west.ObjectPlacement.PlacementRelTo, at(west)], ["ELEMENT", None, [0, 0, 0]])
        self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
