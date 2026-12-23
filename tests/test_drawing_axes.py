# SPDX-License-Identifier: AGPL-3.0-or-later
"""A grid's axes on a drawing: axes of create_drawing and update_drawing, 1.68.0, catalogue 1.59.0."""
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_parts import near  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402

GRID = {"tool": "create_grid", "name": "Main", "container": "Plan 1",
        "u_axes": [{"tag": "A", "start": [0, -1], "end": [0, 5]}, {"tag": "B", "start": [4, -1], "end": [4, 5]}],
        "v_axes": [{"tag": "1", "start": [-1, 0], "end": [7, 0]}]}
A = {"grid": "Main", "tag": "A", "points": [[0, -1, 1.2], [0, 5, 1.2]]}
B = {"grid": "Main", "tag": "B", "points": [[4, -1, 1.2], [4, 5, 1.2]]}
CAMERA = {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [1, 0, 0]}
PLAN = {"tool": "create_drawing", "name": "Plan", "target_view": "PLAN_VIEW", "target_scale": 50, "storey": "Plan 1", "camera": CAMERA,
        "volume": {"width": 8, "height": 6, "near": 0, "far": 1.2}}


def drawn(schema, **more):
    """(model, drawing, grid) with the axes A and B on the drawing."""
    model = house(schema)
    refs = run(model, GRID, dict(PLAN, **dict({"axes": [A, B]}, **more))).refs
    return model, refs["new-2"], refs["new-1"]


def facts(model, e):
    return core.ChangeSet(model).drawing_facts(e)


def annotations(model):
    return {a.Name: a for a in model.by_type("IfcAnnotation") if a.ObjectType == "GRID"}


def to_grid(model):
    return [r for r in model.by_type("IfcRelAssignsToProduct") if r.RelatingProduct.is_a("IfcGrid")]


class DrawingAxesTest(unittest.TestCase):
    def test_written_as_bonsai_stores_them(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, e, grid = drawn(schema)
                got = facts(model, e)
                self.assertEqual(got["axes"], [dict(A, grid=grid.GlobalId), dict(B, grid=grid.GlobalId)])
                self.assertIsNone(got["members"], "an axis is no member")
                self.assertNotIn("annotations", got)
                self.assertEqual([(r.Name, r.RelatingProduct, [o.Name for o in r.RelatedObjects]) for r in to_grid(model)], [("A", grid, ["A"]), ("B", grid, ["B"])])
                parts = core.ChangeSet(model).drawing_parts(e)
                self.assertNotIn(grid, parts["assigns"].RelatedObjects)
                for a in annotations(model).values():
                    self.assertIn(a, parts["assigns"].RelatedObjects)
                    [rep] = a.Representation.Representations
                    self.assertEqual((rep.RepresentationIdentifier, rep.ContextOfItems), ("Annotation", parts["context"]))
                    self.assertEqual(el.get_container(a), el.get_container(e))
                    self.assertFalse(a.IsDefinedBy, "no property set")
                    self.assertEqual(getattr(a, "PredefinedType", "USERDEFINED"), "USERDEFINED")
                self.assertEqual(rule_errors(model), [])

    def test_changed_kept_and_removed(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, e, _ = drawn(schema)
                was = {k: a.GlobalId for k, a in annotations(model).items()}

                def update(**fields):
                    run(model, dict({"tool": "update_drawing", "id": e.GlobalId}, **fields))
                    return facts(model, e).get("axes")
                # another scale and a turned camera: the lines stay where they are, in the drawing's new context
                got = update(target_scale=100, camera=dict(CAMERA, ref_direction=[0, 1, 0]))
                self.assertEqual([x["tag"] for x in got], ["A", "B"])
                for x, want in zip(got, (A, B)):
                    near(self, x["points"], want["points"])
                context = core.ChangeSet(model).drawing_parts(e)["context"]
                self.assertEqual({a.Representation.Representations[0].ContextOfItems for a in annotations(model).values()}, {context})
                self.assertEqual(len(update(labels=[])), 2, "labels leave the axes")
                # replaced: B keeps its GlobalId, A goes, 1 comes with a line of three points
                bent = {"grid": "Main", "tag": "1", "points": [[-1, 0, 1.2], [3, 0, 1.2], [7, 1, 1.2]]}
                got = update(axes=[dict(B, points=[[4, 0, 1.2], [4, 4, 1.2]]), bent])
                near(self, got[0]["points"], [[4, 0, 1.2], [4, 4, 1.2]])
                near(self, got[1]["points"], bent["points"])
                now = annotations(model)
                self.assertEqual((sorted(now), now["B"].GlobalId), (["1", "B"], was["B"]))
                # the grid's axis renamed and removed, and its line on the drawing with it
                run(model, {"tool": "edit_grid", "grid": "Main", "changes": [{"tag": "B", "rename": "C"}]})
                self.assertEqual(([x["tag"] for x in facts(model, e)["axes"]], annotations(model)["C"].GlobalId), (["C", "1"], was["B"]))
                run(model, {"tool": "edit_grid", "grid": "Main", "changes": [{"add": "u", "tag": "D", "start": [6, -1], "end": [6, 5]}, {"remove": "C"}]})
                self.assertEqual([x["tag"] for x in facts(model, e)["axes"]], ["1"])
                self.assertEqual(rule_errors(model), [])
                self.assertIsNone(update(axes=[]))
                self.assertEqual((annotations(model), to_grid(model)), ({}, []))
                self.assertEqual(rule_errors(model), [])

    def test_one_that_is_contained_nowhere(self):
        """As Bonsai leaves its annotations: in the drawing's group and in no spatial structure."""
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, e, grid = drawn(schema, axes=[A])
                [a] = annotations(model).values()
                for r in a.ContainedInStructure:
                    r.RelatedElements = [x for x in r.RelatedElements if x != a]
                self.assertIsNone(el.get_container(a))
                self.assertEqual([x["tag"] for x in facts(model, e)["axes"]], ["A"])
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "axes": [A]})
                self.assertEqual((list(annotations(model).values()), el.get_container(a)), ([a], el.get_container(e)))
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "remove_drawing", "id": e.GlobalId, "confirm": True})
                self.assertEqual((annotations(model), to_grid(model), list(model.by_type("IfcGrid"))), ({}, [], [grid]))
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model = house("IFC4")
        run(model, GRID)
        for axes, words in (([dict(A, grid="Other")], "no grid named"), ([dict(A, tag="X")], "has no axis 'X'; it has 2 U axes"),
                            ([dict(A, points=[[0, 0, 0]])], "2 to 100 points"), ([dict(A, points=[[0, 0, 0], [0, 0, 0]])], "same point twice"),
                            ([dict(A, points=[[0, 0, 0], [0, 1]])], "axes[0].points[1]"), ([A, A], "that is not given already"),
                            ([dict(A, colour="red")], "colour"), ([A] * 501, "at most 500")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as got:
                    core.ChangeSet(model).apply([dict(PLAN, axes=axes)])
                self.assertIn(words, str(got.exception))
        self.assertEqual(annotations(model), {})

    def test_ifc2x3_is_refused(self):
        model = house("IFC2X3")
        run(model, GRID)
        with self.assertRaises(core.ModelOpsError) as got:
            core.ChangeSet(model).apply([dict(PLAN, axes=[A])])
        self.assertIn("upgrade the model", str(got.exception))


if __name__ == "__main__":
    unittest.main()
