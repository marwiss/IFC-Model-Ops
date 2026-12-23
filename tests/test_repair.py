# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the operations that repair what other programs wrote (catalogue 1.48.0): attach_fill, rebase_coordinates, merge_storeys,
edit_storey, adopt_guids, renew_guids, remove_representation, rebuild_as_extrusion, merge_stacked and repair_geometry, in IFC2X3,
IFC4 and IFC 4.3. The faults are made by hand here; no other program's file is used.

Skipped without IfcOpenShell (the EXPRESS rules need pytest too):
    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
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
import ifcopenshell  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.shape  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}
WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [1, 1], "end": [7, 1], "thickness": 0.3, "height": 3, "name": "W"}
NORTH = {**WALL, "start": [1, 6], "end": [7, 6], "name": "N"}
LAYERED = {"tool": "define_type", "kind": "wall", "name": "YV", "layers": [{"material": "Brick", "thickness": 0.1}, {"material": "Wool", "thickness": 0.2}]}


def named(model, name, cls="IfcProduct"):
    return next(e for e in model.by_type(cls) if e.Name == name)


def mesh(e, whole=False, in_world=False):
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", in_world)
    settings.set("disable-opening-subtractions", whole)
    return ifcopenshell.geom.create_shape(settings, e).geometry


def world(e):
    """The box of an element in the world without its openings, metres, from IfcOpenShell's geometry."""
    v = mesh(e, whole=True, in_world=True).verts
    return [round(f(v[i::3]), 4) + 0.0 for f in (min, max) for i in range(3)]


def volume(e):
    """An element's volume with its openings taken out, m³."""
    return ifcopenshell.util.shape.get_volume(mesh(e))


def place(e, parent):
    """A placement made relative to another, the element staying in the world."""
    m = core._cs_compose(core._cs_invert(core._cs_placement(parent)), core._cs_placement(e.ObjectPlacement))
    e.ObjectPlacement.PlacementRelTo = parent
    core.ChangeSet(e.file).set_local(e.ObjectPlacement, m)


def facets(model, e, kind="brep", holes=False):
    """An element's body drawn as another program does: an IfcFacetedBrep or an IfcTriangulatedFaceSet of its triangles; with
    holes its openings are cut into it and taken away, and what filled them stands loose in the storey."""
    g = mesh(e, whole=not holes)
    scale = ifcopenshell.util.unit.calculate_unit_scale(model)
    pts = [[round(c / scale, 6) for c in g.verts[i:i + 3]] for i in range(0, len(g.verts), 3)]
    tris = [g.faces[i:i + 3] for i in range(0, len(g.faces), 3)]
    if kind == "brep":
        points = [model.createIfcCartesianPoint(p) for p in pts]
        faces = [model.createIfcFace([model.createIfcFaceOuterBound(model.createIfcPolyLoop([points[i] for i in t]), True)]) for t in tris]
        item, how = model.createIfcFacetedBrep(model.createIfcClosedShell(faces)), "Brep"
    else:
        item, how = model.createIfcTriangulatedFaceSet(model.createIfcCartesianPointList3D(pts), None, True, [[i + 1 for i in t] for t in tris]), "Tessellation"
    body = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
    body.Items, body.RepresentationType = [item], how
    others = [r for r in e.Representation.Representations if r != body]
    e.Representation.Representations = [body]
    for r in others:
        model.remove(r)
    if holes:
        for o in [r.RelatedOpeningElement for r in e.HasOpenings]:
            for f in list(o.HasFillings):
                place(f.RelatedBuildingElement, e.ObjectPlacement.PlacementRelTo)
                model.remove(f)
            ifcopenshell.api.root.remove_product(model, product=o)
    return item


def brep_points(item):
    return list({q.id(): q for f in item.Outer.CfsFaces for b in f.Bounds for q in b.Bound.Polygon}.values())


