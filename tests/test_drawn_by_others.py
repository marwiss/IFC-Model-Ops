# SPDX-License-Identifier: AGPL-3.0-or-later
"""Slabs, doors and windows drawn as other programs draw them (1.173.0). The models are made here and are nobody's: a slab is made by create_slab and
its shape is then written another way, the same in space, as Revit and ArchiCAD write theirs."""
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
import ifcopenshell.geom  # noqa: E402
from test_core import base_model  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}
ELL = [[0, 0], [8, 0], [8, 3], [5, 3], [5, 6], [0, 6]]
BOX = [[1, 2], [7, 2], [7, 6], [1, 6]]
ROUND = [[0, 0], [6, 0, 7, 2], [6, 4], [0, 4]]  # an arc, so that a mirrored outline would show
FORMS = ("down", "down again", "up under", "straight down")


def measured(e):
    """(volume, box) of an element's body in the world, by the geometry kernel."""
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(s, e).geometry
    v = [shape.verts[i:i + 3] for i in range(0, len(shape.verts), 3)]
    vol = sum(v[a][0] * (v[b][1] * v[c][2] - v[b][2] * v[c][1]) - v[a][1] * (v[b][0] * v[c][2] - v[b][2] * v[c][0]) + v[a][2] * (v[b][0] * v[c][1] - v[b][1] * v[c][0])
              for a, b, c in zip(*[iter(shape.faces)] * 3)) / 6.0
    return round(vol, 4), [round(f(p[k] for p in v), 4) + 0.0 for f in (min, max) for k in range(3)]


def item_of(e):
    return next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]


def written(m, slab, form):
    """The slab's solid in one of FORMS: its profile's z axis down and extruded along it (Revit's floors), the same with the profile's x axis
    turned, down with the extrusion against it (Revit's floors with holes), or up with the extrusion down."""
    item, d = item_of(slab), float(item_of(slab).Depth)
    x, y, z = [float(c) for c in item.Position.Location.Coordinates]
    up, flipped = form in ("up under", "straight down"), form != "straight down"
    turn = {"down": 0.0, "down again": 0.7, "up under": 0.0, "straight down": 0.0}[form]
    ax = (math.cos(turn), math.sin(turn), 0.0)
    ay = tuple(-c for c in (-ax[1], ax[0], 0.0)) if flipped else (-ax[1], ax[0], 0.0)
    into = lambda c: (c[0] * ax[0] + c[1] * ax[1], c[0] * ay[0] + c[1] * ay[1])  # noqa: E731
    p = item.SweptArea
    rings = [core._cs_moved(core._cs_hole_corners(c), lambda u, v: into((u, v))) for c in [p.OuterCurve, *(getattr(p, "InnerCurves", None) or ())]]
    cs = core.ChangeSet(m)
    item.SweptArea = cs.holed_profile(cs.outline_curve(rings[0]), [cs.hole_curve(r) for r in rings[1:]])
    down = m.createIfcDirection((0.0, 0.0, -1.0))
    item.Position = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((x, y, z if form == "up under" else z + d)), down if flipped else m.createIfcDirection((0.0, 0.0, 1.0)), m.createIfcDirection(ax))
    item.ExtrudedDirection = down if up else m.createIfcDirection((0.0, 0.0, 1.0))  # one direction for both, as Revit shares them
    return slab


def boxed(m, slab, outline):
    """A slab's profile as an IfcRectangleProfileDef about its middle, its solid downwards, as Revit writes a floor of four corners."""
    item, d = item_of(slab), float(item_of(slab).Depth)
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    z = float(item.Position.Location.Coordinates[2])
    at = m.createIfcAxis2Placement2D(m.createIfcCartesianPoint((0.0, 0.0)), m.createIfcDirection((0.0, 1.0)))
    item.SweptArea = m.createIfcRectangleProfileDef("AREA", "Floor", at, float(max(ys) - min(ys)), float(max(xs) - min(xs)))
    item.Position = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint(((max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0, z + d)), m.createIfcDirection((0.0, 0.0, -1.0)), m.createIfcDirection((1.0, 0.0, 0.0)))
    return slab


