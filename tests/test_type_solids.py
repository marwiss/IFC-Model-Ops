# SPDX-License-Identifier: AGPL-3.0-or-later
"""A type's form drawn freely, as extruded outlines on planes of their own (set_type_solids and type_solids; P-2639, 1.145.0), turned about an axis and with cuts of a
depth (P-2899, 1.150.0)."""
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

UP = {"x_axis": [1, 0, 0], "z_axis": [0, -1, 0]}  # a plane that stands: its y is the type's z
POST = dict(UP, outline=[[0, 0], [0.1, 0], [0.1, 0.8], [0, 0.8]], axis=[[0, 0], [0, 1]])
RING = dict(UP, outline=[[0.2, 0], [0.3, 0], [0.3, 0.1], [0.2, 0.1]], axis=[[0, 0], [0, 2]], angle=90)
PLATE = {"outline": [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], "depth": 0.1}
POCKET = {"outline": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.4], [0.1, 0.4]], "point": [0, 0, 0.06], "depth": 0.04}


def body(t):
    return t.RepresentationMaps[0].MappedRepresentation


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

    def left(self, outline, holes, size, ends, bevel=False, depth=0.1):
        """The volume of an extrusion whose edges at so many ends are rounded or bevelled: that of its outline drawn in as far as it is at each height."""
        from shapely.geometry import Polygon
        area = Polygon(core._cs_chords([tuple(p) for p in outline], step=0.01), [core._cs_chords([tuple(p) for p in h], step=0.01) for h in holes])
        n, total = 200, area.area * (depth - ends * size)
        for i in range(n):
            h = (i + 0.5) / n * size
            total += ends * size / n * area.buffer(-(size - h if bevel else size - math.sqrt(size ** 2 - (size - h) ** 2)), quad_segs=64).area
        return total

    def test_edges_across_the_extrusion(self):
        """Rounded and bevelled along straight sides, arcs, inner corners and round holes, at either end; they are cuts like others, and stay so (P-2938, 1.155.0)."""
        ell = [[0, 0], [0.8, 0], [0.8, 0.3], [0.3, 0.3], [0.3, 0.7], [0, 0.7]]
        q = 0.1 * (1 - 0.5 ** 0.5)
        soft = [[0.1, 0], [0.9, 0, 1 - q, q], [1, 0.1], [1, 0.5], [0, 0.5], [0, 0.1, q, q]]
        hole = [[0.3, 0.15], [0.3, 0.35], [0.6, 0.35], [0.6, 0.15]]
        for schema, outline, holes, edges, ends in (("IFC2X3", PLATE["outline"], [], {"radius": 0.03}, 1), ("IFC4", ell, [], {"radius": 0.04, "at": "both"}, 2), ("IFC4X3", ell[::-1], [], {"bevel": 0.05, "at": "start"}, 1),
                                                    ("IFC4", soft, [hole], {"radius": 0.03, "holes": True}, 1), ("IFC4", [p[:2] + p[2:] for p in ROUND["outline"]], [], {"radius": 0.02, "at": "both"}, 2)):
            with self.subTest(schema, outline=len(outline), **edges):
                model, t, (one, _) = bench(schema, solids=[{"outline": outline, "holes": holes or None, "depth": 0.1, "edges": [edges]}])
                size = edges.get("radius") or edges["bevel"]
                want = self.left(outline, holes, size, ends, "bevel" in edges)
                self.assertAlmostEqual(measure(one)[0] / want, 1.0, delta=0.0005 if "bevel" in edges else 0.008)  # the kernel draws a round as chords
                self.valid(model)
                told = solids(model, t)[0]
                self.assertTrue(told["cuts"])
                draw(model, t, {"keep": 0, "cuts": told["cuts"]})  # as they are told they draw the same
                self.assertAlmostEqual(measure(one)[0] / want, 1.0, delta=0.0005 if "bevel" in edges else 0.008)  # the kernel draws a round as chords
                draw(model, t, {"keep": 0, "cuts": []})
                self.assertGreater(measure(one)[0], want * 1.001)
        model, t, (one, _) = bench("IFC4", solids=[PLATE])
        draw(model, t, {"keep": 0, "cuts": [POCKET], "edges": [{"radius": 0.04, "sides": [0]}, {"bevel": 0.01, "sides": [1, 3], "at": "start"}]})
        gone = (1 - math.pi / 4) * 0.04 ** 2 * 1 + 2 * 0.5 * 0.01 ** 2 * 0.5 + 0.3 * 0.3 * 0.04
        self.assertAlmostEqual(measure(one)[0], 0.05 - gone, 4)
        draw(model, t, {"keep": 0, "edges": [{"radius": 0.01, "sides": [2]}]})  # beside those it has
        self.assertAlmostEqual(measure(one)[0], 0.05 - gone - (1 - math.pi / 4) * 0.01 ** 2, 4)
        self.assertEqual(len(solids(model, t)[0]["cuts"]), 5)
        obtuse = [[0, 0], [1, 0], [1.3, 0.3], [1.3, 0.6], [0, 0.6]]  # an outer corner whose other side stays sharp is cut all through
        draw(model, t, {"outline": obtuse, "depth": 0.1, "edges": [{"bevel": 0.05, "sides": [0]}]})
        self.assertAlmostEqual(measure(one)[0], 0.1 * (1.3 * 0.6 - 0.045) - (0.05 ** 2 / 2 * 1 + 0.05 ** 3 / 6), 6)
        for words, more in (("give radius", {}), ("one of the two", {"radius": 0.01, "bevel": 0.01}), ("at must be", {"radius": 0.01, "at": "top"}), ("has room for", {"radius": 0.06, "at": "both"}), ("outline has room for", {"radius": 0.3}),
                            ("numbers of the outline's sides", {"radius": 0.01, "sides": [5]}), ("takes nothing", {"radius": 0.0})):
            refused(self, model, words if more.get("radius") != 0.0 else "radius", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [dict(PLATE, depth=0.1 if words != "outline has room for" else 0.9, edges=[more])]})
        refused(self, model, "turned solid has no edges", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [dict(POST, edges=[{"radius": 0.01}])]})
        refused(self, model, "named twice", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [dict(PLATE, edges=[{"radius": 0.01}, {"radius": 0.02, "sides": [1]}])]})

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

    def test_turned_about_an_axis(self):
        """A round post, and a quarter of a ring that starts in the plane it is drawn in and goes counterclockwise, in every unit of length and angle."""
        for schema, unit, degrees in (("IFC2X3", "METRE", False), ("IFC4", "METRE", True), ("IFC4X3", "MILLIMETRE", False)):
            with self.subTest(schema=schema, degrees=degrees):
                model, t, (one, _) = bench(schema, unit)
                if degrees:
                    units, turn = model.by_type("IfcUnitAssignment")[0], model.create_entity("IfcSIUnit", None, "PLANEANGLEUNIT", None, "RADIAN")
                    size = model.create_entity("IfcMeasureWithUnit", model.create_entity("IfcPlaneAngleMeasure", math.radians(1)), turn)
                    degree = model.create_entity("IfcConversionBasedUnit", model.create_entity("IfcDimensionalExponents", 0, 0, 0, 0, 0, 0, 0), "PLANEANGLEUNIT", "DEGREE", size)
                    units.Units = [u for u in units.Units if getattr(u, "UnitType", None) != "PLANEANGLEUNIT"] + [degree]
                draw(model, t, POST)
                self.valid(model)
                self.assertEqual(body(t).RepresentationType, "SweptSolid")
                self.assertAlmostEqual(measure(one)[0] / (math.pi * 0.01 * 0.8), 1, 1)
                draw(model, t, RING)
                self.valid(model)
                low, high = box(one)
                self.near(low + high, (0, 1, 0, 0.3, 1.3, 0.1))
                got = solids(model, t)[0]
                self.assertEqual((got["ifc_class"], got["depth"], got["cuts"], got["axis"], got["angle"]), ("IfcRevolvedAreaSolid", None, [], [[0.0, 0.0], [0.0, 1.0]], 90.0))
                self.assertEqual(got["outline"], [[float(c) for c in p] for p in RING["outline"]])
                item = body(t).Items[0]
                draw(model, t, {"keep": 0, "angle": 180})
                self.assertEqual((body(t).Items[0], solids(model, t)[0]["angle"]), (item, 180.0))
                draw(model, t, {"keep": 0, "axis": [[0.5, 0], [0.5, 1]]})
                self.assertEqual((solids(model, t)[0]["axis"], solids(model, t)[0]["angle"]), ([[0.5, 0.0], [0.5, 1.0]], 180.0), "the angle stays")
                draw(model, t, {"keep": 0, "depth": 0.2})
                self.assertEqual(body(t).Items[0].is_a(), "IfcExtrudedAreaSolid")
                self.assertAlmostEqual(measure(one)[0], 0.1 * 0.1 * 0.2, 6)
                self.valid(model)
                self.assertEqual(len(model.by_type("IfcRevolvedAreaSolid")), 0)

    def test_cuts_of_a_depth(self):
        """A pocket is as deep as it is drawn, beside other solids and alone, and what is told of it draws it again."""
        for schema, unit in (("IFC2X3", "METRE"), ("IFC4", "MILLIMETRE"), ("IFC4X3", "METRE")):
            with self.subTest(schema=schema):
                model, t, (one, _) = bench(schema, unit)
                hole = {"outline": [[0.6, 0.1], [0.9, 0.1], [0.9, 0.4], [0.6, 0.4]], "depth": 0.1}
                draw(model, t, dict(PLATE, cuts=[POCKET, hole]))
                self.valid(model)
                self.assertEqual((body(t).RepresentationType, [i.is_a() for i in body(t).Items]), ("CSG", ["IfcBooleanResult"]))
                volume = 0.05 - 0.09 * 0.04 - 0.09 * 0.1
                self.assertAlmostEqual(measure(one)[0], volume, 6)
                told = solids(model, t)[0]
                self.assertEqual([(c["outline"], c["point"], c["depth"]) for c in told["cuts"]], [([[float(v) for v in p] for p in c["outline"]], c.get("point", [0.0, 0.0, 0.0]), c["depth"]) for c in (POCKET, hole)])
                again = {k: v for k, v in told.items() if k not in ("keep", "ifc_class")}
                draw(model, t, again, SEAT)
                self.valid(model)
                self.assertEqual((body(t).RepresentationType, [i.is_a() for i in body(t).Items]), ("SolidModel", ["IfcCsgSolid", "IfcExtrudedAreaSolid"]))
                self.assertAlmostEqual(measure(one)[0], volume + 1.2 * 0.4 * 0.03, 6)
                self.assertEqual({k: v for k, v in solids(model, t)[0].items() if k != "ifc_class"}, dict(again, keep=0))
                draw(model, t, {"keep": 0, "cuts": []}, {"keep": 1})
                self.valid(model)
                self.assertEqual((body(t).RepresentationType, len(model.by_type("IfcBooleanResult")), len(model.by_type("IfcCsgSolid")), len(model.by_type("IfcExtrudedAreaSolid"))), ("SweptSolid", 0, 0, 2))
                self.assertAlmostEqual(measure(one)[0], 0.05 + 1.2 * 0.4 * 0.03, 6)

    def test_a_cut_solid_keeps_its_colour(self):
        """Through a cut made, its solid made thicker and turned instead of extruded, a cut changed, another solid beside it, and all taken away."""
        model, t, (one, _) = bench(solids=[PLATE])
        style = model.create_entity("IfcSurfaceStyle", Name="Red", Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0), 0.0)])
        model.create_entity("IfcStyledItem", Item=body(t).Items[0], Styles=[style])
        size = len(list(model))
        for n, (steps, volume) in enumerate((([{"keep": 0, "cuts": [POCKET]}], 0.05 - 0.0036), ([{"keep": 0, "depth": 0.08}], 0.04 - 0.09 * 0.02), ([{"keep": 0}, dict(SEAT, point=[0, 0, 1])], 0.04 - 0.0018 + 0.0144),
                                             ([{"keep": 0, "cuts": [dict(POCKET, depth=0.01)]}, {"keep": 1}], 0.04 - 0.0009 + 0.0144), ([{"keep": 0, "axis": [[0, 0], [1, 0]], "angle": 10}, {"keep": 1}], None),
                                             ([{"keep": 0, "depth": 0.1, "cuts": []}], 0.05))):
            with self.subTest(step=n):
                draw(model, t, *steps)
                self.valid(model)
                self.assertEqual([len(i.StyledByItem) for i in body(t).Items], [1, 0][:len(body(t).Items)])
                self.assertEqual(len(model.by_type("IfcStyledItem")), 1)
                if volume is not None:
                    self.assertAlmostEqual(measure(one)[0], volume, 6)
        self.assertEqual(len(list(model)), size, "nothing is left over")

    def test_what_cannot_be_turned_or_cut(self):
        model, t, _ = bench(solids=[PLATE])
        before = model.to_string()
        step = lambda *given: {"tool": "set_type_solids", "type": t.GlobalId, "solids": list(given)}  # noqa: E731
        bulge = [[0.1, 0, -0.05, 0.2], [0.1, 0.4], [0.3, 0.4], [0.3, 0]]
        for words, given in (("not both", dict(PLATE, axis=[[0, 0], [1, 0]])), ("needs axis", {"keep": 0, "angle": 30}), ("both sides of its axis", dict(POST, axis=[[0.05, 0], [0.05, 1]])),
                             ("both sides of its axis", dict(POST, outline=bulge)), ("0.1 to 360", dict(POST, angle=400)), ("two different points", dict(POST, axis=[[0, 0], [0, 0]])), ("two points", dict(POST, axis=[[0, 0]])),
                             ("depth, or axis", {"outline": PLATE["outline"]}), ("cut 0 takes nothing", dict(PLATE, cuts=[dict(POCKET, point=[0, 0, 0.1])])), ("cut 1 takes nothing", dict(PLATE, cuts=[POCKET, POCKET])),
                             ("cut 0 leaves nothing", dict(PLATE, cuts=[dict(PLATE, depth=1)])), ("solids[0].cuts[0]: a new solid needs", dict(PLATE, cuts=[{"depth": 1}])), ("at most 50", dict(PLATE, cuts=[POCKET] * 51)),
                             ("takes no field keep", dict(PLATE, cuts=[dict(POCKET, keep=0)])), ("cut 0 takes nothing", {"keep": 0, "point": [0, 0, 5], "cuts": [POCKET]})):
            with self.subTest(words=words):
                refused(self, model, words, step(given))
                self.assertEqual(model.to_string(), before)

    def test_a_solid_another_program_cut(self):
        """One cut by a plane is told as one that stays or goes, and may stand beside a new one; a cut of a solid that is out of reach is told as any."""
        model, t, _ = bench(solids=[PLATE])
        half = model.create_entity("IfcHalfSpaceSolid", model.create_entity("IfcPlane", model.create_entity("IfcAxis2Placement3D", model.create_entity("IfcCartesianPoint", (0.0, 0.0, 0.05)))), False)
        body(t).Items, body(t).RepresentationType = [model.create_entity("IfcBooleanClippingResult", "DIFFERENCE", body(t).Items[0], half)], "Clipping"
        told = solids(model, t)[0]
        self.assertEqual((told["ifc_class"], told["outline"], told["cuts"]), ("IfcBooleanClippingResult", None, None))
        refused(self, model, "can stay as it is or go", {"tool": "set_type_solids", "type": t.GlobalId, "solids": [{"keep": 0, "cuts": []}]})
        draw(model, t, {"keep": 0}, SEAT)
        self.valid(model)
        self.assertEqual((body(t).RepresentationType, body(t).Items[0].TreeRootExpression.is_a()), ("SolidModel", "IfcBooleanClippingResult"))

    def test_an_element_mirrored_and_copied(self):
        """What turns and is cut goes along when an element is made its own, mirrored."""
        model, t, (one, _) = bench(solids=[dict(PLATE, cuts=[POCKET]), RING])
        was = measure(one)[0]
        run(model, {"tool": "mirror_elements", "ids": [one.GlobalId], "start": [0, 0], "end": [0, 1]})
        self.assertAlmostEqual(measure(one)[0], was, 6)
        self.valid(model)


if __name__ == "__main__":
    unittest.main()
