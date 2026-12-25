# SPDX-License-Identifier: AGPL-3.0-or-later
"""The measures of columns, beams, plates and footings, a wall's base and copied dimensions (edit_element, copy_elements), 1.59.0,
catalogue 1.50.0."""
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
from test_core import base_model, rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def house(schema):
    model = base_model(schema)
    run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None})
    return model


def run(model, *ops):
    """The steps on the model, finished as a change set."""
    cs = core.ChangeSet(model)
    cs.apply(list(ops))
    cs.finish()
    return cs


def element(schema, cls, shape, **fields):
    model = house(schema)
    cs = run(model, dict({"tool": "create_element", "ifc_class": cls, "at": [2, 3], "shape": shape}, **fields))
    e = model.by_id(cs.refs["new-1"].id())
    return model, e


def edit(model, e, **fields):
    """edit_element on e, which keeps its GlobalId; what get_parameters then reads."""
    guid = e.GlobalId
    run(model, dict({"tool": "edit_element", "id": guid}, **fields))
    assert model.by_guid(guid).id() == e.id()
    return core._ChangeSet(model).parameters(e)


def quantity(e, name):
    return next((v[name] for v in el.get_psets(e, qtos_only=True).values() if name in v), None)


def with_holes(model, e, *holes):
    """The element's outline given holes, as other programs write them: corners in metres in the profile's own plane, or (x, y, radius)."""
    solid = next(i for r in e.Representation.Representations if r.RepresentationIdentifier == "Body" for i in r.Items)
    s = 1.0 / core._ChangeSet(model).scale
    point = lambda x, y: model.createIfcCartesianPoint((float(x * s), float(y * s)))  # noqa: E731
    curves = []
    for h in holes:
        if isinstance(h, tuple):
            curves.append(model.createIfcCircle(model.createIfcAxis2Placement2D(point(*h[:2]), None), float(h[2] * s)))
        else:
            pts = [point(*p) for p in h]
            curves.append(model.createIfcPolyline(pts + pts[:1]))
    old = solid.SweptArea
    solid.SweptArea = model.createIfcArbitraryProfileDefWithVoids("AREA", None, old.OuterCurve, curves)
    model.remove(old)
    return solid