class Slabs(unittest.TestCase):
    def slab(self, outline, form, schema="IFC4", **more):
        """(model, change set, slab, what it measures): a slab as create_slab draws it, then written in another form; the same in space."""
        m = base_model(schema)
        cs = core.ChangeSet(m)
        cs.apply([STOREYS, dict({"tool": "create_slab", "storey": "Plan 2", "outline": outline, "thickness": 0.2, "name": "Floor"}, **more)])
        slab = cs.refs["new-1"]
        was = measured(slab)
        boxed(m, slab, outline) if form == "box" else written(m, slab, form)
        self.assertEqual(measured(slab), was, "the same slab in space: " + form)
        return m, core.ChangeSet(m), slab, was

    def sound(self, cs):
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_thickness_keeps_the_top(self):
        for schema in SCHEMAS:
            for form in FORMS:
                m, cs, slab, (vol, box) = self.slab(ROUND, form, schema)
                n = len(list(m))
                cs.apply([{"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.3}])
                got, now = measured(slab)
                self.assertAlmostEqual(got, vol * 1.5, 2, (schema, form))
                self.assertEqual(now[:2] + now[3:], box[:2] + box[3:], (schema, form))
                self.assertAlmostEqual(now[2], box[2] - 0.1, 4)
                self.assertLess(len(list(m)) - n, 40, "nothing left over")
                self.sound(cs)

    def test_outline_top_and_box(self):
        for form in FORMS + ("box",):
            _, cs, slab, _ = self.slab(BOX, form)
            cs.apply([{"tool": "edit_element", "id": slab.GlobalId, "outline": ELL}])
            self.assertEqual(measured(slab)[1], [0.0, 0.0, 2.8, 8.0, 6.0, 3.0], form)
            self.assertAlmostEqual(measured(slab)[0], 39 * 0.2, 3, form)
            cs.apply([{"tool": "edit_element", "id": slab.GlobalId, "top": 0.5}])
            self.assertEqual(measured(slab)[1][5], 3.5, form)
            self.assertAlmostEqual(cs.parameters(slab)["thickness"], 0.2)
            self.sound(cs)

    def test_read_as_it_lies(self):
        for form in FORMS + ("box",):
            _, cs, slab, _ = self.slab(BOX, form)
            got = cs.parameters(slab)
            self.assertEqual(sorted(tuple(round(c, 6) + 0.0 for c in p) for p in got["outline"]), sorted(map(tuple, BOX)), form)
            self.assertAlmostEqual(got["thickness"], 0.2)
            self.assertAlmostEqual(got["top"], 0.0)

    def test_a_name_leaves_the_form(self):
        _, cs, slab, _ = self.slab(ELL, "down")
        was = str(item_of(slab)).upper()
        cs.apply([{"tool": "edit_element", "id": slab.GlobalId, "name": "Bottenplatta"}])
        self.assertEqual(str(item_of(slab)).upper(), was)

    def test_split(self):
        for schema in SCHEMAS:
            for form in FORMS + ("box",):
                outline = BOX if form == "box" else ELL
                m, cs, slab, (vol, box) = self.slab(outline, form, schema)
                cs.apply([{"tool": "split_slab", "id": slab.GlobalId, "line": [[2, -1], [2, 7]]}])
                new = next(s for s in m.by_type("IfcSlab") if s != slab)
                a, b = measured(slab), measured(new)
                self.assertAlmostEqual(a[0] + b[0], vol, 3, (schema, form))
                self.assertEqual((a[1][0], b[1][3], a[1][5], b[1][5]), (2.0, 2.0, box[5], box[5]), (schema, form))
                self.sound(cs)

    def test_holes_of_the_profile_stay(self):
        middles = lambda cs, e: sorted(round((min(p[0] for p in h) + max(p[0] for p in h)) / 2, 3) for h in map(core._cs_chords, cs.parameters(e)["holes"]))  # noqa: E731
        for form in FORMS:
            m, cs, slab, _ = self.slab(ELL, "straight down")
            item = item_of(slab)
            item.SweptArea = m.createIfcArbitraryProfileDefWithVoids("AREA", None, item.SweptArea.OuterCurve, [cs.outline_curve([(1.0, 1.0), (2.0, 1.0), (2.0, 1.5), (1.0, 1.5)]), cs.hole_curve([(3.5, 1.0, 4.0, 1.5), (3.5, 2.0, 3.0, 1.5)])])
            z = float(item.Position.Location.Coordinates[2]) - float(item.Depth)
            item.Position, item.ExtrudedDirection = cs.axis3(0, 0, z), cs.direction(0, 0, 1)
            was = measured(slab)
            written(m, slab, form)
            self.assertEqual(measured(slab), was)
            cs.apply([{"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.4}])
            self.assertAlmostEqual(measured(slab)[0], was[0] * 2, 3, form)
            self.assertEqual(middles(cs, slab), [1.5, 3.5], form)
            cs.apply([{"tool": "mirror_elements", "ids": [slab.GlobalId], "start": [4, 0], "end": [4, 6]}])
            self.assertEqual(middles(cs, slab), [4.5, 6.5], form)
            self.assertAlmostEqual(measured(slab)[0], was[0] * 2, 3, form)
            self.sound(cs)

    def test_slope_falls_and_the_wall_under(self):
        for form in FORMS + ("box",):
            m, cs, slab, _ = self.slab(BOX, form)
            cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [2, 3], "end": [6, 3], "thickness": 0.2, "height": 2.0, "name": "W"}])
            cs.apply([{"tool": "extend_walls", "ids": [cs.refs["new-1"].GlobalId], "to": slab.GlobalId}])
            self.assertAlmostEqual(measured(cs.refs["new-1"])[1][5], 2.8, 4, form)
            for step in ({"slope": {"direction": 0, "angle": 5, "rise": None, "at": None}}, {"falls": {"drains": [[4, 4]], "fall": 2}}):
                m, cs, slab, (_, box) = self.slab(BOX, form)
                cs.apply([dict({"tool": "edit_element", "id": slab.GlobalId}, **step)])
                got = measured(slab)[1]
                self.assertEqual([got[0], got[1], got[3], got[4]], [box[0], box[1], box[3], box[4]], (form, step))
                self.sound(cs)

    def test_why_not(self):
        """What is no outline extruded is refused with what it is, and the slab is as it was."""
        def loose(m, item):  # a box as faces
            p = [m.createIfcCartesianPoint((a, b, c)) for c in (-0.2, 0.0) for a, b in ((1.0, 2.0), (7.0, 2.0), (7.0, 6.0), (1.0, 6.0))]
            rings = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
            return m.createIfcFacetedBrep(m.createIfcClosedShell([m.createIfcFace([m.createIfcFaceOuterBound(m.createIfcPolyLoop([p[i] for i in r]), True)]) for r in rings]))

        def cut(m, item):
            plane = m.createIfcPlane(m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((4.0, 0.0, 0.0)), m.createIfcDirection((1.0, 0.0, 0.0)), m.createIfcDirection((0.0, 1.0, 0.0))))
            return m.createIfcBooleanClippingResult("DIFFERENCE", item, m.createIfcHalfSpaceSolid(plane, False))

        def turned(axis):
            def way(m, item):
                item.Position = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), m.createIfcDirection(axis), m.createIfcDirection((1.0, 0.0, 0.0)))
                return item
            return way

        leaning, standing = turned((0.0, -0.2, 0.98)), turned((0.0, -1.0, 0.0))  # the first as ArchiCAD draws the slabs of a roof
        for make, words in ((loose, "only faces (IfcFacetedBrep)"), (cut, "then cut (IfcBooleanClippingResult)"), (leaning, "at right angles to it"), (standing, "stands on edge")):
            for step in ({"tool": "edit_element", "thickness": 0.3}, {"tool": "split_slab", "line": [[4, 0], [4, 9]]}):
                m, cs, slab, _ = self.slab(BOX, "straight down")
                rep = next(r for r in slab.Representation.Representations if r.RepresentationIdentifier == "Body")
                rep.Items = [make(m, rep.Items[0])]
                was = measured(slab)
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict(step, id=slab.GlobalId)])
                self.assertIn(words, str(caught.exception))
                self.assertIn("draw it anew with create_slab", str(caught.exception))
                self.assertEqual(measured(slab), was)