class RepairTest(unittest.TestCase):
    case = None

    def _formatMessage(self, msg, standard):
        return super()._formatMessage(msg, "%s: %s" % (self.case, standard) if self.case else standard)

    def apply(self, model, *steps, **options):
        cs = core.ChangeSet(model, **options)
        cs.apply([dict(s) for s in steps])
        return cs

    def refused(self, model, step, why):
        with self.assertRaisesRegex(core.ModelOpsError, why):
            self.apply(model, step)

    def valid(self, model):
        if self.case and self.case.endswith(" mm"):  # the EXPRESS rules read no unit: once per schema is enough, and they are slow
            return
        self.assertEqual(rule_errors(model), [])

    def model(self, schema, *steps, mm=False):
        model = base_model(schema)
        if mm:
            next(u for u in model.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT").Prefix = "MILLI"
        self.apply(model, STOREYS, *steps)
        return model

    def each(self, *steps):
        """The model of the steps in every schema, in metres and in millimetres."""
        for schema in SCHEMAS:
            for mm in (False, True):
                self.case = "%s in %s" % (schema, "mm" if mm else "m")
                yield schema, self.model(schema, *steps, mm=mm)


class AttachFillTest(RepairTest):
    DOOR = {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"}

    def loose(self, model):
        """The door as a program without openings writes it: in its storey, the wall whole."""
        door = named(model, "D")
        opening = door.FillsVoids[0].RelatingOpeningElement
        place(door, el.get_container(door).ObjectPlacement)
        model.remove(door.FillsVoids[0])
        ifcopenshell.api.root.remove_product(model, product=opening)
        return door

    def test_door_put_in_its_wall(self):
        for schema, model in self.each(WALL, self.DOOR, NORTH):
            door = self.loose(model)
            guid, stood = door.GlobalId, world(door)
            cs = self.apply(model, {"tool": "attach_fill", "ids": [guid]})
            opening = door.FillsVoids[0].RelatingOpeningElement
            wall = opening.VoidsElements[0].RelatingBuildingElement
            self.assertEqual([wall.Name, door.GlobalId, world(door), el.get_container(door).Name], ["W", guid, stood, "Plan 1"])
            self.assertAlmostEqual(volume(wall), (6 * 3 - 0.9 * 2.1) * 0.3, 5)
            record = cs.repairs[0]
            self.assertEqual([record["tool"], record["changed"][0]["opening"], record["changed"][0]["thickness"], record["changed"][0]["baked"], record["left"]], ["attach_fill", "made", 0.3, False, []])
            self.valid(model)
            left = world(opening)[0]
            self.apply(model, {"tool": "edit_element", "id": guid, "offset": 3})  # the core's own tools work on it afterwards
            self.assertAlmostEqual(world(opening)[0], left + 1, 3)
            self.refused(model, {"tool": "attach_fill", "ids": [guid]}, "is in IfcWall")

    def test_the_opening_there_is_used(self):
        for schema, model in self.each(WALL, self.DOOR):
            door = named(model, "D")
            opening = door.FillsVoids[0].RelatingOpeningElement
            model.remove(door.FillsVoids[0])
            cs = self.apply(model, {"tool": "attach_fill", "ids": [door.id()], "host": named(model, "W").GlobalId})
            self.assertEqual([cs.repairs[0]["changed"][0]["opening"], door.FillsVoids[0].RelatingOpeningElement, len(model.by_type("IfcOpeningElement"))], ["found", opening, 1])
            model.remove(opening.VoidsElements[0])  # an opening whose wall was lost gets it back, with its door
            stood = world(opening)
            self.apply(model, {"tool": "attach_fill", "ids": [opening.id()]})
            self.assertEqual([opening.VoidsElements[0].RelatingBuildingElement.Name, world(opening)], ["W", stood])
            self.valid(model)

    def test_left_when_it_cannot_be_told(self):
        model = self.model("IFC4", WALL, self.DOOR)
        door = self.loose(model)
        step, move = {"tool": "attach_fill", "ids": [door.id()]}, {"tool": "transform_elements", "ids": [door.id()], "dx": 0, "dy": 3, "dz": 0}
        self.apply(model, move)
        self.refused(model, step, "no wall, slab or roof lies round it")
        self.apply(model, {**move, "dy": -3}, {**WALL, "name": "Twin"})
        self.refused(model, step, "more than one element")
        self.assertFalse(model.by_type("IfcOpeningElement"))
        self.apply(model, {**step, "host": named(model, "Twin").id()})
        self.assertEqual(door.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement.Name, "Twin")
        self.refused(model, {"tool": "attach_fill", "ids": [named(model, "W").id()]}, "is no door")

    def test_turned_wall_and_hole_in_the_shape(self):
        turned = {**WALL, "end": [1 + 6 * math.cos(0.7), 1 + 6 * math.sin(0.7)]}
        for schema, model in self.each(turned, self.DOOR):
            door, wall = named(model, "D"), named(model, "W")
            stood, net = world(door), volume(wall)
            facets(model, wall, holes=True)
            self.assertFalse(model.by_type("IfcOpeningElement"))
            cs = self.apply(model, {"tool": "attach_fill", "ids": [door.id()]})
            self.assertTrue(cs.repairs[0]["changed"][0]["baked"])
            self.assertEqual(world(door), stood)
            self.assertAlmostEqual(volume(wall), net, 4)
            self.assertAlmostEqual(cs.repairs[0]["changed"][0]["thickness"], 0.3, 3)
            self.valid(model)


class RebaseTest(RepairTest):
    def test_coordinates_become_the_conversion(self):
        for schema, model in self.each({**WALL, "start": [674001, 6580002], "end": [674007, 6580002]}):
            wall = named(model, "W")
            box = world(wall)
            self.refused(model, {"tool": "rebase_coordinates", "confirm": True}, "crs")
            cs = self.apply(model, {"tool": "rebase_coordinates", "crs": "EPSG:3006", "confirm": True})
            c, point, now = core._geo_conversion(model), cs.repairs[0]["point"], world(wall)
            self.assertEqual([c["crs"], c["eastings"], c["northings"], c["height"]], ["EPSG:3006", *point])
            self.assertLess(max(map(abs, now)), 1000)
            for i in range(3):
                self.assertAlmostEqual(now[i] + point[i], box[i], 2)
            self.valid(model)
            self.refused(model, {"tool": "rebase_coordinates", "confirm": True}, "within 1000 m")

    def test_turned_conversion_and_the_double_offset(self):
        for schema, model in self.each(WALL):
            self.apply(model, {"tool": "set_site", "latitude": 59.0, "longitude": 18.0, "elevation": 5, "crs": "EPSG:3006", "eastings": 100.0, "northings": 200.0, "rotation": 30})

            def on_the_map():
                c, p = core._geo_conversion(model), world(named(model, "W"))
                a = math.radians(c["rotation"])
                return c["eastings"] + math.cos(a) * p[0] - math.sin(a) * p[1], c["northings"] + math.sin(a) * p[0] + math.cos(a) * p[1], c["height"] + p[2]
            was = on_the_map()
            self.apply(model, {"tool": "rebase_coordinates", "point": [10, -20, 1.5], "confirm": True})
            for a, b in zip(on_the_map(), was):
                self.assertAlmostEqual(a, b, 2)
            before = core._geo_conversion(model)["eastings"]
            self.apply(model, {"tool": "rebase_coordinates", "point": [100, 0, 0], "conversion": "keep", "confirm": True})
            self.assertEqual(core._geo_conversion(model)["eastings"], before)
            self.assertGreater(math.dist(on_the_map(), was), 90)
            self.valid(model)

    def test_points_far_from_the_placement(self):
        for schema, model in self.each(WALL):
            wall = named(model, "W")
            unit = 1 / ifcopenshell.util.unit.calculate_unit_scale(model)
            off = (674000 * unit, 6580000 * unit, 0.0)
            item = facets(model, wall, "brep" if schema == "IFC2X3" else "tessellation")
            if schema == "IFC2X3":
                for p in brep_points(item):
                    p.Coordinates = [a + b for a, b in zip(p.Coordinates, off)]
            else:
                item.Coordinates.CoordList = [[a + b for a, b in zip(p, off)] for p in item.Coordinates.CoordList]
            box = world(wall)
            cs = self.apply(model, {"tool": "rebase_coordinates", "crs": "EPSG:3006", "confirm": True})
            now, point = world(wall), cs.repairs[0]["point"]
            for i in range(3):
                self.assertAlmostEqual(now[i] + point[i], box[i], 2)
            self.assertLess(max(abs(c) for q in model.traverse(wall) if q.is_a("IfcCartesianPoint") for c in q.Coordinates), 1000 * unit)
            self.assertEqual(core._cs_placement(named(model, "Plan 2").ObjectPlacement)[3], [0.0, 0.0, 3 * unit])
            self.valid(model)

    def test_refusals(self):
        model = self.model("IFC4", WALL)
        for fields, why in (({}, "confirm"), ({"confirm": True, "point": [1, 2]}, "point"), ({"confirm": True, "point": [0, 0, 0]}, "nothing"),
                            ({"confirm": True, "conversion": "keep", "point": [1, 0, 0]}, "conversion"), ({"confirm": True, "conversion": "x"}, "conversion")):
            with self.subTest(fields=fields):
                self.refused(model, {"tool": "rebase_coordinates", **fields}, why)


class StoreyTest(RepairTest):
    HELP = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Undertak", "elevation": 2.4}], "grid": None}

    def test_merge(self):
        for schema, model in self.each(WALL, self.HELP, {**WALL, "storey": "Undertak", "name": "U", "height": 0.5}):
            low, into = named(model, "Undertak"), named(model, "Plan 1")
            guid, box = named(model, "U").GlobalId, world(named(model, "U"))
            self.apply(model, {"tool": "merge_storeys", "ids": [low.GlobalId], "into": "Plan 1", "confirm": True})
            u = named(model, "U")
            self.assertEqual([u.GlobalId, world(u), el.get_container(u), sorted(s.Name for s in model.by_type("IfcBuildingStorey"))], [guid, box, into, ["Plan 1", "Plan 2"]])
            self.valid(model)
            self.refused(model, {"tool": "merge_storeys", "ids": [into.id()], "into": "Plan 1", "confirm": True}, "stays")
            self.refused(model, {"tool": "merge_storeys", "ids": [u.id()], "into": "Plan 1", "confirm": True}, "storey")
            self.refused(model, {"tool": "merge_storeys", "ids": [into.id()], "into": "Plan 2"}, "confirm")

    def test_edit(self):
        for schema, model in self.each({**WALL, "storey": "Plan 2"}):
            storey, wall = named(model, "Plan 2"), named(model, "W")
            scale, box = ifcopenshell.util.unit.calculate_unit_scale(model), world(wall)
            step = {"tool": "edit_storey", "storey": storey.GlobalId}
            self.refused(model, {**step, "elevation": 3.2}, "contents")
            self.apply(model, {**step, "elevation": 3.2, "contents": "stay", "name": "Plan 02", "description": "Upper"})
            self.assertEqual([storey.Name, storey.Description, world(wall)], ["Plan 02", "Upper", box])
            self.assertAlmostEqual(core._cs_placement(storey.ObjectPlacement)[3][2] * scale, 3.2, 6)
            self.apply(model, {**step, "elevation": 3.0, "contents": "move"})
            self.assertAlmostEqual(world(wall)[2], box[2] - 0.2, 4)
            self.refused(model, {**step, "name": "plan 1"}, "storey")
            self.valid(model)


class GuidTest(RepairTest):
    def versions(self, schema):
        """A model and a later export of it: two walls got new GlobalIds, one of them moved, and one wall is new."""
        a = self.model(schema, WALL, NORTH)
        named(a, "W").Tag, named(a, "N").Tag = "1001", "1002"
        b = ifcopenshell.file.from_string(a.to_string())
        for x in (named(b, "W"), named(b, "N")):
            x.GlobalId = ifcopenshell.guid.new()
        self.apply(b, {"tool": "transform_elements", "ids": [named(b, "N").id()], "dx": 0, "dy": 4, "dz": 0}, {**WALL, "start": [1, 20], "end": [7, 20], "name": "New"})
        return a, b

    def test_adopt_from_the_earlier_version(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                a, b = self.versions(schema)
                step, libraries = {"tool": "adopt_guids", "library": "before", "confirm": True}, {"before": {"file": a}}
                cs = self.apply(b, step, libraries=libraries)
                self.assertEqual(b.by_guid(named(a, "W").GlobalId), named(b, "W"))
                self.assertNotEqual(named(b, "N").GlobalId, named(a, "N").GlobalId)
                self.assertEqual({"N", "New"}, {r["name"] for r in cs.repairs[0]["left"]} & {"N", "New", "W"})
                self.apply(b, {**step, "by": "name", "distance": 5}, libraries=libraries)
                self.assertEqual(named(b, "N").GlobalId, named(a, "N").GlobalId)
                self.valid(b)

    def test_pairs(self):
        model = self.model("IFC4", WALL, NORTH)
        w, n = named(model, "W"), named(model, "N")
        a, b = w.GlobalId, n.GlobalId
        self.apply(model, {"tool": "adopt_guids", "pairs": [{"id": w.id(), "global_id": b}, {"id": n.id(), "global_id": a}], "confirm": True})  # change places
        self.assertEqual([w.GlobalId, n.GlobalId, model.by_guid(a), model.by_guid(b)], [b, a, n, w])
        for bad in (a, "x", "4" + "0" * 21):
            self.refused(model, {"tool": "adopt_guids", "pairs": [{"id": w.id(), "global_id": bad}], "confirm": True}, "GlobalId|is that of")
        self.refused(model, {"tool": "adopt_guids", "confirm": True}, "pairs")

    def test_renew(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema, WALL, NORTH)
                w, n, rel = named(model, "W"), named(model, "N"), model.by_type("IfcRelContainedInSpatialStructure")[0]
                keep = w.GlobalId
                n.GlobalId = rel.GlobalId = keep
                model.by_type("IfcRelAggregates")[0].GlobalId = "not a guid"
                cs = self.apply(model, {"tool": "renew_guids", "confirm": True})
                self.assertEqual(sum(x.GlobalId == keep for x in (w, n)), 1)
                guids = [e.GlobalId for e in model.by_type("IfcRoot")]
                self.assertEqual([len(set(guids)), len(cs.repairs[0]["changed"])], [len(guids), 3])
                self.valid(model)
                self.assertEqual(self.apply(model, {"tool": "renew_guids", "confirm": True}).repairs[0]["changed"], [])
                self.assertEqual(guids, [e.GlobalId for e in model.by_type("IfcRoot")])
                self.apply(model, {"tool": "renew_guids", "ids": [w.id()], "confirm": True})
                self.assertNotIn(w.GlobalId, guids)


class ShapeTest(RepairTest):
    def test_representation_of_a_whole(self):
        roof = {"tool": "create_roof", "storey": "Plan 2", "shape": "gable", "pitch": 30, "overhang": 0.3, "thickness": 0.2, "ridge": "x", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "name": "R"}
        for schema, model in self.each(WALL, roof):
            r, wall = model.by_type("IfcRoof")[0], named(model, "W")
            first = wall.Representation.Representations[0]
            body = model.createIfcShapeRepresentation(first.ContextOfItems, "Body", "SweptSolid", [el.copy_deep(model, x) for x in wall.Representation.Representations if x.RepresentationIdentifier == "Body" for x in x.Items])
            r.Representation = model.createIfcProductDefinitionShape(None, None, [body])
            count = len(model.by_type("IfcExtrudedAreaSolid"))
            step = {"tool": "remove_representation", "ids": [wall.id()], "confirm": True}
            cs = self.apply(model, {**step, "ids": [r.id(), wall.id()]})
            self.assertEqual([r.Representation, len(model.by_type("IfcExtrudedAreaSolid")), [x["name"] for x in cs.repairs[0]["left"]]], [None, count - 1, ["W"]])
            self.assertIsNotNone(wall.Representation)
            self.valid(model)
            self.refused(model, step, "no representation")
            self.apply(model, {**step, "empty": True})
            self.assertEqual([x.RepresentationIdentifier for x in wall.Representation.Representations], ["Axis"])

    def test_wall_rebuilt(self):
        for schema, model in self.each({**WALL, "end": [6, 4]}):
            wall = named(model, "W")
            m = core._cs_placement(wall.ObjectPlacement)
            item = facets(model, wall)
            for q in brep_points(item):  # drawn in the world's coordinates, as an exporter without wall axes does
                q.Coordinates = [round(c, 9) for c in core._cs_at(m, q.Coordinates)]
            place_ = core.ChangeSet(model)
            place_.set_local(wall.ObjectPlacement, core._cs_axes(None))
            box, vol, guid = world(wall), volume(wall), wall.GlobalId
            self.apply(model, {"tool": "rebuild_as_extrusion", "ids": [wall.id()]})
            body = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Body")
            self.assertEqual([body.Items[0].is_a(), body.Items[0].SweptArea.is_a(), wall.GlobalId], ["IfcExtrudedAreaSolid", "IfcRectangleProfileDef", guid])
            for a, b in zip(world(wall), box):
                self.assertAlmostEqual(a, b, 2)
            self.assertAlmostEqual(volume(wall), vol, 4)
            self.assertFalse(model.by_type("IfcFacetedBrep"))
            self.valid(model)
            self.apply(model, {"tool": "edit_element", "id": guid, "height": 2.5})  # the tools read it as a wall of create_wall's form
            self.assertAlmostEqual(world(wall)[5], 2.5, 3)

    def test_layers_are_never_guessed(self):
        for schema, model in self.each(LAYERED, {**WALL, "type": "new-1"}):
            wall = named(model, "W")
            usage = el.get_material(wall, should_inherit=False)
            for r in [r for r in wall.HasAssociations if r.is_a("IfcRelAssociatesMaterial")]:
                model.remove(r)
            model.remove(usage)
            facets(model, wall)
            cs = self.apply(model, {"tool": "rebuild_as_extrusion", "ids": [wall.id()]})
            self.assertIn("first_layer", cs.repairs[0]["changed"][0]["layers"])
            self.assertFalse(model.by_type("IfcMaterialLayerSetUsage"))
            facets(model, wall)
            self.apply(model, {"tool": "rebuild_as_extrusion", "ids": [wall.id()], "first_layer": "left"})
            usage = el.get_material(wall, should_inherit=False)
            self.assertEqual([usage.is_a(), usage.LayerSetDirection, usage.DirectionSense], ["IfcMaterialLayerSetUsage", "AXIS2", "NEGATIVE"])
            self.valid(model)

    def test_shape_of_the_type(self):
        column = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C1", "at": [2, 2], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3}}
        for schema, model in self.each(column, {**column, "name": "C2", "at": [5, 2]}):
            c1, c2 = named(model, "C1"), named(model, "C2")
            facets(model, c1)
            body, old = c1.Representation.Representations[0], [c1.Representation, c2.Representation, c2.Representation.Representations[0]]
            o = model.createIfcCartesianPoint([0.0, 0.0, 0.0])
            source = model.createIfcRepresentationMap(model.createIfcAxis2Placement3D(o), body)
            for c in (c1, c2):
                item = model.createIfcMappedItem(source, model.createIfcCartesianTransformationOperator3D(None, None, o))
                c.Representation = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(body.ContextOfItems, "Body", "MappedRepresentation", [item])])
            for x in old:
                model.remove(x)
            boxes = [world(c) for c in (c1, c2)]
            self.apply(model, {"tool": "rebuild_as_extrusion", "ids": [c1.id(), c2.id()]})
            self.assertEqual([world(c) for c in (c1, c2)], boxes)
            self.assertEqual(source.MappedRepresentation.Items[0].is_a(), "IfcExtrudedAreaSolid")
            self.valid(model)

    def test_wall_with_its_holes_drawn_in(self):
        steps = [WALL, {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                 {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 1.2, "height": 1, "sill": 0.8, "fill": "window", "name": "F"}]
        for schema, model in self.each(*steps):
            wall, door, window = named(model, "W"), named(model, "D"), named(model, "F")
            boxes, net = [world(x) for x in (wall, door, window)], volume(wall)
            facets(model, wall, holes=True)
            trial = ifcopenshell.file.from_string(model.to_string())  # without openings the holes stay in the outline
            self.apply(trial, {"tool": "rebuild_as_extrusion", "ids": [wall.GlobalId]})
            self.assertAlmostEqual(volume(named(trial, "W")), net, 4)
            self.valid(trial)
            cs = self.apply(model, {"tool": "rebuild_as_extrusion", "ids": [wall.GlobalId], "openings": True}, {"tool": "attach_fill", "ids": [door.id(), window.id()]})
            self.assertEqual([r["opening"] for r in cs.repairs[1]["changed"]], ["found", "found"])
            self.assertEqual([world(x) for x in (wall, door, window)], boxes)
            self.assertAlmostEqual(volume(wall), net, 4)
            self.valid(model)

    def test_slab_column_and_no_prism(self):
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 3], [3, 3], [3, 5], [0, 5]], "thickness": 0.25, "name": "S"}
        column = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C", "at": [2, 2], "rotation": 20, "shape": {"profile": "circle", "radius": 0.2, "depth": 3}}
        for schema, model in self.each(slab, column):
            s, c = named(model, "S"), named(model, "C")
            facets(model, s)
            facets(model, c)
            was = [(world(x), volume(x)) for x in (s, c)]
            step = {"tool": "rebuild_as_extrusion", "ids": [c.id()]}
            self.apply(model, {**step, "ids": [s.id(), c.id()]})
            for x, (box, vol) in zip((s, c), was):
                for a, b in zip(world(x), box):
                    self.assertAlmostEqual(a, b, 3)
                self.assertAlmostEqual(volume(x), vol, 4)
            self.valid(model)
            item = facets(model, c)
            for face in item.Outer.CfsFaces[::3]:  # every third side faces inward, as some programs write them (G450, 1.102.0)
                face.Bounds[0].Bound.Polygon = face.Bounds[0].Bound.Polygon[::-1]
            cs = self.apply(model, step)
            self.assertAlmostEqual(cs.repairs[0]["changed"][0]["volume"][0], was[1][1], 4)
            self.assertAlmostEqual(volume(c), was[1][1], 4)
            self.valid(model)
            item = facets(model, c)
            top = max(brep_points(item), key=lambda q: q.Coordinates[2])
            top.Coordinates = [q * 1.5 for q in top.Coordinates]
            self.refused(model, step, "prism")
            item.Outer.CfsFaces = item.Outer.CfsFaces[1:]
            self.refused(model, step, "closed")

    def test_points_faces_and_empty_shapes(self):
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 3], [0, 3]], "thickness": 0.25, "name": "S"}
        for schema, model in self.each(WALL, slab, NORTH):
            wall, void = named(model, "W"), named(model, "N")
            box = world(wall)
            item = facets(model, wall)
            loop = item.Outer.CfsFaces[0].Bounds[0].Bound
            loop.Polygon = [loop.Polygon[0], loop.Polygon[0], loop.Polygon[1], loop.Polygon[2]]
            for r in void.Representation.Representations:
                r.Items = []
            cs = self.apply(model, {"tool": "repair_geometry"})
            self.assertEqual([cs.repairs[0]["counts"]["points"], cs.repairs[0]["counts"]["representations"], void.Representation, len(loop.Polygon), world(wall)], [1, 2, None, 3, box])
            self.valid(model)
            self.assertEqual(self.apply(model, {"tool": "repair_geometry"}).repairs[0]["changed"], [])

    def test_triangles(self):
        model = self.model("IFC4", WALL)
        wall = named(model, "W")
        item = facets(model, wall, "tessellation")
        rows = [list(t) for t in item.CoordIndex]
        item.CoordIndex = rows + [[1, 1, 2]]
        cs = self.apply(model, {"tool": "repair_geometry", "ids": [wall.id()]})
        self.assertEqual([[list(t) for t in item.CoordIndex], cs.repairs[0]["counts"]["triangles"]], [rows, 1])
        self.valid(model)


