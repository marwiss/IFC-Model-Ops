# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a library's file says of itself (set_library_information, library_facts; Dataspatium's P-3058, 1.163.0), in the three schemas, on the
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
    got = core.library_facts(model)
    assert wrong("library_facts", got) == [], wrong("library_facts", got)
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
        m = base("IFC4X3")
        say(m, **ALL)
        first = m.by_type("IfcProjectLibrary")[0]
        two = m.create_entity("IfcLibraryInformation", Name="Upstream", Version="7")
        m.create_entity("IfcRelAssociatesLibrary", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[first], RelatingLibrary=two)
        got = row(m)
        self.assertEqual((got["version"], [x["version"] for x in got["information"]], got["missing"]), (None, ["2026-B", "7"], []))
        say(m, version="2027-A")  # the one of the library's name
        self.assertEqual([x["version"] for x in row(m)["information"]], ["2027-A", "7"])
        more = m.create_entity("IfcProjectLibrary", GlobalId=ifcopenshell.guid.new(), Name="Second")
        self.assertEqual(core.library_facts(m)["count"], 2)
        self.refused(m, "has 2 project libraries", version="3")
        say(m, project_library=more.GlobalId, version="3")
        self.assertEqual([x["version"] for x in core.library_facts(m)["libraries"]], [None, "3"])
        self.refused(m, "must name an IfcProjectLibrary", project_library=m.by_type("IfcProject")[0].GlobalId, version="3")

    def test_refused(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base(schema)
                self.refused(m, "nothing to say")
                self.refused(m, "a library has a name", name=" ")
                for date in ("2026-02-30", "26-12-2026", "2026-12-26T00:00:00"):
                    self.refused(m, "date must be a day", name="A", date=date)
                self.refused(m, "location must be an address", name="A", location="here")
                self.refused(m, "license location must be an address", name="A", license=dict(CC, location="here"))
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

    def test_the_command_line_and_the_server(self):
        with tempfile.TemporaryDirectory() as folder:
            m = base("IFC4")
            say(m, **ALL)
            path = os.path.join(folder, "lib.ifc")
            m.write(path)
            out = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "ifc_model_ops_cli.py"), "library_facts", path], capture_output=True, encoding="utf-8")
            said = json.loads(out.stdout)
            self.assertEqual((out.returncode, said.pop("ok"), said), (0, True, core.library_facts(m)))
            server = mcp.Server()
            session = server.call_tool({"name": "open_model", "arguments": {"path": path}})["structuredContent"]["session"]
            self.assertEqual(server.call_tool({"name": "library_facts", "arguments": {"session": session}})["structuredContent"], core.library_facts(m))


if __name__ == "__main__":
    unittest.main()