def loop_box(m, x0, x1, y0, y1, z0, z1, split=False):
    """A box as an IfcFacetedBrep, its faces in triangles with split."""
    p = {(i, j, k): m.createIfcCartesianPoint((float(x), float(y), float(z))) for i, x in enumerate((x0, x1)) for j, y in enumerate((y0, y1)) for k, z in enumerate((z0, z1))}
    quads = [[(0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)], [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)], [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
             [(0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)], [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)], [(1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)]]
    rings = [r for q in quads for r in ([[q[0], q[1], q[2]], [q[0], q[2], q[3]]] if split else [q])]
    return m.createIfcFacetedBrep(m.createIfcClosedShell([m.createIfcFace([m.createIfcFaceOuterBound(m.createIfcPolyLoop([p[c] for c in r]), True)]) for r in rings]))


def across(m, ring, holes, x, y, z, depth):
    """An outline in the wall's plane extruded across it, as Revit draws a frame: its position's axes are x, -z and y."""
    line = lambda r: m.createIfcPolyline([m.createIfcCartesianPoint((float(a), float(b))) for a, b in r + r[:1]])  # noqa: E731
    profile = m.createIfcArbitraryProfileDefWithVoids("AREA", None, line(ring), [line(h) for h in holes]) if holes else m.createIfcArbitraryClosedProfileDef("AREA", None, line(ring))
    at = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((float(x), float(y), float(z))), m.createIfcDirection((0.0, 1.0, 0.0)), m.createIfcDirection((1.0, 0.0, 0.0)))
    return m.createIfcExtrudedAreaSolid(profile, at, m.createIfcDirection((0.0, 0.0, 1.0)), float(depth))


