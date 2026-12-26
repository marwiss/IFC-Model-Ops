# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a library's file says of itself (set_library_information, read_library_information; Dataspatium's P-3058, 1.163.0), in the three schemas, on the
command line and through the MCP server, and what a type taken from the library says of it."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import ifc_model_ops as core  # noqa: E402
import ifc_model_ops_mcp as mcp  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_library_types import bench, change  # noqa: E402
from test_reads import wrong  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3")
CC = {"id": "CC-BY-4.0", "name": "Creative Commons Attribution 4.0", "location": "https://creativecommons.org/licenses/by/4.0/"}
ALL = {"name": "Wall types", "version": "2026-B", "date": "2026-12-26", "publisher": "Example Ltd", "location": "https://example.org/walls.ifc", "license": CC}


def say(model, **more):
    cs = core.ChangeSet(model)
    cs.apply([dict({"tool": "set_library_information"}, **more)])
    return cs


def row(model):
    got = core.read_library_information(model)
    assert wrong("read_library_information", got) == [], wrong("read_library_information", got)
    assert got["count"] == 1, got
    return got["libraries"][0]


def base(schema):
    m = core.new_model(schema={"IFC4X3": "IFC4X3_ADD2"}.get(schema, schema)) if schema != "IFC2X3" else bench("IFC2X3")[0]
    return m


