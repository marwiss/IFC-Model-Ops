# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of set_material_style's surface (catalogue 1.48.0, P-487): a material's look in 3D as an IfcSurfaceStyle beside its cut's
drawing, in IFC2X3, IFC4 and IFC 4.3.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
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
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.representation as reps  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

STEPS = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
         {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W"},
         {"tool": "assign", "ids": ["new-1"], "storey": None, "material": "Concrete"}]
LOOK = {"tool": "set_material_style", "material": "Concrete", "surface": {"colour": "#336699", "transparency": 0.25}}
CUT = {"tool": "set_material_style", "material": "Concrete", "curve": {"colour": "#000000", "width": 0.5}, "fill": "#ff0000"}


class SurfaceTest(unittest.TestCase):
    def apply(self, model, *steps):
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in steps])
        return cs

    def styles(self, model):
        out = []
        for mdr in model.by_type("IfcMaterialDefinitionRepresentation"):
            for r in mdr.Representations:
                self.assertEqual(len(r.Items), 1)
                for s in r.Items[0].Styles:
                    out += list(s.Styles) if s.is_a("IfcPresentationStyleAssignment") else [s]
        return sorted(s.is_a() for s in out), {s.is_a(): s for s in out}

    def test_colour(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, *STEPS, LOOK)
                names, by = self.styles(model)
                look = by["IfcSurfaceStyle"].Styles[0]
                self.assertEqual([names, by["IfcSurfaceStyle"].Name, look.is_a(), look.Transparency], [["IfcSurfaceStyle"], "Concrete", "IfcSurfaceStyleRendering" if schema == "IFC2X3" else "IfcSurfaceStyleShading", 0.25])
                shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), model.by_type("IfcWall")[0])  # the element shows it
                shown = shape.geometry.materials[0]
                self.assertEqual([round(c, 2) for c in (shown.diffuse.r(), shown.diffuse.g(), shown.diffuse.b(), shown.transparency)], [0.2, 0.4, 0.6, 0.25])
                self.apply(model, {**LOOK, "surface": {"colour": "#ffffff", "reflectance": "METAL", "roughness": 0.3}})
                look = self.styles(model)[1]["IfcSurfaceStyle"].Styles[0]
                self.assertEqual([look.ReflectanceMethod, look.SpecularHighlight.wrappedValue, len(model.by_type("IfcSurfaceStyle")), len(model.by_type("IfcStyledItem"))], ["METAL", 0.3, 1, 1])
                self.assertEqual(rule_errors(model), [])
                self.apply(model, {"tool": "set_material_style", "material": "Concrete", "remove_surface": True})
                self.assertEqual([len(model.by_type(c)) for c in ("IfcSurfaceStyle", "IfcMaterialDefinitionRepresentation", "IfcStyledRepresentation", "IfcColourRgb")], [0, 0, 0, 0])
                self.assertIn("no surface to take off", self.apply(model, {"tool": "set_material_style", "material": "Concrete", "remove_surface": True}).notes[0])

    def test_beside_the_cut(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = base_model(schema)
                self.apply(model, *STEPS, LOOK, CUT)
                every = ["IfcCurveStyle", "IfcFillAreaStyle", "IfcSurfaceStyle"]
                self.assertEqual(self.styles(model)[0], every)
                self.apply(model, {**LOOK, "surface": {"colour": "#010203"}})
                self.assertEqual(self.styles(model)[0], every)
                self.assertEqual(rule_errors(model), [])
                self.apply(model, {"tool": "set_material_style", "material": "Concrete", "remove_surface": True})
                self.assertEqual(self.styles(model)[0], every[:2])
                self.apply(model, LOOK, {"tool": "set_material_style", "material": "Concrete", "remove": True})
                self.assertEqual(self.styles(model)[0], [])

    def test_own_colour_is_told(self):
        model = base_model("IFC4")
        self.apply(model, *STEPS)
        item = reps.get_representation(model.by_type("IfcWall")[0], "Model", "Body", "MODEL_VIEW").Items[0]
        model.createIfcStyledItem(item, [model.createIfcSurfaceStyle(None, "BOTH", [model.createIfcSurfaceStyleShading(model.createIfcColourRgb(None, 1.0, 0.0, 0.0))])])
        self.assertTrue(any("a colour of their own" in n for n in self.apply(model, LOOK).notes))

    def test_refusals(self):
        model = base_model("IFC2X3")
        self.apply(model, *STEPS)
        for fields, why in (({"surface": {"colour": "red"}}, "#rrggbb"), ({"surface": {"colour": "#000000", "transparency": 2}}, "from 0 to 1"), ({"surface": {"colour": "#000000", "reflectance": "SHINY"}}, "must be one of"),
                            ({"target_view": "PLAN_VIEW"}, "drawings are written"), ({"remove_surface": True}, "leave surface")):
            with self.assertRaisesRegex(core.ModelOpsError, why):
                self.apply(model, {**LOOK, **fields})
        with self.assertRaisesRegex(core.ModelOpsError, "drawings are written"):
            self.apply(model, CUT)


if __name__ == "__main__":
    unittest.main()
