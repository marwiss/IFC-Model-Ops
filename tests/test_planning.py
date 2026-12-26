# SPDX-License-Identifier: AGPL-3.0-or-later
"""The work's schedule and costs (1.58.0, catalogue 1.49.0): create_work_schedule, create_task, set_task_time and link_tasks with
schedule_facts, and create_cost_schedule, create_cost_item and assign_cost with cost_facts, in all three schemas."""

import datetime
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")


class Case(unittest.TestCase):
    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError, msg=op) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))

    @staticmethod
    def start(schema, ops, changeset_id=None):
        """A model with a storey and the steps applied."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}] + ops)
        return model, cs


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class ScheduleTest(Case):
    OPS = [{"tool": "create_work_schedule", "name": "Main", "identification": "MS", "predefined_type": "PLANNED"},
           {"tool": "create_task", "name": "Structure", "identification": "1", "start": "2027-04-01", "finish": "2027-05-31"},
           {"tool": "create_task", "parent": "new-2", "name": "Walls", "identification": "1.1", "start": "2027-04-01", "duration": 20},
           {"tool": "create_task", "parent": "new-2", "name": "Slabs", "identification": "1.2", "finish": "2027-05-10", "duration": 10, "after": ["Walls"]},
           {"tool": "create_task", "schedule": "Main", "name": "Complete", "identification": "M1", "milestone": True, "finish": "2027-05-31", "after": ["new-2"]}]

    def test_tasks(self):
        """A schedule with a task in two parts and a milestone, read back the same in every schema and valid against its rules."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS)
                self.assertEqual(rule_errors(model), [])
                facts = cs.schedule_facts()
                g = lambda ref: cs.refs[ref].GlobalId  # noqa: E731
                [s] = facts["schedules"]
                self.assertEqual((s["name"], s["identification"], s["predefined_type"], s["start"], s["finish"], s["tasks"]),
                                 ("Main", "MS", "PLANNED", "2027-04-01", "2027-05-31", [g("new-2"), g("new-5")]))
                rows = {t["name"]: t for t in facts["tasks"]}
                self.assertEqual({k: (t["start"], t["finish"], t["duration"], t["milestone"]) for k, t in rows.items()},
                                 {"Structure": ("2027-04-01", "2027-05-31", 61, False), "Walls": ("2027-04-01", "2027-04-20", 20, False),
                                  "Slabs": ("2027-05-01", "2027-05-10", 10, False), "Complete": ("2027-05-31", "2027-05-31", 0, True)})
                self.assertEqual([rows[k]["parent"] for k in ("Walls", "Slabs", "Structure")], [g("new-2"), g("new-2"), None])
                self.assertEqual({t["schedule"] for t in rows.values()}, {s["id"]}, "a part is in its whole's schedule")
                self.assertEqual(rows["Slabs"]["after"], [{"task": g("new-3"), "type": "FINISH_START", "lag": 0}])
                self.assertEqual(len(model.by_type("IfcRelNests")), 1, "one relationship for the parts")
                self.assertEqual(cs.notes, [n for n in cs.notes if "time unit" in n], "no sequence is broken")
                if schema != "IFC2X3":
                    self.assertEqual(len(model.by_type("IfcRelAssignsToControl")), 1)
                    self.assertEqual(cs.refs["new-1"].HasContext[0].is_a(), "IfcRelDeclares")

    def test_schedule_spans_nested_tasks(self):
        """A task without days of its own does not hide those of the tasks in it."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                _, cs = self.start(schema, [self.OPS[0], {"tool": "create_task", "schedule": "Main", "name": "All", "identification": "1"},
                                            {"tool": "create_task", "parent": "All", "name": "Part", "identification": "1.1", "start": "2027-03-01", "duration": 3},
                                            {"tool": "create_task", "schedule": "Main", "name": "Done", "identification": "2", "milestone": True, "start": "2027-03-20"}])
                got = cs.schedule_facts()["schedules"][0]
                self.assertEqual((got["start"], got["finish"]), ("2027-03-01", "2027-03-20"))

    def test_times(self):
        """set_task_time changes what is given alone, keeps the time of day, and takes off what is empty."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS + [{"tool": "create_task", "name": "Bare", "identification": "2"}])
                bare = lambda name="Bare": next(t for t in cs.schedule_facts()["tasks"] if t["name"] == name)  # noqa: E731
                self.assertEqual((bare()["start"], bare()["duration"]), (None, None))
                cs.apply([{"tool": "set_task_time", "task": "Bare", "start": "2027-06-01", "duration": 5, "completion": 0.25, "actual_start": "2027-06-02"}])
                self.assertEqual([bare()[k] for k in ("start", "finish", "duration", "completion", "actual_start", "actual_finish")], ["2027-06-01", "2027-06-05", 5, 0.25, "2027-06-02", None])
                self.assertEqual(cs.schedule_facts()["schedules"][0]["finish"], "2027-06-05", "the schedule spans it")
                cs.apply([{"tool": "set_task_time", "task": "new-6", "finish": "2027-06-10", "actual_start": "", "completion": 0}])
                self.assertEqual([bare()[k] for k in ("start", "finish", "duration", "completion", "actual_start")], ["2027-06-01", "2027-06-10", 10, None, None])
                cs.apply([{"tool": "set_task_time", "task": "Complete", "start": "2027-06-11"}])
                self.assertEqual([bare("Complete")[k] for k in ("start", "finish", "duration")], ["2027-06-11", "2027-06-11", 0])
                self.assertEqual(rule_errors(model), [])
                n = len(model.by_type("IfcCalendarDate")) if schema == "IFC2X3" else None
                cs.apply([{"tool": "set_task_time", "task": "Bare", "start": "2027-06-02", "finish": "2027-06-10"}])
                if n is not None:
                    self.assertEqual(len(model.by_type("IfcCalendarDate")), n, "the old dates go")
                for op, words in (({"task": "Bare", "finish": "2027-05-01"}, "is before start 2027-06-02"), ({"task": "Bare", "start": "1 June"}, "start must be a date"),
                                  ({"task": "Bare", "start": "2027-06-01", "finish": "2027-06-05", "duration": 9}, "is 5 days, not 9"),
                                  ({"task": "Bare", "duration": 0}, "at least one day"), ({"task": "Complete", "duration": 3}, "a milestone is a point in time"),
                                  ({"task": "Bare", "completion": 40}, "0 to 1"), ({"task": "Bare"}, "give start, finish"), ({"task": "Roof", "duration": 3}, "no task named 'Roof'")):
                    self.refused(cs, {"tool": "set_task_time", **op}, words)

    def test_time_of_day_and_working_time(self):
        """Another program's times keep their hours, and a duration in working time does not follow new days."""
        model, cs = self.start("IFC4", self.OPS)
        walls = cs.refs["new-3"]
        walls.TaskTime.ScheduleStart, walls.TaskTime.ScheduleFinish = "2027-04-01T07:00:00", "2027-04-20T16:00:00"
        walls.TaskTime.DurationType, walls.TaskTime.ScheduleDuration = "WORKTIME", "P14D"
        cs.apply([{"tool": "set_task_time", "task": "Walls", "start": "2027-04-02"}])
        self.assertEqual((walls.TaskTime.ScheduleStart, walls.TaskTime.ScheduleFinish, walls.TaskTime.ScheduleDuration), ("2027-04-02T07:00:00", "2027-04-20T16:00:00", None))
        self.assertTrue(any("14 days of working time" in n for n in cs.notes))
        shared = cs.refs["new-4"]
        shared.TaskTime = walls.TaskTime
        cs.apply([{"tool": "set_task_time", "task": "Slabs", "completion": 1}])
        self.assertIsNone(walls.TaskTime.Completion, "a time two tasks share is made the task's own")
        self.assertEqual([core._iso_days(x) for x in ("P31D", "P2W", "PT12H", "-P1D", "P1M", "", None)], [31, 14, 0.5, -1, None, None, None])

    def test_a_task_moved_as_a_whole(self):
        """Its duration stays as it is written, in hours too, whether it is working time or not (P-1522, 1.82.0)."""
        for schema in SCHEMAS[:2]:
            for written, kind in (("PT4H", "WORKTIME"), ("PT40H", "WORKTIME"), ("PT40H", "ELAPSEDTIME"), ("P1M", "ELAPSEDTIME"), ("P14D", "NOTDEFINED")):
                with self.subTest("%s %s %s" % (schema, written, kind)):
                    model, cs = self.start(schema, self.OPS)
                    walls = next(t for t in model.by_type("IfcTask") if t.Name == "Walls")
                    tt = walls.TaskTime
                    first, last = (datetime.date.fromisoformat(d[:10]) for d in (tt.ScheduleStart, tt.ScheduleFinish))
                    tt.ScheduleDuration, tt.DurationType = written, kind
                    cs.apply([{"tool": "create_work_calendar", "name": "Week", "work_times": [{"weekdays": [1, 2, 3, 4, 5]}]}])
                    cs.apply([{"tool": "assign_work_calendar", "calendar": "Week", "ids": [walls.GlobalId]}])
                    for days in (3, 0):
                        first, last = first + datetime.timedelta(days), last + datetime.timedelta(days)
                        cs.apply([{"tool": "set_task_time", "task": "Walls", "start": first.isoformat(), "finish": last.isoformat()}])
                        self.assertEqual((tt.ScheduleStart[:10], tt.ScheduleDuration, tt.DurationType), (first.isoformat(), written, kind))
                    cs.apply([{"tool": "set_task_time", "task": "Walls", "finish": (last + datetime.timedelta(1)).isoformat()}])
                    self.assertNotEqual(tt.ScheduleDuration, written, "it got longer")

    def test_working_days(self):
        """A duration and a lag in working time are counted by the task's work calendar, and stay working time when it moves (1.77.0)."""
        week = [{"tool": "create_work_calendar", "name": "Week", "work_times": [{"weekdays": [1, 2, 3, 4, 5]}], "days_off": [{"start": "2027-05-06"}]},
                {"tool": "assign_work_calendar", "calendar": "Week", "ids": ["new-1"]}]
        for schema in SCHEMAS[:2]:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS[:1])
                self.refused(cs, {"tool": "create_task", "name": "A", "duration": 3, "worktime": True}, "no work calendar")
                cs.apply(week + [{"tool": "create_task", "name": "A", "start": "2027-04-29", "duration": 6, "worktime": True},
                                 {"tool": "create_task", "parent": "A", "name": "Part", "finish": "2027-05-07", "duration": 3, "worktime": True},
                                 {"tool": "create_task", "name": "B", "start": "2027-05-12", "duration": 2, "after": ["A"]}])
                row = lambda name: next(t for t in cs.schedule_facts()["tasks"] if t["name"] == name)  # noqa: E731
                days = lambda name: [row(name)[k] for k in ("start", "finish", "duration", "worktime")]  # noqa: E731
                self.assertEqual((days("A"), days("Part"), days("B")), (["2027-04-29", "2027-05-07", 6, True], ["2027-05-04", "2027-05-07", 3, True], ["2027-05-12", "2027-05-13", 2, False]))
                cs.apply([{"tool": "set_task_time", "task": "A", "start": "2027-05-03", "duration": 6}])
                self.assertEqual(days("A"), ["2027-05-03", "2027-05-11", 6, True], "still working time")
                cs.notes.clear()
                cs.apply([{"tool": "link_tasks", "from": "A", "to": "B", "lag": 1, "worktime": True}])
                self.assertTrue(any("with 1 working days' lag" in n for n in cs.notes), cs.notes)
                cs.notes.clear()
                cs.apply([{"tool": "set_task_time", "task": "B", "start": "2027-05-13", "finish": "2027-05-17"}, {"tool": "link_tasks", "from": "A", "to": "B", "type": "FINISH_START"}])
                self.assertEqual((row("B")["after"], cs.notes), ([{"task": row("A")["id"], "type": "FINISH_START", "lag": 1, "worktime": True}], []))
                cs.apply([{"tool": "set_task_time", "task": "B", "worktime": True}])
                self.assertEqual(days("B"), ["2027-05-13", "2027-05-17", 3, True])
                cs.apply([{"tool": "set_task_time", "task": "B", "worktime": False}, {"tool": "link_tasks", "from": "A", "to": "B", "worktime": False}])
                self.assertEqual((days("B")[2:], "worktime" in row("B")["after"][0]), ([5, False], False))
                self.assertEqual(rule_errors(model), [])
                self.refused(cs, {"tool": "set_task_time", "task": "A", "start": "2027-05-03", "finish": "2027-05-07", "duration": 5}, "is 4 working days, not 5")
        # Without a calendar a task moved as a whole keeps its working time.
        model, cs = self.start("IFC4", self.OPS)
        cs.refs["new-3"].TaskTime.DurationType, cs.refs["new-3"].TaskTime.ScheduleDuration = "WORKTIME", "P14D"
        cs.apply([{"tool": "set_task_time", "task": "Walls", "start": "2027-04-08", "finish": "2027-04-27"}])
        self.assertEqual((cs.refs["new-3"].TaskTime.DurationType, cs.refs["new-3"].TaskTime.ScheduleDuration), ("WORKTIME", "P14D"))
        _, old = self.start("IFC2X3", self.OPS)
        self.refused(old, {"tool": "set_task_time", "task": "Walls", "duration": 3, "worktime": True}, "IFC2X3 does not say")
        self.refused(old, {"tool": "link_tasks", "from": "Walls", "to": "Slabs", "lag": 1, "worktime": True}, "IFC2X3 does not say")

    def test_copied(self):
        """copy_work_schedule keeps a plan as a baseline: its tasks with nesting, days, order and calendar, without elements or progress (1.77.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                new = schema != "IFC2X3"
                model, cs = self.start(schema, self.OPS + [
                    {"tool": "link_tasks", "from": "Walls", "to": "Slabs", "type": "START_START", "lag": 3}, {"tool": "set_task_time", "task": "Walls", "completion": 0.5, "actual_start": "2027-04-02"},
                    {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "height": 3, "thickness": 0.2}]
                    + ([{"tool": "assign_phase", "ids": ["new-6"], "phase": "Walls"}, {"tool": "create_work_calendar", "name": "Week", "work_times": [{"weekdays": [1, 2]}]}, {"tool": "assign_work_calendar", "calendar": "Week", "ids": ["new-1", "new-3"]}] if new else []))
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "copy_work_schedule", "schedule": "Main", "name": "Baseline 1", "identification": "B1", "predefined_type": "BASELINE"},
                          {"tool": "copy_work_schedule", "schedule": "Main", "name": "As it is", "progress": True}])
                self.assertEqual(rule_errors(model), [])
                facts = cs.schedule_facts()
                names = {t["id"]: t["name"] for t in facts["tasks"]}
                at = {s["name"]: s for s in facts["schedules"]}
                self.assertEqual([(s["identification"], s["predefined_type"], s["start"], s["finish"]) for s in at.values()],
                                 [("MS", "PLANNED", "2027-04-01", "2027-05-31"), ("B1", "BASELINE", "2027-04-01", "2027-05-31"), ("MS", "PLANNED", "2027-04-01", "2027-05-31")])
                keys = ("name", "identification", "milestone", "start", "finish", "duration", "completion", "actual_start")
                rows = lambda s: [[t[k] for k in keys] + [names.get(t["parent"]), [(names[a["task"]], a["type"], a["lag"]) for a in t["after"]]] for t in facts["tasks"] if t["schedule"] == at[s]["id"]]  # noqa: E731
                self.assertEqual(rows("As it is"), rows("Main"))
                self.assertEqual(rows("Baseline 1"), [[None if i in (6, 7) else v for i, v in enumerate(r)] for r in rows("Main")])
                self.assertEqual(len({t["id"] for t in facts["tasks"]}), 12)
                self.assertEqual({at[s]["name"] for s in at if any(t["elements"] for t in facts["tasks"] if t["schedule"] == at[s]["id"])}, {"Main"} if new else set())
                if new:
                    self.assertEqual(len(facts["calendars"][0]["assigned"]), 6)
                cs.apply([{"tool": "set_task_time", "task": cs.refs["new-1"].GlobalId and next(t["id"] for t in facts["tasks"] if t["name"] == "Walls" and t["schedule"] == at["Baseline 1"]["id"]), "start": "2027-03-01"}])
                self.assertEqual([t["start"] for t in cs.schedule_facts()["tasks"] if t["name"] == "Walls"], ["2027-04-01", "2027-03-01", "2027-04-01"], "the times are the copy's own")
                self.refused(cs, {"tool": "copy_work_schedule", "schedule": "Main", "name": "baseline 1"}, "already")

    def test_links(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS)
                after = lambda name="Slabs": [(a["type"], a["lag"]) for t in cs.schedule_facts()["tasks"] if t["name"] == name for a in t["after"]]  # noqa: E731
                [rel] = [r for r in model.by_type("IfcRelSequence") if r.RelatedProcess == cs.refs["new-4"]]
                guid = rel.GlobalId
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "lag": 3}])
                self.assertEqual((after(), rel.GlobalId), ([("FINISH_START", 3)], guid), "changed in place")
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "type": "START_START"}])
                self.assertEqual(after(), [("START_START", 3)], "the lag stays")
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "lag": -2}])
                self.assertEqual(after(), [("START_START", -2)])
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "lag": 40}])
                self.assertTrue(any("breaks its sequence START_START with 40 days' lag" in n for n in cs.notes), cs.notes)
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "lag": 0}])
                if schema != "IFC2X3":
                    self.assertEqual(len(model.by_type("IfcLagTime")), 0, "no lag left behind")
                for op, words in (({"from": "Slabs", "to": "Walls"}, "in a circle"), ({"from": "Walls", "to": "Walls"}, "the same task"), ({"from": "Walls", "to": "Structure"}, "nested in"),
                                  ({"from": "Walls", "to": "Slabs", "type": "AFTER"}, "type must be one of"), ({"from": "Walls", "to": "Slabs", "lag": 1.5}, "whole number of days"),
                                  ({"from": "Structure", "to": "Main", "remove": True}, "no task named 'Main'")):
                    self.refused(cs, {"tool": "link_tasks", **op}, words)
                cs.apply([{"tool": "link_tasks", "from": "Walls", "to": "Slabs", "remove": True}])
                self.assertEqual(after(), [])
                self.assertEqual(rule_errors(model), [])

    def test_move(self):
        """A task moved with what is nested in it, into another task, to a schedule's root or before a task (1.81.0)."""
        ops = [{"tool": "create_work_schedule", "name": "Main", "identification": "MS"}] + [
            {"tool": "create_task", "name": n, "identification": n, "start": a, "finish": b, **({"parent": p} if p else {})}
            for n, p, a, b in (("A", None, "2027-04-01", "2027-04-30"), ("B", "A", "2027-04-02", "2027-04-20"), ("C", "B", "2027-04-02", "2027-04-10"), ("D", None, "2027-05-01", "2027-05-31"), ("E", None, "2027-06-01", "2027-06-02"))]
        ops += [{"tool": "create_work_schedule", "name": "Other", "identification": "O"}, {"tool": "link_tasks", "from": "C", "to": "E"}]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, ops)

                def tree():
                    facts = cs.schedule_facts()
                    names = {t["id"]: t["name"] for t in facts["tasks"]}
                    below = lambda ids: [(names[i], below(k)) if (k := [t.GlobalId for t in cs.nested_under(model.by_guid(i), "IfcTask")]) else names[i] for i in ids]  # noqa: E731
                    return {s["name"]: below(s["tasks"]) for s in facts["schedules"]}
                rows = lambda: {t["name"]: [t[k] for k in ("id", "start", "finish", "duration", "after")] for t in cs.schedule_facts()["tasks"]}  # noqa: E731
                kept, inner = rows(), ("B", ["C"])
                for place, there in (({"parent": "D"}, {"Main": ["A", ("D", [inner]), "E"], "Other": []}),
                                     ({"before": "A"}, {"Main": [inner, "A", "D", "E"], "Other": []}),
                                     ({"before": "D"}, {"Main": ["A", inner, "D", "E"], "Other": []}),
                                     ({"schedule": "Main"}, {"Main": ["A", "D", "E", inner], "Other": []}),
                                     ({"schedule": "Other"}, {"Main": ["A", "D", "E"], "Other": [inner]}),
                                     ({"parent": "A"}, {"Main": [("A", [inner]), "D", "E"], "Other": []})):
                    cs.apply([{"tool": "move_task", "task": "B", **place}])
                    self.assertEqual((tree(), rows()), (there, kept), place)
                    self.assertEqual({t["schedule"] for t in cs.schedule_facts()["tasks"] if t["name"] in "BC"}, {next(s["id"] for s in cs.schedule_facts()["schedules"] if s["name"] == ("Other" if place == {"schedule": "Other"} else "Main"))})
                    self.assertEqual(rule_errors(model), [])
                self.assertTrue(any("'B' (2027-04-02 to 2027-04-20) lies outside 'D'" in n for n in cs.notes), cs.notes)
                cs.apply([{"tool": "move_task", "task": "D", "before": "B"}, {"tool": "move_task", "task": "D", "before": "C"}])
                self.assertEqual(tree()["Main"], [("A", [("B", ["D", "C"])]), "E"])
                for place, words in (({"parent": "C"}, "into itself"), ({"parent": "B"}, "into itself"), ({"before": "C"}, "into itself"), ({"before": "B"}, "before itself"), ({"parent": "E"}, "its own whole"),
                                     ({"parent": "A", "schedule": "Other"}, "give one of"), ({}, "give one of")):
                    self.refused(cs, {"tool": "move_task", "task": "B", **place}, words)
        # The schedules span their tasks, and working time is held against the calendar of the new place.
        model, cs = self.start("IFC4", ops + [{"tool": "create_work_calendar", "name": "Week", "work_times": [{"weekdays": [1, 2, 3, 4, 5]}]}, {"tool": "create_work_calendar", "name": "All", "work_times": [{"weekdays": [1, 2, 3, 4, 5, 6, 7]}]},
                                              {"tool": "assign_work_calendar", "calendar": "Week", "ids": ["new-1"]}, {"tool": "assign_work_calendar", "calendar": "All", "ids": ["new-7"]},
                                              {"tool": "set_task_time", "task": "D", "worktime": True}, {"tool": "move_task", "task": "D", "schedule": "Other"}])
        self.assertEqual([(s["name"], s["start"], s["finish"]) for s in cs.schedule_facts()["schedules"]], [("Main", "2027-04-01", "2027-06-02"), ("Other", "2027-05-01", "2027-05-31")])
        self.assertTrue(any("'D' is 21 working days, and the work calendar of its new place has 31" in n for n in cs.notes), cs.notes)

    def test_a_given_start_stays(self):
        """A start somebody gave is kept while it is before the first task (1.160.0); one from the tasks, or from the making, follows them."""
        task = lambda name, start, **k: {"tool": "create_task", "name": name, "identification": name, "start": start, "duration": 5, **k}  # noqa: E731
        when = lambda name, start: {"tool": "set_task_time", "task": name, "start": start, "duration": 5}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, made = self.start(schema, [{**self.OPS[0], "start": "2027-03-01"}, {"tool": "create_work_schedule", "name": "Free", "identification": "F"},
                                                  task("A", "2027-03-08", schedule="Main"), task("B", "2027-03-15", schedule="Free")])

                def starts(cs):
                    return {s["name"]: s["start"] for s in cs.schedule_facts()["schedules"]}
                self.assertEqual(starts(made), {"Main": "2027-03-01", "Free": "2027-03-15"})
                self.assertEqual(made.schedule_facts()["schedules"][0]["finish"], "2027-03-12", "the finish spans the tasks as before")
                for op, main, free in ((when("A", "2027-03-10"), "2027-03-01", "2027-03-15"), (when("B", "2027-03-20"), "2027-03-01", "2027-03-20"),
                                       (task("C", "2027-03-05", schedule="Main"), "2027-03-01", "2027-03-20"), ({"tool": "remove_phase", "id": "C", "confirm": True}, "2027-03-01", "2027-03-20"),
                                       (task("D", "2027-03-04", schedule="Free"), "2027-03-01", "2027-03-04"), ({"tool": "move_task", "task": "D", "schedule": "Main"}, "2027-03-01", "2027-03-20"),
                                       (when("D", "2027-02-20"), "2027-02-20", "2027-03-20"), (when("D", "2027-02-25"), "2027-02-25", "2027-03-20")):
                    cs = core.ChangeSet(model)  # another day's change set knows only what the file says
                    cs.apply([op])
                    self.assertEqual(starts(cs), {"Main": main, "Free": free}, op)
                self.assertEqual(rule_errors(model), [])
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "copy_work_schedule", "schedule": "Main", "name": "Copy", "identification": "C"}, {"tool": "set_task_time", "task": next(t["id"] for t in made.schedule_facts()["tasks"] if t["name"] == "D"), "start": "2027-02-26"}])
                self.assertEqual(starts(cs), {"Main": "2027-02-26", "Free": "2027-03-20", "Copy": "2027-02-25"})
        # create_phase, and a start on the very day the schedule is made: a time of that day is the making's, its midnight a day somebody wrote.
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for given, want in (("2027-03-01T00:00:00", "2027-03-01T00:00:00"), ("2027-03-01T10:00:01", "2027-03-08T00:00:00"), ("2027-03-01T10:00:00", "2027-03-08T00:00:00")):
                with self.subTest(schema, given=given):
                    model, cs = self.start(schema, self.OPS[:1])
                    s = cs.refs["new-1"]
                    s.CreationDate, s.StartTime = "2027-03-01T10:00:00", given
                    cs.apply([{"tool": "create_phase", "name": "Demolition", "predefined_type": "DEMOLITION", "start": "2027-03-08", "finish": "2027-03-10"}])
                    self.assertEqual((s.StartTime, s.FinishTime), (want, "2027-03-10T23:59:59"))

    def test_a_given_finish_stays(self):
        """A finish somebody gave is kept while it is after the last task (1.161.0); one from the tasks follows them."""
        task = lambda name, finish, **k: {"tool": "create_task", "name": name, "identification": name, "finish": finish, "duration": 5, **k}  # noqa: E731
        when = lambda name, finish: {"tool": "set_task_time", "task": name, "finish": finish, "duration": 5}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, made = self.start(schema, [{**self.OPS[0], "start": "2027-03-01", "finish": "2027-06-30"}, {"tool": "create_work_schedule", "name": "Free", "identification": "F"},
                                                  task("A", "2027-04-10", schedule="Main"), task("B", "2027-04-20", schedule="Free")])

                def days(cs):
                    return {s["name"]: (s["start"], s["finish"]) for s in cs.schedule_facts()["schedules"]}
                self.assertEqual(days(made), {"Main": ("2027-03-01", "2027-06-30"), "Free": ("2027-04-16", "2027-04-20")})
                for op, main, free in ((when("A", "2027-04-15"), "2027-06-30", "2027-04-20"), (when("B", "2027-04-18"), "2027-06-30", "2027-04-18"),
                                       (task("C", "2027-05-05", schedule="Free"), "2027-06-30", "2027-05-05"), ({"tool": "move_task", "task": "C", "schedule": "Main"}, "2027-06-30", "2027-04-18"),
                                       ({"tool": "remove_phase", "id": "C", "confirm": True}, "2027-06-30", "2027-04-18"), (when("A", "2027-07-10"), "2027-07-10", "2027-04-18"),
                                       (when("A", "2027-07-05"), "2027-07-05", "2027-04-18")):
                    cs = core.ChangeSet(model)
                    cs.apply([op])
                    self.assertEqual({k: v[1] for k, v in days(cs).items()}, {"Main": main, "Free": free}, op)
                    self.assertEqual(days(cs)["Main"][0], "2027-03-01")
                self.assertEqual(rule_errors(model), [])
        model, cs = self.start("IFC4", [{**self.OPS[0], "finish": "2027-06-30"}, {"tool": "create_phase", "name": "Demolition", "predefined_type": "DEMOLITION", "start": "2027-03-08", "finish": "2027-03-10"}])
        self.assertEqual(cs.refs["new-1"].FinishTime, "2027-06-30T23:59:59")

    def test_plan_and_refusals(self):
        model, cs = self.start("IFC4X3_ADD2", [{"tool": "create_work_schedule", "name": "A", "plan": "Works", "start": "2027-01-01", "finish": "2027-12-31"},
                                              {"tool": "create_work_schedule", "name": "B", "plan": "works"}])
        [plan] = model.by_type("IfcWorkPlan")
        facts = cs.schedule_facts()
        self.assertEqual([facts["plans"][0]["name"], facts["plans"][0]["schedules"]], ["Works", [s["id"] for s in facts["schedules"]]])
        self.assertEqual((facts["schedules"][0]["start"], facts["schedules"][0]["finish"], facts["schedules"][0]["predefined_type"]), ("2027-01-01", "2027-12-31", None))
        self.assertEqual([d.is_a() for r in model.by_type("IfcRelDeclares") for d in r.RelatedDefinitions], ["IfcWorkPlan"], "the plan is declared, its parts not")
        self.assertEqual(rule_errors(model), [])
        self.refused(cs, {"tool": "create_task", "name": "X"}, "2 work schedules: name one in schedule")
        self.refused(cs, {"tool": "create_work_schedule", "name": "a"}, "has a work schedule named 'a' already")
        self.refused(cs, {"tool": "create_task", "name": "X", "schedule": "A", "predefined_type": "PAINTING"}, "predefined_type must be one of")
        self.refused(cs, {"tool": "create_task", "name": "X", "schedule": "A", "milestone": True, "start": "2027-01-01", "finish": "2027-01-02"}, "give one day")
        self.refused(cs, {"tool": "create_task", "name": "X", "schedule": "A", "after": ["A"]}, "after[0]: no task named 'A'")
        cs.apply([{"tool": "create_task", "name": "X", "schedule": "A"}])
        self.refused(cs, {"tool": "create_task", "name": "Y", "schedule": "B", "parent": "X"}, "a task is in its parent's schedule")
        self.refused(cs, {"tool": "create_task", "name": "Y", "parent": "X", "after": ["X"]}, "which it is nested in")
        self.refused(cs, {"tool": "delete_elements", "ids": ["new-1"], "confirm": True}, "a schedule once its tasks are gone")
        cs.apply([{"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual([s["name"] for s in cs.schedule_facts()["schedules"]], ["A"], "one without tasks is deleted")
        self.assertEqual(rule_errors(model), [])
        _, old = self.start("IFC2X3", [])
        self.refused(old, {"tool": "create_task", "name": "X", "identification": "1"}, "the model has no work schedule")
        self.refused(old, {"tool": "create_work_schedule", "name": "X"}, "requires an identification of every work schedule")
        self.refused(old, {"tool": "create_task", "name": "X", "predefined_type": "MOVE"}, "has no predefined_type")
        self.refused(old, {"tool": "create_task", "name": "X"}, "requires an identification of every task")

    def test_removed(self):
        """remove_phase takes a task with its parts, times and sequences, in IFC2X3 with its time control and dates."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS)
                cs.apply([{"tool": "remove_phase", "id": "Structure", "confirm": True}])
                self.assertEqual([t.Name for t in model.by_type("IfcTask")], ["Complete"])
                left = "IfcScheduleTimeControl" if schema == "IFC2X3" else "IfcTaskTime"
                self.assertEqual((len(model.by_type(left)), len(model.by_type("IfcRelSequence")), len(model.by_type("IfcRelNests"))), (1, 0, 0))
                self.assertEqual(cs.schedule_facts()["schedules"][0]["start"], "2027-05-31")
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "remove_phase", "id": "Complete", "confirm": True}])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcWorkSchedule", "IfcTask", "IfcRelAssignsToControl", left)], [0, 0, 0, 0])
                if schema == "IFC2X3":
                    self.assertEqual(len(model.by_type("IfcCalendarDate")), 0)

    def test_phases_and_derived(self):
        """A task takes elements as a phase does, and the GlobalIds are derived."""
        wall = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}
        made = []
        for _ in range(2):
            model, cs = self.start("IFC4", self.OPS + [wall, {"tool": "assign_phase", "ids": ["new-6"], "phase": "new-3"}], changeset_id="plan")
            self.assertEqual(next(t["elements"] for t in cs.schedule_facts()["tasks"] if t["name"] == "Walls"), [cs.refs["new-6"].GlobalId])
            made.append([x.GlobalId for c in ("IfcControl", "IfcProcess", "IfcRelSequence", "IfcRelNests", "IfcRelAssigns") for x in model.by_type(c)])
        self.assertEqual(made[0], made[1])


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class CostTest(Case):
    WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}
    OPS = [WALL, {**WALL, "start": [0, 5], "end": [6, 5]},
           {"tool": "create_cost_schedule", "name": "Estimate", "identification": "K1", "predefined_type": "ESTIMATE", "status": "DRAFT", "currency": "SEK"}]
    ITEMS = [{"tool": "create_cost_item", "name": "Walls", "identification": "1", "values": [{"category": "*"}]},
             {"tool": "create_cost_item", "parent": "Walls", "name": "Outer walls", "identification": "1.1",
              "values": [{"amount": 1450, "category": "Material", "unit_basis": {"value": 1, "unit": "m2"}}, {"amount": 620.5, "category": "Labour", "unit_basis": {"unit": "h"}}]},
             {"tool": "create_cost_item", "parent": "new-4", "name": "Rent", "values": [{"amount": 95}], "quantities": [{"name": "A", "value": 2, "unit": "d"}, {"name": "B", "value": 12, "unit": "h"}]}]

    def test_items(self):
        for schema in SCHEMAS[:2]:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS + self.ITEMS)
                self.assertEqual(rule_errors(model), [])
                g = lambda ref: cs.refs[ref].GlobalId  # noqa: E731
                facts = cs.cost_facts()
                self.assertEqual(facts["currency"], "SEK")
                [s] = facts["schedules"]
                self.assertEqual((s["name"], s["identification"], s["predefined_type"], s["status"], s["items"]), ("Estimate", "K1", "ESTIMATE", "DRAFT", [g("new-4")]))
                walls, outer, rent = facts["items"]
                self.assertEqual((walls["items"], outer["parent"], outer["schedule"]), ([g("new-5"), g("new-6")], g("new-4"), s["id"]))
                self.assertEqual([(v["amount"], v["category"], v["unit_basis"]) for v in walls["values"] + outer["values"] + rent["values"]],
                                 [(None, "*", None), (1450, "Material", {"value": 1, "unit": "m2"}), (620.5, "Labour", {"value": 1, "unit": "h"}), (95, None, None)])
                self.assertEqual([(q["name"], q["value"], q["unit"], q["element"]) for q in rent["quantities"]], [("A", 172800, "s", None), ("B", 43200, "s", None)])
                self.assertEqual({q.Unit.Name for q in cs.refs["new-6"].CostQuantities}, {"day", "hour"}, "the project has no time unit")
                self.assertEqual(len(model.by_type("IfcRelNests")), 1)

    def test_quantities_follow(self):
        """The elements' own quantities are the item's, follow a change of an element, and leave with it."""
        model, cs = self.start("IFC4X3_ADD2", self.OPS + self.ITEMS + [{"tool": "assign_cost", "item": "Outer walls", "ids": ["new-1", "new-2"], "quantity_name": "NetSideArea"}])
        item = cs.refs["new-5"]
        areas = lambda: sorted(round(q["value"], 3) for i in cs.cost_facts()["items"] if i["id"] == item.GlobalId for q in i["quantities"])  # noqa: E731
        self.assertEqual(areas(), [12, 18])
        self.assertEqual({q["element"] for i in cs.cost_facts()["items"] for q in i["quantities"] if q["element"]}, {cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId})
        cs.apply([{"tool": "edit_element", "id": "new-1", "height": 4}, {"tool": "assign_cost", "item": "new-5", "ids": ["new-1"], "quantity_name": "Qto_WallBaseQuantities.NetSideArea"}])
        self.assertEqual(areas(), [16, 18], "measured anew, and given twice it counts once")
        self.refused(cs, {"tool": "assign_cost", "item": "new-5", "ids": ["new-1"], "quantity_name": "Length"}, "of one kind and unit")
        self.refused(cs, {"tool": "assign_cost", "item": "new-5", "ids": ["new-1"], "quantity_name": "Nothing"}, "has no quantity named Nothing")
        self.refused(cs, {"tool": "assign_cost", "item": "Rent", "ids": ["new-1"], "quantity_name": "NetSideArea"}, "a quantity of its own, A, B")
        self.refused(cs, {"tool": "assign_cost", "item": "Rent", "ids": ["new-3"]}, "covers elements, spaces, tasks")
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual(areas(), [16], "a deleted wall is not counted")
        cs.apply([{"tool": "assign_cost", "item": "new-5", "ids": ["new-1"], "remove": True}])
        self.assertEqual((areas(), item.Controls, item.CostQuantities), ([], (), None))
        self.assertTrue(cs.quantities_named(cs.refs["new-1"], "NetSideArea"), "the wall keeps its quantity")
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "delete_elements", "ids": ["new-3", "new-4"], "confirm": True}])
        self.assertEqual([len(model.by_type(c)) for c in ("IfcCostSchedule", "IfcCostItem", "IfcCostValue", "IfcRelNests", "IfcQuantityTime")], [0, 0, 0, 0, 0])
        self.assertEqual(rule_errors(model), [])

    def test_ifc2x3(self):
        """IFC2X3 relates the values and has no quantities of an item."""
        model, cs = self.start("IFC2X3", self.OPS)
        cs.apply([{"tool": "create_cost_item", "name": "Walls", "values": [{"amount": 100, "category": "Material", "unit_basis": {"unit": "m3"}}, {"amount": 50, "category": "Labour"}]},
                  {"tool": "assign_cost", "item": "Walls", "ids": ["new-1"]}])
        [item] = cs.cost_facts()["items"]
        self.assertEqual([(v["amount"], v["category"], v["unit_basis"]) for v in item["values"]], [(100, "Material", {"value": 1, "unit": "m3"}), (50, "Labour", None)])
        self.assertEqual((item["elements"], item["schedule"]), ([cs.refs["new-1"].GlobalId], cs.refs["new-3"].GlobalId))
        self.assertEqual(rule_errors(model), [])
        for op, words in (({"tool": "create_cost_item", "name": "X", "identification": "1"}, "has no identification"), ({"tool": "create_cost_item", "name": "X", "values": [{"amount": 1}]}, "values[0]: IFC2X3 requires"),
                          ({"tool": "create_cost_item", "name": "X", "quantities": [{"name": "A", "value": 1, "unit": "m"}]}, "has no quantities"),
                          ({"tool": "assign_cost", "item": "Walls", "ids": ["new-1"], "quantity_name": "Length"}, "has no quantities"),
                          ({"tool": "create_cost_schedule", "name": "B"}, "requires an identification"), ({"tool": "create_cost_schedule", "name": "B", "identification": "K1"}, "which no other has")):
            self.refused(cs, op, words)
        cs.apply([{"tool": "delete_elements", "ids": [item["id"]], "confirm": True}])
        self.assertEqual([len(model.by_type(c)) for c in ("IfcCostItem", "IfcRelAssociatesAppliedValue", "IfcCostValue")], [0, 0, 0])
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        _, cs = self.start("IFC4", [])
        self.refused(cs, {"tool": "create_cost_item", "name": "X"}, "no cost schedule: make one")
        cs.apply([{"tool": "create_cost_schedule", "name": "S"}, {"tool": "create_cost_schedule", "name": "T"}])
        item = {"tool": "create_cost_item", "name": "X", "schedule": "S"}
        for op, words in (({"name": "X", "schedule": None}, "2 cost schedules"), ({"values": [{"amount": 1}]}, "has no currency for the amounts"), ({"values": [{}]}, "values[0] needs an amount"),
                          ({"values": [{"category": "*"}, {"amount": 1, "unit_basis": {"unit": "pcs"}}]}, "values[1].unit_basis"), ({"quantities": [{"name": "A", "value": 1.5, "unit": "pcs"}]}, "whole number"),
                          ({"quantities": [{"name": "A", "value": 1, "unit": "m"}, {"name": "B", "value": 1, "unit": "m2"}]}, "of one kind, not m and m2"),
                          ({"quantities": [{"name": "A", "value": -1, "unit": "m"}]}, "quantities[0].value")):
            self.refused(cs, {**item, **op}, words)
        self.refused(cs, {"tool": "create_cost_schedule", "name": "s"}, "already")
        cs.apply([{"tool": "create_cost_schedule", "name": "U", "currency": "EUR"}])
        self.refused(cs, {"tool": "create_cost_schedule", "name": "V", "currency": "SEK"}, "the model's currency is EUR")


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class CostEditTest(Case):
    """edit_cost_item and remove_cost_item (1.59.0, catalogue 1.50.0)."""
    OPS = [{"tool": "create_cost_schedule", "name": "Estimate", "identification": "K1", "currency": "SEK"},
           {"tool": "create_cost_item", "name": "Walls", "values": [{"amount": 10, "category": "Material"}]},
           {"tool": "create_cost_item", "parent": "new-2", "name": "Outer", "description": "Brick", "values": [{"amount": 5, "category": "Material", "unit_basis": {"value": 1, "unit": "m2"}}]},
           {"tool": "create_cost_item", "parent": "new-3", "name": "Mortar"},
           {"tool": "create_cost_item", "name": "Roof"}]

    def test_edit(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                later = schema != "IFC2X3"
                model, cs = self.start(schema, self.OPS)
                item, count = cs.refs["new-3"], len(list(model))
                guid = item.GlobalId
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "edit_cost_item", "item": "Outer", "name": "Outer walls", "description": "", "values": [{"amount": 7, "category": "Material", "unit_basis": {"value": 1, "unit": "m2"}}]}])
                self.assertEqual((item.GlobalId, item.Name, item.Description, len(list(model))), (guid, "Outer walls", None, count))
                row = next(x for x in cs.cost_facts()["items"] if x["id"] == guid)
                self.assertEqual([v["amount"] for v in row["values"]], [7])
                self.assertEqual((len(row["items"]), row["parent"] is not None), (1, True))
                if later:
                    cs.apply([{"tool": "edit_cost_item", "item": guid, "identification": "1.1", "quantities": [{"name": "Area", "value": 12, "unit": "m2"}]}])
                    row = next(x for x in cs.cost_facts()["items"] if x["id"] == guid)
                    self.assertEqual((row["identification"], [q["value"] for q in row["quantities"]]), ("1.1", [12]))
                    cs.apply([{"tool": "edit_cost_item", "item": guid, "quantities": [], "values": []}])
                    self.assertEqual((item.CostQuantities, item.CostValues, len(model.by_type("IfcPhysicalSimpleQuantity"))), (None, None, 0))
                else:
                    self.refused(cs, {"tool": "edit_cost_item", "item": guid, "identification": "1"}, "no identification")
                self.refused(cs, {"tool": "edit_cost_item", "item": guid}, "give name")
                self.assertEqual(rule_errors(model), [])

    def test_place(self):
        """An item moved with what is nested in it, into another item, to a schedule's root or before an item (1.77.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS + [{"tool": "create_cost_schedule", "name": "Other", "identification": "K2"}])

                def tree():
                    facts = cs.cost_facts()
                    items = {x["id"]: x for x in facts["items"]}
                    below = lambda ids: [(items[i]["name"], below(items[i]["items"])) if items[i]["items"] else items[i]["name"] for i in ids]  # noqa: E731
                    return {s["name"]: below(s["items"]) for s in facts["schedules"]}
                for place, there in (({"parent": "Roof"}, {"Estimate": ["Walls", ("Roof", [("Outer", ["Mortar"])])], "Other": []}),
                                     ({"before": "Walls"}, {"Estimate": [("Outer", ["Mortar"]), "Walls", "Roof"], "Other": []}),
                                     ({"before": "Roof", "name": "Outer"}, {"Estimate": ["Walls", ("Outer", ["Mortar"]), "Roof"], "Other": []}),
                                     ({"schedule": "Other"}, {"Estimate": ["Walls", "Roof"], "Other": [("Outer", ["Mortar"])]}),
                                     ({"parent": "Walls"}, {"Estimate": [("Walls", [("Outer", ["Mortar"])]), "Roof"], "Other": []})):
                    cs.apply([{"tool": "edit_cost_item", "item": "Outer", **place}])
                    self.assertEqual(tree(), there, place)
                    self.assertEqual(rule_errors(model), [])
                for place, words in (({"parent": "Mortar"}, "into itself"), ({"parent": "Outer"}, "into itself"), ({"before": "Mortar"}, "into itself"), ({"before": "Outer"}, "before itself"),
                                     ({"parent": "Roof", "schedule": "Other"}, "give one of")):
                    self.refused(cs, {"tool": "edit_cost_item", "item": "Outer", **place}, words)

    def test_the_elements_quantities_stay(self):
        model, cs = self.start("IFC4", self.OPS + [{"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "height": 2, "thickness": 0.2},
                                                   {"tool": "assign_cost", "item": "new-3", "ids": ["new-6"], "quantity_name": "NetSideArea"}])
        item = cs.refs["new-3"]
        self.refused(cs, {"tool": "edit_cost_item", "item": "Outer", "quantities": [{"name": "Area", "value": 12, "unit": "m2"}]}, "elements it covers")
        cs.apply([{"tool": "edit_cost_item", "item": "Outer", "quantities": [], "name": "O"}])
        self.assertEqual((item.Name, item.CostQuantities[0].Name), ("O", "NetSideArea"))

    def test_remove(self):
        for schema in SCHEMAS:
            for nested, left in (("move", ["Outer", "Roof", "Mortar"]), ("delete", ["Roof"])):
                with self.subTest(schema, nested=nested):
                    model, cs = self.start(schema, self.OPS)
                    walls, roof = cs.refs["new-2"], cs.refs["new-5"]
                    guid = walls.GlobalId
                    self.refused(cs, {"tool": "remove_cost_item", "item": "Walls", "confirm": True}, "nested delete")
                    self.refused(cs, {"tool": "remove_cost_item", "item": "Walls", "nested": nested}, "confirm")
                    cs = core.ChangeSet(model)
                    cs.apply([{"tool": "remove_cost_item", "item": "Walls", "nested": nested, "confirm": True}])
                    self.assertIn(guid, [d["guid"] for d in cs.deleted])
                    facts = cs.cost_facts()
                    names = {x["id"]: x["name"] for x in facts["items"]}
                    self.assertEqual(sorted(names.values()), sorted(left))
                    self.assertEqual([names[g] for g in facts["schedules"][0]["items"]], [x for x in left if x != "Mortar"])
                    self.assertEqual(sum(1 for v in model.by_type("IfcCostValue")), 1 if nested == "move" else 0)
                    self.assertEqual(roof.Name, "Roof")
                    self.assertEqual(rule_errors(model), [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class CalendarTest(Case):
    """create_work_calendar, edit_work_calendar and assign_work_calendar (1.59.0, catalogue 1.50.0)."""
    WEEK = {"name": "Week", "weekdays": [1, 2, 3, 4, 5], "hours": [{"start": "12:15", "finish": "16:00"}, {"start": "07:00", "finish": "11:30"}]}
    CALENDAR = {"tool": "create_work_calendar", "name": "Site hours", "identification": "C1", "predefined_type": "FIRSTSHIFT", "work_times": [WEEK],
                "days_off": [{"name": "Summer", "start": "2027-07-12", "finish": "2027-08-06"}, {"name": "New Year", "start": "2027-01-01", "yearly": True}]}
    OPS = [{"tool": "create_work_schedule", "name": "Main", "identification": "MS"}, {"tool": "create_task", "name": "Walls", "identification": "1", "start": "2027-04-01", "duration": 20}]

    def test_calendar(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, self.OPS + [self.CALENDAR, {"tool": "assign_work_calendar", "calendar": "new-3", "ids": ["new-1"]}])
                c, s, t = (cs.refs["new-%d" % i] for i in (3, 1, 2))
                [got] = cs.schedule_facts()["calendars"]
                self.assertEqual((got["name"], got["predefined_type"], got["assigned"]), ("Site hours", "FIRSTSHIFT", [s.GlobalId]))
                self.assertEqual(got["work_times"], [{"name": "Week", "weekdays": [1, 2, 3, 4, 5], "hours": [{"start": "07:00", "finish": "11:30"}, {"start": "12:15", "finish": "16:00"}], "start": None, "finish": None}])
                self.assertEqual(sorted(got["days_off"], key=str), sorted([{"name": "Summer", "start": "2027-07-12", "finish": "2027-08-06", "yearly": False},
                                                                             {"name": "New Year", "start": "2027-01-01", "finish": None, "yearly": True}], key=str))
                self.assertEqual(cs.schedule_facts()["tasks"][0]["schedule"], s.GlobalId, "the calendar is no schedule")
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "edit_work_calendar", "calendar": "Site hours", "identification": "", "days_off": [], "work_times": [{"hours": [{"start": "06:00", "finish": "14:00"}]}]}])
                [got] = cs.schedule_facts()["calendars"]
                self.assertEqual((got["identification"], got["days_off"], got["work_times"][0]["weekdays"], got["assigned"]), (None, [], None, [s.GlobalId]))
                self.assertEqual((len(model.by_type("IfcWorkTime")), len(model.by_type("IfcTimePeriod"))), (1, 1))
                cs.apply([dict(self.CALENDAR, name="Nights"), {"tool": "assign_work_calendar", "calendar": "Nights", "ids": [s.GlobalId, t.GlobalId]}])
                self.assertEqual([len(x["assigned"]) for x in cs.schedule_facts()["calendars"]], [0, 2])
                self.assertTrue(any("left the calendar" in n for n in cs.notes))
                cs.apply([{"tool": "assign_work_calendar", "calendar": "Nights", "ids": [t.GlobalId], "remove": True}])
                self.assertEqual([len(x["assigned"]) for x in cs.schedule_facts()["calendars"]], [0, 1])
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "delete_elements", "ids": [x.GlobalId for x in model.by_type("IfcWorkCalendar")], "confirm": True}])
                self.assertEqual([len(model.by_type(k)) for k in ("IfcWorkCalendar", "IfcWorkTime", "IfcRecurrencePattern", "IfcTimePeriod", "IfcWorkSchedule")], [0, 0, 0, 0, 1])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        _, cs = self.start("IFC4", self.OPS)
        times = lambda **x: dict(self.CALENDAR, work_times=[x])  # noqa: E731
        for op, words in ((times(weekdays=[0]), "1 for Monday"), (times(hours=[{"start": "22:00", "finish": "06:00"}]), "two periods"), (times(hours=[{"start": "25:00", "finish": "26:00"}]), "HH:MM"),
                          (times(hours=[{"start": "07:00", "finish": "12:00"}, {"start": "11:00", "finish": "16:00"}]), "overlap"), (times(start="2027-02-02", finish="2027-01-01"), "before"),
                          (dict(self.CALENDAR, work_times=[]), "1 to 200"), (dict(self.CALENDAR, days_off=[{"start": "2027-01-01", "finish": "2027-01-06", "yearly": True}]), "one day"),
                          ({"tool": "edit_work_calendar", "calendar": "X", "name": "Y"}, "no work calendar")):
            with self.subTest(op):
                self.refused(cs, op, words)
        _, cs = self.start("IFC2X3", self.OPS)
        self.refused(cs, self.CALENDAR, "IFC2X3 has no IfcWorkCalendar")


if __name__ == "__main__":
    unittest.main()
