# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of reference_elements (1.74.0, catalogue 1.64.0): an element belongs to further storeys and other spatial elements beside the
one that contains it (IfcRelReferencedInSpatialStructure), and what the other steps make of that."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import ifc_model_ops as core  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


@unittest.skipUnless(importlib.util.find_spec("ifcopenshell") is not None, "needs IfcOpenShell")
class ReferencesTest(unittest.TestCase):
    def house(self, schema):
        """Three storeys, two columns C and D and a wall W on Plan 1, and a room in it: a change set to go on with, and their ids."""
        import test_core
        cs = core.ChangeSet(test_core.base_model(schema))
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan %d" % (n + 1), "elevation": 3 * n} for n in range(3)], "grid": None},
                  {"tool": "create_element", "ifc_class": "IfcColumn", "storey": "Plan 1", "at": [1, 1], "shape": {"profile": "circle", "radius": 0.15, "depth": 6}, "name": "C"},
                  {"tool": "create_element", "ifc_class": "IfcColumn", "storey": "Plan 1", "at": [4, 1], "shape": {"profile": "circle", "radius": 0.15, "depth": 6}, "name": "D"},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 5], "end": [5, 5], "thickness": 0.2, "height": 2.6, "name": "W"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 1", "name": "R", "outline": [[0, 0], [5, 0], [5, 4], [0, 4]], "height": 5}])
        return cs, {name: next(e.id() for e in cs.m.by_type("IfcProduct") if e.Name == name) for name in ("C", "D", "W", "R")}

    @staticmethod
    def further(cs, i):
        return [s.Name for s in cs.further_of(cs.m.by_id(i))]

    @staticmethod
    def home(cs, i):
        import ifcopenshell.util.element as el
        return el.get_container(cs.m.by_id(i)).Name

    def refused(self, cs, step, words):
        with self.assertRaises(core.ModelOpsError) as got:
            cs.apply([dict({"tool": "reference_elements"}, **step)])
        self.assertIn(words, str(got.exception))

    def valid(self, cs):
        """No relationship is empty or relates something twice, and none refers an element to where it is contained."""
        import ifcopenshell.util.element as el
        rels = cs.m.by_type("IfcRelReferencedInSpatialStructure")
        self.assertEqual(len({r.RelatingStructure.id() for r in rels}), len(rels))
        for r in rels:
            self.assertTrue(r.RelatedElements)
            self.assertEqual(len({e.id() for e in r.RelatedElements}), len(r.RelatedElements))
            self.assertNotIn(r.RelatingStructure, [el.get_container(e) for e in r.RelatedElements])

    def test_add_and_take_out(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                cs, ids = self.house(schema)
                places = {k: core._cs_placement(cs.m.by_id(i).ObjectPlacement) for k, i in ids.items()}
                cs.apply([{"tool": "reference_elements", "ids": [ids["C"], ids["D"], ids["R"]], "structures": ["Plan 2", "Plan 3"]}])
                self.assertEqual([self.further(cs, ids[k]) for k in "CDRW"], [["Plan 2", "Plan 3"]] * 3 + [[]])
                self.assertEqual(self.home(cs, ids["C"]), "Plan 1")
                self.assertTrue({ids["C"], ids["D"], ids["R"]} <= set(cs.changed) | {r["id"] for r in cs.created})
                self.valid(cs)
                got = cs.references_of(ids["C"])
                self.assertEqual((got["container"]["name"], [s["name"] for s in got["structures"]], got["offered"]), ("Plan 1", ["Plan 2", "Plan 3"], []))
                got = cs.references_of(ids["R"])
                self.assertEqual((got["container"]["name"], [s["name"] for s in got["structures"]]), ("Plan 1", ["Plan 2", "Plan 3"]))
                got = cs.references_of(ids["W"])
                self.assertEqual((got["structures"], [s["name"] for s in got["offered"]]), ([], ["Plan 2", "Plan 3"]))
                self.assertIsNone(cs.references_of(cs.m.by_type("IfcBuildingStorey")[0].id()))
                cs.apply([{"tool": "reference_elements", "ids": [ids["C"]], "structures": ["Plan 3"], "remove": True}])
                self.assertEqual([self.further(cs, ids[k]) for k in "CD"], [["Plan 2"], ["Plan 2", "Plan 3"]])
                cs.apply([{"tool": "reference_elements", "ids": [ids["C"], ids["D"], ids["R"]], "structures": None, "remove": True}])
                self.assertEqual(list(cs.m.by_type("IfcRelReferencedInSpatialStructure")), [])
                self.assertEqual({k: core._cs_placement(cs.m.by_id(i).ObjectPlacement) for k, i in ids.items()}, places)

    def test_what_is_there_already_is_passed_over(self):
        cs, ids = self.house("IFC4")
        cs.apply([{"tool": "reference_elements", "ids": [ids["C"]], "structures": ["Plan 2"]},
                  {"tool": "reference_elements", "ids": [ids["C"], ids["D"]], "structures": ["Plan 2"]}])
        self.assertEqual([self.further(cs, ids[k]) for k in "CD"], [["Plan 2"], ["Plan 2"]])
        self.assertTrue(any("referenced in" in n and n.endswith("already") for n in cs.notes))

    def test_refused(self):
        cs, ids = self.house("IFC4")
        c, plan2 = {"ids": [ids["C"]]}, ["Plan 2"]
        self.refused(cs, dict(c, structures=["Plan 1"]), "stands in")
        self.refused(cs, dict(c, structures=[cs.m.by_type("IfcBuilding")[0].GlobalId]), "stands in")
        self.refused(cs, dict(c, structures=["project"]), "the project holds no elements")
        self.refused(cs, dict(c, structures=["Plan 9"]), "Plan 9")
        self.refused(cs, dict(c, structures=[]), "structures must be a list")
        self.refused(cs, dict(c, structures=None), "structures must name")
        self.refused(cs, dict(c, structures=plan2, remove=True), "nothing changed")
        self.refused(cs, dict(c, structures=[None]), "each of structures")
        self.refused(cs, {"ids": [cs.m.by_type("IfcBuilding")[0].id()], "structures": plan2}, "is not referenced in storeys")
        cs.apply([{"tool": "create_opening", "wall_id": ids["W"], "offset": 1, "sill": 0, "width": 0.9, "height": 2.1, "fill": "door", "name": "Q"}])
        self.refused(cs, {"ids": [cs.m.by_type("IfcOpeningElement")[0].id()], "structures": plan2}, "is not referenced in storeys")
        self.assertEqual(list(cs.m.by_type("IfcRelReferencedInSpatialStructure")), [])
        cs.apply([{"tool": "reference_elements", "ids": [cs.m.by_type("IfcDoor")[0].id()], "structures": plan2}])
        self.valid(cs)

    def test_the_steps_that_follow(self):
        """A copy in its own storey is referenced where the original is, one in another storey is not; an element put in a storey it was
        referenced in leaves the reference; a storey merged into another, a class changed and an element or a storey deleted leave no
        reference twice, empty or lost."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                cs, ids = self.house(schema)
                cs.apply([{"tool": "reference_elements", "ids": [ids["C"], ids["D"]], "structures": ["Plan 2", "Plan 3"]},
                          {"tool": "copy_elements", "ids": [ids["C"]], "dx": 0, "dy": 9, "dz": 0},
                          {"tool": "copy_elements", "ids": [ids["C"]], "dx": 0, "dy": 0, "dz": 0, "storeys": ["Plan 2"]}])
                near, up = [e.id() for e in sorted(cs.m.by_type("IfcColumn"), key=lambda e: e.id()) if e.id() not in ids.values()]
                self.assertEqual((self.further(cs, near), self.further(cs, up), self.home(cs, up)), (["Plan 2", "Plan 3"], [], "Plan 2"))
                self.valid(cs)
                cs.apply([{"tool": "assign", "ids": [ids["D"]], "storey": "Plan 2", "material": None}])
                self.assertEqual((self.home(cs, ids["D"]), self.further(cs, ids["D"])), ("Plan 2", ["Plan 3"]))
                self.valid(cs)
                guid = cs.m.by_id(ids["C"]).GlobalId
                cs.apply([{"tool": "change_class", "ids": [ids["C"]], "ifc_class": "IfcMember", "predefined_type": None}])
                self.assertEqual(self.further(cs, cs.m.by_guid(guid).id()), ["Plan 2", "Plan 3"])
                self.valid(cs)
                cs.apply([{"tool": "merge_storeys", "ids": [cs.storey("Plan 3").id()], "into": "Plan 2", "confirm": True}])
                self.assertEqual(self.further(cs, cs.m.by_guid(guid).id()), ["Plan 2"])
                self.assertEqual(self.further(cs, ids["D"]), [])
                self.valid(cs)
                cs.apply([{"tool": "delete_elements", "ids": [cs.m.by_guid(guid).id(), near], "confirm": True}])
                self.assertEqual(list(cs.m.by_type("IfcRelReferencedInSpatialStructure")), [])


if __name__ == "__main__":
    unittest.main()
