# SPDX-License-Identifier: AGPL-3.0-or-later
"""A drawing's signs (annotations of create_drawing and update_drawing) and its labels when their element goes, 1.78.0, catalogue 1.68.0."""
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
from test_core import rule_errors  # noqa: E402
from test_drawing_axes import PLAN, facts  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402

BREAK = {"type": "BREAKLINE", "points": [[0, 1, 1.2], [3, 1, 1.2], [6, 1, 1.2]], "closed": False}
CLOUD = {"type": "REVISION_CLOUD", "points": [[1, 1, 1.2], [3, 1, 1.2], [3, 2, 1.2], [1, 2, 1.2]], "closed": True, "text": "A", "position": [3.2, 2.2, 1.2], "extent": [0.3, 0.2]}
LEVEL = {"type": "PLAN_LEVEL", "points": [[4, 3, 1.2]], "closed": False, "text": "+0,00", "position": [4.4, 3.2, 1.2], "extent": [0.6, 0.2]}


def signs(model, e):
    """The signs as annotations takes them."""
    return [{k: v for k, v in a.items() if k not in ("id", "object_type", "name")} for a in facts(model, e).get("annotations", [])]


def drawn(schema, **more):
    model = house(schema)
    return model, run(model, dict(PLAN, **dict({"annotations": [BREAK, CLOUD, LEVEL]}, **more))).refs["new-1"]


