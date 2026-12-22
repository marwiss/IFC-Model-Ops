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
import ifcopenshell.util.element as el  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
