# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of set_measured_air_flow (1.180.0, catalogue 1.146.0; Dataspatium's P-3360): the air flow measured at air terminals, beside the designed one.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_measured_air_flow
"""
import unittest

from test_planning import HAS_IFCOPENSHELL, Case, core, rule_errors

SOURCE = {"name": "Adjustment", "identification": "V-57-1", "location": "https://example.org/v/57"}
FIRST = {"source": SOURCE, "life_cycle_phase": "OPERATION"}
A, B, C = "2027-01-02T10:30:00", "2027-01-02T11:00:00", "2027-02-03T08:15:00"
LEFT = ("IfcPerformanceHistory", "IfcIrregularTimeSeries", "IfcIrregularTimeSeriesValue", "IfcPropertyReferenceValue", "IfcExternalReferenceRelationship", "IfcRelAssignsToControl", "IfcRelAssociatesDocument")


def terminal(name, x):
    return {"tool": "create_element", "storey": None, "ifc_class": "IfcAirTerminal", "name": name, "at": [x, 0], "z": 2.5,
            "shape": {"profile": "circle", "radius": 0.1, "wall": None, "x": None, "y": None, "flange": None, "fillet": None, "section": None, "depth": 0.1}}


def put(*rows, unit="l/s", **more):
    return {"tool": "set_measured_air_flow", "readings": [{"id": i, "time": t, "value": v} for i, t, v in rows], "unit": unit, **more}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class MeasuredAirFlowTest(Case):
    def house(self, schema, n=2):
        model, cs = self.start(schema, [terminal("T%d" % i, i) for i in range(n)] + [
            {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_AirTerminalOccurrence", "properties": {"AirFlowRate": 0.015}}])
        return model, [cs.refs["new-%d" % (i + 1)] for i in range(n)]

    def refused(self, cs, op, words):
        before = cs.m.to_string()
        super().refused(cs, op, words)
        self.assertEqual(cs.m.to_string(), before, "a step refused leaves the model as it was")

    @staticmethod
    def history(e):
        return [r.RelatingControl for r in e.HasAssignments if r.is_a("IfcRelAssignsToControl") and r.RelatingControl.is_a("IfcPerformanceHistory")]

    def series(self, e):
        pset = self.history(e)[0].IsDefinedBy[0].RelatingPropertyDefinition
        return pset.Name, pset.HasProperties[0].Name, pset.HasProperties[0].PropertyReference

    def values(self, e):
        return [(v.TimeStamp, v.ListValues[0].wrappedValue) for v in self.series(e)[2].Values]

    def test_what_is_measured_at_each_terminal(self):
        """The first values make a history for each terminal; later ones are put in, replaced and taken off, and the designed flow is never touched."""
        import ifcopenshell.util.element as el
        for schema, key in (("IFC4", "AirFlowRate"), ("IFC4X3_ADD2", "AirFlowRateHistory")):
            with self.subTest(schema):
                model, (one, two) = self.house(schema)
                designed = lambda: {k: v for k, v in el.get_psets(one)["Pset_AirTerminalOccurrence"].items()}  # noqa: E731
                was = designed()
                cs = core.ChangeSet(model)
                cs.apply([put((one.GlobalId, B, 14), (two.id(), A, 0), (one.GlobalId, A, 12.5), **FIRST)])
                self.assertEqual(sorted(cs.changed), sorted([one.id(), two.id()]), "each terminal is told as changed")
                for e in (one, two):
                    h, = self.history(e)
                    self.assertEqual((h.Name, h.LifeCyclePhase, [list(r.RelatedObjects) for r in h.Controls]), ("Measured air flow " + e.GlobalId, "OPERATION", [[e]]))
                    self.assertEqual([r.RelatingDocument.Identification for r in h.HasAssociations], ["V-57-1"])
                name, prop, s = self.series(one)
                self.assertEqual((name, prop, s.StartTime, s.EndTime, s.DataOrigin, s.Values[0].ListValues[0].is_a()), ("Pset_AirTerminalPHistory", key, A, B, "MEASURED", "IfcVolumetricFlowRateMeasure"))
                self.assertEqual((self.values(one), self.values(two)), ([(A, 12.5), (B, 14.0)], [(A, 0.0)]))
                self.assertEqual(({x.Unit.id() for x in model.by_type("IfcIrregularTimeSeries")}, s.Unit.UnitType, cs.air_flow_unit_of(s.Unit)), ({s.Unit.id()}, "VOLUMETRICFLOWRATEUNIT", "l/s"))
                self.assertEqual([r.RelatingReference.Location for r in s.HasExternalReference], [SOURCE["location"]], "IFC asks for a time series' source")
                self.assertEqual(rule_errors(model), [])
                later = core.ChangeSet(model)
                later.apply([put((one.GlobalId, B, 15), (one.GlobalId, C, 13), (one.GlobalId, A, None))])
                self.assertEqual((self.values(one), s.StartTime, s.EndTime, self.values(two)), ([(B, 15.0), (C, 13.0)], B, C, [(A, 0.0)]))
                self.assertIn(one.id(), later.changed)
                self.assertNotIn(two.id(), later.changed)
                self.assertEqual([len(model.by_type(x)) for x in ("IfcPerformanceHistory", "IfcIrregularTimeSeries", "IfcIrregularTimeSeriesValue", "IfcDocumentReference", "IfcDerivedUnit")], [2, 2, 3, 1, 1])
                self.assertEqual(designed(), was)
                self.assertEqual(rule_errors(model), [])
                last = core.ChangeSet(model)
                last.apply([put((one.GlobalId, B, None), (one.GlobalId, C, None), (two.GlobalId, A, None))])
                self.assertTrue({one.id(), two.id()} <= set(last.changed), "a terminal whose values all go is told as changed too")
                self.assertEqual([len(model.by_type(x)) for x in LEFT], [0] * len(LEFT), "nothing of it is left")
                self.assertEqual(designed(), was)
                self.assertEqual(rule_errors(model), [])

    def test_the_unit_is_written_out(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, (one, two) = self.house(schema)
                cs = core.ChangeSet(model)
                cs.apply([put((one.GlobalId, A, 45), unit="m3/h", **FIRST), put((two.GlobalId, A, 12.5), **FIRST)])
                self.assertEqual([cs.air_flow_unit_of(self.series(e)[2].Unit) for e in (one, two)], ["m3/h", "l/s"])
                self.refused(cs, put((one.GlobalId, B, 12)), "is in m3/h, not l/s")
                self.assertEqual(rule_errors(model), [])

    def test_what_is_refused(self):
        model, (one, two) = self.house("IFC4")
        cs, g = core.ChangeSet(model), one.GlobalId
        self.refused(cs, put((g, A, 1), source=SOURCE), "needs life_cycle_phase")
        self.refused(cs, put((g, A, 1), life_cycle_phase="OPERATION"), "give source")
        cs.apply([put((g, A, 12), **FIRST)])
        wall = {"tool": "create_wall", "storey": None, "start": [0, 5], "end": [5, 5], "thickness": 0.2, "height": 3}
        cs.apply([wall])
        for op, words in ((put((model.by_type("IfcWall")[0].GlobalId, A, 1), **FIRST), "is no air terminal"), (put((g, B, -1)), "at least 0"), (put((g, B, True)), "at least 0"),
                          (put((g, B, None)), "no measured air flow at 2027-01-02T11:00:00 to take off"), (put((two.GlobalId, A, None), **FIRST), "to take off"),
                          (put((g, B, 1), (one.id(), B, 2)), "two values"), (put((g, B + "Z", 1)), "without a zone"), (put((g, "2027-02-30T10:00:00", 1)), "without a zone"), (put((g, "2027-01-02", 1)), "without a zone"),
                          (put((g, B, 1), unit="m3/s"), "unit must be one of l/s, m3/h"), (put(unit="l/s"), "readings lists 1 to 2000"), (put(*[(g, B, 1)] * 2001), "readings lists 1 to 2000"),
                          ({"tool": "set_measured_air_flow", "unit": "l/s", "readings": [{"id": g, "time": B}]}, "never left out"), (put((g, B, 1), source={"description": "x"}), "at least one of the first three"),
                          (put((g, B, 1), (two.GlobalId, A, 1)), "needs life_cycle_phase")):
            self.refused(cs, op, words)
        self.assertEqual(self.values(one), [(A, 12.0)])
        model, cs = self.start("IFC2X3", [])
        self.refused(cs, put(("new-1", A, 1), **FIRST), "came with IFC4")

    def test_a_history_of_another_program(self):
        """What a history says besides is left; one of several terminals, several of one and a series of another form are refused."""
        import ifcopenshell.guid
        model, (one, two) = self.house("IFC4X3_ADD2")
        cs = core.ChangeSet(model)
        cs.apply([put((one.GlobalId, A, 12), **FIRST)])
        h, s = self.history(one)[0], self.series(one)[2]
        h.Description = "Winter"
        cs.apply([put((one.GlobalId, A, None))])
        self.assertEqual((self.history(one), len(model.by_type("IfcIrregularTimeSeries")), list(h.IsDefinedBy)), ([h], 0, []), "a history that says something else stays")
        cs.apply([{"tool": "delete_elements", "ids": [h.GlobalId], "confirm": True}, put((one.GlobalId, A, 12), **FIRST)])
        h, s = self.history(one)[0], self.series(one)[2]
        s.Values[0].TimeStamp = A + "+01:00"
        self.refused(cs, put((one.GlobalId, B, 1)), "is left as it is")
        s.Values[0].TimeStamp = A
        rel = h.Controls[0]
        rel.RelatedObjects = [one, two]
        self.refused(cs, put((one.GlobalId, B, 1)), "is of other objects too")
        rel.RelatedObjects = [one]
        again = model.create_entity("IfcPerformanceHistory", GlobalId=ifcopenshell.guid.new(), Name="Another", LifeCyclePhase="OPERATION")
        model.create_entity("IfcRelAssignsToControl", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[one], RelatingControl=again)
        cs.apply([put((one.GlobalId, B, 1))])
        self.assertEqual(self.values(one), [(A, 12.0), (B, 1.0)], "one of something else is not in the way")
        model.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[again], RelatingPropertyDefinition=self.history(one)[0].IsDefinedBy[0].RelatingPropertyDefinition)
        self.refused(cs, put((one.GlobalId, C, 1)), "has 2 performance histories")

    def test_many_terminals_at_once(self):
        """More terminals than the ids of one step, with one document for them all."""
        model, every = self.house("IFC4", 1)
        import ifcopenshell.guid
        for i in range(core.ChangeSet.MAX_IDS + 20):
            every.append(model.create_entity("IfcAirTerminal", GlobalId=ifcopenshell.guid.new(), Name="M%d" % i))
        cs = core.ChangeSet(model)
        cs.apply([put(*[(e.GlobalId, A, i) for i, e in enumerate(every)], **FIRST)])
        self.assertEqual(([self.values(e)[0][1] for e in every], len(model.by_type("IfcDocumentReference")), len(model.by_type("IfcRelAssociatesDocument"))), ([float(i) for i in range(len(every))], 1, 1))
        self.assertTrue({e.id() for e in every} <= set(cs.changed))
        cs.apply([put(*[(e.GlobalId, A, None) for e in every])])
        self.assertEqual(len(model.by_type("IfcPerformanceHistory")), 0)

    def test_the_building_of_a_history_is_told_as_changed(self):
        """set_performance_history names the building or the meter also when the step gives no ids."""
        model, _ = self.house("IFC4")
        use = lambda v, **more: {"tool": "set_performance_history", "name": "Use", "consumption": [{"kind": "Water", "unit": "m3", "values": [{"year": 2026, "value": v}]}], **more}  # noqa: E731
        building = model.by_type("IfcBuilding")[0]
        core.ChangeSet(model).apply([use(3, ids=[building.GlobalId], **FIRST)])
        cs = core.ChangeSet(model)
        cs.apply([use(4)])
        self.assertIn(building.id(), cs.changed)


if __name__ == "__main__":
    unittest.main()
