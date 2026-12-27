# SPDX-License-Identifier: AGPL-3.0-or-later
"""A file with a relationship whose property set is missing (IfcRelDefinesByProperties without RelatingPropertyDefinition): the change
set works on the elements it is on, their base quantities too, and leaves the relationship as it was (1.67.0)."""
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
import ifcopenshell  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_geometry import SCHEMAS, made, wall  # noqa: E402


class VoidDefinitionsTest(unittest.TestCase):
    def house(self, schema):
        """Two walls without quantities that share a relationship to a property set the file lacks, as it is read from its text."""
        model, _ = made([wall([0, 0], [6, 0], name="A"), wall([0, 4], [6, 4], name="B")], schema)
        for rel in list(model.by_type("IfcRelDefinesByProperties")):
            model.remove(rel)
        for q in list(model.by_type("IfcElementQuantity")):
            model.remove(q)
        walls = model.by_type("IfcWall")
        gone = model.create_entity("IfcPropertySet", GlobalId="0Missing00000000000001", OwnerHistory=walls[0].OwnerHistory, Name="Gone")
        rel = model.create_entity("IfcRelDefinesByProperties", GlobalId="0Missing00000000000002", OwnerHistory=walls[0].OwnerHistory, RelatedObjects=walls, RelatingPropertyDefinition=gone)
        text = "\n".join(l for l in model.to_string().split("\n") if not l.startswith("#%d=" % gone.id()))
        model = ifcopenshell.file.from_string(text)
        self.assertIsNone(model.by_id(rel.id()).RelatingPropertyDefinition)
        return model, rel.id()

    def named(self, model, name):
        return next(w for w in model.by_type("IfcWall") if w.Name == name)

    def sets(self, model, name, rel):
        """An element's sets, read past the relationship that defines nothing."""
        e = self.named(model, name)
        return {r.RelatingPropertyDefinition.Name: el.get_property_definition(r.RelatingPropertyDefinition) for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.id() != rel}

    def test_the_change_and_the_quantities_are_made(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, rel = self.house(schema)
                a = self.named(model, "A").id()
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "set_attributes", "items": [{"id": a, "name": "A2"}]},
                          {"tool": "set_properties", "ids": [a], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI60"}}])
                self.assertFalse([n for n in cs.notes if "could not be made" in n], cs.notes)
                sets = self.sets(model, "A2", rel)
                self.assertEqual(sets["Pset_WallCommon"]["FireRating"], "EI60")
                # What is said of a wall leaves its form alone, and so no quantities are written (1.171.0); another form of it has them written.
                self.assertFalse([n for n in sets if n.startswith("Qto_")], sorted(sets))
                self.assertEqual(model.by_type("IfcElementQuantity"), ())
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "edit_element", "id": a, "height": 2.4}])
                self.assertFalse([n for n in cs.notes if "could not be made" in n], cs.notes)
                sets = self.sets(model, "A2", rel)
                self.assertAlmostEqual(sets["Qto_WallBaseQuantities"]["Length"], 6)
                self.assertAlmostEqual(sets["Qto_WallBaseQuantities"]["Height"], 2.4)
                self.assertEqual(sets["Pset_WallCommon"]["FireRating"], "EI60")
                self.assertEqual({x.Name for x in model.by_id(rel).RelatedObjects}, {"A2", "B"})
                self.assertIsNone(model.by_id(rel).RelatingPropertyDefinition)

    def test_deleted_objects_leave_it_and_a_refused_step_gives_all_back(self):
        model, rel = self.house("IFC4")
        core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [self.named(model, "A").id()], "confirm": True}])
        self.assertEqual([x.Name for x in model.by_id(rel).RelatedObjects], ["B"])
        with self.assertRaises(core.ModelOpsError):
            core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [999999], "confirm": True}])
        self.assertEqual([x.Name for x in model.by_id(rel).RelatedObjects], ["B"])
        core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [self.named(model, "B").id()], "confirm": True}])
        self.assertEqual(model.by_type("IfcRelDefinesByProperties"), ())


if __name__ == "__main__":
    unittest.main()
