# SPDX-License-Identifier: AGPL-3.0-or-later
"""A type that has a name before it has a form (P-2706, 1.140.0): made, given a class and properties, drawn and placed, in every schema."""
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
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import box  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402
from test_type_parts import parts, piece  # noqa: E402


def draft(name="Bench", **more):
    return dict({"tool": "create_type", "name": name}, **more)


class FormlessTypeTest(unittest.TestCase):
    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def test_from_a_name_to_a_placed_thing(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, draft(description="To sit on"))
                t = model.by_type("IfcBuildingElementProxyType")[0]
                self.assertEqual((t.Name, t.Description, t.PredefinedType, t.RepresentationMaps), ("Bench", "To sit on", "NOTDEFINED", None))
                self.assertEqual([r["guid"] for r in cs.created], [t.GlobalId])
                if schema != "IFC2X3":
                    self.assertEqual(t.HasContext[0].RelatingContext, model.by_type("IfcProject")[0])
                self.valid(model)
                refused(self, model, "has no form yet", {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBuildingElementProxy", "name": "B1", "at": [1, 1], "type": t.GlobalId})
                run(model, {"tool": "set_properties", "ids": [t.GlobalId], "pset": "Bench data", "properties": {"Seats": 3}})
                run(model, {"tool": "change_class", "ids": [t.GlobalId], "ifc_class": "IfcFurnitureType"})
                same = model.by_guid(t_id := model.by_type("IfcFurnitureType")[0].GlobalId)
                self.assertEqual((same.Name, el.get_pset(same, "Bench data")["Seats"], len(model.by_type("IfcBuildingElementProxyType"))), ("Bench", 3, 0))
                cls = "IfcFurnishingElement" if schema == "IFC2X3" else "IfcFurniture"
                run(model, piece(cls, "Drawn", [4, 2], 0, 1.8, 0.5, 0.45))
                e = model.by_type(cls)[0]
                was, gid = box(e), e.GlobalId
                facts = core.ChangeSet(model).type_update_facts(gid, t_id)
                self.assertEqual((facts["form"], facts["type"], facts["occurrences"]), ("shape", {"id": t_id, "name": "Bench"}, 0))
                cs = run(model, {"tool": "update_type_from_element", "id": gid, "type": t_id})
                self.assertEqual((len(cs.created), box(model.by_guid(gid)), el.get_type(model.by_guid(gid)).GlobalId), (0, was, t_id))
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "name": "B2", "at": [8, 2], "type": t_id})
                two = next(x for x in model.by_type(cls) if x.Name == "B2")
                self.assertAlmostEqual(box(two)[1][2], 0.45)
                self.valid(model)

    def test_the_class_follows_what_is_drawn(self):
        model = house("IFC4X3")
        run(model, draft(), piece("IfcLamp", "Drawn", [1, 1], 0, .3, .3, .3), {"tool": "update_type_from_element", "id": "new-2", "type": "new-1"})
        self.assertEqual([t.Name for t in model.by_type("IfcLampType")], ["Bench"])
        self.valid(model)
        run(model, draft("Bin", ifc_class="IfcFurniture", object_type="WASTE BIN"), piece("IfcBuildingElementProxy", "Drawn bin", [3, 1], 0, .3, .3, .8),
            {"tool": "update_type_from_element", "id": "new-2", "type": "new-1"})
        e = next(x for x in model.by_type("IfcFurniture") if x.Name == "Drawn bin")
        t = el.get_type(e)
        self.assertEqual((t.Name, t.PredefinedType, t.ElementType, e.PredefinedType, model.by_type("IfcBuildingElementProxy")), ("Bin", "USERDEFINED", "WASTE BIN", None, ()))
        self.valid(model)

    def test_a_whole_gives_its_parts_and_occurrences_without_a_form_get_them(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                run(model, draft("Sign", ifc_class="IfcElementAssemblyType"))
                t = model.by_type("IfcElementAssemblyType")[0]
                # An occurrence without a form, as another program leaves one.
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "Empty", "at": [9, 3], "rotation": 90})
                empty = model.by_type("IfcElementAssembly")[0]
                core.ChangeSet(model).relate_type(empty, t)
                run(model, piece("IfcMember", "Post", [2, 2], 0, .1, .1, 2), piece("IfcPlate", "Board", [2, 2], 1.5, .8, .02, .5),
                    {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "S1"})
                e = next(x for x in model.by_type("IfcElementAssembly") if x.Name == "S1")
                facts = core.ChangeSet(model).type_update_facts(e.GlobalId, t.GlobalId)
                self.assertEqual((facts["form"], facts["follow"], facts["untied"]), ("parts", 1, []))
                cs = run(model, {"tool": "update_type_from_element", "id": e.GlobalId, "type": t.GlobalId})
                self.assertIn("1 other occurrences got it", " ".join(cs.notes))
                self.assertEqual(sorted(p.Name for p in parts(empty)), ["Board", "Post"])
                self.valid(model)
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "S3", "at": [5, 5], "type": t.GlobalId})
                self.assertEqual(len(parts(next(x for x in model.by_type("IfcElementAssembly") if x.Name == "S3"))), 2)
                self.valid(model)

    def test_the_first_drawn_occurrence_gives_the_form(self):
        model = house("IFC4X3")
        run(model, draft(ifc_class="IfcFurniture"), piece("IfcFurniture", "One", [1, 1], 0, 1, .5, .4, type="new-1"), piece("IfcFurniture", "Two", [5, 1], 0, 2, .5, .4, type="new-1"))
        one, two = model.by_type("IfcFurniture")
        cs = run(model, {"tool": "update_type_from_element", "id": one.GlobalId})
        self.assertIn("1 have a form of their own", " ".join(cs.notes))
        t = model.by_type("IfcFurnitureType")[0]
        self.assertTrue(core.ChangeSet.mapped_from(one, t))
        self.assertFalse(core.ChangeSet.mapped_from(two, t))
        self.valid(model)

    def test_a_type_changes_its_class_with_all_its_occurrences(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                run(model, piece("IfcBuildingElementProxy", "One", [1, 1], 0, 1, .5, .4), {"tool": "define_type_from_element", "id": "new-1", "name": "Thing"},
                    {"tool": "copy_elements", "ids": ["new-1"], "dx": 3, "dy": 0, "dz": 0})
                t = model.by_type("IfcBuildingElementProxyType")[0]
                ids = sorted(x.GlobalId for x in model.by_type("IfcBuildingElementProxy"))
                run(model, {"tool": "change_class", "ids": [t.GlobalId], "ifc_class": "IfcFurniture", "object_type": "BENCH"})
                self.assertEqual((sorted(x.GlobalId for x in model.by_type("IfcFurniture")), len(ids)), (ids, 2))
                t = model.by_type("IfcFurnitureType")[0]
                self.assertEqual((t.Name, t.ElementType, len(el.get_types(t))), ("Thing", "BENCH", 2))
                self.valid(model)

    def test_refused(self):
        model = house("IFC4X3")
        run(model, draft(), draft("Pump", ifc_class="IfcPumpType"), piece("IfcFurniture", "One", [1, 1], 0, 1, .5, .4), {"tool": "define_type_from_element", "id": "new-3", "name": "Has form"},
            piece("IfcFurniture", "Two", [4, 1], 0, 1, .5, .4))
        proxy, pump, full = (next(t.GlobalId for t in model.by_type("IfcElementType") if t.Name == n) for n in ("Bench", "Pump", "Has form"))
        one, two = (next(e.GlobalId for e in model.by_type("IfcFurniture") if e.Name == n) for n in ("One", "Two"))
        for words, step in (("same name", draft("bench")), ("needs a name", draft(" ")), ("not a building element's class", draft("X", ifc_class="IfcSpaceType")),
                            ("not a building element's class", draft("X", ifc_class="IfcOpeningElement")),
                            ("USERDEFINED needs object_type", draft("X", predefined_type="USERDEFINED")), ("is not a PredefinedType", draft("X", ifc_class="IfcPump", predefined_type="SOFA")),
                            ("has the type 'Has form'", {"tool": "update_type_from_element", "id": one, "type": proxy}), ("has a form already", {"tool": "update_type_from_element", "id": two, "type": full}),
                            ("cannot give the IfcPumpType", {"tool": "update_type_from_element", "id": two, "type": pump}), ("leave detach out", {"tool": "change_class", "ids": [proxy], "ifc_class": "IfcLamp", "detach": True}),
                            ("not a building element's class", {"tool": "change_class", "ids": [proxy], "ifc_class": "IfcSpace"})):
            with self.subTest(words):
                refused(self, model, words, step)


if __name__ == "__main__":
    unittest.main()
