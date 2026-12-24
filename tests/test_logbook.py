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
                for r, words in (({"type": "WEEKLY", "days": [1]}, "recurrence.type must be"), ({"type": "YEARLY_BY_DAY_OF_MONTH", "months": [2, 5], "days": [30]}, "month 2 has no day 30"),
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


if __name__ == "__main__":
    unittest.main()