class LibraryInformationTest(unittest.TestCase):
    maxDiff = None

    def valid(self, model):
        logger = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, logger)
        self.assertEqual([s["message"] for s in logger.statements], [])
        self.assertEqual(rule_errors(model), [])

    def refused(self, model, message, **more):
        before = model.to_string()
        with self.assertRaises(core.ModelOpsError) as cm:
            say(model, **more)
        self.assertIn(message, str(cm.exception))
        self.assertEqual(model.to_string().split("DATA;")[1], before.split("DATA;")[1])

    def test_all_of_it_written_and_read(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, x2 = base(schema), schema == "IFC2X3"
                self.assertEqual(row(m)["missing"], ["name", "version", "date", "publisher", "license"])
                cs = say(m, description="Walls of brick", **ALL)
                m = ifcopenshell.file.from_string(m.to_string())
                got = row(m)
                self.assertEqual({k: got[k] for k in ALL}, ALL)
                self.assertEqual((got["missing"], got["ifc_class"], got["publisher_is_person"]), ([], "IfcProject" if x2 else "IfcProjectLibrary", False))
                self.assertEqual(got["description"], None if x2 else "Walls of brick")
                self.assertEqual(any("no place for a library's description" in n for n in cs.notes), x2)
                doc, info = m.by_type("IfcDocumentInformation")[0], m.by_type("IfcLibraryInformation")[0]
                self.assertEqual((doc.Purpose, info.Publisher.is_a()), ("License", "IfcOrganization"))
                if x2:
                    self.assertEqual([(r.Location, r.ItemReference, r.Name) for r in info.LibraryReference], [(ALL["location"], None, None)])
                    self.assertEqual([(r.Location, r.Name) for r in doc.DocumentReferences], [(CC["location"], None)])
                else:
                    self.assertEqual((m.by_type("IfcProjectLibrary")[0].Name, info.VersionDate), ("Wall types", "2026-12-26T00:00:00"))
                self.valid(m)

    def test_changed_in_place_and_taken_off(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base(schema)
                say(m, **ALL)
                kinds = ("IfcLibraryInformation", "IfcDocumentInformation", "IfcRelAssociatesLibrary", "IfcRelAssociatesDocument", "IfcProjectLibrary")
                ids = lambda: [[x.id() for x in m.by_type(k)] for k in (kinds[:4] if schema == "IFC2X3" else kinds)]  # noqa: E731
                size, was = len(list(m)), ids()
                say(m, version="2026-C", date="2027-01-31", publisher="Other Ltd", location="https://example.org/2", license={"id": "LicenseRef-Own", "name": "Own terms"})
                self.assertEqual(ids(), was)
                got = row(m)
                self.assertEqual([got[k] for k in ("name", "version", "date", "publisher", "location", "license")],
                                 ["Wall types", "2026-C", "2027-01-31", "Other Ltd", "https://example.org/2", {"id": "LicenseRef-Own", "name": "Own terms", "location": None}])
                self.assertFalse([o for o in m.by_type("IfcOrganization") if o.Name == "Example Ltd"], "the one before is gone")
                say(m, **ALL)
                self.assertEqual(len(list(m)), size, "nothing is left behind")
                say(m, version="", date="", publisher="", location="", license={})
                self.assertEqual(row(m)["missing"], ["version", "date", "publisher", "license"])
                self.assertFalse(m.by_type("IfcDocumentInformation") + m.by_type("IfcRelAssociatesDocument"))
                self.valid(m)

    def test_a_person_who_published_is_replaced(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                m = base(schema)
                say(m, **ALL)
                person = m.create_entity("IfcPerson", GivenName="Example", FamilyName="Person", Addresses=[m.create_entity("IfcTelecomAddress", ElectronicMailAddresses=["a@example.org"])])
                m.by_type("IfcLibraryInformation")[0].Publisher = person
                self.assertEqual([row(m)[k] for k in ("publisher", "publisher_is_person")], ["Example Person", True])
                say(m, publisher="Example Ltd")
                self.assertEqual([row(m)[k] for k in ("publisher", "publisher_is_person")], ["Example Ltd", False])
                self.assertNotIn("a@example.org", m.to_string())
                self.assertNotIn("'Person'", m.to_string())

    def test_other_documents_and_origins_are_left(self):
        """A type's origin in the library's own name and version, and a document of another purpose, stay as they are."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, lt = bench(schema)
                say(lib, **ALL)
                m = base(schema)
                change(m, {"Lib": {"file": lib, "name": "Wall types"}}, {"tool": "append_type", "library": "Lib", "type": "Bench"})
                origin = m.by_type("IfcLibraryReference")[0]
                info = core._ChangeSet.library_info(origin)
                carrier = m.by_type("IfcProject")[0]
                m.create_entity("IfcRelAssociatesLibrary", GlobalId=ifcopenshell.guid.new(), OwnerHistory=carrier.OwnerHistory, RelatedObjects=[carrier], RelatingLibrary=info)
                other = m.create_entity("IfcDocumentInformation", "D1", "Drawing")
                m.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), OwnerHistory=carrier.OwnerHistory, RelatedObjects=[carrier], RelatingDocument=other)
                say(m, version="9", license=CC)
                self.assertEqual((row(m)["version"], row(m)["name"], row(m)["date"]), ("9", "Wall types", "2026-12-26"))
                self.assertEqual((info.Version, core._ChangeSet.library_info(origin)), ("2026-B", info), "the type still came from the version it came from")
                self.assertEqual({d.Name for d in m.by_type("IfcDocumentInformation")}, {"Drawing", CC["name"]})
                self.valid(m)

    def test_what_the_project_said_goes_to_the_library(self):
        m = base("IFC4")
        project = m.by_type("IfcProject")[0]
        info = m.create_entity("IfcLibraryInformation", Name="Old", Version="1")
        m.create_entity("IfcRelAssociatesLibrary", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[project], RelatingLibrary=info)
        self.assertEqual((row(m)["name"], row(m)["ifc_class"]), ("Old", "IfcProject"))
        say(m, date="2026-01-02")
        self.assertEqual([row(m)[k] for k in ("version", "date", "ifc_class")], ["1", "2026-01-02", "IfcProjectLibrary"])
        self.assertFalse(project.HasAssociations)
        self.valid(m)

    def test_several(self):
        """More than one of either on the library itself is refused with a list of them, and nothing is changed."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base(schema)
                say(m, **ALL)
                carrier = m.by_type("IfcProject" if schema == "IFC2X3" else "IfcProjectLibrary")[0]
                history = m.by_type("IfcProject")[0].OwnerHistory
                two = m.create_entity("IfcLibraryInformation", Name="Upstream", Version="7")
                rel = m.create_entity("IfcRelAssociatesLibrary", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=[carrier], RelatingLibrary=two)
                got = row(m)
                self.assertEqual((got["version"], [x["version"] for x in got["information"]], got["missing"]), (None, ["2026-B", "7"], []))
                self.refused(m, "'Wall types' (2026-B), #%d 'Upstream' (7)" % two.id(), version="1")
                self.refused(m, "more than once", license=CC)
                m.remove(rel)
                other = m.create_entity("IfcDocumentInformation", "MIT", "MIT License", Purpose="License")
                m.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=[carrier], RelatingDocument=other)
                self.assertEqual((row(m)["license"], [x["id"] for x in row(m)["licenses"]]), (None, ["CC-BY-4.0", "MIT"]))
                self.refused(m, "(CC-BY-4.0), #%d 'MIT License' (MIT)" % other.id(), license={})
        m = base("IFC4X3")
        say(m, **ALL)
        more = m.create_entity("IfcProjectLibrary", GlobalId=ifcopenshell.guid.new(), Name="Second")
        self.assertEqual(core.read_library_information(m)["count"], 2)
        self.refused(m, "has 2 project libraries", version="3")
        say(m, project_library=more.GlobalId, version="3")
        self.assertEqual([x["version"] for x in core.read_library_information(m)["libraries"]], ["2026-B", "3"])
        self.refused(m, "must name an IfcProjectLibrary", project_library=m.by_type("IfcProject")[0].GlobalId, version="3")

    def test_what_is_shared_is_left(self):
        """An information or a license that types have too stays theirs, and the library gets its own; {} only unties it."""
        for schema in SCHEMAS:
            for with_type in (True, False):  # in one relationship, or in one each
                with self.subTest(schema, together=with_type):
                    m, lt = bench(schema)
                    say(m, **ALL)
                    history = m.by_type("IfcProject")[0].OwnerHistory
                    info, doc = m.by_type("IfcLibraryInformation")[0], m.by_type("IfcDocumentInformation")[0]
                    for kind, attribute, thing in (("IfcRelAssociatesLibrary", "RelatingLibrary", info), ("IfcRelAssociatesDocument", "RelatingDocument", doc)):
                        if with_type:
                            rel = m.by_type(kind)[0]
                            rel.RelatedObjects = list(rel.RelatedObjects) + [lt]
                        else:
                            m.create_entity(kind, GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=[lt], **{attribute: thing})
                    before = [str(info), str(doc)]
                    say(m, version="9", license={"id": "MIT", "name": "MIT License"})
                    self.assertEqual((row(m)["version"], row(m)["publisher"], row(m)["location"], row(m)["license"]["id"]), ("9", "Example Ltd", ALL["location"], "MIT"))
                    self.assertEqual([str(info), str(doc)], before)
                    self.assertEqual({getattr(r, "RelatingLibrary", None) or r.RelatingDocument for r in lt.HasAssociations if not r.is_a("IfcRelAssociatesMaterial")}, {info, doc})
                    self.valid(m)
                    own = next(r for r in m.by_type("IfcRelAssociatesDocument") if r.RelatingDocument != doc)
                    own.RelatingDocument, mine = doc, own.RelatingDocument
                    m.remove(mine)
                    say(m, license={})
                    self.assertEqual((row(m)["license"], str(doc), m.by_type("IfcDocumentInformation")), (None, before[1], (doc,) if isinstance(m.by_type("IfcWall"), tuple) else [doc]))

    def test_another_name(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                m = base(schema)
                say(m, **ALL)
                self.assertNotIn("information", row(m))
                m.by_type("IfcLibraryInformation")[0].Name = "Other name"
                self.assertEqual((row(m)["name"], row(m)["version"], [x["name"] for x in row(m)["information"]]), ("Wall types", "2026-B", ["Other name"]))
                say(m, name="Wall types")
                self.assertEqual((m.by_type("IfcLibraryInformation")[0].Name, row(m).get("information")), ("Wall types", None))

    def test_the_same_twice_changes_nothing(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base(schema)
                say(m, description="Walls", **ALL)
                before = m.to_string()
                for more in (dict(ALL, description="Walls"), {"version": ALL["version"]}, {"license": CC}, {"publisher": ALL["publisher"], "date": ALL["date"]}):
                    cs = say(m, **more)
                    self.assertEqual(m.to_string(), before)
                    self.assertFalse(cs.changed or cs.created.of(1) or cs.deleted)
                say(m, version="", license={})
                before = m.to_string()
                say(m, version="", license={})
                self.assertEqual(m.to_string(), before)

    def test_only_the_word_agreed_on_is_a_license(self):
        m = base("IFC4")
        say(m, **ALL)
        for word in ("license", "Licence", "License terms", None):
            m.by_type("IfcDocumentInformation")[0].Purpose = word
            self.assertIsNone(row(m)["license"], word)

    def test_refused(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base(schema)
                self.refused(m, "nothing to say")
                self.refused(m, "a library has a name", name=" ")
                for date in ("2026-02-30", "26-12-2026", "2026-12-26T00:00:00"):
                    self.refused(m, "date must be a day", name="A", date=date)
                for bad in ("here", "http://example.org/a", "ftp://example.org", "https://", "https:///a", "https://me@example.org/a", "https://me:word@example.org", "https://example.org\\\\@a.example/", "https://example.org/a b", "urn:x:y"):
                    self.refused(m, "location must be a web address", name="A", location=bad)
                    self.refused(m, "license location must be a web address", name="A", license=dict(CC, location=bad))
                self.refused(m, "has an id", name="A", license={"name": "Free"})
                self.refused(m, "must be an SPDX id", name="A", license={"id": "CC BY", "name": "Free"})
        self.refused(base("IFC2X3"), "has room for 255", name="A", location="https://example.org/" + "a" * 250)
        for schema in SCHEMAS:  # without a name given it is the project's, and without one there it is asked for
            m = base(schema)
            say(m, version="1")
            self.assertEqual(row(m)["name"], m.by_type("IfcProject")[0].Name)
        m = base("IFC2X3")
        m.by_type("IfcProject")[0].Name = None
        self.refused(m, "name is required", version="1")

    def test_a_type_says_what_its_library_says(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, lt = bench(schema)
                say(lib, **ALL)
                m = base(schema)
                cs = change(m, {"Lib": {"file": lib, "name": "Wall types"}}, {"tool": "append_type", "library": "Lib", "type": "Bench"})
                info = core._ChangeSet.library_info(m.by_type("IfcLibraryReference")[0])
                self.assertEqual((info.Name, info.Version), ("Wall types", "2026-B"))
                self.assertEqual(m.by_type("IfcLibraryReference")[0].Location, ALL["location"])
                terms = "Creative Commons Attribution 4.0 (CC-BY-4.0), https://creativecommons.org/licenses/by/4.0/"
                if schema == "IFC2X3":
                    self.assertTrue(any(terms in n for n in cs.notes))
                else:
                    self.assertEqual((info.Description, info.VersionDate), (terms, "2026-12-26T00:00:00"))
                self.assertNotIn("Example Ltd", m.to_string())
                # What the program that opened the library says goes before it, and its version is not given the file's date.
                m = base(schema)
                change(m, {"Lib": {"file": lib, "name": "Wall types", "version": "12", "terms": "Ask us", "uri": "https://example.org/other"}}, {"tool": "append_type", "library": "Lib", "type": "Bench"})
                info = core._ChangeSet.library_info(m.by_type("IfcLibraryReference")[0])
                self.assertEqual((info.Version, info.VersionDate, getattr(info, "Description", "Ask us")), ("12", None, "Ask us"))

    def test_an_address_in_the_file_is_told_as_it_is(self):
        """One that this would not write is read as text, and does not become a type's origin."""
        lib, _lt = bench("IFC4")
        say(lib, **ALL)
        for odd in ("javascript:alert(1)", "http://me:word@example.org/", "somewhere"):
            lib.by_type("IfcLibraryInformation")[0].Location = odd
            self.assertEqual(row(lib)["location"], odd)
            m = base("IFC4")
            change(m, {"Lib": {"file": lib, "name": "Wall types"}}, {"tool": "append_type", "library": "Lib", "type": "Bench"})
            self.assertIsNone(m.by_type("IfcLibraryReference")[0].Location)

    def test_the_command_line_and_the_server(self):
        with tempfile.TemporaryDirectory() as folder:
            m = base("IFC4")
            say(m, **ALL)
            path = os.path.join(folder, "lib.ifc")
            m.write(path)
            out = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "ifc_model_ops_cli.py"), "read_library_information", path], capture_output=True, encoding="utf-8")
            said = json.loads(out.stdout)
            self.assertEqual((out.returncode, said.pop("ok"), said), (0, True, core.read_library_information(m)))
            server = mcp.Server()
            session = server.call_tool({"name": "open_model", "arguments": {"path": path}})["structuredContent"]["session"]
            self.assertEqual(server.call_tool({"name": "read_library_information", "arguments": {"session": session}})["structuredContent"], core.read_library_information(m))


if __name__ == "__main__":
    unittest.main()
