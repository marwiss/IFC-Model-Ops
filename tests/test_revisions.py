# SPDX-License-Identifier: AGPL-3.0-or-later
"""set_revisions: the issues of a sheet's or a drawing's document, 1.67.0, catalogue 1.58.0, and what each says kept with it, 1.68.0, catalogue 1.59.0."""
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
import test_core  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_shapes import house, run  # noqa: E402

A, B, C = {"revision": "A", "date": "2026-10-01", "description": "First issue"}, {"revision": "B", "date": None, "description": None}, {"revision": "C", "date": "2026-12-01", "description": "A door moved"}


def said(x):
    return (x.Identification, x.Name, x.Scope, x.Revision, x.LastRevisionTime, x.Description)


class RevisionsTest(unittest.TestCase):
    def model(self, schema="IFC4"):
        model = house(schema)
        run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3}, test_core.DrawingTest.PLAN, test_core.DrawingTest.SECTION)
        return model

    def docs(self, model, scope):
        return [x for x in model.by_type("IfcDocumentInformation") if x.Scope == scope]

    def test_a_sheet_s_issues(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model = self.model(schema)
                sheet, = self.docs(model, "SHEET")
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": [A, B, C]})
                self.assertEqual(said(sheet), ("S-1", sheet.Name, "SHEET", "C", "2026-12-01T00:00:00", "A door moved"))
                earlier = self.docs(model, None)
                self.assertEqual([said(x) for x in earlier], [("S-1", sheet.Name, None, "A", "2026-10-01T00:00:00", "First issue"), ("S-1", sheet.Name, None, "B", None, None)])
                rels = [r for r in model.by_type("IfcDocumentInformationRelationship") if r.RelationshipType == "Replacement"]
                self.assertEqual([(r.RelatingDocument, r.RelatedDocuments) for r in rels], [(x, (sheet,)) for x in earlier])
                self.assertEqual(rule_errors(model), [])
                first = earlier[0].id()
                # Another drawing on the sheet joins its drawings and not its issues; a list given again keeps the records it can.
                run(model, dict(test_core.DrawingTest.SECTION, name="Section B"), {"tool": "set_revisions", "document": "S-1", "revisions": [A, C]})
                self.assertEqual([x.id() for x in self.docs(model, None)], [first])
                self.assertEqual(len(model.by_type("IfcDocumentInformationRelationship")), 2)
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": []})
                self.assertEqual((self.docs(model, None), sheet.Revision), ([], "C"))
                self.assertEqual(len(model.by_type("IfcDocumentInformationRelationship")), 1)
                self.assertEqual(rule_errors(model), [])

    def test_a_drawing_s_issues_follow_it(self):
        model = self.model()
        run(model, {"tool": "set_revisions", "document": "A-101", "revisions": [A, C]}, {"tool": "set_revisions", "document": "S-1", "revisions": [B, C]},
            {"tool": "update_drawing", "id": "Plan 1, 1:100", "identification": "A-102"})
        self.assertEqual(sorted(x.Identification for x in self.docs(model, None)), ["A-102", "S-1"])
        run(model, {"tool": "remove_drawing", "id": "Plan 1, 1:100", "confirm": True})
        self.assertEqual([x.Identification for x in self.docs(model, None)], ["S-1"])
        run(model, {"tool": "remove_drawing", "id": "Section A", "confirm": True})  # the sheet goes with its last drawing, and so do its issues
        self.assertEqual((len(model.by_type("IfcDocumentInformation")), len(model.by_type("IfcDocumentInformationRelationship"))), (0, 0))
        self.assertEqual(rule_errors(model), [])

    def full(self, model, ident, revision, day, status, scope="SHEET", **more):
        """An issue as another program writes it, with all that a document may say."""
        owner = model.create_entity("IfcOrganization", Name="Office " + revision)
        said = dict(Identification=ident, Name="Plans " + revision, Description="Issue " + revision, Location="sheets/%s.pdf" % revision, Purpose="Permit " + revision,
                    IntendedUse="Use " + revision, Scope=scope, Revision=revision, DocumentOwner=owner, Editors=[owner], CreationTime=day + "T08:15:00", LastRevisionTime=day + "T09:30:00",
                    ElectronicFormat="application/pdf", ValidFrom=day, ValidUntil="2030-01-01", Confidentiality="RESTRICTED", Status=status)
        return model.create_entity("IfcDocumentInformation", **dict(said, **more))

    @staticmethod
    def all_said(x):
        return {k: v for k, v in x.get_info(recursive=False).items() if k not in ("id", "type", "Scope")}

    ROWS = [{"revision": "P"}, {"revision": "A"}, {"revision": "B"}, {"revision": "C", "date": "2026-12-01", "description": "A door moved", "status": "DRAFT"}]

    def test_sheets_of_other_programs_become_the_issues_of_one(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model = self.model(schema)
                sheet, = self.docs(model, "SHEET")
                sheet.LastRevisionTime = "2026-10-01T10:00:00"  # the sheet of the drawings is the older one, A
                b = self.full(model, "S-1", "B", "2026-11-01", "FINAL")
                p = self.full(model, "S-1", "P", "2026-09-01", "REVISION", scope="For the permit")
                on_it = next(r for r in model.by_type("IfcDocumentInformationRelationship") if r.RelatingDocument == sheet).RelatedDocuments
                wall = model.by_type("IfcWall")[0]
                import ifcopenshell.guid
                shown = model.create_entity("IfcRelAssociatesDocument", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[wall], RelatingDocument=sheet)
                was = [self.all_said(x) for x in (p, sheet, b)]
                with self.assertRaises(core.ModelOpsError) as caught:
                    run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS})
                self.assertIn("adopt", str(caught.exception))
                with self.assertRaises(core.ModelOpsError) as caught:
                    run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS[2:], "adopt": True})
                self.assertIn("every one of them", str(caught.exception))
                self.assertEqual([self.all_said(x) for x in (p, sheet, b)], was)
                # The latest there is, without a new issue: every document says what it said.
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS[:3], "adopt": True})
                self.assertEqual([self.all_said(x) for x in (p, sheet, b)], was)
                self.assertEqual([x.Scope for x in (p, sheet, b)], ["For the permit", None, "SHEET"])
                self.assertEqual({(r.RelatingDocument.id(), r.RelationshipType): {x.id() for x in r.RelatedDocuments} for r in model.by_type("IfcDocumentInformationRelationship")},
                                 {(b.id(), "Includes"): {x.id() for x in on_it}, (sheet.id(), "Replacement"): {b.id()}, (p.id(), "Replacement"): {b.id()}})
                self.assertEqual(shown.RelatingDocument, sheet)
                self.assertEqual(rule_errors(model), [])
                # A new issue on the one in force: what it said of B goes to B's own record.
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS})
                self.assertEqual([self.all_said(x) for x in (p, sheet)], was[:2])
                record, = [x for x in model.by_type("IfcDocumentInformation") if x.Revision == "B"]
                self.assertNotEqual(record, b)
                self.assertEqual((self.all_said(record), record.Scope), (was[2], None))
                self.assertEqual((said(b), b.Status, b.ValidFrom, b.DocumentOwner), (("S-1", "Plans B", "SHEET", "C", "2026-12-01T00:00:00", "A door moved"), "DRAFT", None, record.DocumentOwner))
                self.assertEqual(rule_errors(model), [])
                # Again: nothing changes. And the new issue taken back: B is in force as it was.
                text = [str(x) for k in ("IfcDocumentInformation", "IfcDocumentInformationRelationship", "IfcDocumentReference") for x in model.by_type(k)]
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS, "adopt": True})
                self.assertEqual([str(x) for k in ("IfcDocumentInformation", "IfcDocumentInformationRelationship", "IfcDocumentReference") for x in model.by_type(k)], text)
                run(model, {"tool": "set_revisions", "document": "S-1", "revisions": self.ROWS[:3]})
                self.assertEqual([self.all_said(x) for x in (p, sheet, b)], was)
                self.assertEqual(len(model.by_type("IfcDocumentInformationRelationship")), 3)

    def test_a_relationship_another_program_wrote_stays(self):
        model = self.model()
        run(model, {"tool": "set_revisions", "document": "S-1", "revisions": [A, B]})
        a, = self.docs(model, None)
        rel, = [r for r in model.by_type("IfcDocumentInformationRelationship") if r.RelatingDocument == a]
        rel.RelationshipType = "SupersededBy"  # as 1.67.0 named it
        run(model, {"tool": "set_revisions", "document": "S-1", "revisions": [A, B]})
        self.assertEqual((rel.RelationshipType, self.docs(model, None)), ("Replacement", [a]))
        other = self.full(model, "K-9", "1", "2026-01-01", "FINAL", scope=None)
        rel.RelationshipType, rel.RelatedDocuments = "Reference", [other]
        for _ in range(2):  # IFC allows a document one relationship as the relating one
            run(model, {"tool": "set_revisions", "document": "S-1", "revisions": [A, B]})
            self.assertEqual((rel.RelationshipType, rel.RelatedDocuments, [x for x in self.docs(model, None) if x.Identification == "S-1"]), ("Reference", (other,), [a]))
            self.assertEqual(len(model.by_type("IfcDocumentInformationRelationship")), 2)

    def test_a_drawing_goes_on_the_issue_it_names(self):
        model = self.model()
        first, = self.docs(model, "SHEET")
        first.LastRevisionTime = "2026-10-01T10:00:00"
        second = self.full(model, "S-1", "B", "2026-11-01", "FINAL")
        on = lambda sheet: sum(len(r.RelatedDocuments) for r in model.by_type("IfcDocumentInformationRelationship") if r.RelatingDocument == sheet)  # noqa: E731
        run(model, dict(test_core.DrawingTest.SECTION, name="Section B"))  # no revision: the latest
        self.assertEqual((on(first), on(second), first.Revision, second.Revision), (2, 1, "A", "B"))
        run(model, dict(test_core.DrawingTest.SECTION, name="Section C", sheet={"identification": "S-1", "name": "Plans and sections", "revision": "A", "status": None}))
        self.assertEqual((on(first), on(second), first.Revision, second.Revision), (3, 1, "A", "B"))
        with self.assertRaises(core.ModelOpsError) as caught:
            run(model, dict(test_core.DrawingTest.SECTION, name="Section D", sheet={"identification": "S-1", "name": "Plans", "revision": "C", "status": None}))
        self.assertIn("set_revisions", str(caught.exception))

    def test_two_documents_of_a_drawing(self):
        model = self.model()
        old = next(x for x in self.docs(model, "DRAWING") if x.Identification == "A-101")
        old.Revision = "A"
        new = self.full(model, "A-101", "B", "2026-11-01", "FINAL", scope="DRAWING")
        run(model, {"tool": "set_revisions", "document": "A-101", "revisions": [A, B], "adopt": True})
        ref, = [r for r in model.by_type("IfcDocumentReference") if r.Identification == "A-101"]
        self.assertEqual((ref.ReferencedDocument, old.Scope, new.Scope, new.Status), (new, None, "DRAWING", "FINAL"))
        self.assertTrue(any(new in r.RelatedDocuments and old not in r.RelatedDocuments for r in model.by_type("IfcDocumentInformationRelationship") if r.RelationshipType == "Includes"))
        other = next(x for x in self.docs(model, "DRAWING") if x != new)
        other.Identification, other.Revision = "A-101", "C"
        with self.assertRaises(core.ModelOpsError) as caught:
            run(model, {"tool": "set_revisions", "document": "A-101", "revisions": [A, B, C], "adopt": True})
        self.assertIn("2 drawings", str(caught.exception))

    def test_refused(self):
        model = self.model()
        for document, rows, words in (("S-9", [A], "A-101, S-1"), ("S-1", [A, dict(A)], "given twice"), ("S-1", [dict(A, date="2026-02-30")], "YYYY-MM-DD"),
                                      ("S-1", [{"revision": " "}], "is required"), ("S-1", None, "must be a list"), ("S-1", [dict(A, status="OLD")], "status must be DRAFT"), ("S-1", [dict(A, revision=str(i)) for i in range(51)], "at most 50")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    run(model, {"tool": "set_revisions", "document": document, "revisions": rows})
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            run(house("IFC2X3"), {"tool": "set_revisions", "document": "S-1", "revisions": [A]})
        self.assertIn("IFC2X3", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
