# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two versions of a file compared (compare_versions, 1.125.0, P-2310) and a change checked quickly (check_changes, P-2311): that reading
only what the changed rows can say something of gives the very answer that reading both files whole does, for each of the catalogue's
operations and for edits by hand, and that the quick check finds what a change broke."""
import importlib.util
import os
import random
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element  # noqa: E402
from test_core import base_model, examples  # noqa: E402
from test_merge import federation  # noqa: E402
from test_reads import wrong  # noqa: E402

# the operations before which the quantities are measured, so that there are some to lose
MEASURED_FIRST = {"compute_quantities", "edit_element", "delete_elements", "change_type", "change_class", "split_wall", "split_slab", "split_along", "move_opening", "swap_fill",
                  "edit_type", "edit_storey", "edit_curtain_wall", "edit_alignment", "remove_psets"}
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def bytes_of(model):
    return model.to_string().encode("utf-8")


class Versions(unittest.TestCase):
    maxDiff = 4000

    def alike(self, a, b, where="", part=True):
        """Both ways of reading give the same answer, which is returned."""
        whole = core.compare_versions(a, b, whole=True)
        quick = core.compare_versions(a, b, whole=False)
        self.assertEqual((whole.pop("read"), whole.pop("why")), ("whole", "asked"))
        read = (quick.pop("read"), quick.pop("why"))
        if part:
            self.assertEqual(read, ("part", None), where)
        self.assertEqual(quick, whole, where)
        self.assertEqual(wrong("compare_versions", {**whole, "read": "whole", "why": "asked"}), [], where)  # as the catalogue says (1.146.0)
        return whole

    def rows(self, text, pattern, change, count=1):
        """The text of a file with some of its rows that match a pattern written anew."""
        out, n = [], 0
        for row in text.decode().split("\n"):
            if n < count and re.search(pattern, row):
                row, n = change(row), n + 1
            if row is not None:
                out.append(row)
        self.assertEqual(n, count, pattern)
        return "\n".join(out).encode()


class CompareTest(Versions):
    def test_every_operation(self):
        """Each step of the catalogue's examples is a version: what it changed is told the same from the changed rows as from both files."""
        model = base_model()
        cs = core.ChangeSet(model)
        before, done = bytes_of(model), 0
        for op in examples():
            try:
                cs.apply([op])
            except core.ModelOpsError:
                continue
            after = bytes_of(model)
            if after != before:
                self.alike(before, after, op["tool"])
                done += 1
            before = after
        self.assertGreater(done, 100)

    def test_what_is_lost_is_told(self):
        """No step takes a property or a quantity from an object without telling that the object is changed: the file before and after each
        of the catalogue's examples beside what the change set says, with the quantities measured first where ifc5d is at hand."""
        for schema in SCHEMAS:
            model = base_model(schema)
            cs, silent, lost = core.ChangeSet(model), [], 0
            for op in examples():
                measured = importlib.util.find_spec("ifc5d") is not None and op["tool"] in MEASURED_FIRST
                if measured and model.by_type("IfcElement"):
                    cs.apply([{"tool": "compute_quantities", "ids": None}])
                try:
                    before, logged = bytes_of(model), len(cs.step_log)
                    cs.apply([op])
                except core.ModelOpsError:
                    continue
                after = bytes_of(model)
                if after == before:
                    continue
                said = {i for step in cs.step_log[logged:] for i in step["changed"] + step["created"]}
                for row in core.compare_versions(before, after, whole=False)["changed"]:
                    away = [a["path"] for a in row["attributes"] if a["new"] is None and "." in a["path"]]
                    if not away:
                        continue
                    lost += 1
                    e = model.by_guid(row["guid"])
                    kind = ifcopenshell.util.element.get_type(e) if e.is_a("IfcObject") else None
                    if not {e.id(), kind.id() if kind else 0} & said:
                        silent.append((schema, op["tool"], row["type"], row["name"], away))
            self.assertEqual(silent, [])
            self.assertGreater(lost, 0)

    def test_schemas(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                arch, _struct = federation(schema)
                before = bytes_of(arch)
                cs = core.ChangeSet(arch)
                wall = arch.by_type("IfcWall")[0].GlobalId
                cs.apply([{"tool": "set_properties", "ids": [wall], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 90"}},
                          {"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [0, 5], "thickness": 0.2, "height": 3, "name": "New"}])
                got = self.alike(before, bytes_of(arch), schema)
                self.assertEqual([x["name"] for x in got["added"]], ["New"])
                [one] = [x for x in got["changed"] if x["guid"] == wall]
                self.assertEqual([(d["path"], d["old"], d["new"]) for d in one["attributes"]], [("Pset_WallCommon.FireRating", "EI 60", "EI 90")])
                self.assertEqual(one["storey"], "Plan 1")
                back = self.alike(bytes_of(arch), before, schema)
                self.assertEqual([x["name"] for x in back["removed"]], ["New"])

    def test_how_far_and_in_what(self):
        """The files' units, how a part moved in metres and degrees, and the wall that a door and its opening are in (P-2649, 1.133.0)."""
        import ifcopenshell.util.unit
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Q", "elevation": 0}], "grid": None},
                          {"tool": "create_wall", "storey": "Q", "start": [20, 20], "end": [26, 20], "thickness": 0.2, "height": 3, "name": "Host"},
                          {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "Door"},
                          {"tool": "create_wall", "storey": "Q", "start": [20, 30], "end": [26, 30], "thickness": 0.2, "height": 3, "name": "Free"}])
                before = bytes_of(model)
                host, free, door = (model.by_guid(next(e.GlobalId for e in model.by_type(c) if e.Name == n)) for c, n in (("IfcWall", "Host"), ("IfcWall", "Free"), ("IfcDoor", "Door")))
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "transform_elements", "ids": [host.GlobalId], "dx": 0.3, "dy": 0.4, "dz": 0}, {"tool": "rotate_elements", "ids": [free.GlobalId], "about": [20, 30], "angle": 30}])
                after = bytes_of(model)
                got = self.alike(before, after, schema)
                self.assertEqual(got["unit_scale"], {"a": 1.0, "b": 1.0})
                rows = {x["guid"]: x for x in got["changed"]}
                self.assertEqual(rows[host.GlobalId]["moved"], {"vector": [0.3, 0.4, 0.0], "distance": 0.5, "turned": 0.0})
                self.assertNotIn("host", rows[host.GlobalId])
                self.assertAlmostEqual(rows[free.GlobalId]["moved"]["turned"], 30, 3)
                self.assertEqual({rows[x.GlobalId]["host"] for x in (door, door.FillsVoids[0].RelatingOpeningElement)}, {host.GlobalId})
                milli = bytes_of(ifcopenshell.util.unit.convert_file_length_units(ifcopenshell.file.from_string(after.decode()), "MILLIMETRE"))
                got = core.compare_versions(after, milli)
                self.assertEqual(got["unit_scale"], {"a": 1.0, "b": 0.001})
                self.assertFalse([x for x in got["changed"] if "moved" in x], "another unit moves nothing")
                rows = {x["guid"]: x for x in core.compare_versions(before, milli)["changed"]}
                self.assertEqual(rows[host.GlobalId]["moved"]["vector"], [0.3, 0.4, 0.0])
                back = self.alike(after, self.without(after, door), schema)
                self.assertEqual({x["type"]: x.get("host") for x in back["removed"]}, {"IfcDoor": host.GlobalId})

    def without(self, text, door):
        """The file without a door, whose opening is left."""
        model = ifcopenshell.file.from_string(text.decode())
        gone = model.by_guid(door.GlobalId)
        for r in gone.FillsVoids:
            model.remove(r)
        model.remove(gone)
        return bytes_of(model)

    def test_parts_with_a_new_guid(self):
        """A part exported anew under another GlobalId is told as replaced, two in the same place by their Tag (P-2649, 1.133.0)."""
        arch = base_model("IFC4")
        core.ChangeSet(arch).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Q", "elevation": 0}], "grid": None}]
                                   + [{"tool": "create_wall", "storey": "Q", "start": [20, y], "end": [26, y], "thickness": 0.2, "height": 3, "name": "W%d" % y} for y in (20, 30)])
        walls = [e for e in arch.by_type("IfcWall") if e.Name in ("W20", "W30")]
        wall = walls[0]
        twin = ifcopenshell.util.element.copy_deep(arch, wall)
        wall.Tag, twin.Tag, twin.GlobalId = "A", "B", ifcopenshell.guid.new()
        before = bytes_of(arch)
        was = {e.Tag: e.GlobalId for e in (wall, twin)}
        lone = walls[1].GlobalId
        for e in (wall, twin, walls[1]):
            e.GlobalId = ifcopenshell.guid.new()
        now = {e.Tag: e.GlobalId for e in (wall, twin)}
        got = core.compare_versions(before, bytes_of(arch))
        self.assertEqual({x["old"]: x["new"] for x in got["replaced"]}, {was["A"]: now["A"], was["B"]: now["B"], lone: walls[1].GlobalId})
        self.assertEqual((len(got["added"]), len(got["removed"])), (3, 3))
        wall.Tag = twin.Tag = None
        got = core.compare_versions(before, bytes_of(arch))
        self.assertEqual([x["old"] for x in got["replaced"]], [lone], "which of the two is which cannot be told")
        walls[1].ObjectPlacement.RelativePlacement.Location.Coordinates = (91.0, 92.0, 0.0)
        self.assertEqual(core.compare_versions(before, bytes_of(arch))["replaced"], [])

    def test_changed_parts_with_a_new_guid(self):
        """A part that changed and got another GlobalId too is told as one that probably is the same, never as certain (P-2795, 1.149.0)."""
        storey = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Q", "elevation": 0}], "grid": None}]
        wall = lambda name, y, length=6.0, x=20: {"tool": "create_wall", "storey": "Q", "start": [x, y], "end": [x + length, y], "thickness": 0.2, "height": 3, "name": name}  # noqa: E731

        def made(*walls):
            model = base_model("IFC4")
            core.ChangeSet(model).apply(storey + list(walls) + [wall("Kept", 200 + 5 * i) for i in range(6)])
            for i, e in enumerate(x for x in model.by_type("IfcProduct") if x.Name not in {w["name"] for w in walls}):
                e.GlobalId = "0Kept%017d" % i  # most products keep theirs: no export made anew
            return bytes_of(model), {w["name"] + str(i): e.GlobalId for i, (w, e) in enumerate(zip(walls, [e for e in model.by_type("IfcWall") if e.Name in {w["name"] for w in walls}]))}
        before, was = made(wall("Longer", 20), wall("Pushed", 30), wall("Far", 40), wall("Lost", 60))
        after, now = made(wall("Longer", 20, 7.0), wall("Pushed", 30.05), wall("Far", 48), wall("Other", 60))
        for whole in (True, False):
            got = core.compare_versions(before, after, whole=whole)
            rows = {x["old"]: x for x in got["replaced_unsure"]}
            self.assertEqual({k: x["new"] for k, x in rows.items()}, {was["Longer0"]: now["Longer0"], was["Pushed1"]: now["Pushed1"], was["Far2"]: now["Far2"]}, "not two of different names")
            self.assertEqual([rows[was[k]]["why"] for k in ("Longer0", "Pushed1", "Far2")], ["shape", "moved", "moved"])
            self.assertAlmostEqual(rows[was["Longer0"]]["shared"], 6 / 7, 2)
            self.assertIsNone(rows[was["Far2"]]["shared"])
            certain = {x["old"] for x in got["replaced"]}
            self.assertFalse(certain & set(rows))
            self.assertLessEqual(set(rows), {x["guid"] for x in got["removed"]}, "among the removed all the same")
        # Two that share as much with it: nobody can say which it became. And one too far off.
        before, was = made(wall("W", 20, 6.0))
        for other in ((wall("W", 20, 5.0), wall("W", 20, 5.0, 21)), (wall("W", 60, 6.0),)):
            self.assertNotIn("replaced_unsure", core.compare_versions(before, made(*other)[0]))
        with mock.patch.object(core, "VERSION_MEASURED", 0):
            got = core.compare_versions(before, made(wall("W", 20, 5.0))[0])
        self.assertNotIn("replaced_unsure", got)
        self.assertGreaterEqual(got["undrawn"], 2)

    def test_pairs_of_an_export_made_anew(self):
        """Where nearly all GlobalIds are new the Tag and the name pair what is left; the same surface written otherwise is certain; a name tells twins apart (P-2921, 1.152.0)."""
        model = base_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Q", "elevation": 0}], "grid": None}]
                                    + [{"tool": "create_wall", "storey": "Q", "start": [20, y], "end": [26, y], "thickness": 0.2, "height": 3, "name": n}
                                       for n, y in (("Tagged", 20), ("Named", 30), ("Written", 40), ("Twin 1", 50), ("Twin 2", 50))])
        by_name = lambda: {e.Name: e for e in model.by_type("IfcWall")}  # noqa: E731
        by_name()["Tagged"].Tag = "T"
        before, was = bytes_of(model), {n: e.GlobalId for n, e in by_name().items()}
        storey = next(e for e in model.by_type("IfcBuildingStorey") if e.Name == "Q")
        level = storey.GlobalId
        for e in model.by_type("IfcProduct"):
            e.GlobalId = ifcopenshell.guid.new()
        walls = by_name()
        walls["Tagged"].Name, walls["Written"].Name = "Other", "Rewritten"
        for name, by in (("Tagged", 90.0), ("Named", 0.5)):
            at = walls[name].ObjectPlacement.RelativePlacement.Location
            at.Coordinates = (at.Coordinates[0] + by, *at.Coordinates[1:])
        solid = next(i for r in walls["Written"].Representation.Representations if r.RepresentationIdentifier == "Body" for i in r.Items)
        while solid.is_a("IfcBooleanResult"):
            solid = solid.FirstOperand
        self.assertTrue(solid.is_a("IfcExtrudedAreaSolid"))
        solid.SweptArea.ProfileName = "Another word"
        now = {n: e.GlobalId for n, e in walls.items()}
        got = core.compare_versions(before, bytes_of(model))
        sure = {x["old"]: (x["new"], x["why"]) for x in got["replaced"]}
        self.assertEqual({k: sure.get(was[k]) for k in was if k in now and k != "Named"},
                         {"Tagged": (now["Tagged"], "tag"), "Written": (now["Written"], "place"), "Twin 1": (now["Twin 1"], "place"), "Twin 2": (now["Twin 2"], "place")})
        self.assertEqual(sure[level], (storey.GlobalId, "name"), "a storey has no shape")
        self.assertIn({"old": was["Named"], "new": now["Named"], "why": "name", "shared": None}, got["replaced_unsure"])

    def test_what_cannot_be_read_is_told(self):
        """A wrong row takes away only what it says, and the answer names it (1.146.1); a name IfcOpenShell does not have is no fault of the file."""
        import unittest.mock as mock
        import ifcopenshell.util.element as ue
        arch, _struct = federation("IFC4")
        wall = next(w for w in arch.by_type("IfcWall") if w.Name == "A1")
        place, a = wall.ObjectPlacement.RelativePlacement, bytes_of(arch)
        self.assertNotIn("unread", self.alike(a, self.rows(a, "^#%d=" % wall.id(), lambda r: r.replace("'A1'", "'A9'"))))
        b = self.rows(a, "^#%d=" % place.id(), lambda r: r[:r.index("(") + 1] + "#%d,#%d,$);" % (place.Location.id(), wall.id()))  # a wall for a direction
        said = self.alike(a, b, part=False)
        told = next(x for x in said["unread"] if x["guid"] == wall.GlobalId)
        self.assertEqual(told, {"side": "b", "guid": wall.GlobalId, "type": wall.is_a(), "what": ["placement"]})
        changed = next(x for x in said["changed"] if x["guid"] == wall.GlobalId)
        self.assertEqual(([x["path"] for x in changed["attributes"]], changed["storey"]), (["ObjectPlacement"], ue.get_container(wall).Name))
        same = core.compare_versions(b, b, whole=True)  # wrong alike in both: no difference, but no silence either
        self.assertEqual((same["changed"], sorted({x["side"] for x in same["unread"]})), ([], ["a", "b"]))
        for name in ("get_type", "get_psets", "get_container"):
            kept = getattr(ue, name)
            delattr(ue, name)
            try:
                with self.subTest(name), self.assertRaises(AttributeError):
                    core.compare_versions(a, a, whole=True)
            finally:
                setattr(ue, name, kept)
        with mock.patch("ifcopenshell.util.unit.get_unit_scale", side_effect=ValueError("no such unit")):
            for read in (core.georeference_report, core.facts):
                with self.subTest(read.__name__), self.assertRaisesRegex(core.ModelOpsError, "LENGTHUNIT cannot be read"):
                    read(arch)
        with mock.patch.object(core, "_merge_findings", return_value={("error", None, None, "validation failed: x"): 1}), mock.patch.object(core, "_ifc_where_rules", return_value=None):
            untried = []
            self.assertEqual((core._merge_issues(arch, [arch], {}, untried), untried), ([], ["schema", "rules"]))

    def test_a_placement_from_its_rows(self):
        """A placement is read as IfcOpenShell reads it, without its geometry kernel, which 0.9.1 asks and 0.9.0 does not; one row of another kind is told as unread (1.152.0)."""
        import ifcopenshell.util.placement as up
        placed = getattr(up, "get_local_placement", None) or up.get_placement
        for schema in SCHEMAS:
            with self.subTest(schema):
                arch, _struct = federation(schema)
                wall = next(e for e in arch.by_type("IfcWall") if e.Name == "A1")
                core.ChangeSet(arch).apply([{"tool": "rotate_elements", "ids": [wall.GlobalId], "about": [1, 2], "angle": 33}])
                some = [e for e in arch.by_type("IfcProduct") if e.ObjectPlacement is not None and e.ObjectPlacement.is_a("IfcLocalPlacement")]
                self.assertGreater(len(some), 5)
                for e in some:
                    for a, b in zip(core._placed(e.ObjectPlacement).ravel(), placed(e.ObjectPlacement).ravel()):
                        self.assertAlmostEqual(a, b, 6)
                wall.ObjectPlacement.PlacementRelTo = wall.ObjectPlacement
                with self.assertRaisesRegex(ValueError, "stands in itself"):
                    core._placed(wall.ObjectPlacement)

    def test_what_is_shared(self):
        """What many elements have: a type's property, a storey's place and its name, a colour, the project's own row, a relationship moved."""
        arch, _struct = federation("IFC4")
        cs = core.ChangeSet(arch)
        t = arch.by_type("IfcWallType")[0].GlobalId
        cs.apply([{"tool": "set_properties", "ids": [t], "pset": "Pset_WallCommon", "properties": {"AcousticRating": "R 40"}}])
        a = bytes_of(arch)
        self.assertNotIn(b"R 41", a)
        cases = {
            "a type's property": self.rows(a, "R 40", lambda r: r.replace("R 40", "R 41")),
            "a storey's name": self.rows(a, "IFCBUILDINGSTOREY.*Plan 1", lambda r: r.replace("Plan 1", "Plan 9")),
            "the project's name": self.rows(a, "=IFCPROJECT\\(", lambda r: re.sub(r"\);$", ");", r.replace("$", "'x'", 1))),
            "the site's placement": self.rows(a, "=IFCCARTESIANPOINT\\(\\(0\\.,0\\.,3", lambda r: r.replace("0.,3", "0.,4")),
            "a material": self.rows(a, "=IFCMATERIAL\\(", lambda r: r.replace("oncrete", "oncreto")),
            "an owner history": a.replace(b".ADDED.", b".MODIFIED.") if b".ADDED." in a else a.replace(b"ENDSEC;\nEND", b"ENDSEC;\nEND"),
        }
        for where, b in cases.items():
            with self.subTest(where):
                self.alike(a, b, where)
        got = self.alike(a, cases["a type's property"])
        self.assertIn("A1", [x["name"] for x in got["changed"]])

    def test_random_rows(self):
        """Rows taken out, written anew and exchanged at random, as no program would: the answers are the same, or the files are read whole."""
        arch, struct = federation("IFC4")
        a = bytes_of(struct)
        rows = a.decode().split("\n")
        body = [k for k, r in enumerate(rows) if r.startswith("#")]
        chance, part = random.Random(7), 0
        for turn in range(60):
            b = list(rows)
            for k in chance.sample(body, 3):
                numbers = re.findall(r"(?<![#\w])\d+\.\d*", re.sub(r"'[^']*'", "", b[k]))
                text = [x for x in re.findall(r"'[^']*'", b[k]) if 2 < len(x) < 22]
                if numbers:
                    b[k] = b[k].replace(numbers[-1], "%.3f" % (float(numbers[-1]) + 0.125), 1)
                elif text:
                    b[k] = b[k].replace(text[-1], "'%s'" % turn, 1)
            text = "\n".join(b).encode()
            got = core.compare_versions(a, text, whole=False)
            part += got["read"] == "part"
            self.alike(a, text, turn, part=False)
        self.assertGreater(part, 40)

    def test_form(self):
        """The same model with rows broken, comments, blanks, reals and letters written otherwise is the same; a new export is compared by
        GlobalId; a dangling reference and an id given twice are read whole."""
        arch, struct = federation("IFC4")
        core.ChangeSet(arch).apply([{"tool": "create_wall", "storey": "Plan 2", "start": [1, 1], "end": [4, 1], "thickness": 0.2, "height": 3, "name": "V\u00e4gg"}])
        a = bytes_of(arch)
        other = a.replace(b"\n#", b"\r\n#").replace(b"\\X2\\00E4\\X0\\", b"\\X\\E4")
        other = re.sub(rb"(\n#\d+=)(IFCWALL\w*\()", rb"\n/* a wall; */\1\2\r\n", other).replace(b"3.,", b"3.000,")
        got = self.alike(a, other)
        self.assertEqual((got["by"], got["added"], got["removed"], got["changed"], got["unplaced"], got["shared"]), ("step", [], [], [], [], []))
        quick = core.compare_versions(a, a)
        self.assertEqual((quick["read"], quick["changed"], quick["same"]), ("part", [], len(arch.by_type("IfcObjectDefinition"))))
        moved = re.sub(rb"#(\d+)", lambda f: b"#%d" % (int(f.group(1)) + 1000), a)
        got = core.compare_versions(a, moved)
        self.assertEqual((got["by"], got["read"], got["why"], got["changed"]), ("guid", "whole", "guid", []))
        self.assertNotIn("step_ids", str(got))
        lost = self.rows(a, "=IFCSHAPEREPRESENTATION\\(", lambda r: None)
        got = core.compare_versions(a, lost)
        self.assertEqual((got["read"], got["why"], got["dangling"][0]["side"]), ("whole", "dangling", "b"))
        twice = self.rows(a, "=IFCWALL", lambda r: r + "\n" + r)
        try:
            self.assertEqual(core.compare_versions(a, twice)["why"], "twice")
        except OSError as x:  # IfcOpenShell 0.9.1 does not open such a file
            self.assertIn("open file for reading", str(x))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            paths = [os.path.join(folder, n) for n in ("a.ifc", "b.ifc")]
            for p, text in zip(paths, (a, self.rows(a, "=IFCWALL\\(.*'A1'", lambda r: r.replace("'A1'", "'A2'")))):
                with open(p, "wb") as f:
                    f.write(text)
            got = self.alike(*paths)
            self.assertEqual([x["name"] for x in got["changed"]], ["A2"])
            for p in paths:
                os.remove(p)  # nothing holds the files

    def test_rows_read(self):
        """The rows read as numbers say what the file says (1.126.0): the rooted instances by GlobalId with their classes, what each row refers to, the owner histories,
        and between two files which rows are not in both, whichever way the rows are spaced."""
        for schema in SCHEMAS:
            model = base_model(schema)
            for op in examples()[:60]:
                try:
                    core.ChangeSet(model).apply([op])
                except core.ModelOpsError:
                    continue
            model.create_entity("IfcPropertySingleValue", "IFCWALL('", None, model.create_entity("IfcLabel", "#1=IFCWALL('x;('')"))
            a = bytes_of(model)
            spaced = re.sub(rb"(?m)^(#\d+)=(\w+)\(", rb"\1 =\t\2 ( ", a)
            for data in (a, spaced, re.sub(rb"(?m)^#\d+ =\t\w+", lambda x: x.group().lower(), spaced)):
                f = core._StepRows(data)
                self.assertIsNone(f.odd)
                if data is a or data is spaced:
                    self.assertEqual({g.decode(): int(f.ids[r]) for g, r in f.guid.items()}, {e.GlobalId: e.id() for e in model.by_type("IfcRoot")})
                    self.assertEqual({r: bool(f.kind[r] == core._STEP_OBJECT) for r in f.of}, {r: model.by_id(int(f.ids[r])).is_a("IfcObjectDefinition") for r in f.of})
                self.assertEqual(sorted(int(f.ids[r]) for r in range(len(f.ids)) if f.kind[r] == core._STEP_HISTORY), sorted(e.id() for e in model.by_type("IfcOwnerHistory")))
                named = {int(i): {int(f.ids[x]) for x in f.names([r])} for r, i in enumerate(f.ids)}
                self.assertEqual(named, {e.id(): {x.id() for x in model.traverse(e, max_levels=1)[1:] if x.id()} for e in model})
            rows = a.decode().split("\n")
            draw = random.Random(7)
            at = [i for i, r in enumerate(rows) if r.startswith("#")]
            for n in (0, 1, 5, len(at) // 3):
                changed = list(rows)
                for i in draw.sample(at, n):
                    changed[i] = draw.choice((None, rows[i].replace("(", "( ", 1), re.sub(r"\$", "*", rows[i], count=1), re.sub(r"\d\.\d", "7.7", rows[i], count=1)))
                b = "\n".join(r for r in changed if r is not None).encode()
                one, two = core._StepRows(a), core._StepRows(b)
                here, there, order, _ = core._step_differences(one, two)
                left, right = [[r for r in x.decode().split("\n") if r.startswith("#")] for x in (a, b)]
                others = [set(left), set(right)]
                self.assertEqual([here, there, order], [[i for i, r in enumerate(left) if r not in others[1]], [i for i, r in enumerate(right) if r not in others[0]], None])

    def test_rows_that_lack_arguments(self):
        """A row with too few arguments, which no part of a file may be read with, is compared all the same and as the whole files say; the quick
        check names it, and what it could not try."""
        short = lambda n: lambda r: r[:r.index("(") + 1] + ",".join(x.decode() for x in core._step_args(r.encode())[-n:]) + ");"  # noqa: E731
        for schema in SCHEMAS:
            arch, _struct = federation(schema)
            wall = next(w for w in arch.by_type("IfcWall") if w.Name == "A1")
            place = wall.ObjectPlacement.RelativePlacement
            place.Axis, place.RefDirection = arch.create_entity("IfcDirection", (0.0, 0.0, 1.0)), arch.create_entity("IfcDirection", (1.0, 0.0, 0.0))
            a = bytes_of(arch)
            with self.subTest(schema):
                b = self.rows(a, "^#%d=" % place.id(), short(2))
                got = self.alike(a, b, schema, part=False)
                self.assertIn(wall.GlobalId, [x["guid"] for x in got["changed"]])
                self.assertIn(core.compare_versions(a, b)["why"], (None, "unread"))
                quick = core.check_changes(a, b)
                self.assertEqual((quick["ok"], quick["why"]), (False, None))
                self.assertIn((place.id(), "the row has 2 arguments, and IfcAxis2Placement3D has 3 attributes"), [(x["id"], x["message"]) for x in quick["findings"]])
            draw = random.Random(3)
            rows = [r for r in a.decode().split("\n") if r.startswith("#") and len(core._step_args(r.encode())) > 1]
            reads = set()
            for row in draw.sample(rows, 60):
                i, n = int(row[1:row.index("=")]), len(core._step_args(row.encode()))
                for cut in (short(n - 1), lambda r: r[:r.index("(") + 1] + ",".join(x.decode() for x in core._step_args(r.encode())[:-1]) + ");"):
                    b = a.replace(row.encode(), cut(row).encode())
                    with self.subTest(schema, row=cut(row)):
                        self.alike(a, b, row, part=False)
                        reads.add(core.compare_versions(a, b, whole=False)["read"])
                        quick = core.check_changes(a, b, limit=10 ** 6)
                        self.assertIsNot(quick["ok"], True)
                        if quick["why"] is None:
                            self.assertIn((i, "schema"), [(x["id"], x["check"]) for x in quick["findings"]])
                        else:
                            self.assertIn(quick["why"], ("guid", "form", "dangling", "unread", "schema"))
                        model = core._version_open(b)
                        rules = core.broken_rules(model, [i])
                        self.assertEqual(rules["unread"], sorted(set(rules["unread"])))
            self.assertIn("part", reads)

    def test_placed_along_an_alignment(self):
        """What stands on something placed along an alignment is read from a part of the file, with the project's units (1.126.0)."""
        model = base_model("IFC4X3_ADD2")
        cs = core.ChangeSet(model)
        for op in examples():
            if op["tool"] in ("create_storeys_and_grid", "create_alignment", "create_road", "create_linear_elements", "create_wall"):
                try:
                    cs.apply([op])
                except core.ModelOpsError:
                    continue
        along = [p for p in model.by_type("IfcLinearPlacement")]
        if not along:
            curve = next(c for t in ("IfcGradientCurve", "IfcCompositeCurve") for c in model.by_type(t))
            at = model.create_entity("IfcPointByDistanceExpression", DistanceAlong=model.create_entity("IfcLengthMeasure", 3.0), BasisCurve=curve)
            along = [model.create_entity("IfcLinearPlacement", RelativePlacement=model.create_entity("IfcAxis2PlacementLinear", Location=at))]
        wall = model.by_type("IfcWall")[0]
        wall.ObjectPlacement = model.create_entity("IfcLocalPlacement", along[0], wall.ObjectPlacement.RelativePlacement)
        a = bytes_of(model)
        got = self.alike(a, self.rows(a, "^#%d=" % wall.id(), lambda r: r.replace("'%s'" % wall.Name, "'Changed'")))
        self.assertEqual([x["name"] for x in got["changed"]], ["Changed"])

    def test_large_change(self):
        """A change that reaches much of the model is read whole unless a part is asked for."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "P", "elevation": 0}], "grid": None}] + [
            {"tool": "create_wall", "storey": "P", "start": [0, y], "end": [5, y], "thickness": 0.2, "height": 3} for y in range(60)])
        a = bytes_of(model)
        b = self.rows(a, "IFCBUILDINGSTOREY.*'P'", lambda r: r.replace("'P'", "'Q'"))
        self.assertIn(core.compare_versions(a, b)["read"], ("part", "whole"))
        self.assertEqual(self.alike(a, b)["same"] + 1, len(model.by_type("IfcObjectDefinition")))

    def test_how_far_it_has_come(self):
        """(elements read, elements in all), never fewer and all at the end, the same answer, and what the function raises ends the work and leaves no file open (P-2978, 1.156.0)."""
        model = base_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "P", "elevation": 0}], "grid": None}] + [
            {"tool": "create_wall", "storey": "P", "start": [0, y], "end": [5, y], "thickness": 0.2, "height": 3, "name": "W%d" % y} for y in range(9)])
        a = bytes_of(model)
        b = self.rows(a, "IFCWALL.*'W3'", lambda r: r.replace("'W3'", "'V3'"))
        with tempfile.TemporaryDirectory() as folder:
            paths = [os.path.join(folder, n) for n in ("a.ifc", "b.ifc")]
            for path, data in zip(paths, (a, b)):
                with open(path, "wb") as f:
                    f.write(data)
            for whole in (True, False):
                plain, told = core.compare_versions(*paths, whole=whole), []
                with mock.patch.object(core._Progress, "EVERY", 0):
                    got = core.compare_versions(*paths, whole=whole, progress=lambda done, total: told.append((done, total)))
                self.assertEqual(got, plain)
                self.assertEqual(len({t for _, t in told}), 1)
                self.assertEqual((told[0][0], told[-1][0]), (0, told[0][1]))
                self.assertEqual([d for d, _ in told], sorted(d for d, _ in told))
                if whole:
                    self.assertEqual(told[0][1], len(model.by_type("IfcObjectDefinition")))
                for kind in (ValueError, RuntimeError, KeyboardInterrupt):
                    for at in {0, told[0][1] // 2, told[0][1]}:
                        def stop(done, total):
                            if done >= at:
                                raise kind("stopped")
                        with mock.patch.object(core._Progress, "EVERY", 0), self.assertRaisesRegex(kind, "stopped"):
                            core.compare_versions(*paths, whole=whole, progress=stop)


class OrderTest(Versions):
    def test_the_same_rows(self):
        """The catalogue's examples on two copies of a model, in memory at different places, give the same rows: no set is written in the order of a hash."""
        stamp = re.compile(r"\b1[5-9]\d{8}\b|\b20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d")  # when it was done
        for schema in SCHEMAS:
            text = base_model(schema).to_string()
            one, two = (ifcopenshell.file.from_string(text) for _ in range(2))
            both = [core.ChangeSet(m, changeset_id="order") for m in (one, two)]
            differs = []
            for op in examples():
                said = []
                for cs in both:
                    try:
                        cs.apply([op])
                        said.append(None)
                    except core.ModelOpsError as x:
                        said.append(str(x))
                self.assertEqual(said[0] is None, said[1] is None, op["tool"])
                a, b = ([stamp.sub("0", r) for r in m.to_string().split("\n") if r.startswith("#")] for m in (one, two))
                if a != b:
                    differs.append((op["tool"], [(x[:200], y[:200]) for x, y in zip(a, b) if x != y][:2]))
                    break  # what follows differs by this
            with self.subTest(schema):
                self.assertEqual(differs, [])

    def test_a_container_keeps_its_order(self):
        model = base_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "P", "elevation": 0}, {"name": "Q", "elevation": 3}], "grid": None}] + [
            {"tool": "create_wall", "storey": "P", "start": [0, y], "end": [5, y], "thickness": 0.2, "height": 3} for y in range(30)])
        rel = next(r for r in model.by_type("IfcRelContainedInSpatialStructure") if r.RelatingStructure.Name == "P")
        turned = list(rel.RelatedElements)[::-1]
        rel.RelatedElements = turned
        was = [e.id() for e in rel.RelatedElements]
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_wall", "storey": "P", "start": [0, 40 + y], "end": [5, 40 + y], "thickness": 0.2, "height": 3} for y in range(3)] + [{"tool": "delete_elements", "ids": [was[4]], "confirm": True}])
        now = [e.id() for e in rel.RelatedElements]
        self.assertEqual(now[:29], was[:4] + was[5:])
        self.assertEqual(now[29:], sorted(now[29:]))
        self.assertEqual(len(now), 32)


    def test_an_order_that_is_meant(self):
        """The root tasks of a schedule stand in the order that move_task gives them, not by STEP id, also when a step after it writes them anew."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            model = base_model(schema)
            cs = core.ChangeSet(model)
            cs.apply([{"tool": "create_work_schedule", "name": "S"}] + [{"tool": "create_task", "schedule": "S", "name": n} for n in "ABC"] + [{"tool": "move_task", "task": "C", "before": "A"}])
            names = lambda: [t.Name for r in model.by_type("IfcRelAssignsToControl") for t in r.RelatedObjects if t.is_a("IfcTask")]  # noqa: E731, B023
            self.assertEqual(names(), ["C", "A", "B"])
            cs.apply([{"tool": "create_task", "schedule": "S", "name": "D"}])
            self.assertEqual(names(), ["C", "A", "B", "D"])


class CheckTest(Versions):
    @staticmethod
    def all_wrong(text):
        """What the whole check says of a file: {(check, STEP id, attribute or rule)}, and the global rules broken."""
        model = core._version_open(text)
        findings, _ = core.ChangeSet(model).findings(limit=10 ** 9)
        out = {("schema", x["id"], x["attribute"]) for x in findings}
        rules = core._ifc_where_rules(model.schema_identifier)
        every = list(model)
        broken = core._ifc_rules_broken(model, rules, every, values_of=every, files=True)
        return out | {("rule", i, rule) for rule, i in broken if i is not None}, {rule for rule, i in broken if i is None}

    def quick(self, a, b):
        got = core.check_changes(a, b, limit=10 ** 6)
        self.assertIsNone(got["why"])
        return got, {(x["check"], x["id"], x["attribute"] if x["check"] == "schema" else x["message"]) for x in got["findings"]}

    def test_faults(self):
        """A fault that a change made is found among the changed instances and what refers to them, in the whole check's words."""
        for schema in SCHEMAS:
            arch, _struct = federation(schema)
            a = bytes_of(arch)
            was, _ = self.all_wrong(a)
            wall = "=IFCWALL(STANDARDCASE)?\\(.*'A1'"
            row = next(r for r in a.decode().split("\n") if re.search(wall, r))
            guid = re.search(r"'([^']{22})'", row).group(1)
            faults = {
                "nothing": (a, 0),
                "a layer of no thickness": (self.rows(a, "=IFCMATERIALLAYER\\(", lambda r: re.sub(r",\d*\.\d*(E-?\d+)?,", ",-0.2,", r, count=1)), 1),
                "a solid without a depth": (self.rows(a, "=IFCEXTRUDEDAREASOLID", lambda r: re.sub(r",[^,]*\);$", ",0.);", r)), 1),
                "a required attribute left out": (self.rows(a, "=IFCSHAPEREPRESENTATION\\(", lambda r: re.sub(r"\((#\d+),", "($,", r, count=1)), 1),
                "a wrong class referred to": (self.rows(a, wall, lambda r: re.sub(r",#\d+,(#\d+),", r",\1,\1,", r)), 1),
                "a GlobalId another has": (self.rows(a, "=IFCWINDOW\\(", lambda r: re.sub(r"'[^']{22}'", "'%s'" % guid, r, count=1)), None),
                "an element in two storeys": (self.rows(a, "=IFCRELCONTAINEDINSPATIALSTRUCTURE\\(", lambda r: r + "\n" + re.sub(r"'[^']{22}'", "'%s'" % ifcopenshell.guid.new(), re.sub(r"^#\d+", "#99999", r), count=1)), 1),
                "a type's name twice": (self.rows(a, "=IFCSIUNIT\\(.*METRE", lambda r: r + "\n" + re.sub(r"^#\d+", "#99998", r)), 0),
            }
            for where, (b, least) in faults.items():
                with self.subTest("%s, %s" % (schema, where)):
                    if least is None:
                        self.assertEqual(core.check_changes(a, b)["why"], "guid")
                        continue
                    whole, _files = self.all_wrong(b)
                    got, quick = self.quick(a, b)
                    self.assertLessEqual(whole - was, quick)
                    self.assertGreaterEqual(len(whole - was), least, "the whole check finds it")
                    if whole - was:
                        self.assertFalse(got["ok"])
                    self.assertLessEqual(got["checked"], got["instances"] + 5)

    def test_what_operations_write(self):
        """A step's change is right, and only a part of the model is tried; what the whole file must be is named as untried."""
        arch, _struct = federation("IFC4X3_ADD2")
        a = bytes_of(arch)
        core.ChangeSet(arch).apply([{"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [0, 5], "thickness": 0.2, "height": 3, "name": "New"}])
        got = core.check_changes(a, bytes_of(arch), model=arch)
        self.assertEqual((got["ok"], got["errors"], got["findings"]), (True, 0, []))
        self.assertTrue(0 < got["checked"] < got["instances"])
        self.assertIn("IfcSingleProjectInstance", got["untried"]["global_rules"])
        self.assertEqual(core.check_changes(a, a)["checked"], 0)

    def test_rules_of_a_part(self):
        """broken_rules, for a host that has both models open: what a change broke and the base did not, at the instances written and what
        refers to them."""
        base = federation("IFC4")[0]
        a = bytes_of(base)
        b = self.rows(a, "=IFCMATERIALLAYER\\(", lambda r: re.sub(r",\d*\.\d*(E-?\d+)?,", ",-0.2,", r, count=1))
        model = core._version_open(b)
        [layer] = model.by_type("IfcMaterialLayer")
        got = core.broken_rules(model, [layer.id()], base)
        self.assertEqual([i for _rule, i in got["broken"]], [layer.id()])
        self.assertEqual(core.broken_rules(model, [layer.id()], model)["broken"], [])
        self.assertTrue(1 < got["checked"] < len(list(model)))
        self.assertIsNone(core.broken_rules(model, [layer.id()], limit=0))
        [solid] = model.by_type("IfcExtrudedAreaSolid")[:1]
        solid.Depth = -1.0
        self.assertIn(solid.id(), [i for _rule, i in core.broken_rules(model, [solid.id()], base)["broken"]])

    def test_rules_of_what_is_named(self):
        """also: what the written instances name is tried itself, without all that shares it, and what a change took from it is found."""
        base = federation("IFC4")[0]
        model = core._version_open(bytes_of(base))
        [whole] = [x for x in model.by_type("IfcProductDefinitionShape") if len(x.Representations) and all(len(model.get_inverse(r)) == 1 for r in x.Representations)][:1]
        lost = whole.Representations[0]
        whole.Representations = [model.create_entity("IfcShapeRepresentation", *[lost[k] for k in range(4)])]
        got = core.broken_rules(model, [whole.id()], base, also=[lost.id(), whole.id()])
        self.assertIn(lost.id(), [i for _rule, i in got["broken"]])  # a representation of nothing (IfcShapeModel.WR11)
        self.assertNotIn(lost.id(), [i for _rule, i in core.broken_rules(model, [whole.id()], base)["broken"]])
        shared = max(model.by_type("IfcDirection") + model.by_type("IfcAxis2Placement3D"), key=lambda x: len(model.get_inverse(x)))
        near = core.broken_rules(model, [whole.id()], base)["checked"]
        self.assertEqual(core.broken_rules(model, [whole.id()], base, also=[shared.id()])["checked"], near + 1)
        self.assertGreater(core.broken_rules(model, [whole.id(), shared.id()], base)["checked"], near + 1)


if __name__ == "__main__":
    unittest.main()
