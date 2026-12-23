# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of delete_elements on what is no element (catalogue 1.48.0): groups, actors, cost items and schedules, materials, documents,
classes and classifications, in IFC2X3, IFC4 and IFC 4.3; no relationship is left without what IFC requires it to relate.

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
import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "A"}


class DeleteOthersTest(unittest.TestCase):
    def apply(self, model, *steps):
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in steps])
        return cs

    def house(self, schema):
        model = base_model(schema)
        self.apply(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, WALL, {**WALL, "start": [0, 5], "end": [6, 5], "name": "B"},
                   {"tool": "create_group", "ifc_class": "IfcGroup", "name": "G", "ids": ["new-1", "new-2"]},
                   {"tool": "assign", "ids": ["new-1", "new-2"], "storey": None, "material": "Brick"},
                   {"tool": "set_document", "ids": ["new-1"], "name": "Doc", "identification": "D1", "location": "https://example.org/d.pdf", "description": None},
                   {"tool": "set_classification", "ids": ["new-1"], "system": "System", "code": "1.1", "name": "Wall", "uri": None, "parents": [{"code": "1", "name": "Walls", "uri": None}]})
        own = next(iter(model.by_type("IfcOwnerHistory")), None)
        make = lambda cls, **a: model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), OwnerHistory=own, **a)  # noqa: E731
        walls = model.by_type("IfcWall")
        actor = make("IfcActor", Name="Actor", TheActor=model.create_entity("IfcOrganization", Name="Only the actor's"))
        make("IfcRelAssignsToActor", RelatedObjects=walls, RelatingActor=actor)
        schedule = make("IfcCostSchedule", Name="Schedule", **({"ID": "1", "PredefinedType": "NOTDEFINED"} if schema == "IFC2X3" else {}))
        item, below = make("IfcCostItem", Name="Item"), make("IfcCostItem", Name="Below")
        if schema != "IFC2X3":
            below.CostValues = [model.create_entity("IfcCostValue", AppliedValue=model.create_entity("IfcMonetaryMeasure", 10.0))]
        make("IfcRelNests", RelatingObject=item, RelatedObjects=[below])
        make("IfcRelAssignsToControl", RelatedObjects=[item], RelatingControl=schedule)
        make("IfcRelAssignsToControl", RelatedObjects=walls, RelatingControl=item)
        return model

    def test_each(self):
        gone = {"IfcGroup": ("IfcRelAssignsToGroup",), "IfcActor": ("IfcRelAssignsToActor",), "IfcCostItem": ("IfcRelAssignsToControl", "IfcRelNests"), "IfcCostSchedule": (),
                "IfcMaterial": ("IfcRelAssociatesMaterial",), "IfcDocumentReference": ("IfcRelAssociatesDocument",), "IfcClassificationReference": (),
                "IfcClassification": ("IfcRelAssociatesClassification", "IfcClassificationReference")}
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            text = self.house(schema).to_string()
            for cls, others in gone.items():
                with self.subTest(schema=schema, cls=cls):
                    model = ifcopenshell.file.from_string(text)
                    target = next(e for e in model.by_type(cls) if cls != "IfcCostItem" or e.Name == "Item")
                    if cls == "IfcClassificationReference":
                        target = next(e for e in model.by_type(cls) if e.Name == "Wall")
                    i = target.id()
                    cs = self.apply(model, {"tool": "delete_elements", "ids": [i], "confirm": True})
                    self.assertIn(i, [r["id"] for r in cs.deleted])
                    self.assertEqual([len(model.by_type(c)) for c in others], [0] * len(others))
                    self.assertEqual(len(model.by_type("IfcWall")), 2)
                    if cls == "IfcActor":
                        self.assertFalse([o for o in model.by_type("IfcOrganization") if o.Name == "Only the actor's"])
                    if cls == "IfcCostItem":
                        self.assertEqual([len(model.by_type("IfcCostItem")), len(model.by_type("IfcCostValue"))], [0, 0])
                    if cls == "IfcCostSchedule":
                        self.assertTrue(any("stay without one" in n for n in cs.notes))
                    if cls == "IfcClassificationReference":
                        self.assertEqual([len(model.by_type("IfcClassification")), [r.Name for r in model.by_type(cls)]], [1, [] if schema == "IFC2X3" else ["Walls"]])
                        self.assertFalse([r for r in model.by_type("IfcRelAssociatesClassification") if any(o.is_a("IfcWall") for o in r.RelatedObjects)])
                    if cls == "IfcMaterial":
                        self.assertIn("was taken off 2 IfcWall", cs.notes[0])
                    self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = self.house("IFC4")
        self.apply(model, {"tool": "define_type", "kind": "wall", "name": "T", "layers": [{"material": "Brick", "thickness": 0.1}], "predefined_type": None})
        for cls, why in (("IfcMaterial", "is in an IfcMaterialLayer"), ("IfcCartesianPoint", "this one has all its class requires")):
            with self.assertRaisesRegex(core.ModelOpsError, why):
                self.apply(model, {"tool": "delete_elements", "ids": [model.by_type(cls)[0].id()], "confirm": True})

    def test_a_broken_record(self):
        """A record that lacks what its class requires goes when nothing refers to it, and is refused with what refers to it otherwise."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = self.house(schema)
                loose, held = (model.create_entity("IfcShapeRepresentation") for _ in range(2))
                style = model.create_entity("IfcStyledItem", Styles=[])
                shape = model.create_entity("IfcProductDefinitionShape", Representations=[held])
                kept, ids = {e.id() for e in model}, [loose.id(), style.id()]
                cs = self.apply(model, {"tool": "delete_elements", "ids": ids, "confirm": True})
                self.assertEqual(kept - {e.id() for e in model}, set(ids), "these and nothing else")
                self.assertEqual([r["id"] for r in cs.deleted], ids)
                self.assertTrue(any("broken record" in n for n in cs.notes), cs.notes)
                with self.assertRaisesRegex(core.ModelOpsError, r"is broken \(ContextOfItems is \$\), is referred to by IfcProductDefinitionShape #%d" % shape.id()):
                    self.apply(model, {"tool": "delete_elements", "ids": [held.id()], "confirm": True})


class ZoneMembersTest(unittest.TestCase):
    def test_no_wall_in_a_zone(self):
        """set_entity_attributes holds IfcZone's rule for its members when the relationship is what changes."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, dict(WALL),
                          {**WALL, "start": [0, 5], "end": [6, 5]}, {**WALL, "end": [0, 5]}, {**WALL, "start": [6, 0], "end": [6, 5]}, {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.7}])
                cs.apply([{"tool": "create_group", "ifc_class": "IfcZone", "name": "Z", "ids": [model.by_type("IfcSpace")[0].id()]}])
                rel, wall, space = (model.by_type(c)[0] for c in ("IfcRelAssignsToGroup", "IfcWall", "IfcSpace"))
                step = {"tool": "set_entity_attributes", "id": rel.id(), "attributes": {"RelatedObjects": [{"ref": space.id()}, {"ref": wall.id()}]}}
                with self.assertRaisesRegex(core.ModelOpsError, "IfcZone"):
                    core.ChangeSet(model).apply([step])
                self.assertEqual([o.is_a() for o in rel.RelatedObjects], ["IfcSpace"])
                step["attributes"] = {"RelatedObjects": [{"ref": space.id()}], "Name": "Members"}
                core.ChangeSet(model).apply([step])
                self.assertEqual(rel.Name, "Members")


if __name__ == "__main__":
    unittest.main()
