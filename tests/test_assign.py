# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of assign's container (catalogue 1.48.0, P-111), in IFC2X3, IFC4 and IFC 4.3.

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
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.schema  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

WALL = {"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W"}


class AssignContainerTest(unittest.TestCase):
    def apply(self, model, *steps):
        core.ChangeSet(model).apply([dict(s) for s in steps])

    def test_building_site_and_storey(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}, WALL,
                           {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2, "sill": 0, "fill": "door", "name": "D"})
                wall, building = model.by_type("IfcWall")[0], model.by_type("IfcBuilding")[0]
                stood = core._cs_placement(wall.ObjectPlacement)
                step = {"tool": "assign", "ids": [wall.id()], "storey": None, "material": None}
                for to in (building, model.by_type("IfcSite")[0], next(s for s in model.by_type("IfcBuildingStorey") if s.Name == "Plan 1")):
                    self.apply(model, {**step, "container": to.GlobalId})
                    self.assertEqual([el.get_container(wall), core._cs_placement(wall.ObjectPlacement)], [to, stood])
                    self.assertEqual(rule_errors(model), [])
                self.apply(model, {**step, "container": building.Name or building.id(), "material": "Concrete"})
                self.assertEqual([el.get_container(wall), el.get_material(wall).Name], [building, "Concrete"])
                opening = model.by_type("IfcOpeningElement")[0]
                for fields, why in (({"container": model.by_type("IfcProject")[0].id()}, "contains no elements"), ({"container": building.id(), "storey": "Plan 1"}, "not both"),
                                    ({"container": building.id(), "ids": [opening.id()]}, "is an opening"), ({}, "give a storey or another container"), ({"container": "Nowhere"}, "no spatial element")):
                    with self.assertRaisesRegex(core.ModelOpsError, why):
                        self.apply(model, {**step, **fields})

    def test_a_standard_case_keeps_its_usage(self):
        """A wall or a beam of a StandardCase class has its new material as a layer or a profile of a usage, which the schema wants of it, and its type keeps its own."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
                           {"tool": "define_type", "kind": "wall", "name": "Y", "layers": [{"material": "Brick", "thickness": 0.12}, {"material": "Wool", "thickness": 0.08}]}, {**WALL, "type": "new-1"})
                wall = ifcopenshell.util.schema.reassign_class(model, model.by_type("IfcWall")[0], "IfcWallStandardCase")
                before, kind = el.get_material(wall), el.get_type(wall)
                self.assertEqual((before.is_a(), rule_errors(model)), ("IfcMaterialLayerSetUsage", []))
                lying, theirs = list(before)[1:], el.get_material(kind)
                self.apply(model, {"tool": "assign", "ids": [wall.id()], "storey": None, "material": "Concrete"})
                usage = el.get_material(wall)
                self.assertEqual((usage.is_a(), list(usage)[1:], rule_errors(model)), ("IfcMaterialLayerSetUsage", lying, []))
                self.assertEqual([(x.Material.Name, round(x.LayerThickness * core.ChangeSet(model).scale, 6)) for x in usage.ForLayerSet.MaterialLayers], [("Concrete", 0.2)])
                self.assertEqual((el.get_material(kind), [x.Material.Name for x in theirs.MaterialLayers]), (theirs, ["Brick", "Wool"]))
                if schema != "IFC4":  # the only one with a beam of a StandardCase
                    continue
                profile = model.create_entity("IfcRectangleProfileDef", "AREA", "P", None, 0.1, 0.2)
                old = model.create_entity("IfcMaterialProfileSet", MaterialProfiles=[model.create_entity("IfcMaterialProfile", Name="Whole", Material=model.create_entity("IfcMaterial", "Pine"), Profile=profile)])
                beam = model.create_entity("IfcBeamStandardCase", ifcopenshell.guid.new(), Name="B")
                core.ChangeSet(model).associate(beam, model.create_entity("IfcMaterialProfileSetUsage", old, 8))
                self.apply(model, {"tool": "assign", "ids": [beam.id()], "storey": None, "material": "Steel"})
                usage = el.get_material(beam)
                one = usage.ForProfileSet.MaterialProfiles[0]
                self.assertEqual((usage.is_a(), usage.CardinalPoint, one.Name, one.Material.Name, one.Profile), ("IfcMaterialProfileSetUsage", 8, "Whole", "Steel", profile))


if __name__ == "__main__":
    unittest.main()
