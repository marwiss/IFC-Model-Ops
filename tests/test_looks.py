# SPDX-License-Identifier: AGPL-3.0-or-later
"""Presentation layers, colours of single faces and the round corners of tubes and angles, 1.61.0, catalogue 1.52.0."""
import importlib.util
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell.guid  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_parts import spans, wall  # noqa: E402
from test_repair import facets  # noqa: E402
from test_shapes import SCHEMAS, edit, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402


def layers(model):
    return {r["name"]: r["elements"] for r in core.ChangeSet(model).layer_facts()}


class LayerTest(unittest.TestCase):
    def test_layers(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, wall((0, 0), (4, 0)), wall((0, 5), (4, 5)))
                a, b = cs.refs["new-1"], cs.refs["new-2"]
                run(model, {"tool": "assign_layer", "ids": [a.GlobalId, b.GlobalId], "name": "WALLS", "description": "All walls", "identifier": "20"})
                self.assertEqual(layers(model), {"WALLS": 2})
                run(model, {"tool": "assign_layer", "ids": [b.GlobalId], "name": "INNER"})
                self.assertEqual(layers(model), {"INNER": 1, "WALLS": 1})
                run(model, {"tool": "edit_layer", "layer": "WALLS", "name": "OUTER", "description": ""})
                kept, = [x for x in model.by_type("IfcPresentationLayerAssignment") if x.Name == "OUTER"]
                self.assertEqual((kept.Description, kept.Identifier), (None, "20"))
                refused(self, model, "give merge true", {"tool": "edit_layer", "layer": "INNER", "name": "OUTER"})
                refused(self, model, "its layers are 'INNER', 'OUTER'", {"tool": "remove_layer", "layer": "NONE"})
                copy = run(model, {"tool": "copy_elements", "ids": [a.GlobalId], "dx": 0, "dy": 10}).refs["new-1"]
                self.assertEqual(layers(model), {"INNER": 1, "OUTER": 2})
                run(model, {"tool": "edit_element", "id": a.GlobalId, "thickness": 0.3})
                self.assertEqual(layers(model), {"INNER": 1, "OUTER": 2})
                run(model, {"tool": "edit_layer", "layer": "INNER", "name": "OUTER", "merge": True})
                self.assertEqual(layers(model), {"OUTER": 3})
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "delete_elements", "ids": [copy.GlobalId], "confirm": True})
                self.assertEqual(layers(model), {"OUTER": 2})
                run(model, {"tool": "assign_layer", "ids": [a.GlobalId]})
                self.assertEqual(layers(model), {"OUTER": 1})
                run(model, {"tool": "remove_layer", "layer": "OUTER"})
                self.assertEqual(model.by_type("IfcPresentationLayerAssignment"), ())
                self.assertEqual(spans(b)[0], spans(a)[0])
                self.assertEqual(rule_errors(model), [])

    def test_styles_go_with_their_layer(self):
        """The styles of a layer that is emptied or merged away leave with it, unless something else uses them (1.62.0)."""
        away = ({"tool": "assign_layer", "name": "New"}, {"tool": "assign_layer", "name": "Held"}, {"tool": "assign_layer", "name": None},
                {"tool": "edit_layer", "layer": "Styled", "name": "Held", "merge": True}, {"tool": "remove_layer", "layer": "Styled"})
        for schema in SCHEMAS:
            for op in away:
                for shared in (False, True):
                    with self.subTest(schema=schema, op=op, shared=shared):
                        model = house(schema)
                        cs = run(model, wall((0, 0), (4, 0)), wall((0, 5), (4, 5)))
                        a, b = cs.refs["new-1"], cs.refs["new-2"]
                        style = model.create_entity("IfcCurveStyle", Name="Red", CurveColour=model.create_entity("IfcColourRgb", Red=0.9, Green=0.1, Blue=0.1))
                        model.create_entity("IfcPresentationLayerWithStyle", Name="Styled", AssignedItems=list(a.Representation.Representations), LayerOn=True, LayerFrozen=False,
                                            LayerBlocked=False, LayerStyles=[style])
                        kept = {"LayerStyles": [style]} if shared else {}
                        model.create_entity("IfcPresentationLayerWithStyle" if shared else "IfcPresentationLayerAssignment", Name="Held", AssignedItems=list(b.Representation.Representations),
                                            **(dict(kept, LayerOn=True, LayerFrozen=False, LayerBlocked=False) if shared else {}))
                        run(model, dict(op, ids=[a.GlobalId]) if op["tool"] == "assign_layer" else op)
                        self.assertNotIn("Styled", layers(model))
                        self.assertEqual([x.Name for x in model.by_type("IfcCurveStyle")], ["Red"] if shared else [])
                        self.assertEqual(len([c for c in model.by_type("IfcColourRgb") if round(c.Red, 3) == 0.9 and round(c.Green, 3) == 0.1]), int(shared))

    def test_a_large_layer(self):
        """The time to put elements on a layer follows the elements, not the elements times what the layer holds (1.62.0)."""
        model = house("IFC4")
        cs = run(model, wall((0, 0), (4, 0)))
        rep = cs.refs["new-1"].Representation.Representations[0]
        more = [model.create_entity("IfcShapeRepresentation", rep.ContextOfItems, "Body", "SweptSolid", rep.Items) for _ in range(8000)]
        layer = model.create_entity("IfcPresentationLayerAssignment", Name="Large", AssignedItems=more)
        ids = []
        for i in range(400):
            shape = model.create_entity("IfcShapeRepresentation", rep.ContextOfItems, "Body", "SweptSolid", [model.create_entity("IfcExtrudedAreaSolid", *list(rep.Items[0])[:4])])
            e = model.create_entity("IfcBuildingElementProxy", GlobalId=ifcopenshell.guid.new(), Representation=model.create_entity("IfcProductDefinitionShape", None, None, [shape]))
            ids.append(e.GlobalId)
        change, start = core.ChangeSet(model), time.perf_counter()
        change.apply([{"tool": "assign_layer", "ids": ids, "name": "Large"}])
        took = time.perf_counter() - start
        self.assertEqual(len(layer.AssignedItems), 8400)
        if not os.environ.get("FOLLOW_KNOWN"):  # with it every change set is made several times over (tests/both_ways.py)
            self.assertLess(took, 1.0, "2.5 s before")

    def test_an_item_on_a_layer_and_the_last_one_deleted(self):
        model = house("IFC4")
        a = run(model, wall((0, 0), (4, 0))).refs["new-1"]
        item = next(r for r in a.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
        model.create_entity("IfcPresentationLayerAssignment", Name="Other", AssignedItems=[item])
        self.assertEqual(layers(model), {"Other": 1})
        run(model, {"tool": "assign_layer", "ids": [a.GlobalId], "name": "Mine"})
        self.assertEqual(layers(model), {"Mine": 1})
        run(model, {"tool": "delete_elements", "ids": [a.GlobalId], "confirm": True})
        self.assertEqual(layers(model), {})
        self.assertEqual(rule_errors(model), [])


class FaceStyleTest(unittest.TestCase):
    def faced(self, schema, kind):
        """A wall drawn as another program does, as a brep or a face set of triangles."""
        model = house(schema)
        w = run(model, wall((0, 0), (4, 0))).refs["new-1"]
        facets(model, w, kind)
        return model, w

    def test_colours(self):
        for schema, kind in (("IFC4", "set"), ("IFC4X3_ADD2", "set"), ("IFC4", "brep"), ("IFC2X3", "brep")):
            with self.subTest(schema, kind=kind):
                model, w = self.faced(schema, kind)
                n = core.ChangeSet(model).face_facts(w.GlobalId)["faces"]
                self.assertGreaterEqual(n, 12)
                step = {"tool": "set_face_style", "id": w.GlobalId}
                cs = run(model, dict(step, faces=[1, 2], colour="#ff0000"), dict(step, faces=[3], colour="#0000FF"))
                self.assertEqual(any("other faces are grey" in x for x in cs.notes), kind == "set")
                want = [{"colour": "#ff0000", "transparency": 0.0, "faces": [1, 2]}, {"colour": "#0000ff", "transparency": 0.0, "faces": [3]}]
                self.assertEqual(core.ChangeSet(model).face_facts(w.GlobalId)["styles"], want)
                if kind == "set":
                    m, = model.by_type("IfcIndexedColourMap")
                    self.assertEqual((len(m.ColourIndex), len(m.Colours.ColourList)), (n, 3))
                self.assertEqual(rule_errors(model), [])
                # A copy has them too, and deleting it leaves nothing of them behind.
                copy = run(model, {"tool": "copy_elements", "ids": [w.GlobalId], "dx": 0, "dy": 5}).refs["new-1"]
                self.assertEqual(core.ChangeSet(model).face_facts(copy.GlobalId)["styles"], want)
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "delete_elements", "ids": [copy.GlobalId], "confirm": True})
                if schema != "IFC2X3":
                    self.assertEqual(len(model.by_type("IfcIndexedColourMap")), 1 if kind == "set" else 0)
                self.assertEqual(len(model.by_type("IfcStyledItem")), 0 if kind == "set" else 3)
                self.assertEqual(rule_errors(model), [])
                run(model, dict(step, faces=[1], remove=True))
                self.assertEqual(core.ChangeSet(model).face_facts(w.GlobalId)["styles"][0]["faces"], [2])
                run(model, dict(step, colour="#00ff00", transparency=0.5))
                self.assertEqual([(s["transparency"], len(s["faces"])) for s in core.ChangeSet(model).face_facts(w.GlobalId)["styles"]], [(0.5, n)])
                run(model, dict(step, remove=True))
                self.assertEqual(core.ChangeSet(model).face_facts(w.GlobalId)["styles"], [])
                for cls in ("IfcStyledItem", "IfcSurfaceStyle", "IfcColourRgb") + (("IfcIndexedColourMap", "IfcColourRgbList") if schema != "IFC2X3" else ()):
                    self.assertEqual(len(model.by_type(cls)), 0, cls)
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model = house("IFC4")
        w = run(model, wall((0, 0), (4, 0))).refs["new-1"]
        step = {"tool": "set_face_style", "id": w.GlobalId, "faces": [1], "colour": "#ff0000"}
        refused(self, model, "has no faces of its own to colour", step)
        self.assertIn("IfcExtrudedAreaSolid", core.ChangeSet(model).face_facts(w.GlobalId)["note"])
        facets(model, w, "set")
        refused(self, model, "whole numbers from 1 to", dict(step, faces=[1000]))
        refused(self, model, "must be a colour as #rrggbb", dict(step, colour=None))
        refused(self, model, "leave colour and transparency null", dict(step, remove=True))


