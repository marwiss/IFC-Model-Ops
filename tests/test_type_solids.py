# SPDX-License-Identifier: AGPL-3.0-or-later
"""A type's form drawn freely, as extruded outlines on planes of their own (set_type_solids and type_solids; P-2639, 1.145.0)."""
import importlib.util
import math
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
from test_framing import box, measure  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

SEAT = {"outline": [[0, 0], [1.2, 0], [1.2, 0.4], [0, 0.4]], "point": [0, 0, 0.42], "depth": 0.03}
BACK = {"outline": [[0, 0], [1.2, 0], [1.2, 0.5], [0, 0.5]], "point": [0, 0.4, 0.45], "x_axis": [1, 0, 0], "z_axis": [0, -1, 0], "depth": 0.02}
ROUND = {"outline": [[0.1 * math.cos(a), 0.1 * math.sin(a), 0.1 * math.cos(a + 1), 0.1 * math.sin(a + 1)] for a in (0, 2 * math.pi / 3, 4 * math.pi / 3)], "depth": 0.42}


def bench(schema="IFC4X3", unit="METRE", solids=None):
    """A bench type of solids with two benches in the model, one turned."""
    model = house(schema)
    if unit != "METRE":
        next(u for u in model.by_type("IfcUnitAssignment")[0].Units if getattr(u, "UnitType", None) == "LENGTHUNIT").Prefix = "MILLI"
    cls = "IfcFurnishingElement" if schema == "IFC2X3" else "IfcFurniture"
    run(model, {"tool": "create_type", "name": "Bench", "ifc_class": cls}, {"tool": "set_type_solids", "type": "new-1", "solids": solids or [SEAT, BACK]},
        *({"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "name": "B%d" % k, "type": "new-1", "at": [3 * k, 1], "rotation": 90 * k} for k in range(2)))
    return model, next(t for t in model.by_type("IfcTypeProduct") if t.Name == "Bench"), [e for e in model.by_type(cls) if e.is_a("IfcElement")]


def draw(model, t, *solids):
    return run(model, {"tool": "set_type_solids", "type": t.GlobalId, "solids": list(solids)})


def solids(model, t):
    return core.ChangeSet(model).type_solids(t.GlobalId)["solids"]


class TypeSolidsTest(unittest.TestCase):
    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def near(self, a, b):
        self.assertTrue(len(a) == len(b) and max(abs(x - y) for x, y in zip(a, b)) < 1e-6, (a, b))

    def test_a_form_of_two_solids_on_their_own_planes(self):
        for schema, unit in (("IFC2X3", "METRE"), ("IFC4", "METRE"), ("IFC4X3", "MILLIMETRE")):
            with self.subTest(schema=schema):
                model, t, (one, two) = bench(schema, unit)
                self.valid(model)
                self.assertAlmostEqual(measure(one)[0], 1.2 * 0.4 * 0.03 + 1.2 * 0.5 * 0.02, 6)
                low, high = box(one)
                self.near([b - a for a, b in zip(low, high)], [1.2, 0.4, 0.53])
                self.assertAlmostEqual(measure(two)[0], measure(one)[0], 6)
                got = solids(model, t)
                for g, want in zip(got, (SEAT, BACK)):
                    self.near(g["point"], want["point"])
                    self.near(g["z_axis"], want.get("z_axis", [0, 0, 1]))
                    self.assertEqual((g["outline"], g["holes"], g["depth"]), ([[float(c) for c in p] for p in want["outline"]], [], want["depth"]))

    def test_changed_kept_and_taken_away(self):
        """What is kept keeps its entity and its colour, what is changed its colour, what is not named goes, and the elements follow."""
        model, t, (one, _) = bench()
        items = t.RepresentationMaps[0].MappedRepresentation.Items
        style = model.create_entity("IfcSurfaceStyle", Name="Red", Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0), 0.0)])
        for i in items:
            model.create_entity("IfcStyledItem", Item=i, Styles=[style])
        seat = items[0].id()
        cs = draw(model, t, {"keep": 0}, dict(ROUND, point=[0.2, 0.2, 0]), {"keep": 1, "depth": 0.05})
        self.assertTrue([n for n in cs.notes if n == "type 'Bench' is drawn by 3 solids now, and its 2 elements with it"], cs.notes)
        items = t.RepresentationMaps[0].MappedRepresentation.Items
        self.assertEqual((items[0].id(), [len(i.StyledByItem) for i in items], items[2].Depth), (seat, [1, 0, 1], 0.05))
        self.assertAlmostEqual(measure(one)[0], 1.2 * 0.4 * 0.03 + 1.2 * 0.5 * 0.05 + math.pi * 0.01 * 0.42, 3)
        self.valid(model)
        draw(model, t, {"keep": 0, "holes": [[[0.1, 0.1], [0.3, 0.1], [0.3, 0.3], [0.1, 0.3]]]}, {"keep": 1})
        self.assertEqual((len(model.by_type("IfcExtrudedAreaSolid")), len(model.by_type("IfcStyledItem"))), (2, 1), "nothing is left of the one that went")
        self.assertEqual(solids(model, t)[0]["holes"], [[[0.1, 0.1], [0.3, 0.1], [0.3, 0.3], [0.1, 0.3]]])
        draw(model, t, {"keep": 0, "holes": [], "point": [0, 0, 1]})
        self.near(solids(model, t)[0]["point"], [0, 0, 1])
        self.assertAlmostEqual(measure(one)[0], 1.2 * 0.4 * 0.03, 6)
        self.valid(model)

    def test_a_solid_drawn_downward_is_told_the_other_way_up(self):
        """An extrusion against its plane's z axis is told with the plane turned, and stands where it stood when its outline is given back."""
        model, t, (one, _) = bench(solids=[SEAT, BACK])
        item = t.RepresentationMaps[0].MappedRepresentation.Items[0]
        item.ExtrudedDirection = model.create_entity("IfcDirection", (0.0, 0.0, -1.0))
        before, was = box(one), solids(model, t)[0]
        self.assertEqual(was["z_axis"], [0.0, 0.0, -1.0])
        draw(model, t, {"keep": 0, "outline": was["outline"]}, {"keep": 1})
        self.near([c for p in box(one) for c in p], [c for p in before for c in p])
        self.assertEqual(solids(model, t)[0], was)
        self.valid(model)

    def test_an_element_with_a_form_of_its_own(self):
        model, t, (one, two) = bench()
        two.Representation.Representations = [model.create_entity("IfcShapeRepresentation", one.Representation.Representations[0].ContextOfItems, "Body", "SweptSolid", [
            model.create_entity("IfcExtrudedAreaSolid", model.create_entity("IfcRectangleProfileDef", "AREA", None, None, 1.0, 1.0), None, model.create_entity("IfcDirection", (0.0, 0.0, 1.0)), 1.0)])]
        facts = core.ChangeSet(model).type_solids(t.GlobalId)
        self.assertEqual((facts["refused"], facts["occurrences"], facts["own"]), (None, 1, 1))
        cs = draw(model, t, {"keep": 0})
        self.assertTrue([n for n in cs.notes if "with a form of their own keep it" in n], cs.notes)
        self.assertAlmostEqual(measure(two)[0], 1.0, 6)

    def test_a_shared_form_is_made_the_types_own(self):
        """A copy of the type that shares its representation keeps the form it had."""
        model, t, _ = bench()
        rep = t.RepresentationMaps[0].MappedRepresentation
        other = model.create_entity("IfcFurnitureType", GlobalId=ifcopenshell.guid.new(), Name="Twin", AssemblyPlace="NOTDEFINED", RepresentationMaps=[model.create_entity("IfcRepresentationMap", t.RepresentationMaps[0].MappingOrigin, rep)])
        draw(model, t, {"keep": 1, "depth": 0.1})
        self.assertEqual((len(solids(model, other)), len(solids(model, t)), solids(model, other)[1]["depth"]), (2, 1, 0.02))

    def test_a_leaf_of_a_divided_door(self):
        """The leaf's type of a door that is divided is drawn as any other, and the doors show it."""
        model = house("IFC4X3")
        run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 2.7}, {"tool": "define_type", "kind": "door", "name": "D", "layers": [], "width": 0.9, "height": 2.1},
            {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-2"}, {"tool": "fill_to_parts", "type": "new-2"})
        leaf = next(x for x in model.by_type("IfcBuildingElementPartType") if x.ElementType == "Leaf")
        now = solids(model, leaf)[0]
        draw(model, leaf, {"keep": 0, "holes": [[[x, y] for x, y in ((0.2, 1.2), (0.6, 1.2), (0.6, 1.8), (0.2, 1.8))]]} if abs(now["z_axis"][1]) > 0.5 else {"keep": 0, "depth": now["depth"] - 0.2})
        part = next(p for p in core.ChangeSet.own_parts(model.by_type("IfcDoor")[0]) if p.Name == "Leaf")
        self.assertLess(measure(part)[0], now["depth"] * 0.85 * 0.035)
        self.assertIn("leaf of the type is changed or gone", core.ChangeSet(model).fill_split_facts(model.by_type("IfcDoorType")[0].GlobalId)["lost"][0])
        self.valid(model)

    def test_refusals(self):
        model, t, _ = bench()
        before = model.to_string()
        step = lambda *given, **more: dict({"tool": "set_type_solids", "type": t.GlobalId, "solids": list(given)}, **more)  # noqa: E731
        square = [[0.1, 0.1], [0.3, 0.1], [0.3, 0.3], [0.1, 0.3]]
        for words, given in (("the ones the type has", step({"keep": 0}, {"keep": 1})), ("0 to 1", step({"keep": 2})), ("twice", step({"keep": 0}, {"keep": 0, "depth": 1})), ("1 to 200 solids", step()),
                             ("needs outline", step({"depth": 1})), ("crosses itself", step(dict(SEAT, outline=[[0, 0], [1, 1], [1, 0], [0, 1]]))), ("outside", step(dict(SEAT, holes=[[[2, 2], [3, 2], [3, 3]]]))),
                             ("two holes touch", step(dict(SEAT, holes=[square, square]))), ("no length", step(dict(SEAT, z_axis=[0, 0, 0]))), ("solids[1] takes no field colour", step({"keep": 0}, {"keep": 1, "colour": "red"}))):
            refused(self, model, words, given)
            self.assertEqual(model.to_string(), before)
        run(model, {"tool": "define_type", "kind": "wall", "name": "W", "layers": [{"material": "Brick", "thickness": 0.1}]}, {"tool": "define_type", "kind": "door", "name": "D", "layers": [], "width": 0.9, "height": 2.1})
        refused(self, model, "drawn by its layers", step(SEAT, type=model.by_type("IfcWallType")[0].GlobalId))
        refused(self, model, "divide it with fill_to_parts", step(SEAT, type=model.by_type("IfcDoorType")[0].GlobalId))
        self.assertIn("lining and panels", core.ChangeSet(model).type_solids(model.by_type("IfcDoorType")[0].GlobalId)["refused"])

    def test_beside_a_mesh(self):
        """A mesh stays or goes, but no solid is drawn beside it, since a body is of one kind."""
        model, t, _ = bench()
        rep = t.RepresentationMaps[0].MappedRepresentation
        mesh = model.create_entity("IfcTriangulatedFaceSet", model.create_entity("IfcCartesianPointList3D", ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))), None, True, ((1, 3, 2), (1, 2, 4), (2, 3, 4), (3, 1, 4)))
        rep.Items, rep.RepresentationType = [mesh], "Tessellation"
        self.assertEqual([(x["ifc_class"], x["outline"]) for x in solids(model, t)], [("IfcTriangulatedFaceSet", None)])
        refused(self, model, "are no solids", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [{"keep": 0}, SEAT]})
        refused(self, model, "can stay as it is or go", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [{"keep": 0, "depth": 1}]})
        draw(model, t, SEAT)
        self.assertEqual((rep.RepresentationType if rep.id() else "", tuple(model.by_type("IfcTriangulatedFaceSet"))), ("SweptSolid", ()))


if __name__ == "__main__":
    unittest.main()
