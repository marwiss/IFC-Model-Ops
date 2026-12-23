# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of set_service_life (1.75.0, catalogue 1.65.0): the expected service life of elements and types in every schema, and its way
from IFC2X3 to IFC4 (migrate_schema)."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import ifc_model_ops as core  # noqa: E402


@unittest.skipUnless(importlib.util.find_spec("ifcopenshell") is not None, "needs IfcOpenShell")
class ServiceLifeTest(unittest.TestCase):
    def house(self, schema):
        """Three columns, C and D of one type, and their ids."""
        import test_core
        cs = core.ChangeSet(test_core.base_model(schema))
        column = {"tool": "create_element", "ifc_class": "IfcColumn", "storey": "Plan 1", "shape": {"profile": "circle", "radius": 0.15, "depth": 3}}
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
                 + [dict(column, at=[n, 1], name=name) for n, name in enumerate("CDE")])
        ids = {name: next(e.id() for e in cs.m.by_type("IfcColumn") if e.Name == name) for name in "CDE"}
        cs.apply([{"tool": "define_type_from_element", "id": ids["C"], "name": "Pillar"}])
        ids["T"] = cs.m.by_type("IfcColumnType")[0].id()
        cs.apply([{"tool": "change_type", "ids": [ids["D"]], "type": ids["T"]}])
        self.assertEqual(self.members(cs, ids["T"]), {ids["C"], ids["D"]})
        return cs, ids

    @staticmethod
    def members(cs, i):
        return {e.id() for e in cs.type_occurrences(cs.m.by_id(i))}

    @staticmethod
    def step(cs, ids, years):
        cs.apply([{"tool": "set_service_life", "ids": ids, "years": years}])

    @staticmethod
    def lives(m):
        """IFC2X3: {years: names}, each IfcServiceLife with something in it and one relationship."""
        cs, out = core.ChangeSet(m), {}
        for c in m.by_type("IfcServiceLife"):
            (rel,) = c.Controls
            assert c.ServiceLifeType == "EXPECTEDSERVICELIFE" and cs.life_years(c) not in out and rel.GlobalId and rel.OwnerHistory and c.OwnerHistory
            out[cs.life_years(c)] = sorted(e.Name for e in rel.RelatedObjects)
        return out

    @staticmethod
    def own(m, i):
        import ifcopenshell.util.element as el
        return el.get_pset(m.by_id(i), "Pset_ServiceLife", "ServiceLifeDuration", should_inherit=False)

    def refused(self, cs, ids, years, words):
        with self.assertRaises(core.ModelOpsError) as got:
            self.step(cs, ids, years)
        self.assertIn(words, str(got.exception))

    def test_ifc4_writes_the_set(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                cs, ids = self.house(schema)
                self.step(cs, [ids["T"], ids["E"]], 50)
                for k in "TE":
                    pset = next(p for p in cs.m.by_type("IfcPropertyBoundedValue") if p in self.properties(cs.m, ids[k]))
                    self.assertEqual([getattr(pset, a).wrappedValue for a in ("LowerBoundValue", "UpperBoundValue", "SetPointValue")], ["P50Y"] * 3)
                    self.assertTrue(pset.SetPointValue.is_a("IfcDuration"))
                self.assertIsNone(self.own(cs.m, ids["C"]))
                self.step(cs, [ids["C"], ids["E"]], None)
                self.assertIsNone(self.own(cs.m, ids["E"]))
                self.assertIsNotNone(self.own(cs.m, ids["T"]))
                self.refused(cs, [ids["C"]], None, "nothing changed")

    @staticmethod
    def properties(m, i):
        import ifcopenshell.util.element as el
        held = el.get_psets(m.by_id(i), should_inherit=False).get("Pset_ServiceLife")
        return m.by_id(held["id"]).HasProperties if held else ()

    def test_ifc2x3_controls_the_elements(self):
        cs, ids = self.house("IFC2X3")
        self.step(cs, [ids["T"], ids["E"]], 30)  # the type's elements get it
        self.assertEqual(self.lives(cs.m), {30: ["C", "D", "E"]})
        control = cs.m.by_type("IfcServiceLife")[0].GlobalId
        self.step(cs, [ids["E"]], 25)
        self.assertEqual(self.lives(cs.m), {30: ["C", "D"], 25: ["E"]})
        self.step(cs, [ids["E"]], 30)  # back to the shared one, and the empty one goes
        self.assertEqual((self.lives(cs.m), cs.m.by_type("IfcServiceLife")[0].GlobalId), ({30: ["C", "D", "E"]}, control))
        self.step(cs, [ids["E"]], 30)
        self.assertEqual(self.lives(cs.m), {30: ["C", "D", "E"]})
        self.step(cs, [ids["C"]], None)
        self.assertEqual(self.lives(cs.m), {30: ["D", "E"]})
        self.refused(cs, [ids["C"]], None, "nothing changed")
        self.step(cs, [ids["D"], ids["E"]], None)
        self.assertEqual([cs.m.by_type(c) for c in ("IfcServiceLife", "IfcRelAssignsToControl")], [(), ()])

    def test_ifc2x3_time_unit_and_other_lives(self):
        cs, ids = self.house("IFC2X3")
        cs.assign_units([cs.m.create_entity("IfcConversionBasedUnit", cs.m.create_entity("IfcDimensionalExponents", 0, 0, 1, 0, 0, 0, 0), "TIMEUNIT", "day",
                                            cs.m.create_entity("IfcMeasureWithUnit", cs.m.create_entity("IfcTimeMeasure", 86400.0), cs.m.create_entity("IfcSIUnit", UnitType="TIMEUNIT", Name="SECOND")))])
        self.step(cs, [ids["C"]], 40)
        control = cs.m.by_type("IfcServiceLife")[0]
        self.assertAlmostEqual(control.ServiceLifeDuration, 40 * 365.25)
        control.ServiceLifeDuration = 40 * 365.0  # another program's year
        self.assertEqual(self.lives(cs.m), {40: ["C"]})
        control.ServiceLifeType = "REFERENCESERVICELIFE"  # another kind of life stays beside the expected one
        self.step(cs, [ids["C"]], 20)
        self.assertEqual(sorted(c.ServiceLifeType for c in cs.m.by_type("IfcServiceLife")), ["EXPECTEDSERVICELIFE", "REFERENCESERVICELIFE"])

    def test_source(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                cs, ids = self.house(schema)

                def say(names, **fields):
                    cs.apply([dict({"tool": "set_service_life", "ids": [ids[n] for n in names]}, **fields)])

                def told():
                    return {r["guid"]: (r["years"], r["source"]) for r in core.service_lives(cs.m)}
                guid = {k: cs.m.by_id(i).GlobalId for k, i in ids.items()}
                say("CD", years=30, source=" EPD 12 ")
                say("E", years=30)
                self.assertEqual(told(), {guid["C"]: (30, "EPD 12"), guid["D"]: (30, "EPD 12"), guid["E"]: (30, None)})
                if schema == "IFC2X3":
                    self.assertEqual({c.Description for c in cs.m.by_type("IfcServiceLife")}, {"EPD 12", None})
                else:
                    text = "Description" if schema == "IFC4" else "Specification"
                    self.assertEqual(getattr(self.properties(cs.m, ids["C"])[0], text), "EPD 12")
                say("CE", years=40)  # what is not given stays
                self.assertEqual(told(), {guid["C"]: (40, "EPD 12"), guid["D"]: (30, "EPD 12"), guid["E"]: (40, None)})
                say("C", years=40, source="")
                self.assertEqual(told()[guid["C"]], (40, None))
                self.assertEqual(told()[guid["D"]], (30, "EPD 12"))
                with self.assertRaisesRegex(core.ModelOpsError, "takes the service life off"):
                    say("C", years=None, source="x")
                with self.assertRaisesRegex(core.ModelOpsError, "source must be a text"):
                    say("C", years=1, source=3)
                for to in [x for x in ("IFC4", "IFC4X3_ADD2") if x > schema]:
                    new, _ = core.migrate_schema(cs.m, to)
                    self.assertEqual({r["guid"]: (r["years"], r["source"]) for r in core.service_lives(new)}, told(), to)

    def test_refused(self):
        for schema in ("IFC2X3", "IFC4"):
            with self.subTest(schema):
                cs, ids = self.house(schema)
                for years in (0, 1000, 2.5, True, "30"):
                    self.refused(cs, [ids["C"]], years, "whole number")
                self.refused(cs, [cs.m.by_type("IfcBuildingStorey")[0].id()], 30, "has no service life")

    def test_migrated(self):
        cs, ids = self.house("IFC2X3")
        self.step(cs, [ids["C"], ids["D"]], 30)
        self.step(cs, [ids["E"]], 15)
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                new, report = core.migrate_schema(cs.m, schema)
                self.assertEqual([self.properties(new, ids[k])[0].SetPointValue.wrappedValue for k in "CDE"], ["P30Y", "P30Y", "P15Y"])
                self.assertEqual(report["mapped"]["IfcServiceLife > Pset_ServiceLife"], 2)
                self.assertNotIn("IfcServiceLife", report["dropped"])


if __name__ == "__main__":
    unittest.main()