class SignsTest(unittest.TestCase):
    def test_there_and_back(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, e = drawn(schema)
                self.assertEqual(signs(model, e), [BREAK, CLOUD, LEVEL])
                self.assertEqual(facts(model, e)["labels"], [], "a sign with a text is no label")
                made = {a.ObjectType: a for a in model.by_type("IfcAnnotation") if a != e}
                self.assertEqual(sorted(made), ["BREAKLINE", "PLAN_LEVEL", "REVISION_CLOUD"])
                context = core.ChangeSet(model).drawing_parts(e)["context"]
                for a in made.values():
                    self.assertTrue(all(r.ContextOfItems == context for r in a.Representation.Representations))
                    self.assertFalse(a.IsDefinedBy, "no property set")
                self.assertEqual(rule_errors(model), [])

    def test_changed(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                label = {"text": "Room", "position": [2, 2, 1.2], "extent": [1, 0.2]}
                model, e = drawn(schema, labels=[label])
                was = {a.ObjectType: a.GlobalId for a in model.by_type("IfcAnnotation")}
                # A new scale and a turned camera leave them where they stand.
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "target_scale": 20, "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [0, 1, 0]}})
                self.assertEqual(signs(model, e), [BREAK, CLOUD, LEVEL])
                other = dict(CLOUD, text="B")
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "annotations": [other, dict(BREAK, points=[[0, 0, 1.2], [1, 0, 1.2]])]})
                self.assertEqual({a.ObjectType: a.GlobalId for a in model.by_type("IfcAnnotation")}, {k: v for k, v in was.items() if k != "PLAN_LEVEL"})
                self.assertEqual(signs(model, e)[0], other)
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "labels": []})
                self.assertEqual(len(signs(model, e)), 2, "labels leaves the signs")
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "annotations": []})
                self.assertEqual(signs(model, e), [])
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "remove_drawing", "id": e.GlobalId, "confirm": True})
                self.assertEqual(len(model.by_type("IfcAnnotation")), 0)

    def test_refused(self):
        for bad, said in ((dict(BREAK, type="TREE"), "type must be"), (dict(BREAK, points=[]), "1 to 500 points"), (dict(BREAK, extent=[1, 1]), "the text's"),
                          (dict(CLOUD, position=None), "needs its position"), (dict(BREAK, closed=True, points=BREAK["points"][:2]), "at least 3"),
                          (dict(CLOUD, points=CLOUD["points"] + CLOUD["points"][:1]), "without its first point")):
            with self.subTest(said):
                with self.assertRaises(core.ModelOpsError) as caught:
                    drawn("IFC4", annotations=[bad])
                self.assertIn(said, str(caught.exception))

    def test_symbols_of_elements(self):
        cross = [[[2, 1, 1.2], [2.2, 1.2, 1.2]], [[2, 1.2, 1.2], [2.2, 1, 1.2]], [[2, 1, 1.2], [2.2, 1, 1.2], [2.2, 1.2, 1.2], [2, 1, 1.2]]]
        wall = lambda y, name: {"tool": "create_wall", "storey": "Plan 1", "start": [0, y], "end": [4, y], "thickness": 0.2, "height": 3, "name": name}  # noqa: E731
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                given = [{"type": "SYMBOL", "lines": cross, "element": "new-1"}, {"type": "SYMBOL", "points": [[5, 1, 1.2], [5, 2, 1.2]], "element": "new-2"}, dict(BREAK, element="new-2"), {"type": "SYMBOL", "lines": cross[:2]}]
                cs = run(model, wall(0, "A"), wall(3, "B"), dict(PLAN, annotations=given))
                a, b, e = (cs.refs["new-%d" % (i + 1)] for i in range(3))
                self.assertEqual(signs(model, e), [{"type": "SYMBOL", "lines": cross, "element": a.GlobalId}, {"type": "SYMBOL", "points": [[5, 1, 1.2], [5, 2, 1.2]], "closed": False, "element": b.GlobalId},
                                                   dict(BREAK, element=b.GlobalId), {"type": "SYMBOL", "lines": cross[:2]}])
                sets = [i for x in model.by_type("IfcAnnotation") if x.ObjectType == "SYMBOL" for r in x.Representation.Representations for i in r.Items]
                self.assertEqual([(i.is_a(), len(i.Elements)) for i in sets], [("IfcGeometricCurveSet", 3), ("IfcGeometricCurveSet", 1), ("IfcGeometricCurveSet", 2)])
                was = {x["element"]: x["id"] for x in facts(model, e)["annotations"] if x["type"] == "SYMBOL" and "element" in x}
                # Another order: each keeps the annotation of its element; the camera and the storey's coordinates leave every line where it is.
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "annotations": [{"type": "SYMBOL", "lines": cross[:1], "element": b.GlobalId}, {"type": "SYMBOL", "lines": cross, "element": a.GlobalId}]})
                self.assertEqual({x["element"]: x["id"] for x in facts(model, e)["annotations"]}, was)
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [0, 1, 0]}})
                self.assertIn({"type": "SYMBOL", "lines": cross, "element": a.GlobalId}, signs(model, e))
                self.assertEqual(rule_errors(model), [])
                # One that another program draws by a name is not the core's to take away.
                bonsai = next(x for x in model.by_type("IfcAnnotation") if x.GlobalId == was[b.GlobalId])
                run(model, {"tool": "set_properties", "ids": [bonsai.GlobalId], "pset": "EPset_Annotation", "properties": {"Symbol": "door"}})
                run(model, {"tool": "delete_elements", "ids": [a.id()], "confirm": True})
                self.assertEqual([x.GlobalId for x in model.by_type("IfcAnnotation") if x.ObjectType == "SYMBOL"], [bonsai.GlobalId])
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "annotations": []})
                self.assertEqual([x.GlobalId for x in model.by_type("IfcAnnotation") if x.ObjectType == "SYMBOL"], [bonsai.GlobalId])
                self.assertEqual(rule_errors(model), [])
        for bad, said in (({"type": "SYMBOL", "points": [[1, 1, 1.2]]}, "at least 2 points"), ({"type": "SYMBOL"}, "needs points, or lines"), ({"type": "SYMBOL", "points": cross[0], "lines": cross}, "not both"),
                          ({"type": "SYMBOL", "lines": cross, "closed": True}, "closed is for points"), ({"type": "SYMBOL", "lines": [cross[0]] * 21}, "1 to 20 lines"),
                          ({"type": "SYMBOL", "lines": [[[k % 2, k, 1.2] for k in range(251)]] * 2}, "500 points together")):
            with self.subTest(said):
                with self.assertRaises(core.ModelOpsError) as caught:
                    drawn("IFC4", annotations=[bad])
                self.assertIn(said, str(caught.exception))

    def test_label_goes_with_its_element(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                wall = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3, "name": "W"}
                door = {"tool": "create_opening", "wall_id": "new-1", "fill": "door", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "type": None}
                at = {"position": [2, 2, 1.2], "extent": [1, 0.2]}
                cs = run(model, wall, door, dict(PLAN, labels=[dict(at, element="new-1", text="W"), dict(at, element="new-2", text="D"), dict(at, text="Free")]))
                cs = run(model, {"tool": "delete_elements", "ids": [cs.refs["new-1"].id()], "confirm": True})
                self.assertEqual(sorted(a.Name for a in model.by_type("IfcAnnotation")), ["Free", "Plan"])
                self.assertEqual(sorted(d["name"] for d in cs.deleted if d["ifc_class"] == "IfcAnnotation"), ["D", "W"])
                self.assertEqual(len(model.by_type("IfcRelAssignsToProduct")), 0)
                self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
