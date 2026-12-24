# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of what a building's logbook needs of the core (1.106.0; Dataspatium's P-2001 to P-2011): a task that comes back, how long a document is
valid, an event on a system, the tasks done that lose a part, and the logbook passed over when a step names no schedule.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_logbook
"""
import unittest

from test_planning import HAS_IFCOPENSHELL, SCHEMAS, Case, rule_errors

BOOK = {"tool": "create_work_schedule", "name": "Loggbok", "identification": "LOGBOOK", "predefined_type": "ACTUAL"}
WALL = {"tool": "create_wall", "storey": None, "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 3}
DUCT = {"tool": "create_element", "storey": None, "ifc_class": "IfcDuctSegment", "at": [0, 0], "z": 2.5, "shape": {"profile": "circle", "radius": 0.1, "wall": None, "x": None, "y": None, "flange": None, "fillet": None, "section": None, "depth": 3}}


def task(name, **more):
    return {"tool": "create_task", "name": name, "identification": name, **more}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class LogbookTest(Case):
    def test_a_task_that_comes_back(self):
        """set_task_time's recurrence makes, changes and takes off an IfcTaskTimeRecurring, and every other value of the time stays."""
        again = lambda **k: {"tool": "set_task_time", "task": "A", "recurrence": k}  # noqa: E731
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [{"tool": "create_work_schedule", "name": "Care", "identification": "MAINTENANCE"},
                                                task("A", start="2026-05-15", duration=2), task("B")])
                a, b = cs.refs["new-2"], cs.refs["new-3"]
                a.TaskTime.Completion, a.TaskTime.IsCritical, a.TaskTime.EarlyStart = 0.5, True, "2026-05-01T00:00:00"
                old = list(a.TaskTime)
                cs.apply([again(type="YEARLY_BY_DAY_OF_MONTH", interval=3, months=[5], days=[15])])
                self.assertEqual((a.TaskTime.is_a(), list(a.TaskTime)[:20]), ("IfcTaskTimeRecurring", old))
                p = a.TaskTime.Recurrence
                self.assertEqual([p.RecurrenceType, p.Interval, list(p.MonthComponent), list(p.DayComponent), p.Occurrences], ["YEARLY_BY_DAY_OF_MONTH", 3, [5], [15], None])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcTaskTime", "IfcRecurrencePattern")], [1, 1], "the old time goes")
                fact = lambda n: next(t for t in cs.schedule_facts()["tasks"] if t["name"] == n)  # noqa: E731
                self.assertEqual(fact("A")["recurrence"], {"type": "YEARLY_BY_DAY_OF_MONTH", "interval": 3, "months": [5], "days": [15], "occurrences": None})
                self.assertNotIn("recurrence", fact("B"))
                cs.apply([dict(again(type="MONTHLY_BY_DAY_OF_MONTH", days=[31, 1], occurrences=6), start="2026-05-14")])
                self.assertEqual([fact("A")[k] for k in ("start", "completion", "critical")], ["2026-05-14", 0.5, True])
                self.assertEqual(fact("A")["recurrence"], {"type": "MONTHLY_BY_DAY_OF_MONTH", "interval": 1, "months": None, "days": [1, 31], "occurrences": 6})
                self.assertIn("day 31 of the month, which not every month has", " ".join(cs.notes))
                self.assertEqual(len(model.by_type("IfcRecurrencePattern")), 1)
                cs.apply([{"tool": "set_task_time", "task": "B", "recurrence": {"type": "MONTHLY_BY_DAY_OF_MONTH", "days": [1], "interval": 2}}])
                self.assertEqual(b.TaskTime.is_a(), "IfcTaskTimeRecurring")
                self.assertIn("has no start to count from", " ".join(cs.notes))
                self.assertEqual(rule_errors(model), [])
                for r, words in (({"type": "HOURLY", "days": [1]}, "recurrence.type must be"), ({"type": "YEARLY_BY_DAY_OF_MONTH", "months": [2, 5], "days": [30]}, "month 2 has no day 30"),
                                 ({"type": "YEARLY_BY_DAY_OF_MONTH", "days": [1]}, "recurrence.months lists"), ({"type": "MONTHLY_BY_DAY_OF_MONTH", "months": [1], "days": [1]}, "months goes with"),
                                 ({"type": "MONTHLY_BY_DAY_OF_MONTH", "days": [32]}, "recurrence.days lists"), ({"type": "MONTHLY_BY_DAY_OF_MONTH", "days": [1], "interval": 0}, "recurrence.interval is"),
                                 ({"days": [1]}, "recurrence.type must be"), ({"every": 2}, "takes no field every")):
                    self.refused(cs, {"tool": "set_task_time", "task": "A", "recurrence": r}, words)
                cs.apply([again()])
                self.assertEqual((a.TaskTime.is_a(), len(model.by_type("IfcRecurrencePattern")), fact("A")["start"]), ("IfcTaskTime", 1, "2026-05-14"))
                cs.apply([again()])
                self.assertIn("no recurrence to take off", " ".join(cs.notes))
                cs.apply([{"tool": "copy_work_schedule", "schedule": "Care", "name": "Copy"}])
                self.assertEqual(sum(t.TaskTime.is_a("IfcTaskTimeRecurring") for t in model.by_type("IfcTask") if t.TaskTime), 2, "a copy comes back too")
        _, cs = self.start("IFC2X3", [{"tool": "create_work_schedule", "name": "Care", "identification": "M"}, task("A")])
        self.refused(cs, again(type="MONTHLY_BY_DAY_OF_MONTH", days=[1]), "IFC2X3 has no task time that comes back")

    def test_a_task_that_comes_back_by_day_week_and_weekday(self):
        """The patterns that IFC gives a weekday or nothing but an interval; each has its own components, all of them and no other."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [{"tool": "create_work_schedule", "name": "Care", "identification": "MAINTENANCE"}, task("A", start="2026-05-11"), task("B")])
                again = lambda name="A", **k: {"tool": "set_task_time", "task": name, "recurrence": k}  # noqa: E731
                fact = lambda: next(t for t in cs.schedule_facts()["tasks"] if t["name"] == "A")["recurrence"]  # noqa: E731
                none = {"interval": 1, "months": None, "days": None, "weekdays": None, "position": None, "occurrences": None}
                for given in ({"type": "WEEKLY", "interval": 2, "weekdays": [1, 4]}, {"type": "DAILY", "interval": 10, "occurrences": 5}, {"type": "DAILY"},
                              {"type": "MONTHLY_BY_POSITION", "weekdays": [1], "position": 1}, {"type": "MONTHLY_BY_POSITION", "weekdays": [5], "position": -1, "interval": 3}):
                    cs.apply([again(**given)])
                    self.assertEqual(fact(), {**none, **given})
                    self.assertEqual(rule_errors(model), [])
                    cs.apply([again(**fact())])
                    self.assertEqual(fact(), {**none, **given}, "what is read can be written")
                p = model.by_type("IfcRecurrencePattern")
                self.assertEqual([(x.RecurrenceType, x.DayComponent, x.WeekdayComponent, x.MonthComponent, x.Position, x.Interval, x.Occurrences) for x in p], [("MONTHLY_BY_POSITION", None, (5,), None, -1, 3, None)])
                self.assertNotIn("not every month has", " ".join(cs.notes))
                cs.apply([again(type="MONTHLY_BY_POSITION", weekdays=[1], position=5), again("B", type="WEEKLY", weekdays=[1], interval=2)])
                self.assertIn("the fifth of a weekday in the month, which not every month has", " ".join(cs.notes))
                self.assertIn("comes back every 2 weeks and has no start to count from", " ".join(cs.notes))
                for r, words in (({"type": "WEEKLY"}, "recurrence.weekdays lists whole numbers from 1 to 7"), ({"type": "WEEKLY", "weekdays": [0]}, "recurrence.weekdays lists"),
                                 ({"type": "WEEKLY", "weekdays": [1], "days": [1]}, "days goes with YEARLY_BY_DAY_OF_MONTH and MONTHLY_BY_DAY_OF_MONTH, not with WEEKLY"),
                                 ({"type": "WEEKLY", "weekdays": [1], "position": 1}, "position goes with MONTHLY_BY_POSITION"), ({"type": "DAILY", "weekdays": [1]}, "weekdays goes with MONTHLY_BY_POSITION and WEEKLY, not with DAILY"),
                                 ({"type": "MONTHLY_BY_POSITION", "weekdays": [1]}, "recurrence.position is which"), ({"type": "MONTHLY_BY_POSITION", "position": 1}, "recurrence.weekdays lists"),
                                 ({"type": "MONTHLY_BY_POSITION", "weekdays": [1, 2], "position": 1}, "is one weekday"), ({"type": "MONTHLY_BY_POSITION", "weekdays": [1], "position": 0}, "recurrence.position is which"),
                                 ({"type": "MONTHLY_BY_DAY_OF_MONTH", "days": [1], "weekdays": [1]}, "weekdays goes with"), ({"type": "DAILY", "interval": 0}, "recurrence.interval is")):
                    self.refused(cs, again(**r), words)

    def test_how_long_a_document_is_valid(self):
        doc = lambda **k: {"tool": "set_document", "ids": ["new-1"], "identification": "BES-1", **k}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL])
                got = lambda: [((cs.when(d.ValidFrom) or "")[:10], (cs.when(d.ValidUntil) or "")[:10], d.Purpose, d.Revision) for d in model.by_type("IfcDocumentInformation")]  # noqa: E731
                cs.apply([doc(name="Certificate", valid_from="2026-05-18", valid_until="2029-05-18", purpose="Inspection")])
                self.assertEqual(got(), [("2026-05-18", "2029-05-18", "Inspection", None)])
                cs.apply([doc(valid_until="2030-05-18")])
                self.assertEqual(got(), [("2026-05-18", "2030-05-18", "Inspection", None)], "what is left out stays")
                self.refused(cs, doc(valid_until="2025-01-01"), "before 2026-05-18, from when it is valid")
                self.refused(cs, doc(valid_until="2025-02-30"), "valid_until must be a day")
                self.refused(cs, {"tool": "set_document", "ids": ["new-1"], "name": "X", "purpose": "Y"}, "identification is required")
                cs.apply([doc(revision="B")])
                self.assertEqual(got(), [("", "", "Inspection", "B")], "a new issue has days of its own")
                self.assertIn("was valid until 2030-05-18", " ".join(cs.notes))
                cs.apply([doc(revision="B", valid_until="2031-01-01"), doc(revision="B", valid_until="", purpose="")])
                self.assertEqual(got(), [("", "", None, "B")])
                if schema == "IFC2X3":
                    self.assertEqual(len(model.by_type("IfcCalendarDate")), 0, "the old days go")
                self.assertEqual(rule_errors(model), [])

    def test_an_event_on_a_system(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [DUCT, dict(BOOK), {"tool": "create_group", "ids": ["new-1"], "ifc_class": "IfcDistributionSystem", "predefined_type": "VENTILATION", "name": "LB01"},
                                                {"tool": "create_group", "ids": ["new-1"], "ifc_class": "IfcInventory", "name": "Reuse"}, task("Inspected", schedule="new-2")])
                system, inventory, event = (cs.refs["new-%d" % i] for i in (3, 4, 5))
                cs.apply([{"tool": "assign_phase", "ids": ["new-3", "new-4", "new-1"], "phase": "Inspected"}])
                self.assertEqual({o for r in event.OperatesOn for o in r.RelatedObjects}, {system, inventory, cs.refs["new-1"]})
                facts = cs.phase_facts()["phases"][0]
                self.assertEqual((facts["elements"], set(facts["groups"])), ([cs.refs["new-1"].GlobalId], {system.GlobalId, inventory.GlobalId}))
                self.assertEqual(set(cs.schedule_facts()["tasks"][0]["groups"]), {system.GlobalId, inventory.GlobalId})
                self.assertEqual(rule_errors(model), [])
                self.refused(cs, {"tool": "assign_phase", "ids": ["new-2"], "phase": "Inspected"}, "nor a group of them")
                cs.apply([{"tool": "assign_phase", "ids": ["new-4"], "phase": "Inspected", "remove": True}, {"tool": "delete_elements", "ids": ["new-3", "new-1"], "confirm": True}])
                self.assertEqual(list(event.OperatesOn), [], "an assignment of nothing goes")
                self.assertRegex(" ".join(cs.notes), r"the task 'Inspected' \(%s\) of the schedule 'Loggbok'.*loses 2 of" % event.GlobalId.replace("$", r"\$"))
                self.assertEqual(rule_errors(model), [])

    def test_only_what_is_done_is_told_of(self):
        model, cs = self.start("IFC4", [WALL, WALL, {"tool": "create_work_schedule", "name": "Plan", "predefined_type": "PLANNED"}, task("Build", schedule="new-3"), dict(BOOK), task("Built", schedule="new-5"),
                                        {"tool": "assign_phase", "ids": ["new-1"], "phase": "Build"}, {"tool": "assign_phase", "ids": ["new-1", "new-2"], "phase": "Built"}])
        cs.apply([{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
        told = [n for n in cs.notes if "loses" in n]
        self.assertEqual(len(told), 1)
        self.assertIn(cs.refs["new-6"].GlobalId, told[0])
        self.assertEqual([o.GlobalId for r in cs.refs["new-6"].OperatesOn for o in r.RelatedObjects], [cs.refs["new-2"].GlobalId])

    def test_what_is_done_in_a_plan_of_waste_or_maintenance(self):
        """A done task under a phase of the plan is told of, one not done yet is not, nor one of another plan (1.108.0)."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for ident, n in (("WASTE", 3), ("maintenance", 3), ("BUILD", 0)):
                with self.subTest(schema=schema, ident=ident):
                    model, cs = self.start(schema, [WALL, {"tool": "create_work_schedule", "name": "Plan", "identification": ident, "predefined_type": "PLANNED"}, task("Stage", schedule="new-2")]
                                           + [task(k, parent="new-3") for k in ("Day", "Whole", "Said", "Half")])
                    cs.apply([{"tool": "set_task_time", "task": "Day", "actual_start": "2026-05-01", "actual_finish": "2026-05-02"}, {"tool": "set_task_time", "task": "Whole", "completion": 1},
                              {"tool": "set_task_time", "task": "Half", "completion": 0.5}])
                    cs.refs["new-6"].Status = "COMPLETED"
                    cs.apply([{"tool": "assign_phase", "ids": ["new-1"], "phase": "new-%d" % i} for i in (4, 5, 6, 7)] + [{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
                    told = [x for x in cs.notes if "of the plan 'Plan' is done and loses 1 of" in x]
                    self.assertEqual(len(told), n, cs.notes)
                    self.assertFalse(any("'Half'" in x or "'Stage'" in x for x in told))
                    self.assertEqual(rule_errors(model), [])

    def test_the_logbook_is_never_chosen(self):
        phase = {"tool": "create_phase", "name": "Stage 1", "predefined_type": "CONSTRUCTION"}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, [dict(BOOK)])
                self.refused(cs, task("A"), "no work schedule but its logbook")
                if schema != "IFC2X3":
                    cs.apply([phase])
                    self.assertEqual(cs.schedule_of(cs.refs["new-2"]).PredefinedType, "PLANNED")
                    self.assertIn("'Loggbok' is the logbook and is not chosen", " ".join(cs.notes))
                else:
                    cs.apply([{"tool": "create_work_schedule", "name": "Phases", "identification": "P"}])
                cs.apply([task("A"), task("B", schedule="Loggbok")])
                self.assertEqual([cs.schedule_of(t).Name for t in model.by_type("IfcTask") if t.Name in "AB"], ["Phases", "Loggbok"])

    def test_what_a_building_uses_each_year(self):
        """set_performance_history makes, extends and corrects the yearly values, each kind in its own unit, with a source."""
        source = {"name": "Meter readings", "location": "https://example.org/meters/17"}
        kind = lambda k, unit, origin=None, **years: {"kind": k, "unit": unit, "origin": origin, "values": [{"year": int(y[1:]), "value": v} for y, v in years.items()]}  # noqa: E731
        put = lambda *rows, **more: {"tool": "set_performance_history", "name": "Use", "consumption": list(rows) or None, **more}  # noqa: E731
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [])
                building = model.by_type("IfcBuilding")[0]
                new = {"ids": [building.GlobalId], "life_cycle_phase": "OPERATION", "source": source}
                for left in new:
                    self.refused(cs, put(kind("Heat", "kWh", y2025=1), **{k: v for k, v in new.items() if k != left}), "a new one needs %s" % left)
                self.assertEqual(len(model.by_type("IfcPerformanceHistory")), 0, "a step refused makes nothing")
                cs.apply([put(kind("Heat", "kWh", "MEASURED", y2025=41200, y2026=39800), kind("Water", "m3", y2026=310), kind("Steam", "kg", y2026=0), **new)])
                history = model.by_type("IfcPerformanceHistory")[0]
                series = lambda: {p.Name: p.PropertyReference for r in history.IsDefinedBy for p in r.RelatingPropertyDefinition.HasProperties}  # noqa: E731
                values = lambda k: [(v.TimeStamp[:10], v.ListValues[0].is_a(), v.ListValues[0].wrappedValue) for v in series()[k].Values]  # noqa: E731
                self.assertEqual(values("Heat"), [("2025-12-31", "IfcEnergyMeasure", 41200.0), ("2026-12-31", "IfcEnergyMeasure", 39800.0)])
                self.assertEqual([values("Water")[0][1:], values("Steam")[0][1:]], [("IfcVolumeMeasure", 310.0), ("IfcMassMeasure", 0.0)])
                heat = series()["Heat"]
                self.assertEqual((heat.StartTime[:10], heat.EndTime[:10], heat.DataOrigin, series()["Water"].DataOrigin), ("2025-01-01", "2026-12-31", "MEASURED", "NOTDEFINED"))
                self.assertEqual([cs.unit_of(series()[k].Unit) for k in ("Heat", "Water", "Steam")], ["kWh", "m3", "kg"])
                self.assertEqual([list(r.RelatedObjects) for r in history.Controls], [[building]])
                self.assertEqual([r.RelatingDocument.Location for r in history.HasAssociations], [source["location"]])
                self.assertEqual({r.RelatingReference.Location for k in series() for r in series()[k].HasExternalReference}, {source["location"]}, "IFC asks for a time series' source")
                self.assertEqual((history.LifeCyclePhase, history.IsDefinedBy[0].RelatingPropertyDefinition.Name), ("OPERATION", "Pset_UtilityConsumptionPHistory"))
                self.assertEqual(rule_errors(model), [])
                cs.apply([put(kind("Heat", "kWh", y2025=None, y2026=40000, y2027=38500), kind("Electricity", "GJ", y2026=20))])
                self.assertEqual([(d, v) for d, _, v in values("Heat")], [("2026-12-31", 40000.0), ("2027-12-31", 38500.0)])
                self.assertEqual((series()["Heat"].StartTime[:10], series()["Heat"].DataOrigin, series()["Heat"]), ("2026-01-01", "MEASURED", heat), "in place, what is left out kept")
                self.assertEqual([len(model.by_type(c)) for c in ("IfcPerformanceHistory", "IfcIrregularTimeSeriesValue", "IfcConversionBasedUnit")], [1, 5, len({u.id() for u in model.by_type("IfcConversionBasedUnit")})])
                for row, words in ((kind("Heat", "GJ", y2028=1), "is in kWh, not GJ"), (kind("Water", "kWh", y2028=1), "unit must be m3"), (kind("Fuel", "m3", y2028=-1), "at least 0"),
                                   (kind("Fuel", "m3", y2028=None), "has no years to take off"), (kind("Gas", "m3", y2028=1), "kind must be one of")):
                    self.refused(cs, put(row), words)
                self.refused(cs, put(kind("Heat", "kWh", y2028=1), ids=[model.by_type("IfcBuildingStorey")[0].GlobalId]), "given to a building or a meter")
                cs.apply([put(kind("Water", "m3", y2026=None), kind("Steam", "kg", y2026=None), kind("Electricity", "GJ", y2026=None))])
                self.assertEqual((list(series()), len(model.by_type("IfcIrregularTimeSeries"))), (["Heat"], 1), "a kind without years goes")
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "delete_elements", "ids": [history.GlobalId], "confirm": True}])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcPerformanceHistory", "IfcIrregularTimeSeries", "IfcIrregularTimeSeriesValue", "IfcPropertySet", "IfcExternalReferenceRelationship")], [0] * 5, "nothing of it is left")
                self.assertEqual(rule_errors(model), [])
        _, cs = self.start("IFC2X3", [])
        self.refused(cs, put(kind("Heat", "kWh", y2025=1)), "came with IFC4")

    def test_what_a_building_uses_each_month(self):
        """set_performance_history's months, each at its own end; a kind has years or months, never both."""
        kind = lambda k, unit, *rows: {"kind": k, "unit": unit, "values": [{"month" if isinstance(at, str) else "year": at, "value": v} for at, v in rows]}  # noqa: E731
        put = lambda *rows, **more: {"tool": "set_performance_history", "name": "Use", "consumption": list(rows), **more}  # noqa: E731
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [])
                new = {"ids": [model.by_type("IfcBuilding")[0].GlobalId], "life_cycle_phase": "OPERATION", "source": {"name": "Meter readings"}}
                cs.apply([put(kind("Heat", "kWh", ("2024-02", 29), ("2024-01", 31), ("2023-12", 30)), kind("Water", "m3", (2024, 310)), kind("Fuel", "m3", ("2024-12", 5)), **new)])
                history = model.by_type("IfcPerformanceHistory")[0]
                series = lambda k: next(p.PropertyReference for r in history.IsDefinedBy for p in r.RelatingPropertyDefinition.HasProperties if p.Name == k)  # noqa: E731
                got = lambda k: (series(k).StartTime, series(k).EndTime, [(v.TimeStamp, v.ListValues[0].wrappedValue) for v in series(k).Values])  # noqa: E731
                self.assertEqual(got("Heat"), ("2023-12-01T00:00:00", "2024-02-29T23:59:59", [("2023-12-31T23:59:59", 30.0), ("2024-01-31T23:59:59", 31.0), ("2024-02-29T23:59:59", 29.0)]))
                self.assertEqual(got("Water"), ("2024-01-01T00:00:00", "2024-12-31T23:59:59", [("2024-12-31T23:59:59", 310.0)]))
                self.assertEqual(got("Fuel"), ("2024-12-01T00:00:00", "2024-12-31T23:59:59", [("2024-12-31T23:59:59", 5.0)]), "a December alone is a month")
                self.assertEqual(rule_errors(model), [])
                cs.apply([put(kind("Heat", "kWh", ("2023-12", None), ("2024-02", 28), ("2024-03", 20)), kind("Fuel", "m3", ("2025-01", 6)))])
                self.assertEqual(got("Heat"), ("2024-01-01T00:00:00", "2024-03-31T23:59:59", [("2024-01-31T23:59:59", 31.0), ("2024-02-29T23:59:59", 28.0), ("2024-03-31T23:59:59", 20.0)]))
                self.assertEqual(len(series("Fuel").Values), 2)
                for row, words in ((kind("Heat", "kWh", (2024, 1)), "is by the month; give its values by the month too"), (kind("Fuel", "m3", (2025, None)), "is by the month"),
                                   (kind("Water", "m3", ("2025-01", 1)), "is not by the month; give months to a history of its own"),
                                   (kind("Steam", "kg", ("2024-01", 1), (2025, 1)), "both years and months"), (kind("Steam", "kg", ("2024-13", 1)), "month is a year and a month"),
                                   (kind("Steam", "kg", ("2024-1", 1)), "month is a year and a month"), (kind("Steam", "kg", ("2024-01", 1), ("2024-01", 2)), "each once"),
                                   (kind("Steam", "kg", ("2024-01", None)), "has no months to take off"), (kind("Steam", "kg", ("2024-01", -1)), "used in 2024-01, at least 0"),
                                   ({"kind": "Steam", "unit": "kg", "values": [{"year": 2024, "month": "2024-01", "value": 1}]}, "a year or a month, not both"),
                                   ({"kind": "Steam", "unit": "kg", "values": [{"value": 1}]}, "year is a year of four digits")):
                    self.refused(cs, put(row), words)
                cs.apply([put(kind("Heat", "kWh", ("2024-01", None), ("2024-02", None), ("2024-03", None)))])
                self.assertEqual(len(model.by_type("IfcIrregularTimeSeries")), 2, "a kind without months goes")
                self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