class StackedTest(RepairTest):
    def test_walls(self):
        steps = [WALL, {**WALL, "storey": "Plan 2", "name": "Upper", "height": 2.8}, {"tool": "create_opening", "wall_id": "new-2", "offset": 2, "width": 1, "height": 1, "sill": 0.5, "fill": "window", "name": "F"}]
        for schema, model in self.each(*steps):
            low, up, window = named(model, "W"), named(model, "Upper"), named(model, "F")
            guid, gone, box, net = low.GlobalId, up.GlobalId, world(window), volume(low) + volume(up)
            cs = self.apply(model, {"tool": "merge_stacked", "ids": [up.id(), low.id()], "confirm": True})
            self.assertEqual([w.GlobalId for w in model.by_type("IfcWall")], [guid])
            self.assertEqual([world(low)[2], world(low)[5], world(window)], [0.0, 5.8, box])
            self.assertAlmostEqual(volume(low), net, 4)
            self.assertEqual(window.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement, low)
            self.assertIn(gone, [d["guid"] for d in cs.deleted])
            self.valid(model)

    def test_columns_and_refusals(self):
        column = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C1", "at": [2, 2], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3}}
        for schema, model in self.each(column, {**column, "storey": "Plan 2", "name": "C2"}, {**column, "at": [2.1, 2], "storey": "Plan 2", "name": "Beside"}, WALL):
            step = {"tool": "merge_stacked", "confirm": True}
            ids = {n: named(model, n).id() for n in ("C1", "C2", "Beside", "W")}
            for pair, why in ((("C1", "Beside"), "outline"), (("C1", "W"), "class"), (("C1", "C1"), "two")):
                self.refused(model, {**step, "ids": [ids[p] for p in pair]}, why)
            self.apply(model, {**step, "ids": [ids["C1"], ids["C2"]]})
            self.assertEqual([world(named(model, "C1"))[5], len(model.by_type("IfcColumn"))], [6.0, 2])
            self.valid(model)


if __name__ == "__main__":
    unittest.main()
