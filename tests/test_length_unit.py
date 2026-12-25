# SPDX-License-Identifier: AGPL-3.0-or-later
"""A model whose unit of length cannot be read is not changed until set_units names one, and one that names none counts in metres and says so (1.147.0)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
import ifc_model_ops as core  # noqa: E402

from test_core import base_model  # noqa: E402

STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}
WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3, "name": "V1"}
NOTE = "the file names no unit of length, so its numbers are taken for metres"


def length_units(model):
    return [u for u in model.by_type("IfcProject")[0].UnitsInContext.Units if getattr(u, "UnitType", None) == "LENGTHUNIT"]


def spoilt(how, schema="IFC4"):
    """A model whose unit of length is not to be reckoned in metres."""
    model = base_model(schema)
    units = model.by_type("IfcProject")[0].UnitsInContext
    old = length_units(model)[0]
    metre = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    dims = model.create_entity("IfcDimensionalExponents", 1, 0, 0, 0, 0, 0, 0)
    made = {"factor": lambda: [model.create_entity("IfcConversionBasedUnit", dims, "LENGTHUNIT", "FOOT")],
            "zero": lambda: [model.create_entity("IfcConversionBasedUnit", dims, "LENGTHUNIT", "FOOT",
                                                 model.create_entity("IfcMeasureWithUnit", model.create_entity("IfcLengthMeasure", 0.0), metre))],
            "context": lambda: [model.create_entity("IfcContextDependentUnit", dims, "LENGTHUNIT", "PIECE")],
            "two": lambda: [old, model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE")]}[how]()
    units.Units = [u for u in units.Units if u != old] + made
    return model


class LengthUnitTest(unittest.TestCase):
    def test_unreadable_is_refused(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            for how in ("factor", "zero", "context", "two"):
                with self.subTest(schema, how=how):
                    model = spoilt(how, schema)
                    before = model.to_string()
                    for ops in ([STOREYS, WALL], [{"tool": "set_units", "length": "mm", "convert": True}], [{"tool": "set_units", "length": "mm"}], [{"tool": "set_units", "currency": "SEK", "convert": False}]):
                        with self.assertRaisesRegex(core.ModelOpsError, "unit of length cannot be read"):
                            core.ChangeSet(model).apply(ops)
                    self.assertEqual(model.to_string(), before)
                    with self.assertRaisesRegex(core.ModelOpsError, "LENGTHUNIT cannot be read"):
                        core.georeference_report(model)

    def test_named_anew(self):
        """set_units with convert false names the unit, and the steps after it are written in it."""
        for schema in ("IFC2X3", "IFC4"):
            for how in ("factor", "zero", "context", "two"):
                with self.subTest(schema, how=how):
                    model = spoilt(how, schema)
                    cs = core.ChangeSet(model)
                    cs.apply([{"tool": "set_units", "length": "mm", "convert": False}, STOREYS, WALL])
                    self.assertEqual([(u.Prefix, u.Name) for u in length_units(model)], [("MILLI", "METRE")])
                    self.assertTrue(any(n.startswith("the unit of length could not be read") for n in cs.notes), cs.notes)
                    self.assertNotIn(NOTE, cs.notes)
                    solid = next(s for s in model.by_type("IfcExtrudedAreaSolid"))
                    self.assertAlmostEqual(solid.Depth, 3000.0)
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_none_is_metres_and_said(self):
        model = base_model("IFC4")
        units = model.by_type("IfcProject")[0].UnitsInContext
        units.Units = [u for u in units.Units if getattr(u, "UnitType", None) != "LENGTHUNIT"]
        cs = core.ChangeSet(model)
        cs.apply([STOREYS, WALL])
        self.assertEqual(cs.notes.count(NOTE), 1)
        self.assertAlmostEqual(model.by_type("IfcExtrudedAreaSolid")[0].Depth, 3.0)
        cs.apply([dict(WALL, start=[0, 5], end=[4, 5], name="V2")])
        self.assertEqual(cs.notes.count(NOTE), 1)
        named = core.ChangeSet(base_model("IFC4"))
        named.apply([STOREYS, WALL])
        self.assertNotIn(NOTE, named.notes)


if __name__ == "__main__":
    unittest.main()