def rect(w, h):
    return [(-w / 2.0, -h / 2.0), (w / 2.0, -h / 2.0), (w / 2.0, h / 2.0), (-w / 2.0, h / 2.0)]


class Fills(unittest.TestCase):
    """A wall 0.3 m thick from [0, 0] to [10, 0] with doors and windows 1.0 m wide at offsets 1, 3 and 5, as two programs draw them. Revit's way: the opening one rectangle
    extruded across the wall, the type's frame outlines extruded across it and its pane a standing rectangle, from the opening's corner. ArchiCAD's way: the opening
    the same rectangle twice and its box, the type's shape faces about its middle, moved there by the mapped item, and each window its own box, which its type shows."""

    def house(self, way, kind="window", schema="IFC4", w=1.0, h=1.2, sill=0.9, name=None, turned=False):
        m = base_model(schema)
        cs = core.ChangeSet(m)
        cs.apply([STOREYS])
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [10, 0], "thickness": 0.3, "height": 2.7, "name": "W"}])
        wall = next(iter(m.by_type("IfcWall")))
        cs.apply([{"tool": "create_opening", "wall_id": wall.GlobalId, "offset": o, "width": w, "height": h, "sill": sill, "fill": kind, "name": "%s:F%d" % (name or "Fast", o)} for o in (1, 3, 5)])
        body = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Body")
        ctx = body.ContextOfItems
        cls = {"window": "IfcWindow", "door": "IfcDoor"}[kind]
        fills = sorted(m.by_type(cls), key=lambda x: x.Name)
        old = schema == "IFC2X3"
        typ = m.create_entity(cls + ("Style" if old else "Type"), GlobalId=ifcopenshell.guid.new(), OwnerHistory=wall.OwnerHistory, Name=name or "Fast",
                              **({"OperationType": "NOTDEFINED", "ConstructionType": "NOTDEFINED", "ParameterTakesPrecedence": False, "Sizeable": False} if old
                                 else dict({"PredefinedType": cls[3:].upper(), "ParameterTakesPrecedence": False}, **{"PartitioningType" if kind == "window" else "OperationType": "NOTDEFINED"})))
        typ.Tag = "4711"
        if way == "revit":
            body.Items[0].SweptArea = m.createIfcRectangleProfileDef("AREA", None, m.createIfcAxis2Placement2D(m.createIfcCartesianPoint((5.0, 0.0)), m.createIfcDirection((-1.0, 0.0))), 10.0, 0.3)
            f = 0.06
            items = [across(m, rect(w, h), [rect(w - 2 * f, h - 2 * f)], w / 2.0, 0.0, h / 2.0, 0.1),
                     m.createIfcExtrudedAreaSolid(m.createIfcRectangleProfileDef("AREA", None, m.createIfcAxis2Placement2D(m.createIfcCartesianPoint((0.0, 0.0)), None), 0.02, w - 2 * f),
                                                  m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((w / 2.0, 0.05, f)), m.createIfcDirection((0.0, 0.0, 1.0)), m.createIfcDirection((0.0, -1.0, 0.0))),
                                                  m.createIfcDirection((0.0, 0.0, 1.0)), h - 2 * f)]
            shift = 0.0
        else:
            a, b, f = -w / 2.0, w / 2.0, 0.05
            items = [loop_box(m, a, a + f, 0, 0.1, 0, h), loop_box(m, b - f, b, 0, 0.1, 0, h, True), loop_box(m, a + f, b - f, 0, 0.1, 0, f), loop_box(m, a + f, b - f, 0, 0.1, h - f, h),
                     loop_box(m, a + f, b - f, 0.04, 0.06, f, h - f, True)]
            if kind == "door":
                items.append(loop_box(m, b - 0.15, b - 0.1, -0.04, 0.14, 1.0, 1.03))  # its handle
            shift = w / 2.0
        rep = m.createIfcShapeRepresentation(ctx, "Body", "SweptSolid" if way == "revit" else "Brep", items)
        style = m.createIfcSurfaceStyle("Frame", "BOTH", [m.createIfcSurfaceStyleRendering(m.createIfcColourRgb(None, 0.5, 0.3, 0.1), 0.0, None, None, None, None, None, None, "FLAT")])
        m.createIfcStyledItem(items[0], [m.createIfcPresentationStyleAssignment([style])] if old else [style], None)
        rmap = m.createIfcRepresentationMap(m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None), rep)
        maps = [rmap]
        for x in fills:
            o = x.FillsVoids[0].RelatingOpeningElement
            middle = lambda: m.createIfcAxis2Placement2D(m.createIfcCartesianPoint((w / 2.0, 0.0)), None)  # noqa: E731
            cut = lambda s: m.createIfcExtrudedAreaSolid(m.createIfcRectangleProfileDef("AREA", None, middle(), w, h), m.createIfcAxis2Placement3D(  # noqa: E731
                m.createIfcCartesianPoint((0.0, 0.2 * s, h / 2.0)), m.createIfcDirection((0.0, float(s), 0.0)), m.createIfcDirection((1.0, 0.0, 0.0))), m.createIfcDirection((0.0, 0.0, -1.0)), 0.4)
            reps = [m.createIfcShapeRepresentation(ctx, "Body", "SweptSolid", [cut(1)] + ([cut(-1)] if way != "revit" else []))]
            if way != "revit":
                reps.append(m.createIfcShapeRepresentation(ctx, "Box", "BoundingBox", [m.createIfcBoundingBox(m.createIfcCartesianPoint((0.0, -0.2, 0.0)), w, 0.4, h)]))
            o.Representation = m.createIfcProductDefinitionShape(None, None, reps)
            if turned:  # hung from the other side
                pl = x.ObjectPlacement.RelativePlacement
                pl.Location, pl.Axis, pl.RefDirection = m.createIfcCartesianPoint((w, 0.0, 0.0)), m.createIfcDirection((0.0, 0.0, 1.0)), m.createIfcDirection((-1.0, 0.0, 0.0))
            target = m.createIfcCartesianTransformationOperator3D(None, None, m.createIfcCartesianPoint((shift, 0.0, 0.0)), None, None)
            mine = [m.createIfcShapeRepresentation(ctx, "Body", "MappedRepresentation", [m.createIfcMappedItem(rmap, target)])]
            if way != "revit":
                mine.append(m.createIfcShapeRepresentation(ctx, "Box", "BoundingBox", [m.createIfcBoundingBox(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), w, 0.1, h)]))
                maps.append(m.createIfcRepresentationMap(m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None), mine[1]))
            x.Representation = m.createIfcProductDefinitionShape(None, None, mine)
        typ.RepresentationMaps = maps
        m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=wall.OwnerHistory, RelatedObjects=fills, RelatingType=typ)
        for r in [r for r in m.by_type("IfcShapeRepresentation") if not m.get_total_inverses(r)]:
            cs.drop(r, keep=[r.ContextOfItems])
        for sh in [x for x in m.by_type("IfcProductDefinitionShape") if not m.get_total_inverses(x)]:
            cs.drop(sh, keep=[ctx])
        return m, core.ChangeSet(m), wall, fills, typ

    def box(self, e):
        return measured(e)[1]

    def solid(self, e):
        """An element's own box and volume, not cut by anything."""
        s = ifcopenshell.geom.settings()
        s.set("use-world-coords", True)
        s.set("disable-opening-subtractions", True)
        v = ifcopenshell.geom.create_shape(s, e).geometry.verts
        return [round(f(v[k::3]), 4) + 0.0 for f in (min, max) for k in range(3)]

    def test_width_and_height(self):
        """It grows from its corner nearest the wall's start, its hole with it; the frame keeps its size; the others of the type and the type stay."""
        import ifcopenshell.util.element as el
        for schema in SCHEMAS:
            for way in ("revit", "archicad"):
                for turned in (False, True):
                    case = schema, way, turned
                    m, cs, wall, (a, b, c), typ = self.house(way, schema=schema, turned=turned)
                    for e in m.by_type("IfcShapeRepresentation"):
                        self.assertTrue(m.get_total_inverses(e))
                    was, stood, vol, others = self.box(b), self.box(a), measured(wall)[0], [measured(x) for x in (a, c)]
                    self.assertEqual((was[0], was[2], was[3], was[5]), (3.0, 0.9, 4.0, 2.1), case)
                    cs.apply([{"tool": "edit_element", "id": b.GlobalId, "width": 1.5, "height": 1.4}])
                    now, hole = self.box(b), self.solid(b.FillsVoids[0].RelatingOpeningElement)
                    self.assertEqual(now, [3.0, was[1], 0.9, 4.5, was[4], 2.3], case)
                    self.assertEqual([hole[k] for k in (0, 2, 3, 5)], [3.0, 0.9, 4.5, 2.3], case)
                    self.assertEqual((b.OverallWidth, b.OverallHeight, a.OverallWidth), (1.5, 1.4, 1.0))
                    self.assertAlmostEqual(vol - measured(wall)[0], (1.5 * 1.4 - 1.2) * 0.3, 3, case)
                    self.assertEqual([measured(x) for x in (a, c)], others, case)
                    new = el.get_type(b)
                    self.assertNotEqual(new, typ)
                    self.assertEqual((sorted(x.id() for x in el.get_types(typ)), typ.Name, new.Name, new.Tag), ([a.id(), c.id()], "Fast", "Fast (1500 x 1400)", None), case)
                    xs = sorted({round(p[0], 4) for r in core._cs_bodies(b) for i in r.Items for p in core._cs_item_points(i)})
                    self.assertAlmostEqual(xs[1] - xs[0], 0.06 if way == "revit" else 0.05, 4, "the frame is as wide as it was")
                    self.assertTrue(core._cs_bodies(b)[0].Items[0].MappingSource.MappedRepresentation.Items[0].StyledByItem, "its colour came along")
                    self.assertEqual(cs.findings()[1], 0, (case, cs.findings()[0][:4]))
                    self.assertTrue(any("2 more of its own size, which stay" in n for n in cs.notes), cs.notes)
                    for e in m.by_type("IfcRepresentationMap") + m.by_type("IfcShapeRepresentation"):
                        self.assertTrue(m.get_total_inverses(e), "nothing is left over")
                    self.assertEqual(stood, self.box(a))

    def test_the_type_when_it_is_alone_or_alike(self):
        """Two windows made the same size are of one type; the last of a type takes the type with it, or goes over to one that is alike."""
        import ifcopenshell.util.element as el
        for way in ("revit", "archicad"):
            m, cs, _, (a, b, c), typ = self.house(way, name="Fast 1000 x 1200mm")
            n = len(m.by_type("IfcWindowType"))
            cs.apply([{"tool": "edit_element", "id": x.GlobalId, "width": 1.25} for x in (a, b)])
            ta, tb = el.get_type(a), el.get_type(b)
            self.assertEqual((ta.Name, a.Name, c.Name), ("Fast 1250 x 1200mm", "Fast 1250 x 1200mm:F1", "Fast 1000 x 1200mm:F5"))
            self.assertEqual((ta, len(m.by_type("IfcWindowType"))), (tb, n + 1), way)
            cs.apply([{"tool": "edit_element", "id": c.GlobalId, "height": 1.0}])
            self.assertEqual((el.get_type(c), typ.Name, c.Name), (typ, "Fast 1000 x 1000mm", "Fast 1000 x 1000mm:F5"))
            self.assertEqual(self.box(c)[2::3], [0.9, 1.9])
            self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:4])

    def test_a_type_of_several_sizes(self):
        """A type whose windows have several sizes, as ArchiCAD's have, stays the window's type and gets one more shape."""
        import ifcopenshell.util.element as el
        m, cs, _, (a, b, c), typ = self.house("archicad")
        a.OverallWidth = 1.1
        n = len(typ.RepresentationMaps)
        cs.apply([{"tool": "edit_element", "id": b.GlobalId, "width": 1.3}])
        self.assertEqual((el.get_type(b), len(typ.RepresentationMaps), len(m.by_type("IfcWindowType"))), (typ, n + 1, 1))
        self.assertEqual((self.box(b)[0::3], self.box(c)[0::3]), ([3.0, 4.3], [5.0, 6.0]))

    def test_a_door_keeps_its_handle(self):
        for turned in (False, True):
            m, cs, _, (a, b, c), typ = self.house("archicad", "door", h=2.1, sill=0.0, turned=turned)
            z = lambda e: sorted({round(p[2], 4) for r in core._cs_bodies(e) for i in r.Items for p in core._cs_item_points(i)})  # noqa: E731
            cs.apply([{"tool": "edit_element", "id": b.GlobalId, "width": 0.9, "height": 2.3}])
            self.assertEqual(self.box(b)[0::3], [3.0, 3.9])
            self.assertEqual(z(b), [0.0, 0.05, 1.0, 1.03, 2.25, 2.3], "the handle is as high above the floor")
            self.assertEqual(z(a), [0.0, 0.05, 1.0, 1.03, 2.05, 2.1])

    def test_a_type_without_a_lining_depth(self):
        """A new door of another program's type stands in its opening and within the wall, on both sides, also when the shape lies about its middle or is deeper than the wall."""
        for way in ("revit", "archicad"):
            for y0, y1, want in ((None, None, None), (-0.3, -0.2, None), (-0.05, 0.35, (-0.2, 0.2))):
                m, cs, wall, fills, typ = self.house(way, "door", h=2.1, sill=0.0)
                items = typ.RepresentationMaps[0].MappedRepresentation
                if y0 is not None:
                    x0 = 0.0 if way == "revit" else -0.5
                    items.Items = [loop_box(m, x0, x0 + 1.0, y0, y1, 0, 2.1)]
                    if y0 == -0.3 and way == "archicad":  # a lining that is told, with the shape beside it
                        typ.HasPropertySets = [m.create_entity("IfcDoorLiningProperties", GlobalId=ifcopenshell.guid.new(), Name="L", LiningDepth=0.1)]
                        items.Items = [loop_box(m, x0, x0 + 1.0, 0.3, 0.4, 0, 2.1)]
                for side in ("left", "right"):
                    cs.apply([{"tool": "create_opening", "wall_id": wall.GlobalId, "offset": 7 if side == "left" else 8.5, "width": None, "height": None, "sill": 0, "fill": "door", "name": side, "type": typ.GlobalId, "side": side}])
                    new = next(x for x in m.by_type("IfcDoor") if x.Name == side)
                    got = self.box(new)
                    self.assertEqual(got[0::3], [7.0, 8.0] if side == "left" else [8.5, 9.5], (way, side, y0))
                    if want is not None:
                        self.assertEqual((got[1], got[4]), want, (way, side))
                    else:
                        self.assertEqual(got[4] if side == "left" else got[1], 0.15 if side == "left" else -0.15, (way, side, y0))
                        self.assertTrue(got[1] >= -0.15 and got[4] <= 0.15, (way, side, y0, got))

    def test_a_type_drawn_anew(self):
        """edit_fill_type draws a type from the opening's side: one whose shape lies about its middle, or whose windows have several sizes, is refused, not laid beside its openings."""
        step = {"tool": "edit_fill_type", "partitioning": "SINGLE_PANEL", "lining_depth": 0.1}
        m, cs, _, (a, b, c), typ = self.house("revit")
        was = self.box(b)
        cs.apply([dict(step, type=typ.GlobalId)])
        self.assertEqual(self.box(b)[0::3], [3.0, 4.0])
        self.assertEqual(self.box(b)[4], was[4])  # and its face in the wall where it was
        for way, words in (("archicad", "about its middle"), ("revit", "have 2 sizes")):
            m, cs, _, (a, b, c), typ = self.house(way)
            if way == "revit":
                a.OverallWidth = 1.1
            was = self.box(b)
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([dict(step, type=typ.GlobalId)])
            self.assertIn(words, str(caught.exception))
            self.assertEqual(self.box(b), was)

    def test_offset_and_sill(self):
        m, cs, _, (a, b, c), typ = self.house("revit")
        self.assertEqual({k: v for k, v in cs.parameters(b).items() if k in ("offset", "width", "height", "sill")}, {"offset": 3.0, "width": 1.0, "height": 1.2, "sill": 0.9})
        cs.apply([{"tool": "edit_element", "id": b.GlobalId, "offset": 2.8, "width": 1.4, "sill": 0.6}])
        self.assertEqual((self.box(b)[0::3], self.box(b)[2::3]), ([2.8, 4.2], [0.6, 1.8]))
        self.assertEqual(self.solid(b.FillsVoids[0].RelatingOpeningElement)[0::3], [2.8, 4.2])

    def test_its_own_size(self):
        """A door or window that says another size than its hole is read as edit_element takes it, and a refusal says what was given; the opening keeps the hole's."""
        for schema in SCHEMAS:
            for way in ("revit", "archicad"):
                for kind, h, sill in (("window", 1.2, 0.9), ("door", 2.1, 0.0)):
                    case = schema, way, kind
                    m, cs, _, (a, b, c), typ = self.house(way, kind, schema, h=h, sill=sill)
                    hole = b.FillsVoids[0].RelatingOpeningElement
                    for x in (a, b, c):
                        x.OverallWidth, x.OverallHeight = 0.9, h - 0.1
                    size = lambda e: tuple(cs.parameters(e)[k] for k in ("offset", "width", "height", "sill"))  # noqa: E731
                    self.assertEqual((size(b), size(hole)), ((3.0, 0.9, round(h - 0.1, 6), sill), (3.0, 1.0, h, sill)), case)
                    was = self.box(b)
                    cs.apply([dict({"tool": "edit_element", "id": b.GlobalId}, **{k: cs.parameters(b)[k] for k in ("offset", "width", "height", "sill")})])
                    self.assertEqual(self.box(b), was, "what is read and given back changes nothing")
                    cs.apply([{"tool": "edit_element", "id": b.GlobalId, "width": 1.1, "height": h}])
                    self.assertEqual((size(b), size(hole)), ((3.0, 1.1, h, sill), (3.0, 1.2, round(h + 0.1, 6), sill)), case)
                    self.assertEqual((round(b.OverallWidth, 6), round(b.OverallHeight, 6)), (1.1, h), case)
                    least = {}
                    for e in (a, a.FillsVoids[0].RelatingOpeningElement):
                        with self.assertRaises(core.ModelOpsError) as caught:
                            cs.apply([{"tool": "edit_element", "id": e.GlobalId, "width": 0.06}])
                        self.assertIn("cannot be 0.06 m wide", str(caught.exception), case)
                        least[e == a] = float(str(caught.exception).split("more than ")[1].split(" m")[0])
                    self.assertAlmostEqual(least[False] - least[True], 0.1, 3, case)
                    cs.apply([{"tool": "edit_element", "id": a.GlobalId, "width": least[True] + 0.001}])  # and what it says is enough is
                    self.assertAlmostEqual(cs.parameters(a)["width"], least[True] + 0.001, 6, case)

    def test_no_with_the_reason(self):
        """What would become another form is refused, and so is what has no room."""
        def slanting(m, wall, x):
            rep = core._cs_bodies(x)[0].Items[0].MappingSource.MappedRepresentation
            rep.Items = list(rep.Items) + [across(m, [(-0.4, -0.5), (-0.36, -0.5), (0.4, 0.5), (0.36, 0.5)], [], 0.5, 0.02, 0.6, 0.02)]

        def round_top(m, wall, x):
            o = x.FillsVoids[0].RelatingOpeningElement
            o.Representation.Representations[0].Items[0].SweptArea = m.createIfcCircleProfileDef("AREA", None, m.createIfcAxis2Placement2D(m.createIfcCartesianPoint((0.5, 0.0)), None), 0.5)

        def in_a_slab(m, wall, x):
            rel = x.FillsVoids[0].RelatingOpeningElement.VoidsElements[0]
            rel.RelatingBuildingElement = m.create_entity("IfcRoof", GlobalId=ifcopenshell.guid.new(), OwnerHistory=wall.OwnerHistory, Name="R", ObjectPlacement=wall.ObjectPlacement)
        for change, step, words in ((slanting, {"width": 1.2}, "slanting or curved edge"), (round_top, {"width": 1.2}, "not rectangular"), (in_a_slab, {"width": 1.2}, "is in IfcRoof"),
                                    (None, {"width": 0.1}, "frame and lining keep their sizes"), (None, {"height": 3.0}, "beyond wall")):
            m, cs, wall, (a, b, c), typ = self.house("revit")
            if change is not None:
                change(m, wall, b)
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([dict({"tool": "edit_element", "id": b.GlobalId}, **step)])
            self.assertIn(words, str(caught.exception))
            self.assertEqual((b.OverallWidth, b.OverallHeight), (1.0, 1.2))

    def test_old_sizes_are_told(self):
        m, cs, _, (a, b, c), typ = self.house("revit")
        length = m.create_entity("IfcLengthMeasure", 1.0)
        typ.HasPropertySets = [m.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name="Others", HasProperties=[m.createIfcPropertySingleValue("Width", None, length, None)])]
        cs.apply([{"tool": "edit_element", "id": b.GlobalId, "width": 1.2}])
        self.assertTrue(any("Others.Width" in n for n in cs.notes), cs.notes)


if __name__ == "__main__":
    unittest.main()
