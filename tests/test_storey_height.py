# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of a storey's height where the file gives it by the placement alone, as IFC 4.3 does (1.78.0)."""

import unittest

from test_core import base_model, core


class StoreyHeightTest(unittest.TestCase):
    def test_over_the_building(self):
        """Without Elevation a storey's height is its placement's over its building's, not over the world's zero."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}])
        building = model.by_type("IfcBuilding")[0]
        building.ObjectPlacement = model.createIfcLocalPlacement(None, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 52.0))))
        storeys = {s.Name: s for s in model.by_type("IfcBuildingStorey")}
        for s, z in ((storeys["Plan 1"], 0.0), (storeys["Plan 2"], 3.0)):
            s.Elevation = None
            s.ObjectPlacement = model.createIfcLocalPlacement(building.ObjectPlacement, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, z / cs.scale))))
        self.assertEqual([s["elevation"] for s in core.topology(model)], [0.0, 3.0])
        self.assertAlmostEqual(cs.storey_height(storeys["Plan 1"]), 3.0)
        storeys["Plan 1"].Elevation = 0.0  # one of them with the attribute: measured against the same zero
        self.assertAlmostEqual(cs.storey_height(storeys["Plan 1"]), 3.0)
        self.assertEqual(cs.storey(None).Name, "Plan 1")


if __name__ == "__main__":
    unittest.main()
