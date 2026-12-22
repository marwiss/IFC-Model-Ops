# SPDX-License-Identifier: AGPL-3.0-or-later
"""create_element for every concrete IfcElement class of the schema, with a shape, its type's or none (1.58.0, catalogue 1.49.0)."""

import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}


def element(cls, **more):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "predefined_type": None, "object_type": None, "name": cls, "at": [1, 2], "z": 0.5, "rotation": 90, "shape": None, "stair": None,
            "part_of": None, "host": None, **more}


BOX = {"profile": "rectangle", "x": 0.4, "y": 0.6, "radius": None, "outline": None, "depth": 1.2, "along": "z"}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class AnyElementTest(unittest.TestCase):
    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError, msg=op) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))

    def test_every_class(self):
        """Every concrete class is made with a box and without a shape and breaks no rule, or is refused with its reason."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([STOREY])
                decl = core._ifc_declaration(cs.schema_def(), "IfcElement")
                made, no = [], {}
                for cls in core._ifc_concrete(decl):
                    if cls in ("IfcStair", "IfcRamp", "IfcCurtainWall"):
                        continue
                    try:
                        cs.any_element_class(cls)
                    except core.DataspatiumError as exc:
                        no[cls] = str(exc)
                        continue
                    cs.apply([element(cls, shape=BOX), element(cls)])
                    made.append(cls)
                self.assertGreater(len(made), {"IFC2X3": 35, "IFC4": 105, "IFC4X3_ADD2": 130}[schema], sorted(no))
                for cls, why in no.items():
                    self.assertTrue("Case" in cls or "alone" in why or (schema == "IFC2X3" and "needs" in why), (cls, why))
                for cls in made:
                    pair = [e for e in model.by_type(cls, False) if e.Name == cls or cls == "IfcFurnishingElement"]
                    self.assertGreaterEqual(len(pair), 1 if cls == "IfcFurnishingElement" and schema != "IFC2X3" else 2, cls) if cls != "IfcFurnishingElement" else None
                    for e in pair:
                        self.assertEqual(core.ChangeSet(model).container(e).Name, "Plan 1")
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([STOREY])
        for cls, words in (("IfcOpeningElement", "create_opening makes it"), ("IfcProjectionElement", "IfcRelProjectsElement"), ("IfcWallStandardCase", "give IfcWall"), ("IfcBuildingElement", "IfcBuildingElement is abstract in IFC4"),
                           ("IfcSpace", "must be a concrete IfcElement class"), ("IfcWallType", "must be a concrete IfcElement class"), ("IfcBolier", "near: IfcBoiler"), ("IfcTrackElement", "is not an entity of IFC4")):
            self.refused(cs, element(cls), words)
        self.refused(cs, element("IfcColumn", shape={**BOX, "depth": None}), "shape.depth is required")
        self.refused(cs, element("IfcStair"), "an IfcStair needs stair")
        old = core.ChangeSet(base_model("IFC2X3"))
        old.apply([STOREY])
        self.refused(old, element("IfcReinforcingBar"), "needs NominalDiameter, CrossSectionArea in IFC2X3")

    def test_type_and_place(self):
        """A shapeless element takes its type's maps; without a type it has a place alone, and is a whole for parts."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([STOREY, element("IfcValve", predefined_type="CHECK", shape=BOX), {"tool": "define_type_from_element", "id": "new-1", "name": "Valve"}, element("ifcvalve", type="new-2", at=[4, 4]),
                  element("IfcElementAssembly", at=None, z=None, rotation=None), element("IfcPump", storey=None, part_of="new-4", shape=BOX), element("IfcWall", shape=BOX)])
        second, whole, pump = cs.refs["new-3"], cs.refs["new-4"], cs.refs["new-5"]
        self.assertEqual((second.is_a(), second.PredefinedType, second.Representation.Representations[0].RepresentationType), ("IfcValve", None, "MappedRepresentation"))
        self.assertEqual((whole.Representation, tuple(whole.ObjectPlacement.RelativePlacement.Location.Coordinates)), (None, (0, 0, 0)))
        self.assertEqual(pump.Decomposes[0].RelatingObject, whole)
        self.assertTrue(any("create_wall makes an IfcWall" in n for n in cs.notes))
        self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