class HolesTest(unittest.TestCase):
    """An outline edited round the holes of its profile (1.127.0)."""
    SQUARE = [[1, 1], [2, 1], [2, 2], [1, 2]]

    def holds(self, model, e, solid, p, area, plan):
        """The holes lie where they did, in the file and in what get_parameters reads, and the volume is that between them."""
        self.assertEqual((solid.SweptArea.is_a(), len(solid.SweptArea.InnerCurves)), ("IfcArbitraryProfileDefWithVoids", 2))
        self.assertEqual([sorted(p["holes"][0]), len(p["holes"])], [sorted(plan), 2])
        self.assertAlmostEqual(p["holes"][1][0][0] + p["holes"][1][1][0], 2 * (plan[0][0] + 2.5))
        self.assertAlmostEqual(measure(e)[0], area, 2)
        self.assertAlmostEqual(quantity(e, "NetVolume"), area, 6)
        self.assertEqual(rule_errors(model), [])

    def refuses(self, model, e, words, **fields):
        before = model.to_string()
        with self.assertRaisesRegex(core.ModelOpsError, words):
            run(model, dict({"tool": "edit_element", "id": e.GlobalId}, **fields))
        self.assertEqual(model.to_string(), before)

    def test_plate(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, e = element(schema, "IfcPlate", {"profile": "polygon", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "depth": 0.1}, at=[0, 0])
                solid = with_holes(model, e, self.SQUARE, (3.5, 1.5, 0.5))
                round_ = 3.14159265 * 0.25
                now = core._ChangeSet(model).parameters(e)
                self.assertEqual(sorted(now["outline"]), [[0, 0], [0, 4], [6, 0], [6, 4]])
                p = edit(model, e, outline=[[0.5, 0.5], [7, 0], [6, 4], [0, 4]])
                self.assertEqual(p["outline"], [[0.5, 0.5], [7, 0], [6, 4], [0, 4]])
                self.holds(model, e, solid, p, (23.25 - 1 - round_) * 0.1, self.SQUARE)
                for outline, words in (([[1.5, 0], [6, 0], [6, 4], [1.5, 4]], "would come outside the new outline"), ([[1, 0], [6, 0], [6, 4], [1, 4]], "touch its edge"),
                                       ([[0, 0], [3.2, 0], [3.2, 4], [0, 4]], "the holes keep their places")):
                    self.refuses(model, e, words, outline=outline)
                p = edit(model, e, shape={"depth": 0.2})
                self.assertEqual(len(solid.SweptArea.InnerCurves), 2)

    def test_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2})
                e = model.by_id(cs.refs["new-1"].id())
                solid = with_holes(model, e, self.SQUARE, (3.5, 1.5, 0.5))
                p = edit(model, e, outline=[[0, 0], [8, 0], [8, 4], [0, 4]], thickness=0.3)
                self.assertEqual((p["thickness"], p["outline"][1]), (0.3, [8, 0]))
                self.holds(model, e, solid, p, (32 - 1 - 3.14159265 * 0.25) * 0.3, self.SQUARE)
                self.refuses(model, e, "would come outside", outline=[[1.5, 0], [8, 0], [8, 4], [1.5, 4]])

    def slab(self, schema="IFC4X3_ADD2", thickness=0.2, outline=((0, 0), (6, 0), (6, 4), (0, 4))):
        model = house(schema)
        cs = run(model, {"tool": "create_slab", "storey": "Plan 1", "outline": [list(p) for p in outline], "thickness": thickness})
        e = model.by_id(cs.refs["new-1"].id())
        return model, e, with_holes(model, e, self.SQUARE, (3.5, 1.5, 0.5))

    def round_area(self, p):
        """The area of the round hole, drawn in straight pieces."""
        ring = p["holes"][1]
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2

    def test_a_slab_with_holes_slopes(self):
        """Its holes keep their places and stay plumb (1.128.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, e, _ = self.slab(schema)
                p = edit(model, e, slope={"direction": 0, "angle": 10, "rise": None, "at": None})
                self.assertEqual((p["slope"]["angle"], sorted(p["holes"][0]), len(p["holes"])), (10, sorted(self.SQUARE), 2))
                left = 24 - 1 - self.round_area(p)
                self.assertAlmostEqual(left, 23 - 3.14159265 * 0.25, 1)
                self.assertAlmostEqual(measure(e)[0], left * 0.2 / math.cos(math.radians(10)), 4)
                self.assertEqual(rule_errors(model), [])
                p = edit(model, e, outline=[[0.5, 0.5], [8, 0], [8, 4], [0, 4]], thickness=0.3)
                self.assertEqual((p["thickness"], sorted(p["holes"][0]), len(p["holes"])), (0.3, sorted(self.SQUARE), 2))
                self.refuses(model, e, "would come outside", outline=[[1.5, 0], [8, 0], [8, 4], [1.5, 4]])
                p = edit(model, e, level=True)
                self.assertNotIn("slope", p)
                self.assertEqual((sorted(p["holes"][0]), len(p["holes"])), (sorted(self.SQUARE), 2))
                self.assertEqual(rule_errors(model), [])

    def test_falls_round_holes(self):
        for schema in SCHEMAS:
            for underside in ("level", "parallel"):
                for drains in ([[3, 3]], [[1.5, 3], [5, 3]], [[2.5, 0.8], [4.7, 2.5]]):  # the second pair has its ridge through the round hole
                    with self.subTest(schema=schema, underside=underside, drains=drains):
                        model, e, _ = self.slab(schema)
                        plain, f, _x = self.slab(schema)
                        with_ = {"drains": drains, "fall": None, "depth": 0.05, "underside": underside}
                        p = edit(model, e, falls=with_)
                        self.assertEqual((p["falls"]["depth"], p["falls"]["underside"], sorted(p["falls"]["drains"]), p["thickness"]), (0.05, underside, drains, 0.2))
                        self.assertEqual((sorted(p["holes"][0]) if len(p["holes"][0]) == 4 else sorted(p["holes"][1]), len(p["holes"])), (sorted(self.SQUARE), 2))
                        whole, _pts = measure(e)
                        self.assertAlmostEqual(whole, quantity(e, "NetVolume"), 5)
                        self.assertAlmostEqual(quantity(e, "GrossArea"), 23 - 3.14159265 * 0.25, 1)
                        if underside == "parallel":
                            self.assertAlmostEqual(whole, 0.2 * quantity(e, "GrossArea"), 6)
                        self.assertEqual(rule_errors(model), [])
                        q = edit(model, e, thickness=0.3)
                        self.assertEqual((q["thickness"], sorted(q["falls"]["drains"]), len(q["holes"])), (0.3, drains, 2))
                        q = edit(model, e, level=True)
                        self.assertNotIn("falls", q)
                        self.assertAlmostEqual(measure(e)[0], 0.3 * quantity(e, "GrossArea"), 5)
                        self.assertEqual(rule_errors(model), [])
        model, e, _ = self.slab()
        self.refuses(model, e, "drain 1 at .* lies in a hole of the slab", falls={"drains": [[1.5, 1.5]], "fall": None, "depth": 0.05, "underside": None})
        self.refuses(model, e, "drain 1 at .* lies in a hole of the slab", falls={"drains": [[2.02, 1.5]], "fall": None, "depth": 0.05, "underside": None})

    def test_mirrored_with_its_holes(self):
        for schema in SCHEMAS:
            for how in (None, {"slope": {"direction": 0, "angle": 10, "rise": None, "at": None}}, {"falls": {"drains": [[3, 3]], "fall": None, "depth": 0.05, "underside": None}}):
                with self.subTest(schema=schema, how=how):
                    model, e, _ = self.slab(schema)
                    if how:
                        edit(model, e, **how)
                    was, now = measure(e)[0], None
                    run(model, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [8, 0], "end": [8, 1]})
                    now = core._ChangeSet(model).parameters(e)
                    self.assertEqual({tuple(q) for q in now["outline"]}, {(10, 0), (10, 4), (16, 0), (16, 4)})
                    square, circle = sorted(now["holes"], key=lambda h: -max(q[0] for q in h))
                    self.assertEqual(sorted(square), [[14, 1], [14, 2], [15, 1], [15, 2]])
                    self.assertAlmostEqual((min(q[0] for q in circle) + max(q[0] for q in circle)) / 2, 12.5, 6)
                    self.assertAlmostEqual(measure(e)[0], was, 5)
                    self.assertEqual(rule_errors(model), [])

    def test_a_split_through_holes(self):
        model, e, _ = self.slab()
        before = model.to_string()
        with self.assertRaisesRegex(core.ModelOpsError, "one outline with holes, which a cut would open"):
            run(model, {"tool": "split_slab", "id": e.GlobalId, "line": [[3, -1], [3, 5]]})
        self.assertEqual(model.to_string(), before)

    def test_a_hole_that_cannot_be_read(self):
        model, e = element("IFC4X3_ADD2", "IfcPlate", {"profile": "polygon", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "depth": 0.1})
        solid = with_holes(model, e, (3, 2, 0.5))
        circle = solid.SweptArea.InnerCurves[0]
        solid.SweptArea.InnerCurves = [model.createIfcEllipse(model.createIfcAxis2Placement2D(model.createIfcCartesianPoint((3.0, 2.0)), None), 1.0, 0.5)]
        el.remove_deep2(model, circle)
        self.refuses(model, e, "whose form cannot be read", outline=[[0, 0], [7, 0], [7, 4], [0, 4]])


class ShapeTest(unittest.TestCase):
    def test_column(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, e = element(schema, "IfcColumn", {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3})
                before = len(list(model))
                p = edit(model, e, shape={"x": 0.5, "depth": 2.5}, base=0.5)
                self.assertEqual((p["kind"], p["shape"]["x"], p["shape"]["y"], p["shape"]["depth"], p["base"], p["along"]), ("shape", 0.5, 0.4, 2.5, 0.5, "z"))
                self.assertEqual(len(list(model)), before)
                pts = measure(e)[1]
                self.assertEqual((min(q[2] for q in pts), max(q[2] for q in pts)), (0.5, 3.0))
                self.assertEqual((min(q[0] for q in pts), max(q[0] for q in pts)), (1.75, 2.25))
                self.assertAlmostEqual(quantity(e, "GrossVolume"), 0.5, 6)
                p = edit(model, e, shape={"profile": "i", "x": 0.2, "y": 0.19, "wall": 0.0065, "flange": 0.01, "section": "HEA200"})
                self.assertEqual((p["shape"]["profile"], p["shape"]["section"], p["shape"]["depth"]), ("i", "HEA200", 2.5))
                p = edit(model, e, shape={"y": 0.24})
                self.assertEqual((p["shape"]["section"], p["shape"]["wall"], p["shape"]["y"]), (None, 0.0065, 0.24))
                self.assertEqual(rule_errors(model), [])

    def test_beam(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, e = element(schema, "IfcBeam", {"profile": "rectangle", "x": 0.2, "y": 0.4, "depth": 4, "along": "x"}, z=2.7, rotation=90)
                p = core._ChangeSet(model).parameters(e)
                self.assertEqual((p["start"], p["end"], p["base"]), ([2, 3], [2, 7], 2.7))
                p = edit(model, e, end=[8, 11])
                self.assertEqual((p["start"], p["end"], p["shape"]["depth"]), ([2, 3], [8, 11], 10))
                p = edit(model, e, start=[8, 1], base=3, shape={"y": 0.5})
                self.assertEqual((p["start"], p["end"], p["base"], p["shape"]["y"]), ([8, 1], [8, 11], 3, 0.5))
                p = edit(model, e, shape={"depth": 6})
                self.assertEqual((p["start"], p["end"]), ([8, 1], [8, 7]))
                p = edit(model, e, end=[8, 9], shape={"depth": 2})
                self.assertEqual((p["start"], p["end"]), ([8, 7], [8, 9]))
                self.assertAlmostEqual(quantity(e, "Length"), 2, 6)
                pts = measure(e)[1]
                self.assertEqual((min(q[2] for q in pts), max(q[2] for q in pts)), (2.75, 3.25))
                self.assertEqual(rule_errors(model), [])

    def test_plate_and_footing(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, e = element(schema, "IfcPlate", {"profile": "polygon", "outline": [[0, 0], [2, 0], [2, 1], [0, 1]], "depth": 0.02}, rotation=90)
                p = edit(model, e, outline=[[1, 1], [4, 1], [4, 3], [1, 3]], shape={"depth": 0.03}, base=1)
                self.assertEqual((p["outline"], p["base"], p["shape"]["depth"]), ([[1, 1], [4, 1], [4, 3], [1, 3]], 1, 0.03))
                self.assertAlmostEqual(quantity(e, "GrossVolume"), 0.18, 6)
                p = edit(model, e, shape={"profile": "circle", "radius": 0.5})
                xs, ys = list(zip(*measure(e)[1]))[:2]
                self.assertEqual([round(v, 2) for v in (min(xs), max(xs), min(ys), max(ys), p["shape"]["radius"])], [2, 3, 1.5, 2.5, 0.5])
                self.assertEqual(rule_errors(model), [])
                model, e = element(schema, "IfcFooting", {"profile": "rectangle", "x": 1, "y": 1, "depth": 0.3}, z=-0.5)
                p = edit(model, e, shape={"x": 1.5, "depth": 0.4}, base=-0.6)
                self.assertEqual((p["base"], p["shape"]["x"]), (-0.6, 1.5))
                self.assertAlmostEqual(quantity(e, "GrossVolume"), 0.6, 6)

    def test_typed_column(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model = house(schema)
                run(model, {"tool": "define_type", "kind": "column", "name": "P1", "layers": None, "profile": {"profile": "rectangle", "x": 0.3, "y": 0.3}, "material": "Concrete"},
                    {"tool": "create_element", "ifc_class": "IfcColumn", "type": "new-1", "at": [0, 0], "shape": {"profile": "type", "depth": 3}})
                e, = model.by_type("IfcColumn")
                profile = core._ChangeSet.body_item(e)[1].SweptArea
                edit(model, e, shape={"depth": 4})
                axis = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Axis").Items[0]
                self.assertAlmostEqual(axis.Points[1].Coordinates[2] * core._ChangeSet(model).scale, 4, 9)
                self.assertEqual(core._ChangeSet.body_item(e)[1].SweptArea, profile)
                with self.assertRaisesRegex(core.DataspatiumError, "its type's"):
                    edit(model, e, shape={"x": 0.4})
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, e = element("IFC4", "IfcColumn", {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3})
        for fields, why in (({"shape": {"radius": 1}}, "takes x, y"), ({"shape": {"profile": "circle"}}, "radius"), ({"shape": {}}, "nothing"),
                            ({"shape": {"size": 1}}, "no field size"), ({"start": [0, 0]}, "stands"), ({"thickness": 1}, "not thickness"),
                            ({"outline": [[0, 0], [1, 1], [1, 0], [0, 1]]}, "crosses"), ({"outline": [[0, 0], [1, 0], [1, 1]], "shape": {"x": 1}}, "either"),
                            ({"shape": {"depth": 500}}, "at most")):
            with self.subTest(fields), self.assertRaisesRegex(core.DataspatiumError, why):
                edit(model, e, **fields)


class WallBaseTest(unittest.TestCase):
    def test_base(self):
        for schema in SCHEMAS:
            for through in (None, [3, 1]):
                with self.subTest(schema, through=through):
                    model = house(schema)
                    cs = run(model, dict({"tool": "create_wall", "start": [0, 0], "end": [6, 0], "height": 3, "thickness": 0.2}, **({"through": through} if through else {})),
                             {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1, "height": 1, "sill": 1, "fill": "window"})
                    e = cs.refs["new-1"]
                    place = [list(core._cs_placement(w.ObjectPlacement)[3]) for w in model.by_type("IfcWindow")]
                    p = edit(model, e, base=-1)
                    self.assertEqual((p["base"], p["height"]), (-1, 4))
                    p = edit(model, e, base=0.5, height=2)
                    self.assertEqual((p["base"], p["height"]), (0.5, 2))
                    zs = [q[2] for q in measure(e)[1]]
                    self.assertEqual((min(zs), max(zs)), (0.5, 2.5))
                    self.assertEqual([list(core._cs_placement(w.ObjectPlacement)[3]) for w in model.by_type("IfcWindow")], place)
                    for fields, why in (({"base": 1.5}, "below the wall's new foot"), ({"base": 2.5}, "at or above"), ({"base": 30}, "at most")):
                        with self.assertRaisesRegex(core.DataspatiumError, why):
                            edit(model, e, **fields)
                    self.assertEqual(rule_errors(model), [])


class CopyDimensionTest(unittest.TestCase):
    def test_copy(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_dimension", "points": [[0, 0, 0], [5, 0, 0]], "name": "A", "container": "Plan 1"})
                old = cs.refs["new-1"]
                cs = run(model, {"tool": "copy_elements", "ids": [old.GlobalId], "dx": 0, "dy": 2, "dz": 0})
                new = cs.refs["new-1"]
                self.assertEqual((new.ObjectType, len(model.by_type("IfcAnnotation"))), ("DIMENSION", 2))
                self.assertNotEqual((new.GlobalId, new.Representation), (old.GlobalId, old.Representation))
                a, b = (core._cs_placement(x.ObjectPlacement)[3] for x in (old, new))
                self.assertAlmostEqual((b[1] - a[1]) * core._ChangeSet(model).scale, 2, 9)
                self.assertEqual(len(new.ContainedInStructure), 1)
                self.assertEqual(rule_errors(model), [])
                old.ObjectType = "TEXT"
                if hasattr(old, "PredefinedType"):
                    old.PredefinedType = "USERDEFINED"
                with self.assertRaisesRegex(core.DataspatiumError, "other annotations"):
                    run(model, {"tool": "copy_elements", "ids": [old.GlobalId], "dx": 1, "dy": 0, "dz": 0})


if __name__ == "__main__":
    unittest.main()
