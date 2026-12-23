# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of change_type's shapes (1.77.0): an element drawn with its type's profile or layers takes the new type's, and a wall or slab the
core cannot draw anew takes a type of its own thickness alone, in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import SCHEMAS, made, measure, wall  # noqa: E402


def layered(kind, name, thickness):
    return {"tool": "define_type", "kind": kind, "name": name, "layers": [{"material": "Brick", "thickness": thickness}]}


def profiled(kind, name, x, y):
    return {"tool": "define_type", "kind": kind, "name": name, "material": "Steel", "profile": {"profile": "rectangle", "x": x, "y": y}}


def heights(e):
    return tuple(f(p[2] for p in measure(e)[1]) for f in (min, max))


class ChangeTypeShapeTest(unittest.TestCase):
    def changed(self, model, e, to):
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "change_type", "ids": [e.GlobalId], "type": to.GlobalId}])
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(el.get_type(e), to)
        return [n for n in cs.notes if "IsExternal" not in n]

    def test_profile(self):
        """A column gets the new type's profile and a footing keeps its top; the old usage goes with the old type."""
        for schema in SCHEMAS[1:]:  # IFC2X3 has no profile sets
            with self.subTest(schema):
                column = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "P", "at": [0, 0], "type": "new-1", "shape": {"profile": "type", "depth": 3}}
                model, cs = made([profiled("column", "C1", 0.2, 0.2), profiled("column", "C2", 0.4, 0.4), column, dict(column, at=[2, 0]),
                                  profiled("footing", "F1", 0.6, 0.3), profiled("footing", "F2", 0.8, 0.5), wall([0, 2], [4, 2]), {"tool": "create_footings", "ids": ["new-7"], "type": "new-5"}], schema)
                r = cs.refs
                self.assertEqual(self.changed(model, r["new-3"], r["new-2"]), [])
                self.assertEqual((round(measure(r["new-3"])[0], 4), round(measure(r["new-4"])[0], 4)), (0.48, 0.12), "the other of the old type stays")
                self.assertEqual(sorted(u.ForProfileSet.Name for u in model.by_type("IfcMaterialProfileSetUsage")), ["C1", "C2", "F1"])
                self.assertEqual(self.changed(model, r["new-8"], r["new-6"]), [])
                self.assertEqual((round(measure(r["new-8"])[0], 4), heights(r["new-8"])), (round(4 * 0.8 * 0.5, 4), (-0.5, 0.0)))

    def test_layers(self):
        """A cladding grows out from its wall and a roof slab from its underside."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([layered("covering", "K1", 0.02), layered("covering", "K2", 0.05), wall([0, 0], [4, 0]),
                                  {"tool": "create_coverings", "ids": ["new-3"], "predefined_type": "CLADDING", "type": "new-1", "side": "right"},
                                  layered("roof", "R1", 0.2), layered("roof", "R2", 0.3),
                                  {"tool": "create_roof", "shape": "shed", "storey": "Plan 1", "outline": [[0, 0], [4, 0], [4, 4], [0, 4]], "pitch": 10, "overhang": 0, "type": "new-5", "base": 3}], schema)
                r = cs.refs
                self.assertEqual(self.changed(model, r["new-4"], r["new-2"]), [])
                ys = [p[1] for p in measure(r["new-4"])[1]]
                self.assertEqual((min(ys), max(ys)), (-0.15, -0.1))
                slab = r["new-7"].IsDecomposedBy[0].RelatedObjects[0]
                was, low = measure(slab)[0], heights(slab)[0]
                self.assertEqual(self.changed(model, slab, r["new-6"]), [])
                self.assertAlmostEqual(measure(slab)[0], was * 1.5, 3)
                self.assertAlmostEqual(heights(slab)[0], low, 4)
                self.assertEqual({u.ForLayerSet.LayerSetName for u in model.by_type("IfcMaterialLayerSetUsage")}, {"K2", "R2"})

    def test_wall_of_another_form(self):
        """A wall with an outline of its own keeps it with a type as thick as its layers, or without layers; a thicker type is refused."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([layered("wall", "A", 0.2), layered("wall", "B", 0.2), layered("wall", "C", 0.3), wall([0, 0], [4, 0], type="new-1", thickness=None)], schema)
                w = cs.refs["new-4"]
                body = next(x for x in w.Representation.Representations if x.RepresentationIdentifier == "Body").Items[0]
                body.SweptArea = model.createIfcArbitraryClosedProfileDef("AREA", None, model.createIfcPolyline(
                    [model.createIfcCartesianPoint(p) for p in ([0.0, -0.1], [4.0, -0.1], [4.0, 1.0], [3.8, 1.0], [3.8, 0.1], [0.0, 0.1], [0.0, -0.1])]))
                volume = measure(w)[0]
                self.assertEqual(self.changed(model, w, cs.refs["new-2"]), [])
                self.assertEqual((measure(w)[0], [u.ForLayerSet.LayerSetName for u in model.by_type("IfcMaterialLayerSetUsage")]), (volume, ["B"]))
                with self.assertRaisesRegex(core.DataspatiumError, "cannot be changed in place"):
                    core.ChangeSet(model).apply([{"tool": "change_type", "ids": [w.GlobalId], "type": cs.refs["new-3"].GlobalId}])


if __name__ == "__main__":
    unittest.main()
