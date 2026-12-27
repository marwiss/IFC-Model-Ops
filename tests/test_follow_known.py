# SPDX-License-Identifier: AGPL-3.0-or-later
"""Known and Touched (1.170.0): what a host knows of a whole model that it keeps open. With them a change set gives what it gives by the
model alone, through series of changes, refusals and changes taken back, and what is not so is found by the self-check."""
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
import both_ways  # noqa: E402
from test_guid_changes import SCHEMAS, WALL, base  # noqa: E402

ChangeSet = both_ways.PLAIN  # not the suite's, when that is tried both ways itself
APPLICATION = {"application": {"identifier": "try", "name": "Try", "version": "1", "developer": "Try"}}


def series(there):
    """Changes one after another, each a change set of its own; those marked are refused."""
    a, b = there["A"][1], there["B"][1]
    return [
        ([{**WALL, "name": "D", "start": [0, 0], "end": [0, 5]}], False),
        ([{"tool": "delete_elements", "ids": ["there is none"], "confirm": True}], True),
        ([{"tool": "edit_element", "id": a, "name": "A1"}], None),
        ([{"tool": "transform_elements", "ids": [b], "dx": 0, "dy": 1, "dz": 0}], None),
        ([{**WALL, "name": "E"}, {"tool": "create_wall", "storey": "No such storey"}], True),  # refused when something is made already
        ([{"tool": "edit_element", "id": a, "thickness": 0.3}], None),
        ([{"tool": "set_properties", "ids": [a], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI60"}}], None),
        ([{"tool": "delete_elements", "ids": [b], "confirm": True}], None),
        ([{**WALL, "name": "F", "storey": "Plan 2", "start": [0, 0], "end": [0, 5]}], False),
        ([{"tool": "copy_elements", "ids": [a], "dx": 0, "dy": 9, "dz": 0}], None),
    ]


def know(model, check=False):
    known = core.Known(model, check)
    return known, core.Touched(model, known)


class FollowKnown(unittest.TestCase):
    def test_a_series_gives_what_the_file_read_anew_gives(self):
        for schema in SCHEMAS:
            for history in (None, APPLICATION):
                with self.subTest(schema=schema, history=bool(history)):
                    model, there = base(schema)
                    text, opened, known, carried, done = model.to_string(), None, None, 0, 0
                    for n, (ops, refused) in enumerate(series(there)):
                        got = both_ways.both(text, ops, {"history": history, "defer": True}, n, opened, known)
                        if refused is not None:
                            self.assertEqual(refused, got["refused"] is not None, got["refused"])
                        done += got["refused"] is None
                        carried += opened is not None
                        text, opened, known = got["text"], got["model"], got["known"]
                    self.assertGreaterEqual(done, 6)
                    self.assertGreaterEqual(carried, 6)

    def test_what_lists_an_instance_stands_in_its_order_when_taken_back(self):
        """Also a list that the schema lets hold a single instance, and those of an instance that was away meanwhile, of another class even."""
        model, there = base("IFC2X3")
        a, b = (model.by_id(there[k][0]) for k in ("A", "B"))
        b.Representation.Representations = a.Representation.Representations  # shared, which IFC2X3 does not allow and files have
        owner = a.OwnerHistory
        for n in range(3):
            pset = model.create_entity("IfcPropertySet", "%022d" % n, owner, "Set %d" % n, None, [model.create_entity("IfcPropertySingleValue", "Told")])
            model.create_entity("IfcRelDefinesByProperties", "%022d" % (n + 9), owner, None, None, [a, b], pset)
        text = model.to_string()
        model = both_ways.open_text(text)
        known, before = core.Known(model), both_ways.lists_of(model)
        i, shape = there["A"][0], model.by_id(there["A"][0]).Representation.id()

        def another_class(m):
            # Without the one that goes: a newer IfcOpenShell tells nothing of an instance that is taken away, not even its STEP id.
            rels = [(r, [x for x in r.RelatedObjects if x.id() != i]) for r in m.by_id(i).IsDefinedBy]
            guid = m.by_id(i).GlobalId
            m.remove(m.by_id(i))
            e = m.create_entity("IfcDoor", guid, id=i)
            for r, others in reversed(rels):
                r.RelatedObjects = [e, *others]

        def own_shape(m):
            pds = m.by_id(shape)
            pds.Representations = [m.create_entity("IfcShapeRepresentation", *list(pds.Representations[0]))]
        for change in (another_class, own_shape):
            with self.subTest(change.__name__):
                touched = core.Touched(model, known)
                change(model)
                touched.let_go()
                self.assertEqual(touched.back(), "same")
                self.assertEqual((model.to_string(), both_ways.lists_of(model)), (text, before))

    def test_what_refers_to_an_instance_is_met_by_step_id(self):
        """IfcOpenShell gives it as a set, whose order follows where the model lies in memory."""
        model, there = base("IFC4")
        cs, e = ChangeSet(model), model.by_id(there["A"][0])
        for n in range(40):
            model.create_entity("IfcRelDefinesByProperties", "%022d" % n, None, None, None, [e], model.create_entity("IfcPropertySet", "%022d" % (n + 99), None, "S"))
        with cs.ordering():
            got = [x.id() for x in model.get_inverse(e)]
            with cs.ordering():
                self.assertEqual([x.id() for x in model.get_inverse(e)], got)
            self.assertEqual([x.id() for x in model.get_inverse(e)], got)
        self.assertEqual(got, sorted(got))
        self.assertIsInstance(model.get_inverse(e), set)

    def test_nothing_is_read_of_the_whole_model(self):
        model, _ = base("IFC4")
        known, touched = know(model)
        asked, whole = [], model.__class__

        class Watched(whole):
            def by_type(self, cls, include_subtypes=True):
                asked.append(cls)
                return whole.by_type(self, cls, include_subtypes)

            def entity_names(self):
                asked.append("every instance")
                return whole.entity_names(self)
        model.__class__ = Watched
        try:
            cs = ChangeSet(model, changeset_id="x", history=APPLICATION, known=known, touched=touched)
            cs.apply([{**WALL, "name": "D", "start": [0, 0], "end": [0, 5]}])
            touched.let_go()
            cs.findings(ids=touched.old | touched.made)
        finally:
            model.__class__ = whole
        self.assertEqual(touched.back(), "same")
        self.assertNotIn("IfcRoot", asked)
        self.assertNotIn("IfcRelDefinesByProperties", asked)
        self.assertNotIn("every instance", asked)

    def test_one_that_shares_the_globalid_is_checked_too(self):
        model, there = base("IFC4")
        a, b, c = (model.by_id(there[x][0]) for x in "ABC")
        c.GlobalId = b.GlobalId
        for named in (a, b):  # b shares it already, and a gets it in the change
            known, touched = know(model)
            cs = ChangeSet(model, known=known, touched=touched)
            cs.apply([])
            named.GlobalId = b.GlobalId
            touched.let_go()
            ids = {named.id()}
            got = cs.findings(ids=ids)
            self.assertEqual(got, ChangeSet(model).findings(ids=ids))
            self.assertGreater(got[1], 0)

    def test_a_relationship_without_its_property_set(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model, there = base(schema)
                wall = there["A"]
                cs = ChangeSet(model)
                cs.apply([{"tool": "set_properties", "ids": [wall[1]], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI60"}}])
                rel = next(r for r in model.by_type("IfcRelDefinesByProperties") if wall[0] in {x.id() for x in r.RelatedObjects})
                model.remove(rel.RelatingPropertyDefinition)
                self.assertEqual(core.Known(model).void, {rel.id()})
                got = both_ways.both(model.to_string(), [{"tool": "set_properties", "ids": [wall[1]], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI30"}}], after=True)
                self.assertIsNone(got["refused"])

    def test_objects_of_ifc2x3_without_an_owner_history(self):
        model, _ = base("IFC2X3")
        for e in model.by_type("IfcRoot")[:4]:
            e.OwnerHistory = None
        known, touched = know(model)
        self.assertTrue(known.unowned)
        ChangeSet(model, known=known, touched=touched).apply([])
        self.assertFalse([e for e in model.by_type("IfcRoot") if e.OwnerHistory is None])

    def test_what_is_of_another_model_is_not_gone_by(self):
        model, _ = base("IFC4")
        other, _ = base("IFC4")
        known, touched = know(other)
        self.assertIn("another model", ChangeSet(model, known=known, touched=touched).known_fault)
        known, touched = know(model)
        touched.let_go()
        cs = ChangeSet(model, known=known, touched=touched)
        self.assertIn("not told", cs.known_fault)
        self.assertIsNone(cs.known)
        core.Touched(model, known)
        self.assertIn("not told", ChangeSet(model, known=known, touched=touched).known_fault)

    def test_one_made_with_a_globalid_that_is_there_already(self):
        model, there = base("IFC4")
        for of in ("A", "B"):  # one that the change touches too, and one that it leaves
            known, touched = know(model)
            model.by_id(there["A"][0]).Name = "Another"
            model.create_entity("IfcWall", GlobalId=there[of][1])
            touched.let_go()
            self.assertEqual(touched.back(), "same")
            self.assertEqual(model.by_guid(there[of][1]).id(), there[of][0])

    def test_what_the_text_of_the_file_tells(self):
        import tempfile
        for schema in SCHEMAS:
            model, there = base(schema)
            ChangeSet(model).apply([{"tool": "set_properties", "ids": [there["A"][1]], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI60"}}])
            model.by_id(there["B"][0]).GlobalId = there["A"][1]  # two that share one
            text = model.to_string()
            pset = next(e for e in model.by_type("IfcPropertySet") if e.Name == "Pset_WallCommon")
            row = next(x for x in text.splitlines() if x.startswith("#%d=" % pset.id()))
            for name, given, told in (("as written", text, True), ("with spaces", text.replace("=IFC", "= IFC"), True), ("a set that is not there", text.replace(row + "\n", ""), True),
                                      ("rows on one line", text.replace(";\n#", ";#"), False), ("rows on two lines", text.replace("=IFCWALL(", "=IFCWALL(\n"), False)):
                with self.subTest(schema=schema, name=name), tempfile.TemporaryDirectory() as folder:
                    path = os.path.join(folder, "it.ifc")
                    with open(path, "w", encoding="utf-8", newline="\n") as f:
                        f.write(given)
                    opened = both_ways.open_text(given)
                    alone, read = core.Known(opened), core.Known(opened, path=path)
                    self.assertEqual((alone.guids, alone.void, alone.count, alone.top, alone.unowned), (read.guids, read.void, read.count, read.top, read.unowned))
                    self.assertEqual(told, read.told_by(path) is not None)
                    host = core.Known(opened, told={"count": alone.count, "guids": alone.guids, "void": sorted(alone.void), "unowned": alone.unowned})  # a host that read the file itself
                    self.assertEqual((host.count, host.top, host.void, host.unowned, host.holders(there["A"][1])), (alone.count, alone.top, alone.void, alone.unowned, alone.holders(there["A"][1])))
                    self.assertEqual(core.Known.packed("123456789", 5), 0xCBF43926 << 32 | 5)
                    self.assertEqual(len(alone.void), int(name == "a set that is not there"))

    def test_the_self_check_finds_what_was_done_untold(self):
        def add(model, there):
            model.create_entity("IfcWall", GlobalId="0" * 22)

        def remove(model, there):
            model.remove(model.by_id(there["C"][0]))

        def rename(model, there):
            model.by_id(there["C"][0]).GlobalId = "0" * 22
        want = {add: "highest STEP id", remove: "number of instances", rename: "GlobalIds"}
        for untold, words in want.items():
            for check in (True, False):
                with self.subTest(untold=untold.__name__, check=check):
                    model, there = base("IFC4")
                    known = core.Known(model, check)
                    untold(model, there)
                    alone = both_ways.open_text(model.to_string())
                    touched = core.Touched(model, known)
                    cs = ChangeSet(model, changeset_id="x", known=known, touched=touched)
                    if check or untold is add:  # the highest STEP id is always looked at
                        self.assertIn(words, cs.known_fault)
                        steps = [{**WALL, "name": "D", "start": [0, 0], "end": [0, 5]}]
                        cs.apply(steps)
                        ChangeSet(alone, changeset_id="x").apply(steps)
                        self.assertEqual(model.to_string(), alone.to_string())
                    else:
                        self.assertIsNone(cs.known_fault)

    def test_the_self_check_agrees_through_a_series(self):
        model, there = base("IFC4")
        known = core.Known(model, True)
        for n, (ops, _) in enumerate(series(there)):
            touched = core.Touched(model, known)
            cs = ChangeSet(model, changeset_id="s%d" % n, defer=True, known=known, touched=touched)
            self.assertIsNone(cs.known_fault)
            try:
                cs.apply(ops)
            except core.ModelOpsError:
                touched.let_go()
                self.assertEqual(touched.back(), "same")
                continue
            both_ways.carry(cs, touched, known)
        self.assertIsNone(known.fault())

    def test_the_rules_near_a_change_are_those_of_the_whole_file(self):
        """broken_rules(files=True) on what a change wrote and named finds what the rules find in the whole file, in changes made at random."""
        import random
        rnd = random.Random(20)
        model, _ = base("IFC4X3_ADD2")
        rules, known = core._ifc_where_rules(model.schema_identifier), core.Known(model)

        def whole():
            every = list(model)
            return core._ifc_rules_broken(model, rules, every, values_of=every, files=True, unread=set())

        def named(values, out):
            for v in values:
                if isinstance(v, tuple) and v:
                    out.add(v[1]) if v[0] == "#" else named(v, out)
            return out
        had, kinds, breaking, files = whole(), {}, 0, 0
        for e in model:
            kinds.setdefault(e.is_a(), []).append(e.id())
        for n in range(150):
            touched = core.Touched(model, known)
            e = model.by_id(rnd.choice(kinds["IfcProject" if n % 15 == 0 else rnd.choice(sorted(kinds))]))
            try:
                k = rnd.randrange(len(e))
                v = e[k]
                if n % 15 == 0:
                    model.create_entity("IfcProject", "%022d" % n, Name="Another")
                elif rnd.random() < 0.2:
                    model.remove(e)
                else:
                    e[k] = v[:-1] if isinstance(v, tuple) else -v if isinstance(v, float) else None if hasattr(v, "is_a") else "x"
            except Exception:
                pass  # not every value can be written
            touched.let_go()
            there = [i for i in touched.old | touched.made if core._there(model, i) is not None]
            also = named([core._packed_value(x) for i in there for x in model.by_id(i)], named([v for was in touched.was.values() for v in was[0]], set()))
            new = whole() - had
            got = core.broken_rules(model, there, also=[i for i in also if core._there(model, i) is not None], files=True)
            self.assertEqual(set(got["broken"]) - had, new)
            self.assertEqual(got["global_rules"], [])
            breaking, files = breaking + bool(new), files + any(i is None for _, i in new)
            self.assertEqual(touched.back(), "same")
        self.assertGreater(breaking, 20)
        self.assertGreater(files, 5)


if __name__ == "__main__":
    unittest.main()
