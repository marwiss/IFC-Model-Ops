# SPDX-License-Identifier: AGPL-3.0-or-later
"""The origin of a type or an element moved and its axes turned (P-2707, 1.140.0): every corner of everything stands where it stood, for occurrences that are
turned, mirrored and scaled, with openings, ports, parts and joints."""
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
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402
from test_type_parts import parts, piece  # noqa: E402

TURNED = {"point": [0.5, 0.25, 0.1], "x_axis": [0, 1, 0]}
TILTED = {"point": [-0.3, 0.2, 0.4], "x_axis": [1, 1, 0], "z_axis": [0, 0.6, 0.8]}


def corners(model):
    """{GlobalId: its corners in the world, sorted}, as IfcOpenShell draws every product that has a body, and the matrix of each that has none."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    for e in model.by_type("IfcProduct"):
        if core._is_placeholder(e):
            continue
        if e.Representation is not None and any(r.RepresentationIdentifier == "Body" for r in e.Representation.Representations):
            v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
            out[e.GlobalId] = sorted({tuple(round(c, 5) + 0.0 for c in v[i:i + 3]) for i in range(0, len(v), 3)})
    return out


class MoveOriginTest(unittest.TestCase):
    maxDiff = 2000

    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def same(self, was, now):
        self.assertEqual(sorted(was), sorted(now))
        for k, a in was.items():
            self.assertEqual(len(a), len(now[k]))
            left = list(now[k])
            for p in a:
                q = min(left, key=lambda q: math.dist(p, q))
                self.assertLess(math.dist(p, q), 1e-4)
                left.remove(q)

    def moved(self, model, given, how):
        """The step run and undone; nothing has moved after either. Returns the notes."""
        was = corners(model)
        cs = run(model, dict({"tool": "move_origin", "id": given}, **how))
        self.same(was, corners(model))
        self.valid(model)
        return cs.notes

    def bench(self, schema):
        """A type with four occurrences: one as drawn, one turned, one mirrored and one scaled through its mapped item's target."""
        model = house(schema)
        run(model, piece("IfcBuildingElementProxy", "One", [2, 1], 0.2, 1.8, 0.5, 0.45), {"tool": "define_type_from_element", "id": "new-1", "name": "Bench"})
        t = model.by_type("IfcBuildingElementProxyType")[0]
        run(model, *[{"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBuildingElementProxy", "name": n, "at": at, "rotation": a, "type": t.GlobalId} for n, at, a in
                     (("Turned", [6, 1], 35), ("Mirrored", [10, 1], 110), ("Scaled", [14, 1], 20))])
        by = {e.Name: e for e in model.by_type("IfcBuildingElementProxy")}
        point, direction = model.createIfcCartesianPoint, model.createIfcDirection
        by["Mirrored"].Representation.Representations[0].Items[0].MappingTarget = model.createIfcCartesianTransformationOperator3D(
            direction((-1., 0., 0.)), direction((0., 1., 0.)), point((0.3, 0.1, 0.)), 1.0, direction((0., 0., 1.)))
        by["Scaled"].Representation.Representations[0].Items[0].MappingTarget = model.createIfcCartesianTransformationOperator3D(
            direction((0., 1., 0.)), direction((-1., 0., 0.)), point((0.3, 0.1, 0.2)), 1.5, direction((0., 0., 1.)))
        return model, t, by

    def test_a_type_turned_mirrored_and_scaled(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            for how in (TURNED, TILTED, {"point": [1, 0, 0]}):
                with self.subTest(schema, how=how):
                    model, t, by = self.bench(schema)
                    self.valid(model)
                    before = {n: core._cs_placement(e.ObjectPlacement) for n, e in by.items()}
                    facts = core.ChangeSet(model).origin_facts(t.GlobalId, **how)
                    self.assertEqual((facts["refused"], facts["occurrences"], facts["follow"], facts["kept"], facts["box"]), (None, 4, 4, [], [[-0.9, -0.25, 0.0], [0.9, 0.25, 0.45]]))
                    self.moved(model, t.GlobalId, how)
                    P = core.ChangeSet(model).new_frame(how)
                    for q, w in zip(core._cs_compose(before["One"], P), core._cs_placement(by["One"].ObjectPlacement)):
                        for a, b in zip(q, w):
                            self.assertAlmostEqual(a, b, 6)
                    self.assertEqual(core._cs_axes(t.RepresentationMaps[0].MappingOrigin), core._cs_axes(None))

    def test_an_origin_of_the_map_is_taken_in(self):
        model, t, by = self.bench("IFC4")
        t.RepresentationMaps[0].MappingOrigin = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((2., 1., 0.)), model.createIfcDirection((0., 0., 1.)), model.createIfcDirection((0., 1., 0.)))
        self.moved(model, t.GlobalId, TURNED)
        self.assertEqual(core._cs_axes(t.RepresentationMaps[0].MappingOrigin), core._cs_axes(None))

    def test_one_stretched_unevenly_keeps_its_origin(self):
        model, t, by = self.bench("IFC4")
        d, p = model.createIfcDirection, model.createIfcCartesianPoint
        by["Scaled"].Representation.Representations[0].Items[0].MappingTarget = model.createIfcCartesianTransformationOperator3DnonUniform(
            d((1., 0., 0.)), d((0., 1., 0.)), p((0., 0., 0.)), 1.0, d((0., 0., 1.)), 2.0, 1.0)
        place = core._cs_placement(by["Scaled"].ObjectPlacement)
        notes = self.moved(model, t.GlobalId, TURNED)  # a quarter turn keeps the stretch square
        self.assertIn("stretched unevenly", " ".join(notes))
        self.assertEqual(core._cs_placement(by["Scaled"].ObjectPlacement), place)
        refused(self, model, "skew", {"tool": "move_origin", "id": t.GlobalId, "x_axis": [1, 1, 0]})
        self.moved(model, t.GlobalId, {"point": [0.1, 0.2, 0.3]})

    def test_what_belongs_to_an_occurrence_stays(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model, t, by = self.bench(schema)
                one, turned = by["One"], by["Turned"]
                run(model, piece("IfcDiscreteAccessory", "Plate", [2, 1], 0.7, .2, .2, .02))
                plate = model.by_type("IfcDiscreteAccessory")[0]
                made = core.ChangeSet(model)
                opening = made.root("IfcOpeningElement", "Hole")
                opening.ObjectPlacement = made.placement(turned.ObjectPlacement, 0.2, 0.0, 0.1)
                opening.Representation = made.box(0.3, 2.0, 0.2, y0=-1.0)
                model.createIfcRelVoidsElement(ifcopenshell.guid.new(), None, None, None, turned, opening)
                joint = model.createIfcRelConnectsElements(ifcopenshell.guid.new(), None, None, None, model.createIfcConnectionPointGeometry(
                    model.createIfcCartesianPoint((0.1, 0.2, 0.45)), model.createIfcCartesianPoint((0., 0., 0.))), one, plate)
                at = lambda: core._cs_at(core._cs_placement(one.ObjectPlacement), [float(c) for c in joint.ConnectionGeometry.PointOnRelatingElement.Coordinates])  # noqa: E731
                line = model.createIfcShapeRepresentation(t.RepresentationMaps[0].MappedRepresentation.ContextOfItems, "Axis", "Curve3D", [model.createIfcPolyline([model.createIfcCartesianPoint(c) for c in ((-.9, 0., 0.), (.9, 0., 0.))])])
                one.Representation.Representations = list(one.Representation.Representations) + [line]
                end = lambda: core._cs_at(core._cs_placement(one.ObjectPlacement), [float(c) for c in one.Representation.Representations[1].Items[0].Points[1].Coordinates])  # noqa: E731
                was = at(), end()
                self.moved(model, t.GlobalId, TILTED)
                for a, b in zip(was, (at(), end())):
                    self.assertLess(math.dist(a, b), 1e-6)
                self.assertEqual([float(c) for c in joint.ConnectionGeometry.PointOnRelatedElement.Coordinates], [0.0, 0.0, 0.0])

    def test_a_type_of_parts_and_a_part_of_a_type(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                run(model, piece("IfcMember", "Post", [2, 2], 0, .1, .1, 2), piece("IfcPlate", "Board", [2, 2], 1.5, .8, .02, .5),
                    {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "S1"}, {"tool": "define_type_from_element", "id": "new-3", "name": "Sign"})
                sign = model.by_type("IfcElementAssemblyType")[0]
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "S2", "at": [6, 3], "rotation": 50, "type": sign.GlobalId})
                facts = core.ChangeSet(model).origin_facts(sign.GlobalId)
                self.assertEqual((facts["occurrences"], facts["follow"], facts["refused"]), (2, 2, None))
                self.assertAlmostEqual(facts["box"][1][2] - facts["box"][0][2], 2.0)
                self.moved(model, sign.GlobalId, TILTED)
                for e in model.by_type("IfcElementAssembly"):
                    if not core._is_placeholder(e):
                        self.assertFalse(core.ChangeSet(model).differs_within(e))
                board = model.by_type("IfcPlateType")[0]
                facts = core.ChangeSet(model).origin_facts(board.GlobalId)
                self.assertEqual((facts["occurrences"], facts["parts"], facts["follow"]), (2, 1, 3))
                self.moved(model, board.GlobalId, TURNED)
                was = corners(model)
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcElementAssembly", "name": "S3", "at": [9, 3], "type": sign.GlobalId})
                new = next(e for e in model.by_type("IfcElementAssembly") if e.Name == "S3")
                self.assertEqual((len(parts(new)), core.ChangeSet(model).differs_within(new), len(corners(model)) - len(was)), (2, False, 2))

    def test_an_element_without_a_type(self):
        model = house("IFC4X3")
        run(model, piece("IfcBuildingElementProxy", "Lone", [3, 3], 0, 1, .5, .4), {"tool": "copy_elements", "ids": ["new-1"], "dx": 3, "dy": 0, "dz": 0},
            dict(piece("IfcPipeSegment", "Pipe", [3, 6], 1, .1, .1, 2), ports={"flow": "along"}))
        lone, copy = model.by_type("IfcBuildingElementProxy")
        old, copy.Representation = copy.Representation, lone.Representation  # a file that writes what is alike once
        core.ChangeSet(model).drop_shape(old)
        self.moved(model, lone.GlobalId, TILTED)
        self.assertNotEqual(copy.Representation, lone.Representation)
        ports = lambda: sorted([round(c, 6) for c in core._cs_placement(p.ObjectPlacement)[3]] for p in model.by_type("IfcDistributionPort"))  # noqa: E731
        was = ports()
        self.moved(model, model.by_type("IfcPipeSegment")[0].GlobalId, {"point": [0, 0, 1]})
        self.assertEqual((ports(), len(was)), (was, 2))

    def test_shapes_of_other_kinds(self):
        model = house("IFC4")
        run(model, piece("IfcFurniture", "One", [2, 1], 0, 1, 1, 1), {"tool": "define_type_from_element", "id": "new-1", "name": "T"},
            {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFurniture", "name": "Two", "at": [5, 5], "rotation": 30, "type": "new-2"})
        t = model.by_type("IfcFurnitureType")[0]
        rep = t.RepresentationMaps[0].MappedRepresentation
        P = lambda *c: model.createIfcCartesianPoint(tuple(float(x) for x in c))  # noqa: E731
        axes = lambda *c: model.createIfcAxis2Placement3D(P(*c), model.createIfcDirection((0., 0., 1.)), model.createIfcDirection((1., 0., 0.)))  # noqa: E731
        cube = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
        faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        pts = [P(*c) for c in cube]
        brep = model.createIfcFacetedBrep(model.createIfcClosedShell([model.createIfcFace([model.createIfcFaceOuterBound(model.createIfcPolyLoop([pts[i] for i in f]), True)]) for f in faces]))
        mesh = model.createIfcPolygonalFaceSet(model.createIfcCartesianPointList3D([tuple(float(c) for c in p) for p in cube]), True, [model.createIfcIndexedPolygonalFace([i + 1 for i in f]) for f in faces])
        disk = model.createIfcSweptDiskSolid(model.createIfcPolyline([P(0, 0, 0), P(1, 0, 0), P(1, 1, 1)]), 0.05)
        cut = model.createIfcBooleanClippingResult("DIFFERENCE", rep.Items[0], model.createIfcHalfSpaceSolid(model.createIfcPlane(axes(0, 0, .5)), False))
        block = model.createIfcCsgSolid(model.createIfcBlock(axes(.2, .3, .4), 1., 2., 3.))
        for kind, item in (("Brep", brep), ("Tessellation", mesh), ("AdvancedSweptSolid", disk), ("Clipping", cut), ("CSG", block)):
            with self.subTest(kind):
                rep.Items, rep.RepresentationType = [item], kind
                was = corners(model)
                run(model, dict({"tool": "move_origin", "id": t.GlobalId}, **TILTED))
                if item is disk:  # the points round a tube are elsewhere round it
                    for k, now in corners(model).items():
                        for a, b in zip(*[[f(c[i] for c in q) for f in (min, max) for i in range(3)] for q in (was[k], now)]):
                            self.assertAlmostEqual(a, b, 2)
                else:
                    self.same(was, corners(model))
                rep = t.RepresentationMaps[0].MappedRepresentation

    def test_refused(self):
        model = house("IFC4X3")
        run(model, wall((0, 0), (6, 0)), {"tool": "create_type", "name": "Draft"}, {"tool": "define_type", "kind": "door", "name": "D9", "width": .9, "height": 2.1},
            {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-3"}, piece("IfcFurniture", "One", [3, 3], 0, 1, 1, 1), {"tool": "define_type_from_element", "id": "new-5", "name": "T"})
        w, draft, door, dt, e, t = (model.by_type(c)[0].GlobalId for c in ("IfcWall", "IfcBuildingElementProxyType", "IfcDoor", "IfcDoorType", "IfcFurniture", "IfcFurnitureType"))
        for given, words, how in ((w, "along its own line", TURNED), (draft, "has no form yet", TURNED), (door, "corner of its opening", TURNED), (dt, "corner of its opening", TURNED), (e, "from its type 'T'", TURNED),
                                  (t, "there already", {"point": [0, 0, 0]}), (t, "give point, x_axis", {}), (t, "square to each other", {"x_axis": [0, 0, 1], "z_axis": [0, 0, 2]}), (t, "points nowhere", {"x_axis": [0, 0, 0]})):
            with self.subTest(words):
                refused(self, model, words, dict({"tool": "move_origin", "id": given}, **how))
                if how is TURNED:
                    self.assertIn(words, core.ChangeSet(model).origin_facts(given)["refused"])


if __name__ == "__main__":
    unittest.main()