class RoundCornerTest(unittest.TestCase):
    TUBE = {"profile": "rectangle_hollow", "x": 0.1, "y": 0.1, "wall": 0.01, "fillet": 0.015, "outer_fillet": 0.025, "section": "KKR 100x100x10", "depth": 3}
    ANGLE = {"profile": "l", "x": 0.1, "y": 0.1, "wall": 0.01, "fillet": 0.012, "edge_radius": 0.006, "section": "L 100x100x10", "depth": 3}

    def column(self, shape):
        return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C", "at": [1, 1], "shape": shape}

    def test_areas(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, self.column(self.TUBE), self.column(self.ANGLE))
                tube, angle = cs.refs["new-1"], cs.refs["new-2"]
                # The standard tables' areas: 32.6 cm2 (EN 10219-2) and 19.2 cm2 (EN 10056-1).
                self.assertAlmostEqual(quantity(tube, "CrossSectionArea") * 1e4, 32.57, 2)
                self.assertAlmostEqual(quantity(angle, "CrossSectionArea") * 1e4, 19.15, 2)
                for e in (tube, angle):
                    self.assertAlmostEqual(measure(e)[0] / quantity(e, "GrossVolume"), 1.0, 2)
                self.assertEqual(rule_errors(model), [])
                got = edit(model, tube, shape={"outer_fillet": 0.02})["shape"]
                self.assertEqual((got["outer_fillet"], got["fillet"], got["section"]), (0.02, 0.015, None))
                self.assertEqual(edit(model, angle, shape={"wall": 0.012})["shape"]["edge_radius"], 0.006)
                self.assertNotIn("edge_radius", got)

    def test_types_and_refused(self):
        model = house("IFC4")
        profile = {k: v for k, v in self.TUBE.items() if k != "depth"}
        t = run(model, {"tool": "define_type", "kind": "column", "name": "KKR", "profile": profile}).refs["new-1"]
        p, = model.by_type("IfcRectangleHollowProfileDef")
        self.assertAlmostEqual(p.OuterFilletRadius * core.ChangeSet(model).scale, 0.025)
        run(model, {"tool": "edit_type", "id": t.GlobalId, "profile": dict(profile, outer_fillet=0.022)})
        self.assertAlmostEqual(model.by_type("IfcRectangleHollowProfileDef")[0].OuterFilletRadius * core.ChangeSet(model).scale, 0.022)
        refused(self, model, "outer_fillet 0.05 m does not fit", self.column(dict(self.TUBE, outer_fillet=0.05, fillet=None)))
        refused(self, model, "edge_radius 0.02 m does not fit", self.column(dict(self.ANGLE, edge_radius=0.02)))
        refused(self, model, "leave it null for the profile l", self.column(dict(self.ANGLE, outer_fillet=0.02)))


if __name__ == "__main__":
    unittest.main()
