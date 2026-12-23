# SPDX-License-Identifier: AGPL-3.0-or-later
"""set_revisions: the issues of a sheet's or a drawing's document, 1.67.0, catalogue 1.58.0."""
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
                rels = [r for r in model.by_type("IfcDocumentInformationRelationship") if r.RelationshipType == "SupersededBy"]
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

    def test_refused(self):
        model = self.model()
        for document, rows, words in (("S-9", [A], "A-101, S-1"), ("S-1", [A, dict(A)], "given twice"), ("S-1", [dict(A, date="2026-02-30")], "YYYY-MM-DD"),
                                      ("S-1", [{"revision": " "}], "is required"), ("S-1", None, "must be a list"), ("S-1", [dict(A, revision=str(i)) for i in range(51)], "at most 50")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    run(model, {"tool": "set_revisions", "document": document, "revisions": rows})
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            run(house("IFC2X3"), {"tool": "set_revisions", "document": "S-1", "revisions": [A]})
        self.assertIn("IFC2X3", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
