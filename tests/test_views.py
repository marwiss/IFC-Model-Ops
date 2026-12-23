# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copies after the Reference View 1.2 and the Design Transfer View (P-1513 and P-1514, 1.84.0)."""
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
from test_shapes import house, quantity, run  # noqa: E402

LAYERS = [{"material": "Brick", "thickness": 0.1}, {"material": "Wool", "thickness": 0.2}]


def building(prefix=None):
    """A storey with a typed wall and a window, a wall joined to it, a slab with an arc and a hole, a roof and a room."""
    model = house("IFC4")
    next(u for u in model.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT").Prefix = prefix
    got = run(model, {"tool": "define_type", "kind": "wall", "name": "Outer", "layers": LAYERS},
              {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": None, "height": 2.7, "name": "W", "type": "new-1"},
              {"tool": "create_opening", "wall_id": "new-2", "offset": 2.5, "width": 1, "height": 1, "sill": 1, "fill": "window"},
              {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 5], "thickness": None, "height": 2.7, "name": "E", "type": "new-1"},
              {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0, 8, 2.5], [6, 5], [0, 5]], "thickness": 0.2, "name": "S"},
              {"tool": "create_slab_opening", "slab_id": "new-5", "at": [1, 1], "width": 1, "length": 2},
              {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [6, 0], [6, 5], [0, 5]], "pitch": 30, "overhang": 0.4, "thickness": 0.2, "ridge": "x", "base": 2.7, "name": "R"},
              {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "thickness": 0.2, "height": 2.5, "name": "Plain"})
    return model, got.refs


def volume(e):
    """The volume the kernel gives an element's body, without openings taken away by anyone but the body itself."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("disable-opening-subtractions", True)
    held = ifcopenshell.geom.create_shape(settings, e)
    v, f = held.geometry.verts, held.geometry.faces
    p = [v[i:i + 3] for i in range(0, len(v), 3)]
    return abs(sum(core._cs_dot(p[f[i]], core._cs_cross(p[f[i + 1]], p[f[i + 2]])) for i in range(0, len(f), 3))) / 6.0


def body(e):
    return next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")


class ReferenceViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.refs = building()
        cls.said = cls.model.to_string()
        cls.copy, cls.report = core.to_view(cls.model)

    def of(self, ref):
        return self.copy.by_guid(self.refs[ref].GlobalId)

    def test_only_classes_of_the_view(self):
        self.assertEqual({e.is_a() for e in self.copy} - core.RV_CLASSES, set())
        self.assertEqual(self.report["left"], [])
        self.assertEqual(self.report["header"], "ReferenceView_V1.2")
        self.assertIn("ViewDefinition [ReferenceView_V1.2]", self.copy.header.file_description.description)
        self.assertTrue(self.report["unchecked"])
        self.assertIn("IfcRelConnectsPathElements", [r["kind"] for r in self.report["removed"]])
        self.assertEqual(rule_errors(self.copy), [])

    def test_the_model_is_not_changed(self):
        self.assertEqual(self.model.to_string(), self.said)
        for e in self.model.by_type("IfcElement"):
            self.assertEqual(self.copy.by_guid(e.GlobalId).is_a(), e.is_a())

    def test_the_hole_is_in_the_body(self):
        wall, plain, slab = self.of("new-2"), self.of("new-8"), self.of("new-5")
        self.assertEqual(body(wall).RepresentationType, "Tessellation")
        self.assertAlmostEqual(volume(wall), quantity(wall, "NetVolume"), 5)
        self.assertAlmostEqual(quantity(wall, "GrossVolume") - quantity(wall, "NetVolume"), 0.3, 6)
        self.assertEqual(body(plain).RepresentationType, "SweptSolid")
        self.assertTrue(body(plain).Items[0].SweptArea.OuterCurve.is_a("IfcIndexedPolyCurve"))
        self.assertAlmostEqual(volume(plain), 4 * 0.2 * 2.5, 6)
        self.assertAlmostEqual(volume(slab), quantity(slab, "NetVolume"), 1)
        for o in self.copy.by_type("IfcOpeningElement"):
            self.assertEqual([r.RepresentationIdentifier for r in o.Representation.Representations], ["Reference"])

    def test_in_millimetres(self):
        model, refs = building("MILLI")
        copy, report = core.to_view(model)
        wall = copy.by_guid(refs["new-2"].GlobalId)
        self.assertEqual((report["left"], rule_errors(copy)), ([], []))
        self.assertAlmostEqual(volume(wall), quantity(wall, "NetVolume"), 5)
        self.assertAlmostEqual(max(p[0] for p in body(wall).Items[0].Coordinates.CoordList), 6150, 3)

    def test_layers_are_constituents(self):
        wall = self.of("new-2")
        got = [r.RelatingMaterial for r in wall.HasAssociations if r.is_a("IfcRelAssociatesMaterial")][0]
        self.assertEqual([(c.Name, c.Material.Name, round(c.Fraction, 6)) for c in sorted(got.MaterialConstituents, key=lambda c: c.Fraction)], [("Brick", "Brick", 0.333333), ("Wool", "Wool", 0.666667)])


class TransferViewTest(unittest.TestCase):
    def test_no_name_is_made_up(self):
        model, refs = building()
        copy, report = core.to_view(model, "DesignTransferView")
        self.assertEqual(report["header"], "notYetAssigned")
        self.assertIn("draft", report["why"])
        self.assertIn("ViewDefinition [notYetAssigned]", copy.header.file_description.description)
        self.assertEqual(len(copy.by_type("IfcMaterialLayerSetUsage")), len(model.by_type("IfcMaterialLayerSetUsage")))
        wall = copy.by_guid(refs["new-2"].GlobalId)
        self.assertAlmostEqual(quantity(wall, "GrossVolume") - quantity(wall, "NetVolume"), 0.3, 6)
        self.assertAlmostEqual(volume(wall), quantity(wall, "GrossVolume"), 5)

    def test_refused(self):
        for schema in ("IFC2X3", "IFC4X3"):
            with self.assertRaises(core.ModelOpsError):
                core.to_view(house(schema))
        with self.assertRaises(core.ModelOpsError):
            core.to_view(house("IFC4"), "CoordinationView")


if __name__ == "__main__":
    unittest.main()
