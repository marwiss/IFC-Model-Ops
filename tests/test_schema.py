# SPDX-License-Identifier: AGPL-3.0-or-later
"""Another schema for a model (migrate_schema) and the file's header (set_header, header_facts), 1.58.0."""

import ast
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
OPS = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
       {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3},
       {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door"},
       {"tool": "create_work_schedule", "name": "Main", "identification": "S1"}, {"tool": "create_task", "schedule": "Main", "name": "Walls", "identification": "1", "start": "2027-02-01", "duration": 5},
       {"tool": "create_task", "schedule": "Main", "name": "Done", "identification": "2", "milestone": True, "start": "2027-02-08", "after": "Walls"}, {"tool": "link_tasks", "from": "Walls", "to": "Done", "type": "FINISH_START", "lag": 2},
       {"tool": "create_cost_schedule", "name": "Budget", "identification": "B1", "currency": "SEK"}, {"tool": "create_cost_item", "schedule": "Budget", "name": "Walls", "values": [{"amount": 1200, "category": "Labor"}]}]


class HeldFileTest(unittest.TestCase):
    def test_header_of_a_held_file(self):
        """A header belongs to its C++ file and does not hold it: read from a file no name holds, it is freed memory, which is mostly read
        without a sign and at times stops the program (1.59.0, in WebAssembly). So no header is read straight off a call."""
        with open(core.__file__, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        loose = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "header" and isinstance(n.value, ast.Call)]
        self.assertEqual(loose, [], "lines that read the header of a file nobody holds")


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class SchemaTest(unittest.TestCase):
    def test_old_file(self):
        """IFC2X3 to both later schemas: ids kept, the task's times and the item's values in IFC4's places, old classes under new names."""
        old = base_model("IFC2X3")
        core.ChangeSet(old).apply(OPS)
        owner = old.by_type("IfcOwnerHistory")[0]
        guid = importlib.import_module("ifcopenshell.guid").new
        steel = old.create_entity("IfcMaterial", "Steel")
        old.create_entity("IfcMechanicalMaterialProperties", Material=steel, YoungModulus=2.1e11)
        style = old.create_entity("IfcDoorStyle", guid(), owner, "D1", OperationType="SINGLE_SWING_LEFT", ConstructionType="WOOD", ParameterTakesPrecedence=False, Sizeable=False)
        machine = old.create_entity("IfcEquipmentElement", guid(), owner, "Machine")
        node = old.create_entity("IfcBoundaryNodeCondition", "Spring", LinearStiffnessX=1000.0)
        support = old.create_entity("IfcStructuralPointConnection", guid(), owner, "Support", AppliedCondition=node)
        program = old.create_entity("IfcSpaceProgram", guid(), owner, "Needs", SpaceProgramIdentifier="1", StandardRequiredArea=12.0)
        before = old.to_string()
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                new, report = core.migrate_schema(old, schema)
                self.assertEqual(old.to_string(), before, "the model given is not changed")
                self.assertEqual((new.schema_identifier, report["from"], report["schema"], report["steps"][-1]), (schema, "IFC2X3", schema, schema))
                self.assertEqual((new.by_id(style.id()).is_a(), new.by_id(style.id()).PredefinedType, new.by_id(style.id()).OperationType, new.by_id(style.id()).GlobalId), ("IfcDoorType", "DOOR", "SINGLE_SWING_LEFT", style.GlobalId))
                self.assertEqual(new.by_id(machine.id()).is_a(), "IfcBuildingElementProxy")
                self.assertEqual((report["mapped"]["IfcDoorStyle > IfcDoorType"], report["mapped"]["IfcScheduleTimeControl > IfcTaskTime"], report["mapped"]["IfcRelAssociatesAppliedValue > IfcCostItem.CostValues"]), (1, 2, 1))
                self.assertEqual((report["dropped"], report["lost"].get("IfcDoorStyle.ConstructionType")), ({"IfcSpaceProgram": 1}, 1))
                self.assertIn(program.GlobalId, report["guids"]["missing"])
                self.assertEqual(len(report["guids"]["missing"]), report["guids"]["before"] - report["guids"]["after"])
                spring = new.by_id(support.id()).AppliedCondition.TranslationalStiffnessX
                self.assertEqual((spring.is_a(), spring.wrappedValue, new.by_type("IfcCostSchedule")[0].Identification), ("IfcLinearStiffnessMeasure", 1000, "B1"))
                cs = core.ChangeSet(new)
                tasks = {t["name"]: t for t in cs.schedule_facts()["tasks"]}
                self.assertEqual((tasks["Walls"]["start"][:10], tasks["Walls"]["duration"], tasks["Done"]["milestone"]), ("2027-02-01", 5, True))
                self.assertEqual(new.by_type("IfcRelSequence")[0].TimeLag.LagValue.wrappedValue, "P2D")
                self.assertEqual(cs.cost_facts()["items"][0]["values"][0]["amount"], 1200)
                props = next(x for x in new.by_type("IfcMaterialProperties"))
                self.assertEqual((props.Name, props.Properties[0].Name, props.Properties[0].NominalValue.wrappedValue), ("Pset_MaterialMechanical", "YoungModulus", 2.1e11))
                self.assertEqual([x for x in rule_errors(new) if "ConnectsStructuralMembers" not in str(x["attribute"])], [], "the lone support of the test apart")

    def test_ifc4_file(self):
        """An IFC4 model as IFC4.3: every GlobalId and STEP id, no broken rule."""
        old = base_model("IFC4")
        core.ChangeSet(old).apply(OPS)
        wall = old.by_type("IfcWall")[0]
        colour = old.create_entity("IfcSurfaceStyle", "Red", "BOTH", [old.create_entity("IfcSurfaceStyleShading", old.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0))])
        item = old.create_entity("IfcStyledItem", wall.Representation.Representations[0].Items[0], [old.create_entity("IfcPresentationStyleAssignment", [colour])])
        plain = old.create_entity("IfcPropertySingleValue", "P", "Said of it", old.create_entity("IfcLabel", "x"))
        guid = importlib.import_module("ifcopenshell.guid").new
        pset = old.create_entity("IfcPropertySet", guid(), None, "Example", None, [plain])
        old.create_entity("IfcRelDefinesByProperties", guid(), None, None, None, [wall], pset)
        proxy = old.create_entity("IfcProxy", guid(), None, "Thing", ProxyType="PRODUCT")
        count = old.create_entity("IfcQuantityCount", "Count", None, None, 3.0)
        half = old.create_entity("IfcQuantityCount", "Half", None, None, 2.5)
        old.create_entity("IfcElementQuantity", guid(), None, "Q", None, None, [count, half])
        new, report = core.migrate_schema(old)
        self.assertEqual((report["guids"]["before"], report["guids"]["missing"], report["dropped"], report["unset"]), (report["guids"]["after"], [], {}, {}))
        self.assertEqual([s.is_a() for s in new.by_id(item.id()).Styles], ["IfcSurfaceStyle"])
        self.assertEqual((new.by_id(plain.id()).Specification, new.by_id(proxy.id()).is_a()), ("Said of it", "IfcBuildingElementProxy"))
        self.assertEqual((new.by_id(count.id()).CountValue, new.by_id(half.id()).is_a(), new.by_id(half.id()).NumberValue), (3, "IfcQuantityNumber", 2.5))
        self.assertEqual({e.id(): e.GlobalId for e in new.by_type("IfcRoot")}, {e.id(): e.GlobalId for e in old.by_type("IfcRoot")})
        self.assertEqual(rule_errors(new), [])
        was, now = ([e for e in core.facts(m)["elements"] if "Proxy" not in e["element"]] for m in (old, new))
        self.assertEqual(sorted(map(str, now)), sorted(map(str, was)))

    def test_analysis_models_resources_and_objectives(self):
        """What 1.63.0 makes in IFC2X3 reads the same in both later schemas: supports held and free, not stiffnesses of -1 and 0, a member's
        element, a resource's quantity and an objective's metric; the Axis IFC4 requires is set, and told (1.63.0)."""
        from test_analysis import ResourceTest, frame, op
        from test_shapes import house, run
        old = house("IFC2X3")
        run(old, *frame(True), op("create_element", storey="Plan 1", ifc_class="IfcColumn", name="Post", at=[0, 5], shape={"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 3}),
            op("edit_structural_item", id="new-4", element="new-15"))
        run(old, *ResourceTest.PLAN[:4], op("create_resource", name="Crew", kind="crew", tasks=["Frame"], quantity={"value": 8, "unit": "h"}),
            op("create_resource", name="Studs", kind="material", quantity={"value": 2.5, "unit": "m3"}),
            op("create_objective", name="Rooms", metrics=[{"name": "Area", "benchmark": "GREATERTHANOREQUALTO", "value": 7, "unit": "m2"}]))

        def said(model):
            cs = core._ChangeSet(model)
            got = dict(cs.structural_facts(), resources=cs.resource_facts(), objectives=cs.objective_facts())
            return {k: sorted(({f: x for f, x in r.items() if f != "axis"} for r in v), key=lambda r: str(r["id"])) for k, v in got.items()}
        was = said(old)
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                new, report = core.migrate_schema(old, schema)
                self.assertEqual(rule_errors(new), [])
                self.assertEqual(said(new), was)
                self.assertEqual((report["dropped"], report["lost"], report["unset"], report["filled"]), ({}, {}, {}, {"IfcStructuralCurveMember.Axis": 3}))
                self.assertEqual((report["mapped"]["IfcRelConnectsStructuralElement > IfcRelAssignsToProduct"], report["mapped"]["IfcStructuralLoadGroup > IfcStructuralLoadCase"]), (1, 2))
                self.assertEqual(report["guids"]["missing"], [])
                beam = next(m for m in new.by_type("IfcStructuralCurveMember") if m.Name == "Beam")
                self.assertEqual(tuple(beam.Axis.DirectionRatios), (0.0, 0.0, 1.0))

    @staticmethod
    def every_class(schema, seed):
        """A file with up to four instances of nearly every class of a schema, their values made up by their types: nothing that is built, but every place a value can have."""
        import random
        import ifcopenshell
        rnd, defs = random.Random(seed), ifcopenshell.schema_by_name(schema)
        # Left out in IFC2X3: what the core reads the meaning of, which made-up values have none of.
        classes = [e for e in defs.entities() if not e.is_abstract() and not (schema == "IFC2X3" and (e.name() in ("IfcRelConnectsStructuralElement", "IfcPresentationStyleAssignment") or e._is("IfcConstructionResource")))]
        rows, made = [], {}
        plain = {"<string>": ("'a'", "'b$,(c'", "'\\X2\\00E5\\X0\\\'\'\\X2\\000A\\X0\\x;'"), "<real>": ("1.5", "2.", "-3.25E-07"), "<number>": ("2.", "2.5"), "<integer>": ("3",), "<boolean>": (".T.", ".F."), "<logical>": (".T.", ".F.", ".U.")}

        def value(t, typed=False, deep=0):
            if deep > 6:
                return None
            if hasattr(t, "type_of_element"):
                got = [value(t.type_of_element(), typed, deep + 1) for _ in range(max(2, t.bound1()))]
                return None if None in got else "(%s)" % ",".join(dict.fromkeys(got) if got[0][0] == "#" else got)
            d = t.declared_type() if hasattr(t, "declared_type") and not hasattr(t, "name") else t
            if not hasattr(d, "name"):
                return rnd.choice(plain[str(t)]) if str(t) in plain else None
            if d.as_entity():
                there = [i for e in classes if e._is(d.name()) for i in made.get(e.name(), ())]
                return "#%d" % rnd.choice(there) if there else None
            if d.as_select_type():
                return next((v for v in (value(rnd.choice(d.as_select_type().select_list()), True, deep + 1) for _ in range(8)) if v is not None), None)
            if d.as_enumeration_type():
                got = ".%s." % rnd.choice(d.as_enumeration_type().enumeration_items())
            else:
                got = None if typed and hasattr(d.declared_type(), "type_of_element") else value(d.declared_type(), False, deep + 1)
            return "%s(%s)" % (d.name().upper(), got) if typed and got is not None else got
        for _ in range(12):  # what an instance refers to stands before it
            for e in rnd.sample(classes, len(classes)):
                got = ["*" if d else "$" if a.optional() and rnd.random() < 0.4 else "'%s'" % ifcopenshell.guid.new() if a.name() == "GlobalId" else value(a.type_of_attribute()) or ("$" if a.optional() else None)
                       for a, d in zip(e.all_attributes(), e.derived())]
                if len(made.get(e.name(), ())) < 4 and None not in got:
                    rows.append("#%d=%s(%s);" % (len(rows) + 1, e.name().upper(), ",".join(got)))
                    made.setdefault(e.name(), []).append(len(rows))
        head = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [x]'),'2;1');\nFILE_NAME('a','2026-01-01T00:00:00',(''),(''),'','','');\nFILE_SCHEMA(('%s'));\nENDSEC;\nDATA;\n" % schema
        return ifcopenshell.file.from_string(head + "\n".join(rows) + "\nENDSEC;\nEND-ISO-10303-21;\n"), len(made)

    def test_what_is_alike_is_taken_over(self):
        """The quick way (1.135.0) gives what making every instance anew gives, for nearly every class of both schemas, and makes few anew in a common file."""
        from unittest import mock
        import ifcopenshell.guid  # noqa: F401
        common = base_model("IFC4")
        core.ChangeSet(common).apply(OPS)
        for schema, model, least in (("IFC2X3", *self.every_class("IFC2X3", 1)), ("IFC4", *self.every_class("IFC4", 1)), ("IFC4", common, 0)):
            self.assertGreater(least + 520 * (model is common), 500, "classes tried")
            for to in ("IFC4", "IFC4X3_ADD2")[schema == "IFC4":]:
                with self.subTest(schema, to=to, instances=len(model.entity_names())):
                    before, laid = model.to_string(), []
                    way = core._migrate_laid
                    with mock.patch.object(core, "_migrate_laid", side_effect=lambda *a: laid.append(way(*a)) or laid[-1]):
                        new, report = core.migrate_schema(model, to)
                    self.assertTrue(laid and None not in laid, "the quick way was taken")
                    self.assertEqual(model.to_string(), before, "the model given is not changed")
                    if model is common:
                        self.assertLess(len(laid[0][1]), len(model.entity_names()) / 4)
                    other, told = core.migrate_schema(model, to, whole=True)
                    self.assertEqual(new.to_string().split("DATA;")[1].splitlines(), other.to_string().split("DATA;")[1].splitlines())
                    self.assertEqual(report, told)

    def test_dates_and_plain_values_under_new_names(self):
        """An approval's date, which has another name in IFC4, a metric's, which is one of several types there, and a material's yes or no (1.135.0)."""
        old = base_model("IFC2X3")
        date = old.create_entity("IfcDateAndTime", old.create_entity("IfcCalendarDate", 24, 12, 2026), old.create_entity("IfcLocalTime", 9, 30, 0.0))
        approval = old.create_entity("IfcApproval", ApprovalDateTime=date, Name="Drawing", Identifier="A1")
        metric = old.create_entity("IfcMetric", Name="Ready", ConstraintGrade="HARD", Benchmark="LESSTHANOREQUALTO", DataValue=date)
        water = old.create_entity("IfcWaterProperties", Material=old.create_entity("IfcMaterial", "Water"), IsPotable=True)
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for whole in (False, True):
                with self.subTest(schema, whole=whole):
                    new, report = core.migrate_schema(old, schema, whole=whole)
                    self.assertEqual(new.by_id(approval.id()).TimeOfApproval, "2026-12-24T09:30:00")
                    value = new.by_id(metric.id()).DataValue
                    self.assertEqual((value.is_a(), value.wrappedValue), ("IfcDateTime", "2026-12-24T09:30:00"))
                    prop, = new.by_id(water.id()).Properties
                    self.assertEqual((prop.Name, prop.NominalValue.is_a(), prop.NominalValue.wrappedValue), ("IsPotable", "IfcBoolean", True))
                    self.assertEqual(report["lost"], {})

    def test_how_far_it_has_come(self):
        """P-2687: (records done, records in all), never fewer, all at the end, and what the function raises ends the work with the model as it was."""
        import contextlib
        import io
        from unittest import mock
        old = base_model("IFC2X3")
        core.ChangeSet(old).apply(OPS[:3])
        before, records = old.to_string(), len(old.entity_names())
        plain = core.migrate_schema(old, "IFC4X3_ADD2")
        for whole in (False, True):
            for every in (0, 1000):
                told, out = [], io.StringIO()
                with mock.patch.object(core._Progress, "EVERY", every), contextlib.redirect_stdout(out):
                    got = core.migrate_schema(old, "IFC4X3_ADD2", whole=whole, progress=lambda done, total: (told.append((done, total)), print("told")))
                self.assertEqual({t for _, t in told}, {2 * records}, "each record once for each schema")
                self.assertEqual((told[0][0], told[-1][0]), (0, 2 * records))
                self.assertEqual([d for d, _ in told], sorted(d for d, _ in told))
                self.assertEqual(out.getvalue(), "told\n" * len(told), "what the function prints comes out")
                if every:
                    self.assertLess(len(told), 10, "sparsely")
                self.assertEqual((got[0].to_string().split("DATA;")[1], got[1]), (plain[0].to_string().split("DATA;")[1], plain[1]))
            for at in (0, 1, records):
                class Stop(Exception):
                    pass

                def stop(done, total):
                    if done >= at:
                        raise Stop
                limit = sys.getrecursionlimit()
                with mock.patch.object(core._Progress, "EVERY", 0), self.assertRaises(Stop):
                    core.migrate_schema(old, "IFC4X3_ADD2", whole=whole, progress=stop)
                self.assertEqual((old.to_string(), sys.getrecursionlimit()), (before, limit))

    def test_refusals(self):
        for now, asked, words in (("IFC4", "IFC2X3", "not taken back from IFC4 to IFC2X3"), ("IFC4X3_ADD2", "IFC4", "not taken back"), ("IFC4", "IFC4", "is IFC4 already"), ("IFC4", "IFC5", "schema must be"),
                                  ("IFC4X3_ADD2", "IFC4X3", "already")):
            with self.assertRaises(core.ModelOpsError) as caught:
                core.migrate_schema(base_model(now), asked)
            self.assertIn(words, str(caught.exception))

    def test_header_names_no_version_that_is_not_known(self):
        """IfcOpenShell's wheel for the browser gives its version as 0.0.0 (1.59.0)."""
        import ifcopenshell
        from unittest import mock
        with mock.patch.object(ifcopenshell, "version", "0.0.0"):
            said = core.set_header(base_model("IFC4"))["preprocessor"]
            self.assertRegex(said, r"\(IfcOpenShell [0-9][^ ]*\)$")
            self.assertNotIn("0.0.0", said)
            with mock.patch("importlib.metadata.version", return_value="0.0.0"):
                self.assertNotIn("0.0.0", core.set_header(base_model("IFC4"))["preprocessor"])
                with mock.patch.object(ifcopenshell, "file", side_effect=RuntimeError):
                    self.assertEqual(core._kernel_name(), "IfcOpenShell")

    def test_header(self):
        model = base_model("IFC4X3_ADD2")
        fn = model.header.file_name
        fn.name, fn.author, fn.organization, fn.originating_system = "C:\\Users\\example\\house.ifc", ("Example Person",), ("unknown",), "Other CAD"
        self.assertEqual(core.header_facts(model)["people"], ["Example Person", "C:\\Users\\example\\house.ifc"])
        app = {"name": "Viewer", "version": "2.0", "developer": "Example"}
        got = core.set_header(model, application=app)
        self.assertEqual((got["file_name"], got["author"], got["originating_system"], got["description"]), ("house.ifc", ["Example Person"], "Other CAD", ["ViewDefinition [notYetAssigned]"]))
        self.assertTrue(got["preprocessor"].startswith("Viewer 2.0 (IfcOpenShell "))
        got = core.set_header(model, "new.ifc", application=app, author="", organization=["A", "B"], authorization="Me", new=True)
        self.assertEqual((got["file_name"], got["author"], got["organization"], got["authorization"], got["originating_system"]), ("new.ifc", [], ["A", "B"], "Me", "Example - Viewer - 2.0"))
        import ifcopenshell
        self.assertEqual(core.header_facts(ifcopenshell.file.from_string(model.to_string()))["organization"], ["A", "B"])
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "tidy_owner_history", "confirm": True, "anonymise": True}])
        self.assertEqual((core.header_facts(model)["people"], any("file header" in n for n in cs.notes)), ([], True))
        with self.assertRaises(core.ModelOpsError):
            core.set_header(model, application={"version": "1"})
        old = base_model("IFC4")
        old.header.file_description.description = ("ViewDefinition [ReferenceView_V1.2]", "Comment [x]")
        self.assertEqual(core.set_header(old)["description"], ["ViewDefinition [ReferenceView_V1.2]", "Comment [x]"])

    def test_no_view_claimed(self):
        """P-1040: the header claims no view in IFC4; one the core wrote before goes when openings are not cut out, another program's stays."""
        none, view, app = "ViewDefinition [notYetAssigned]", "ViewDefinition [ReferenceView_V1.2]", {"name": "Viewer", "version": "2.0", "developer": "Example"}
        for schema, want in (("IFC2X3", "ViewDefinition [CoordinationView_V2.0]"), ("IFC4", none), ("IFC4X3_ADD2", none)):
            self.assertEqual(core.set_header(base_model(schema), new=True)["description"], [want])
        steps = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 3},
                 {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 1, "sill": 1, "fill": "window"}]
        for origin, holes, want in (("Example - Viewer - 1.0", True, none), ("Dataspatium - Dataspatium - 0.8.6", True, none), ("Example - Viewer - 1.0", False, view), ("Other CAD", True, view), ("", True, view)):
            with self.subTest(origin=origin, holes=holes):
                model = base_model("IFC4")
                core.ChangeSet(model).apply(steps if holes else steps[:2])
                model.header.file_description.description, model.header.file_name.originating_system = (view, "Comment [x]"), origin
                self.assertEqual(core.set_header(model, application=app)["description"], [want, "Comment [x]"])


if __name__ == "__main__":
    unittest.main()
