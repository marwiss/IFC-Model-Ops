# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alignments by their design parameters, their stations, what is placed along them and what is swept along them, 1.62.0,
catalogue 1.53.0. The reference values are from buildingSMART's test set of alignment segments (single points of it)."""
import importlib.util
import json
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
import numpy as np  # noqa: E402
import ifcopenshell.api.unit  # noqa: E402
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
from ifcopenshell import ifcopenshell_wrapper as wrapper  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402
from test_shapes import run  # noqa: E402
from test_stairs import refused  # noqa: E402

PLAN = [{"type": "line", "length": 50}, {"type": "clothoid", "length": 80, "start_radius": None, "end_radius": -400}, {"type": "arc", "length": 60, "start_radius": -400},
        {"type": "bloss", "length": 80, "start_radius": -400, "end_radius": 600}, {"type": "helmert", "length": 80, "start_radius": 600, "end_radius": None}]
PROFILE = [{"type": "gradient", "length": 100, "start_gradient": 0.02}, {"type": "parabola", "length": 80, "end_gradient": -0.01},
           {"type": "arc", "length": 50, "end_gradient": 0.01}, {"type": "gradient", "length": None}]
CANT = [{"type": "constant", "length": 50}, {"type": "linear", "length": 80, "left": [0, 0.12]}, {"type": "constant", "length": 60},
        {"type": "bloss", "length": 80, "left": [0.12, 0], "right": [0, 0.08]}, {"type": "helmert", "length": 80, "right": [0.08, 0]}]


def model_in(milli=False):
    model = base_model()
    if milli:
        ifcopenshell.api.unit.assign_unit(model, units=[ifcopenshell.api.unit.add_si_unit(model, unit_type="LENGTHUNIT", prefix="MILLI")])
    run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None})
    return model


def alignment(name="Line", plan=PLAN, **fields):
    return dict({"tool": "create_alignment", "name": name, "start": [100, 200], "direction": 30, "horizontal": plan}, **fields)


def straight(**fields):
    return alignment(plan=[{"type": "line", "length": 100}], **dict({"start": [0, 0], "direction": 0}, **fields))


def frames(curve, distances):
    """IfcOpenShell's own frames of a curve at distances in metres: (origin, x, y, z)."""
    evaluator = wrapper.function_item_evaluator(ifcopenshell.geom.settings(), wrapper.map_shape(ifcopenshell.geom.settings(), curve))
    out = []
    for d in distances:
        m = evaluator.evaluate(d)
        out.append(tuple(tuple(float(m[i][k]) for i in range(3)) for k in (3, 0, 1, 2)))
    return out


def placed(e):
    """Where IfcOpenShell puts a product: (origin, x, y, z), in metres."""
    m = wrapper.map_shape(ifcopenshell.geom.settings(), e.ObjectPlacement).components
    return tuple(tuple(float(m[i][k]) for i in range(3)) for k in (3, 0, 1, 2))


class Close(unittest.TestCase):
    def near(self, a, b, tol=1e-5, msg=None):
        self.assertEqual(len(a), len(b), msg)
        self.assertLess(max(abs(x - y) for x, y in zip(a, b)), tol, (msg, a, b))

    def unused(self, model):
        """No resource is left without a user."""
        return [e for e in model if not e.is_a("IfcRoot") and model.get_total_inverses(e) == 0 and not any(e.is_a(c) for c in ("IfcOwnerHistory", "IfcGeometricRepresentationContext", "IfcSIUnit"))]


class LineTest(Close):
    """create_alignment."""

    def test_reference_points(self):
        """Single points of buildingSMART's set, from the core's own line and from IfcOpenShell's of the curves written."""
        cases = [("horizontal", {"type": "bloss", "length": 100, "start_radius": -1000, "end_radius": -300}, 20, (19.9985256662, -0.2085787884)),
                 ("horizontal", {"type": "arc", "length": 100, "start_radius": 300}, 100, (98.1584090388, 16.5129161056)),
                 ("vertical", {"type": "arc", "length": 100, "start_gradient": -0.5, "end_gradient": -1}, 100, (100, -62.0759220056)),
                 ("vertical", {"type": "parabola", "length": 100, "start_gradient": -0.5, "end_gradient": -1}, 100, (100, -65)),
                 ("vertical", {"type": "arc", "length": 100, "start_gradient": -0.5, "end_gradient": 0}, 100, (100, -13.60679775))]
        for milli in (False, True):
            for key, segment, d, want in cases:
                with self.subTest((milli, segment)):
                    model = model_in(milli)
                    fields = {"horizontal": [segment]} if key == "horizontal" else {"vertical": [segment], "start_height": 10}
                    cs = run(model, straight(**fields))
                    [a] = model.by_type("IfcAlignment")
                    o = cs.alignment_line(a).frame(d)[3]
                    self.near((o[0], o[1] if key == "horizontal" else o[2]), want, 5e-6)
                    [(p, _, _, _)] = frames(cs.alignment_curves_of(a)["plan" if key == "horizontal" else "profile"], [d - 1e-9])
                    self.near((p[0], p[1 if key == "horizontal" else 2]), want, 1e-5)

    def test_track(self):
        """Plan, profile and cant with every kind of transition: IfcOpenShell draws the curves where the core has the line."""
        kinds = ["clothoid", "bloss", "cosine", "sine", "helmert", "viennese"]
        for milli in (False, True):
            model = model_in(milli)
            for kind in kinds:
                plan = [dict(g, type=kind, gravity_height=1.8 if kind == "viennese" else None) if g["type"] in kinds else g for g in PLAN]
                cant = [dict(c, type={"clothoid": "linear"}.get(kind, kind)) if c["type"] != "constant" else c for c in CANT]
                cs = run(model, alignment(kind, plan, start_height=12, vertical=PROFILE, cant=cant, rail_head_distance=1.5))
                a = model.by_type("IfcAlignment")[-1]
                line, curves = cs.alignment_line(a), cs.alignment_curves_of(a)
                self.assertAlmostEqual(line.length, 350)
                ds = [0, 20, 60, 90, 122, 129, 160, 181, 200, 229, 250, 271, 320, 349]
                for key in ("profile", "cant"):
                    for d, (o, x, y, z) in zip(ds, frames(curves[key], ds)):
                        own = line.frame(d, key)
                        self.near(o, own[3], 1e-5, (kind, key, d))
                        self.near((z[0], z[1], x[2]), (own[2][0], own[2][1], own[0][2]), 2e-3, (kind, key, d))
            self.assertEqual(rule_errors(model), [])
            self.assertEqual(self.unused(model), [])

    def test_structure(self):
        model = model_in()
        cs = run(model, alignment(start_height=12, vertical=PROFILE, cant=CANT, rail_head_distance=1.5, start_station=1250.5, description="Main track"))
        a = model.by_id(cs.refs["new-1"].id())
        self.assertEqual(a.Decomposes[0].RelatingObject.is_a(), "IfcProject")
        nests = sorted(([x.is_a() for x in r.RelatedObjects] for r in a.IsNestedBy), key=len)
        self.assertEqual(nests, [["IfcReferent"], ["IfcAlignmentHorizontal", "IfcAlignmentVertical", "IfcAlignmentCant"]])
        for cls, n in (("IfcAlignmentHorizontal", 6), ("IfcAlignmentVertical", 5), ("IfcAlignmentCant", 6)):
            [layout] = model.by_type(cls)
            segments = [s.DesignParameters for s in layout.IsNestedBy[0].RelatedObjects]
            self.assertEqual(len(segments), n)
            last = segments[-1]
            self.assertEqual(last.SegmentLength if cls == "IfcAlignmentHorizontal" else last.HorizontalLength, 0, "closed by a segment without length")
        self.assertEqual([(r.RepresentationIdentifier, r.RepresentationType, r.Items[0].is_a()) for r in a.Representation.Representations],
                         [("FootPrint", "Curve2D", "IfcCompositeCurve"), ("Axis", "Curve3D", "IfcSegmentedReferenceCurve")])
        plan = a.Representation.Representations[0].Items[0]
        self.assertEqual([s.Transition for s in plan.Segments], ["CONTSAMEGRADIENTSAMECURVATURE"] * 6 + ["DISCONTINUOUS"], "a Helmert curve is two segments")
        [r] = model.by_type("IfcReferent")
        self.assertEqual((r.Name, r.PredefinedType, el.get_pset(r, "Pset_Stationing")["Station"]), ("1+250.500", "STATION", 1250.5))
        self.near(placed(r)[0], (100, 200, 12))
        facts = cs.alignment_facts("Line")
        self.assertEqual((facts["length"], facts["start"], facts["direction"], facts["start_height"], facts["description"]), (350, [100, 200], 30, 12, "Main track"))
        self.assertEqual(facts["horizontal"][1], {"type": "clothoid", "length": 80, "start_radius": None, "end_radius": -400, "gravity_height": None})
        self.assertEqual(facts["vertical"][-1], {"type": "gradient", "length": 120, "start_gradient": 0.01, "end_gradient": 0.01})
        # what it reads makes the same line again
        again = {k: v for k, v in facts.items() if k in ("start", "direction", "horizontal", "start_height", "vertical", "cant", "rail_head_distance")}
        run(model, dict(again, tool="create_alignment", name="Again"))
        other = cs.alignment_facts("Again")
        self.assertEqual({k: other[k] for k in again}, again)
        self.near(other["end"], facts["end"], 1e-5)

    def test_plan_alone(self):
        model = model_in()
        run(model, straight())
        [a] = model.by_type("IfcAlignment")
        self.assertEqual([(r.RepresentationIdentifier, r.RepresentationType) for r in a.Representation.Representations], [("Axis", "Curve2D")])
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        line = {"type": "line", "length": 100}
        level = {"type": "gradient", "length": None, "start_gradient": 0}
        for schema in ("IFC2X3", "IFC4"):
            refused(self, base_model(schema), "needs IFC 4.3", straight())
        for words, op in (("needs a name", straight(name=" ")), ("start is required", straight(start=None)), ("at least one segment", straight(horizontal=[])),
                          ("has no radius", straight(horizontal=[dict(line, start_radius=300)])), ("one radius", straight(horizontal=[{"type": "arc", "length": 10}])),
                          ("from one radius to another", straight(horizontal=[{"type": "clothoid", "length": 10, "start_radius": 300, "end_radius": 300}])),
                          ("is under 1 m", straight(horizontal=[{"type": "arc", "length": 10, "start_radius": 0.5}])),
                          ("ten times round", straight(horizontal=[{"type": "arc", "length": 100, "start_radius": 1}])),
                          ("different ways", straight(horizontal=[{"type": "cubic", "length": 10, "end_radius": 300}])),
                          ("gravity_height is for", straight(horizontal=[dict(line, gravity_height=1.8)])),
                          ("end together", straight(vertical=[dict(level, length=90)])), ("leaves nothing", straight(vertical=[dict(level, length=100), level])),
                          ("0.02 for two per cent", straight(vertical=[dict(level, start_gradient=2)])), ("same at both ends", straight(vertical=[dict(level, end_gradient=0.1)])),
                          ("from one gradient to another", straight(vertical=[{"type": "arc", "length": None, "start_gradient": 0.1, "end_gradient": 0.1}])),
                          ("start_gradient is required", straight(vertical=[{"type": "gradient", "length": None}])), ("goes with vertical", straight(start_height=3)),
                          ("needs the profile", straight(cant=[{"type": "constant", "length": None}], rail_head_distance=1.5)),
                          ("rail_head_distance is required", straight(vertical=[level], cant=[{"type": "constant", "length": None}])),
                          ("cannot be", straight(vertical=[level], cant=[{"type": "constant", "length": None, "left": [120, 120]}], rail_head_distance=1.5)),
                          ("nothing changes over it", straight(vertical=[level], cant=[{"type": "linear", "length": None}], rail_head_distance=1.5))):
            with self.subTest(words):
                refused(self, base_model(), words, op)
        model = model_in()
        run(model, straight())
        refused(self, model, "already", straight())

    def test_a_kink_is_noted(self):
        cs = run(model_in(), straight(vertical=[{"type": "gradient", "length": 40, "start_gradient": 0}, {"type": "gradient", "length": None, "start_gradient": 0.05}]))
        self.assertTrue(any("breaks where vertical segment 2" in n for n in cs.notes), cs.notes)


class CornerTest(Close):
    """A line that turns at a point in plan (P-1158, 1.91.0): IFC joins its segments there with the transition CONTINUOUS."""
    PLAN = [{"type": "line", "length": 50}, {"type": "line", "length": 40, "turn": 30}, {"type": "arc", "length": 30, "start_radius": 100}, {"type": "line", "length": 20, "turn": -45}]
    LEVEL = {"start_height": 10, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.02}]}
    END = (227.98605, 239.40781, 12.8)
    TURNS = [None, 30, None, -45]

    def line(self, milli=False, **fields):
        model = model_in(milli)
        cs = run(model, alignment(plan=self.PLAN, **dict({"direction": 0}, **self.LEVEL, **fields)))
        return model, model.by_type("IfcAlignment")[0], cs

    def turns(self, model):
        return [g.get("turn") for g in core.ChangeSet(model).alignment_facts("Line")["horizontal"]]

    def test_written_and_read(self):
        for milli in (False, True):
            model, a, cs = self.line(milli)
            self.assertTrue(any("corner in plan where these horizontal segments begin: 2 (30°), 4 (-45°)" in n for n in cs.notes), cs.notes)
            curve = cs.alignment_curves_of(a)["plan"]
            self.assertEqual([s.Transition for s in curve.Segments], ["CONTINUOUS", "CONTSAMEGRADIENT", "CONTINUOUS", "CONTSAMEGRADIENTSAMECURVATURE", "DISCONTINUOUS"])
            facts = core.ChangeSet(model).alignment_facts("Line")
            self.near(facts["end"], self.END)
            self.assertEqual(self.turns(model), self.TURNS)
            line = cs.alignment_line(a)
            for d, (o, x, _, _) in zip((0, 30, 60, 100, 125, 139), frames(cs.alignment_curves_of(a)["profile"], (0, 30, 60, 100, 125, 139))):
                self.near(o, line.frame(d)[3], 1e-5, d)
                self.near(x, line.frame(d)[0], 1e-5, d)
            self.assertEqual(rule_errors(model), [])

    def test_every_edit_keeps_the_corners(self):
        moved = (self.END[0] + 1, self.END[1], self.END[2])
        for words, fields, end in (("moved", {"start": [101, 200]}, moved), ("turned", {"direction": 90}, (100 - (self.END[1] - 200), 200 + self.END[0] - 100, 12.8)),
                                   ("lifted", {"start_height": 11}, (*self.END[:2], 13.8)), ("named", {"description": "Path"}, self.END),
                                   ("levelled", {"vertical": [{"type": "gradient", "length": None, "start_gradient": 0}]}, (*self.END[:2], 10)),
                                   ("canted", {"cant": [{"type": "constant", "length": None}], "rail_head_distance": 1.5}, self.END), ("given back", None, self.END)):
            with self.subTest(words):
                model, a, _ = self.line()
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 6}},
                    {"tool": "place_along", "ids": ["new-1"], "alignment": "Line", "distance": 140})
                given = fields if fields is not None else {"horizontal": core.ChangeSet(model).alignment_facts("Line")["horizontal"]}
                run(model, dict({"tool": "edit_alignment", "id": "Line"}, **given))
                self.near(core.ChangeSet(model).alignment_facts("Line")["end"], end)
                self.assertEqual(self.turns(model), self.TURNS)
                self.near(placed(model.by_type("IfcColumn")[0])[0], end, 1e-4, "what stands along it follows")
                self.assertEqual(rule_errors(model), [])
                self.assertEqual(self.unused(model), [])

    def test_a_gap_of_another_program_is_moved_as_it_is(self):
        model, a, _ = self.line()
        third = model.by_type("IfcAlignmentHorizontalSegment")[2]
        third.StartPoint = model.createIfcCartesianPoint([third.StartPoint.Coordinates[0], third.StartPoint.Coordinates[1] + 0.25])
        run(model, {"tool": "edit_alignment", "id": "Line", "start": [0, 0]})
        rows = core.ChangeSet(model).alignment_parameters(a)["horizontal"]
        self.near((rows[2]["x"], rows[2]["y"]), (84.641016, 20.25))

    def test_a_viennese_bend_after_a_corner(self):
        model = model_in()
        plan = [{"type": "line", "length": 50}, {"type": "line", "length": 50, "turn": 20}, {"type": "viennese", "length": 80, "end_radius": 400, "gravity_height": 1.8}]
        cant = [{"type": "constant", "length": 100}, {"type": "viennese", "length": 80, "right": [0, 0.1]}]
        cs = run(model, alignment(plan=plan, start_height=0, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}], cant=cant, rail_head_distance=1.5))
        end = cs.alignment_facts("Line")["end"]
        self.assertEqual(self.turns(model), [None, 20, None])
        run(model, {"tool": "edit_alignment", "id": "Line", "cant": [cant[0], dict(cant[1], right=[0, 0.15])]})
        self.assertEqual(self.turns(model), [None, 20, None])
        run(model, {"tool": "edit_alignment", "id": "Line", "cant": cant})
        self.near(core.ChangeSet(model).alignment_facts("Line")["end"], end)

    def test_a_smooth_line_in_its_place_is_said(self):
        model, _, _ = self.line()
        cs = run(model, {"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 140}]})
        self.assertTrue(any("the new ones give no turn: 2 (30°), 4 (-45°)" in n for n in cs.notes), cs.notes)
        cs = run(model, {"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 140}]})
        self.assertFalse(any("corner" in n for n in cs.notes), cs.notes)

    def test_a_rounding_is_no_corner(self):
        model, a, _ = self.line()
        third = model.by_type("IfcAlignmentHorizontalSegment")[2]
        third.StartDirection = third.StartDirection + 5e-5
        self.assertEqual([t is None for t in self.turns(model)], [True, False, True, False])

    # -- what is swept along the line past a corner is mitred there
    BOX = {"profile": "rectangle", "x": 4, "y": 1}

    def bent(self, turn, shape=None, sweep=None, milli=False, plan=None, ifc_class="IfcCourse", grade=0, **fields):
        model = model_in(milli)
        plan = plan or [{"type": "line", "length": 50}, {"type": "line", "length": 50, "turn": turn}]
        run(model, alignment(plan=plan, **dict({"start": [0, 0], "direction": 0, "start_height": 10, "vertical": [{"type": "gradient", "length": None, "start_gradient": grade}]}, **fields)))
        cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": ifc_class, "name": "Course", "shape": dict(shape or self.BOX, alignment=dict({"id": "Line"}, **(sweep or {})))})
        return model, model.by_type(ifc_class)[0], cs

    def pieces(self, e):
        [rep] = e.Representation.Representations
        return rep.RepresentationType, [i.is_a() for i in rep.Items]

    def solid(self, brep):
        """The volume of a faceted solid in its own points, which must be closed, its faces plane and turned outward."""
        total, sides = 0.0, {}
        for f in brep.Outer.CfsFaces:
            loops = [[p.Coordinates for p in b.Bound.Polygon] for b in f.Bounds]
            a, b, c = loops[0][:3]
            n = core._cs_cross([q - p for p, q in zip(a, b)], [q - p for p, q in zip(b, c)])
            for loop in loops:
                for p, q in zip(loop, loop[1:] + loop[:1]):
                    sides[(p, q)] = sides.get((p, q), 0) + 1
                    self.assertLess(abs(core._cs_dot(n, [y - x for x, y in zip(a, p)])) / math.hypot(*n), 1e-5 * max(1, math.dist(a, p)))
                for p, q in zip(loop[1:], loop[2:]):
                    total += core._cs_dot(loop[0], core._cs_cross(p, q)) / 6
        self.assertTrue(all(v == 1 and (q, p) in sides for (p, q), v in sides.items()))
        return total

    def quantities(self, e):
        return next(iter(el.get_psets(e, qtos_only=True).values()))

    def corners_of(self, e):
        return [[c * core.ChangeSet(e.file).scale for c in p.Coordinates] for i in e.Representation.Representations[0].Items if i.is_a("IfcFacetedBrep")
                for f in i.Outer.CfsFaces for b in f.Bounds for p in b.Bound.Polygon]

    def test_a_mitre_at_a_corner(self):
        for milli in (False, True):
            for turn in (90, -90):
                model, e, cs = self.bent(turn, milli=milli)
                s = 1000 if milli else 1
                self.assertEqual(self.pieces(e), ("SolidModel", ["IfcSectionedSolidHorizontal", "IfcFacetedBrep", "IfcFacetedBrep", "IfcSectionedSolidHorizontal"]))
                self.assertFalse(any("corner" in n for n in cs.notes), cs.notes)
                first, before, after, last = e.Representation.Representations[0].Items
                stops = [p.Location.DistanceAlong.wrappedValue / s for i in (first, last) for p in i.CrossSectionPositions]
                self.near(stops, (0, 47.95, 52.05, 100))
                self.near((self.solid(before) / s ** 3, self.solid(after) / s ** 3), (8.2, 8.2), 1e-6)
                side = math.copysign(1, turn)
                points = self.corners_of(e)
                for p in ((52, -2 * side, 9.5), (48, 2 * side, 10.5)):  # the mitre's outer and inner corner
                    self.assertLess(min(math.dist(p, q) for q in points), 1e-6)
                self.near([f(p[0] for p in points) for f in (min, max)], (47.95, 52))
                q = self.quantities(e)
                self.near([q[k] for k in ("Length", "Width", "Thickness")], (100 * s, 4 * s, s))
                self.near((q["GrossVolume"], q["Volume"]), (400, 400), 1e-4)
                self.assertEqual((rule_errors(model), self.unused(model)), ([], []))

    def test_the_pieces_meet_the_swept_solids(self):
        """IfcOpenShell's own section of the solid where it stops is the end of the mitred piece."""
        model, e, _ = self.bent(30, sweep={"offset_lateral": 1, "offset_vertical": -0.5}, grade=0.05)
        rep = e.Representation.Representations[0]
        items = rep.Items
        ends = [{tuple(p.Coordinates) for p in b.Outer.CfsFaces[k].Bounds[0].Bound.Polygon} for b, k in ((items[1], 0), (items[2], 1))]
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        for i, end in ((0, ends[0]), (3, ends[1])):
            rep.Items = [items[i]]
            v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
            drawn = list(zip(v[0::3], v[1::3], v[2::3]))
            for p in end:
                self.assertLess(min(math.dist(p, q) for q in drawn), 1e-4)
        rep.Items = items

    def test_volume_of_a_profile_beside_the_line(self):
        t = 2 * math.tan(math.radians(30))
        for lateral, volume in ((3, 4 * (100 - 3 * t)), (-3, 4 * (100 + 3 * t))):
            model, e, _ = self.bent(60, sweep={"offset_lateral": lateral})
            self.near([self.quantities(e)["Volume"]], [volume], 1e-5)
            items = e.Representation.Representations[0].Items
            pieces = [p.Location.DistanceAlong.wrappedValue for i in (items[0], items[-1]) for p in i.CrossSectionPositions]
            drawn = 4 * (pieces[1] - pieces[0] + pieces[3] - pieces[2]) + sum(self.solid(i) for i in items[1:3])
            self.near([drawn], [volume], 1e-5)

    def test_profiles(self):
        outline = [[0, 0], [2, 0], [2, 0.5], [1, 0.3], [1, 1], [0, 1]]
        area, tube = 1.4, 0.3 * 0.2 - 0.28 * 0.18 + (4 - 24 * math.sin(math.pi / 24)) * (0.01 ** 2 - 0.02 ** 2)
        way = {"polygon": None, "circle": 100, "rectangle_hollow": 100}
        for shape, face in (({"profile": "polygon", "outline": outline}, area), ({"profile": "circle", "radius": 0.5}, 6 * math.sin(math.pi / 24)),
                            ({"profile": "rectangle_hollow", "x": 0.3, "y": 0.2, "wall": 0.01, "fillet": 0.01, "outer_fillet": 0.02}, tube)):
            with self.subTest(shape["profile"]):
                model, e, _ = self.bent(50, shape, ifc_class="IfcBeam")
                q, items = self.quantities(e), e.Representation.Representations[0].Items
                self.near([q["CrossSectionArea"]], [face], 1e-7)
                self.assertGreater(self.solid(items[1]), 0)
                if way[shape["profile"]]:
                    self.near([q["GrossVolume"]], [face * way[shape["profile"]]], 1e-5)
                else:
                    drawn = face * (sum(b - a for a, b in [[p.Location.DistanceAlong.wrappedValue for p in i.CrossSectionPositions] for i in (items[0], items[3])])) + self.solid(items[1]) + self.solid(items[2])
                    self.near([q["GrossVolume"]], [drawn], 1e-5)
                self.near([q["GrossSurfaceArea"] - q["OuterSurfaceArea"]], [2 * face], 1e-7)
                self.assertEqual((rule_errors(model), self.unused(model)), ([], []))
        for name, wide in (("u", 0.1), ("i", 0.1), ("t", 0.1), ("l", 0.1)):
            model, e, _ = self.bent(45, {"profile": name, "x": wide, "y": 0.2, "wall": 0.01, "flange": 0.015 if name != "l" else None, "fillet": 0.01}, ifc_class="IfcBeam")
            cs = core.ChangeSet(model)
            rings = cs.profile_rings(cs.swept_along(e)["profile"])
            face = abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(rings[0], rings[0][1:] + rings[0][:1]))) / 2
            self.near([face], [self.quantities(e)["CrossSectionArea"]], 1e-5, name)
            self.assertGreater(self.solid(e.Representation.Representations[0].Items[1]), 0)

    def test_two_corners_a_curve_and_a_cant(self):
        plan = [{"type": "line", "length": 50}, {"type": "arc", "length": 30, "start_radius": 20, "turn": 40}, {"type": "line", "length": 40, "turn": -70}]
        model, e, _ = self.bent(0, plan=plan)
        self.assertEqual(len(self.pieces(e)[1]), 7)
        self.near([self.quantities(e)["Volume"]], [480], 1e-2)
        self.assertEqual(rule_errors(model), [])
        model, e, _ = self.bent(30, cant=[{"type": "constant", "length": None, "right": [0.1, 0.1]}], rail_head_distance=1.5, sweep={"follow": "cant"})
        self.assertEqual(len(self.pieces(e)[1]), 4)
        self.near([self.quantities(e)["Volume"]], [400], 1e-3)
        for i in e.Representation.Representations[0].Items[1:3]:
            self.assertGreater(self.solid(i), 2)

    def test_a_type_with_another_profile(self):
        model = model_in()
        run(model, alignment(plan=[{"type": "line", "length": 50}, {"type": "line", "length": 50, "turn": 90}], start_height=0, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]),
            {"tool": "define_type", "kind": "beam", "name": "B", "profile": {"profile": "rectangle", "x": 0.2, "y": 0.4}, "material": "Steel"},
            {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "Beam", "type": "new-2", "shape": {"profile": "type", "alignment": {"id": "Line"}}})
        [e] = model.by_type("IfcBeam")
        self.near([self.quantities(e)["NetVolume"]], [8], 1e-6)
        run(model, {"tool": "edit_type", "id": model.by_type("IfcBeamType")[0].GlobalId, "profile": {"profile": "rectangle", "x": 0.6, "y": 0.4}})
        self.assertEqual(len(self.pieces(e)[1]), 4)
        self.near([self.quantities(e)["NetVolume"]], [24], 1e-6)
        self.assertEqual((rule_errors(model), self.unused(model)), ([], []))

    @unittest.skipUnless(importlib.util.find_spec("ifc5d"), "needs ifc5d")
    def test_measured_exactly(self):
        for shape in (self.BOX, {"profile": "circle", "radius": 0.5}):
            model, e, _ = self.bent(90, shape)
            volume = self.quantities(e)["Volume"]
            run(model, {"tool": "compute_quantities", "ids": [e.GlobalId]})
            self.near([self.quantities(e)["Volume"], self.quantities(e)["GrossVolume"]], [volume, volume], 1e-9)

    def test_a_kerb(self):
        model, e, _ = self.bent(90, {"profile": "rectangle", "x": 0.15, "y": 0.3}, ifc_class="IfcKerb", sweep={"offset_lateral": 4})
        q = self.quantities(e)
        self.near([q[k] for k in ("Length", "Width", "Height", "Volume")], (100, 0.15, 0.3, 0.045 * 92), 1e-6)

    def test_where_no_mitre_fits(self):
        near = [{"type": "line", "length": 50}, {"type": "line", "length": 2, "turn": 60}, {"type": "line", "length": 50, "turn": 60}]
        for words, fields, note, items in (("too sharp", {"turn": 130}, "50 m", 1), ("near the end", {"turn": 90, "sweep": {"to": 51}}, "50 m", 1), ("close together", {"turn": 0, "plan": near}, "52 m", 4)):
            with self.subTest(words):
                model, e, cs = self.bent(**fields)
                self.assertTrue(any("past a corner of the line, %s along it, without a mitre" % note in n for n in cs.notes), cs.notes)
                self.assertEqual(len(self.pieces(e)[1]), items)
                self.assertNotIn("Volume", self.quantities(e))
                self.assertEqual(rule_errors(model), [])
        model, e, cs = self.bent(90, sweep={"from": 50})
        self.assertEqual((self.pieces(e), [n for n in cs.notes if "corner" in n]), (("AdvancedSweptSolid", ["IfcSectionedSolidHorizontal"]), []))

    def test_the_mitres_follow_the_line(self):
        level = [{"type": "gradient", "length": None, "start_gradient": 0.01}]
        plan = lambda *turns: [{"type": "line", "length": 50}] + [{"type": "line", "length": 50 / len(turns), "turn": t} for t in turns]  # noqa: E731
        for words, change, items, volume in (("moved", {"start": [10, 20]}, 4, 400), ("another turn", {"horizontal": plan(-30)}, 4, 400), ("one more", {"horizontal": plan(20, 30)}, 7, 400),
                                             ("smooth", {"horizontal": plan(None)}, 1, 400), ("leaning", {"vertical": level}, 4, 400 * math.hypot(1, 0.01))):
            with self.subTest(words):
                model, e, _ = self.bent(90)
                guid = e.GlobalId
                run(model, dict({"tool": "edit_alignment", "id": "Line"}, **change))
                fresh, twin, _ = self.bent(90)
                run(fresh, {"tool": "delete_elements", "ids": [twin.GlobalId], "confirm": True}, dict({"tool": "edit_alignment", "id": "Line"}, **change),
                    {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCourse", "name": "Course", "shape": dict(self.BOX, alignment={"id": "Line"})})
                e, twin = model.by_guid(guid), fresh.by_type("IfcCourse")[0]
                self.assertEqual((self.pieces(e), len(self.pieces(e)[1])), (self.pieces(twin), items))
                for p, q in zip(self.corners_of(e), self.corners_of(twin)):
                    self.near(p, q)
                self.near([self.quantities(e)["Volume"]], [volume], 1e-5)
                self.assertEqual((rule_errors(model), self.unused(model)), ([], []))
        model, e, _ = self.bent(0, plan=[{"type": "line", "length": 100}])
        self.assertEqual(len(self.pieces(e)[1]), 1)
        run(model, {"tool": "edit_alignment", "id": "Line", "horizontal": plan(90)})
        self.assertEqual(len(self.pieces(model.by_type("IfcCourse")[0])[1]), 4)

    def test_refusals(self):
        line = {"type": "line", "length": 10}
        refused(self, model_in(), "a turn is between two segments", straight(horizontal=[dict(line, turn=10)]))
        refused(self, model_in(), "-180 to 180", straight(horizontal=[line, dict(line, turn=200)]))


class EditTest(Close):
    def track(self, milli=False, **fields):
        model = model_in(milli)
        run(model, alignment(**dict({"start_height": 12, "vertical": PROFILE, "cant": CANT, "rail_head_distance": 1.5, "start_station": 1000}, **fields)))
        [a] = model.by_type("IfcAlignment")
        return model, a

    def test_new_plan(self):
        for milli in (False, True):
            model, a = self.track(milli)
            guid = a.GlobalId
            [plan] = model.by_type("IfcAlignmentHorizontal")
            segments = [s.GlobalId for s in plan.IsNestedBy[0].RelatedObjects]
            vertical = [s.GlobalId for s in model.by_type("IfcAlignmentVertical")[0].IsNestedBy[0].RelatedObjects]
            run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 6}},
                {"tool": "place_along", "ids": ["new-1"], "alignment": "Line", "distance": 250, "offset_lateral": -3})
            [e] = model.by_type("IfcColumn")
            cs = run(model, {"tool": "edit_alignment", "id": "Line", "direction": 0, "horizontal": [{"type": "line", "length": 200}, {"type": "arc", "length": 150, "start_radius": 500}]})
            self.assertEqual(a.GlobalId, guid)
            self.assertEqual([s.GlobalId for s in plan.IsNestedBy[0].RelatedObjects], segments[:3])
            self.assertEqual([s.GlobalId for s in model.by_type("IfcAlignmentVertical")[0].IsNestedBy[0].RelatedObjects], vertical)
            self.assertEqual(len(model.by_type("IfcCompositeCurve")), 3, "the plan, the gradient curve and the cant's, and none of the old")
            own = cs.alignment_line(a).frame(250, "plan", -3)
            self.near(placed(e)[0], own[3])
            self.near([c * (0.001 if milli else 1) for c in e.ObjectPlacement.CartesianPosition.Location.Coordinates], own[3])
            self.assertEqual(rule_errors(model), [])
            self.assertEqual(self.unused(model), [])

    def test_layouts_come_and_go(self):
        model, a = self.track()
        run(model, {"tool": "edit_alignment", "id": a.GlobalId, "cant": []})
        self.assertEqual((len(model.by_type("IfcAlignmentCant")), len(model.by_type("IfcSegmentedReferenceCurve"))), (0, 0))
        run(model, {"tool": "edit_alignment", "id": a.GlobalId, "vertical": []})
        self.assertEqual([x.is_a() for r in a.IsNestedBy for x in r.RelatedObjects if x.is_a("IfcLinearElement")], ["IfcAlignmentHorizontal"])
        self.near(placed(model.by_type("IfcReferent")[0])[0], (100, 200, 0), msg="the station follows down to the plan")
        self.assertEqual(self.unused(model), [])
        run(model, {"tool": "edit_alignment", "id": a.GlobalId, "start_height": 5, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.01}]})
        run(model, {"tool": "edit_alignment", "id": a.GlobalId, "start_height": 8, "name": "Other", "description": ""})
        self.assertEqual((a.Name, a.Description), ("Other", None))
        self.near(placed(model.by_type("IfcReferent")[0])[0], (100, 200, 8))
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(self.unused(model), [])

    def test_refusals(self):
        model, a = self.track()
        for words, fields in (("nothing to change", {}), ("the new line in plan is 100 m", {"horizontal": [{"type": "line", "length": 100}]}), ("needs the profile", {"vertical": []})):
            refused(self, model, words, dict({"tool": "edit_alignment", "id": "Line"}, **fields))
        run(model, {"tool": "set_stationing", "id": "Line", "referents": [{"distance": 0, "station": 0}, {"distance": 300, "station": 300}]})
        refused(self, model, "IfcReferent", {"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 200}], "vertical": [{"type": "gradient", "length": None, "start_gradient": 0}], "cant": []})
        refused(self, model, "no alignment 'Nowhere'", {"tool": "edit_alignment", "id": "Nowhere", "start": [0, 0]})

    def test_a_turn_follows(self):
        """An element turned along the line keeps its turn from it when the line changes, beside one without a turn (1.97.0)."""
        model, a = self.track()
        column = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 6}}
        run(model, column, column, *({"tool": "place_along", "ids": [r], "alignment": "Line", "distance": 120, "rotation": v} for r, v in (("new-1", 0), ("new-2", 30))))
        one, two = model.by_type("IfcColumn")
        turn = lambda: math.degrees(math.atan2(*(sum(p * q for p, q in zip(placed(two)[1], placed(one)[i])) for i in (2, 1))))
        before = placed(one)
        self.assertAlmostEqual(turn(), 30, 3)
        run(model, {"tool": "edit_alignment", "id": "Line", "start": [500, 0], "direction": 200})
        self.assertGreater(math.dist(before[0], placed(one)[0]), 100)
        self.near(placed(two)[0], placed(one)[0], 1e-4)
        self.assertAlmostEqual(turn(), 30, 3)
        self.assertEqual(rule_errors(model), [])

    def test_deleted(self):
        model, a = self.track()
        run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 6}},
            {"tool": "place_along", "ids": ["new-1"], "alignment": "Line", "distance": 120, "rotation": 90})
        [e] = model.by_type("IfcColumn")
        before = placed(e)
        cs = run(model, {"tool": "delete_elements", "ids": [a.GlobalId], "confirm": True})
        self.assertEqual([len(model.by_type(c)) for c in ("IfcLinearElement", "IfcReferent", "IfcAlignmentSegment", "IfcCompositeCurve", "IfcRelNests", "IfcAlignment")], [0] * 6)
        self.assertEqual(len(model.by_type("IfcLinearPlacement")), 0)
        for p, q in zip(before, placed(e)):
            self.near(p, q)
        self.assertTrue(any("keep their places" in n for n in cs.notes))
        self.assertEqual(self.unused(model), [])
        self.assertEqual(rule_errors(model), [])


class StationTest(Close):
    def test_stations(self):
        for milli in (False, True):
            model = model_in(milli)
            run(model, straight(start_station=500))
            [first] = model.by_type("IfcReferent")
            guid = first.GlobalId
            cs = run(model, {"tool": "set_stationing", "id": "Line", "referents": [{"distance": 60, "station": 1000, "incoming_station": 560, "name": "Jump"}, {"distance": 0, "station": 500}]})
            facts = cs.alignment_facts("Line")["referents"]
            self.assertEqual([(r["distance"], r["station"], r["incoming_station"], r["name"]) for r in facts], [(0, 500, None, "0+500.000"), (60, 1000, 560, "Jump")])
            self.assertEqual(facts[0]["increasing"], None)
            self.assertEqual(model.by_guid(guid).Name, "0+500.000")
            run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcSign", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 2}},
                {"tool": "place_along", "ids": ["new-1"], "alignment": "Line", "station": 1020})
            self.near(placed(model.by_type("IfcSign")[0])[0], (80, 0, 0))
            refused(self, model, "is not on the alignment", {"tool": "place_along", "ids": [model.by_type("IfcSign")[0].GlobalId], "alignment": "Line", "station": 700})
            self.assertEqual(rule_errors(model), [])
            run(model, {"tool": "set_stationing", "id": "Line", "referents": []})
            self.assertEqual((len(model.by_type("IfcReferent")), len(model.by_type("IfcRelNests"))), (0, 2), "the layout and its segments alone")
            self.assertEqual(self.unused(model), [])

    def test_refusals(self):
        model = model_in()
        run(model, straight())
        for words, rows in (("which is 100 m long", [{"distance": 101, "station": 0}]), ("the station jumps", [{"distance": 5, "station": 0}, {"distance": 5, "station": 1}]),
                            ("station is required", [{"distance": 5}])):
            refused(self, model, words, {"tool": "set_stationing", "id": "Line", "referents": rows})


class EventTest(Close):
    """set_line_events (1.109.0): where the crossfall and the width of a road change along its line, and its edges."""
    FALL = [{"distance": 0, "side": "BOTH", "value": 0.025}, {"distance": 40, "side": "BOTH", "value": 0.05, "transition": "LINEAR"}]
    WIDTH = [{"distance": 0, "side": "BOTH", "value": 3.5}, {"distance": 40, "side": "RIGHT", "value": 4.5, "transition": "LINEAR"}, {"distance": 70, "side": "LEFT", "value": 5, "transition": "CONST", "name": "Bay"}]

    def events(self, **fields):
        return dict({"tool": "set_line_events", "id": "Line"}, **fields)

    def edge(self, model, side):
        return next(a for a in model.by_type("IfcAlignment") if a.Representation.Representations[0].Items[0].is_a("IfcOffsetCurveByDistances") and a.Representation.Representations[0].Items[0].Tag == side)

    def at(self, model, side, distances):
        """Where IfcOpenShell draws an edge at distances along the line."""
        return [f[0] for f in frames(self.edge(model, side).Representation.Representations[0].Items[0], distances)]

    def test_events_and_edges(self):
        for milli in (False, True):
            with self.subTest(milli=milli):
                model = model_in(milli)
                run(model, straight(start_station=500, start_height=10, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]))
                station = model.by_type("IfcReferent")[0].GlobalId
                cs = run(model, self.events(superelevation=self.FALL, width=self.WIDTH, edges=[{"side": "LEFT"}, {"side": "RIGHT", "name": "Kerb line"}]))
                f = cs.alignment_facts("Line")
                self.assertEqual([(x["kind"], x["distance"], x["side"], x["value"], x["transition"], x["name"]) for x in f["events"]],
                                 [("superelevation", 0, "BOTH", 0.025, None, "2.5 % BOTH"), ("superelevation", 40, "BOTH", 0.05, "LINEAR", "5 % BOTH"), ("width", 0, "BOTH", 3.5, None, "3.5 m BOTH"),
                                  ("width", 40, "RIGHT", 4.5, "LINEAR", "4.5 m RIGHT"), ("width", 70, "LEFT", 5, "CONST", "Bay")])
                self.assertEqual((f["edges"], [(r["distance"], r["station"]) for r in f["referents"]]), ([{"side": "LEFT", "name": "Line LEFT"}, {"side": "RIGHT", "name": "Kerb line"}], [(0, 500)]))
                line = next(a for a in model.by_type("IfcAlignment") if a.Name == "Line")
                nest = next(r for r in line.IsNestedBy if any(x.is_a("IfcReferent") for x in r.RelatedObjects))
                self.assertEqual([x.PredefinedType for x in nest.RelatedObjects if x.is_a("IfcReferent")][0], "STATION", "the line starts at its first referent")
                self.near(self.at(model, "LEFT", [20])[0], (20, 3.5, 10 + 3.5 * 0.0375), 1e-3)
                self.near(self.at(model, "RIGHT", [40])[0], (40, -4.5, 10 - 4.5 * 0.05), 1e-3)
                self.near(self.at(model, "LEFT", [69])[0], (69, 3.5, 10 + 3.5 * 0.05), 1e-3)
                self.near(self.at(model, "LEFT", [90])[0], (90, 5, 10 + 5 * 0.05), 1e-3)
                for d in (12, 33):  # a width and a crossfall that change together
                    w, s = 3.5 + d / 40.0, 0.025 + 0.025 * d / 40.0
                    self.near(self.at(model, "RIGHT", [d])[0], (d, -w, 10 - w * s), 2e-3)
                self.assertEqual((rule_errors(model), self.unused(model)), ([], []))
                # the stations and what stands at one are not touched by the events, nor the events by the stations
                run(model, {"tool": "set_stationing", "id": "Line", "referents": [{"distance": 0, "station": 600}]})
                self.assertEqual(model.by_guid(station).Name, "0+600.000")
                self.assertEqual(len(cs.alignment_facts("Line")["events"]), 5)
                self.assertEqual(cs.station_distance(line, cs.alignment_line(line), 650), 50)
                run(model, {"tool": "set_stationing", "id": "Line", "referents": []})
                self.assertEqual(len(core.ChangeSet(model).alignment_facts("Line")["events"]), 5)
                self.assertEqual((rule_errors(model), self.unused(model)), ([], []))

    def test_changed_and_taken_away(self):
        model = model_in()
        run(model, straight(start_height=0, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]))
        run(model, self.events(superelevation=self.FALL, width=self.WIDTH, edges=[{"side": "LEFT"}]))
        guids = {(x["kind"], x["distance"], x["side"]): x["entity"].GlobalId for x in core.ChangeSet(model).events_of(model.by_type("IfcAlignment")[0])}
        edge = self.edge(model, "LEFT").GlobalId
        run(model, self.events(width=[{"distance": 0, "side": "BOTH", "value": 4}, {"distance": 70, "side": "LEFT", "value": 6}, {"distance": 80, "side": "LEFT", "value": 6}][:1]))
        now = core.ChangeSet(model).events_of(next(a for a in model.by_type("IfcAlignment") if a.Name == "Line"))
        self.assertEqual([(x["kind"], x["value"], x["name"]) for x in now], [("superelevation", 0.025, "2.5 % BOTH"), ("superelevation", 0.05, "5 % BOTH"), ("width", 4, "4 m BOTH")])
        self.assertEqual(now[2]["entity"].GlobalId, guids[("width", 0, "BOTH")])
        self.near(self.at(model, "LEFT", [50])[0], (50, 4, 0.2), 1e-3, "the edge follows the events")
        run(model, {"tool": "edit_alignment", "id": "Line", "start": [0, 10], "direction": 90})
        self.near(self.at(model, "LEFT", [50])[0], (-4, 60, 0.2), 1e-3, "and the line")
        run(model, {"tool": "edit_alignment", "id": "Line", "vertical": []})
        rep = model.by_guid(edge).Representation.Representations[0]
        self.assertEqual((rep.RepresentationType, rep.Items[0].BasisCurve.is_a(), rep.Items[0].OffsetValues[0].OffsetVertical), ("Curve3D", "IfcCompositeCurve", None))
        self.assertEqual((rule_errors(model), self.unused(model)), ([], []))
        refused(self, model, "follows the widths on its side", self.events(width=[]))
        run(model, self.events(width=[], edges=[]))
        self.assertEqual([a.Name for a in model.by_type("IfcAlignment")], ["Line"])
        run(model, self.events(superelevation=[]))
        self.assertEqual((len(model.by_type("IfcReferent")), len(model.by_type("IfcRelPositions"))), (0, 0))
        self.assertNotIn("events", core.ChangeSet(model).alignment_facts("Line"))
        self.assertEqual((rule_errors(model), self.unused(model)), ([], []))

    def test_the_line_deleted(self):
        model = model_in()
        run(model, straight(start_station=0))
        run(model, self.events(width=self.WIDTH, edges=[{"side": "LEFT", "name": "Edge"}]))
        [line] = [a for a in model.by_type("IfcAlignment") if a.Name == "Line"]
        run(model, {"tool": "delete_elements", "ids": [line.GlobalId], "confirm": True})
        self.assertEqual(([a.Name for a in model.by_type("IfcAlignment")], len(model.by_type("IfcReferent"))), (["Edge"], 0))
        self.near(self.at(model, "LEFT", [50])[0], (50, 3.5, 0), 1e-3, "an edge keeps its place")
        self.assertEqual((rule_errors(model), self.unused(model)), ([], []))
        run(model, {"tool": "delete_elements", "ids": [model.by_type("IfcAlignment")[0].GlobalId], "confirm": True})
        self.assertEqual((len(model.by_type("IfcCompositeCurve")), len(model.by_type("IfcOffsetCurveByDistances")), self.unused(model)), (0, 0, []))

    def test_refusals(self):
        model = model_in()
        run(model, straight())
        one = lambda **k: [dict({"distance": 0, "side": "LEFT", "value": 1}, **k)]  # noqa: E731
        for words, fields in (("give superelevation, width or edges", {}), ("which is 100 m long", {"width": one(distance=101)}), ("side must be LEFT", {"width": one(side="UP")}),
                              ("at least 0 m", {"width": one(value=-1)}), ("0.025 for 2.5 %", {"superelevation": one(value=2.5)}), ("must be LINEAR or null", {"superelevation": one(transition="CONST")}),
                              ("for the same side", {"width": one() + one(side="BOTH")}), ("follows the widths", {"edges": [{"side": "LEFT"}]}), ("gives no transition", {"width": one() + one(distance=50, value=2), "edges": [{"side": "LEFT"}]}),
                              ("another alignment named", {"width": one(), "edges": [{"side": "LEFT", "name": "Line"}]}), ("each once", {"width": one(), "edges": [{"side": "LEFT"}, {"side": "LEFT"}]})):
            refused(self, model, words, self.events(**fields))
        self.assertEqual(len(model.by_type("IfcReferent")), 0)


class UnitTest(Close):
    """An alignment in a file whose units change."""

    def test_the_curves_keep_their_place(self):
        with open(os.path.join(os.path.dirname(HERE), "conformance", "stretch.json"), encoding="utf-8") as f:
            case = json.load(f)
        model = core.new_model(**case["base"])
        core.ChangeSet(model).apply(case["steps"][:12])

        self.assertTrue(model.by_type("IfcPolynomialCurve"), "a parabola among them")

        def places():
            """Every fifth metre's frame of the plan, profile and cant curves."""
            return [f for a in sorted(model.by_type("IfcAlignment"), key=lambda a: a.Name) for r in a.Representation.Representations for c in r.Items
                    for f in frames(c, [5.0 * n + 0.5 for n in range(int(length[a.Name] // 5))])]
        length = {x["name"]: x["length"] for x in core.facts(model)["alignments"]["lines"]}
        facts, before = core.facts(model)["alignments"], places()
        self.assertEqual(len(before), 116)
        for unit in ("m", "ft", "mm"):
            core.ChangeSet(model).apply([{"tool": "set_units", "length": unit, "convert": True}])
            self.assertEqual(core.facts(model)["alignments"], facts, unit)
            for a, b in zip(places(), before):
                for v, w in zip(a, b):
                    self.near(v, w, 1e-6, unit)
            self.assertEqual(rule_errors(model), [])


class PositionTest(Close):
    """An alignment's one IfcRelPositions: its stations and what stands along it (P-1913, 1.101.0)."""
    COLUMN = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [1, 1], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.2, "depth": 6}}

    @staticmethod
    def related(model):
        return {r.RelatingPositioningElement.Name: sorted(p.Name for p in r.RelatedProducts) for r in model.by_type("IfcRelPositions")}

    def two(self):
        model = model_in()
        other = dict(straight(start_station=500), name="Other")
        run(model, straight(start_station=0), other, *(dict(self.COLUMN, name=n) for n in "ABC"), {"tool": "place_along", "ids": ["new-3", "new-4"], "alignment": "Line", "distance": 20, "spacing": 10},
            {"tool": "place_along", "ids": ["new-5"], "alignment": "Line", "distance": 60, "rotation": 30})
        return model, {e.Name: e.GlobalId for e in model.by_type("IfcColumn")}

    def test_one_each(self):
        model, ids = self.two()
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "B", "C"], "Other": ["0+500.000"]})
        self.assertEqual(len(model.by_type("IfcRelPositions")), 2)
        for e in model.by_type("IfcColumn"):  # SPS005 and SPS007, the rules in force
            self.assertEqual([len(e.ContainedInStructure), len(e.Decomposes), len(e.Nests), len(e.ReferencedInStructures)], [1, 0, 0, 0])
        for r in model.by_type("IfcReferent"):  # ALB005
            self.assertTrue(r.PositionedRelativeTo[0].RelatingPositioningElement.is_a("IfcAlignment"))
        guid = next(r for r in model.by_type("IfcRelPositions") if r.RelatingPositioningElement.Name == "Line").GlobalId
        run(model, {"tool": "place_along", "ids": [ids["A"]], "alignment": "Line", "distance": 25}, {"tool": "place_along", "ids": [ids["B"]], "alignment": "Other", "distance": 5})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "C"], "Other": ["0+500.000", "B"]})
        self.assertEqual(model.by_guid(guid).RelatingPositioningElement.Name, "Line")
        run(model, {"tool": "set_stationing", "id": "Line", "referents": [{"distance": 0, "station": 0}, {"distance": 50, "station": 50}]})
        self.assertEqual(self.related(model)["Line"], ["0+000.000", "0+050.000", "A", "C"])
        run(model, {"tool": "set_stationing", "id": "Line", "referents": []}, {"tool": "delete_elements", "ids": [ids["A"], ids["C"]], "confirm": True})
        self.assertEqual(self.related(model), {"Other": ["0+500.000", "B"]}, "an empty one goes")
        run(model, {"tool": "delete_elements", "ids": [next(a.GlobalId for a in model.by_type("IfcAlignment") if a.Name == "Other")], "confirm": True})
        self.assertEqual((self.related(model), len(model.by_type("IfcColumn"))), ({}, 1))
        self.assertEqual(rule_errors(model), [])

    def test_the_round_trip_and_an_older_file(self):
        model, ids = self.two()
        again = ifcopenshell.file.from_string(model.to_string())
        run(again, {"tool": "edit_alignment", "id": "Line", "start": [500, 0]})
        self.assertEqual(self.related(again), self.related(model))
        old = ifcopenshell.file.from_string(model.to_string())
        for r in old.by_type("IfcRelPositions"):
            old.remove(r)
        before = {n: placed(old.by_guid(g)) for n, g in ids.items()}
        facts = core.facts(old)["alignments"]
        self.assertEqual(facts, core.facts(model)["alignments"])
        run(old, {"tool": "edit_alignment", "id": "Line", "description": "Main"})
        self.assertEqual((self.related(old), {n: placed(old.by_guid(g)) for n, g in ids.items()}), ({}, before), "nothing is related by itself")
        run(old, {"tool": "place_along", "ids": [ids["A"]], "alignment": "Line", "station": 40})
        self.assertEqual(self.related(old), {"Line": ["A"]})
        run(old, {"tool": "delete_elements", "ids": [ids["B"]], "confirm": True})
        self.assertEqual(rule_errors(old), [])

    def test_what_is_swept(self):
        """An element swept along a line is in its relationship (P-1991, 1.102.0), when the line changes, and leaves it when it is moved or deleted."""
        model = model_in()
        layer = {"tool": "create_element", "ifc_class": "IfcCourse", "shape": {"profile": "polygon", "outline": [[-1, -0.5], [1, -0.5], [1, 0], [-1, 0]], "alignment": {"id": "Line"}}}
        run(model, straight(start_height=5, start_station=0, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]), dict(layer, name="Top"), dict(layer, name="Base"),
            dict(self.COLUMN, name="A"), {"tool": "place_along", "ids": ["new-4"], "alignment": "Line", "distance": 20})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "Base", "Top"]})
        self.assertEqual(len(model.by_type("IfcRelPositions")), 1)
        for e in model.by_type("IfcCourse"):  # SPS005 and SPS007, the rules in force
            self.assertEqual([len(e.ContainedInStructure), len(e.PositionedRelativeTo)], [1, 1])
        run(model, {"tool": "edit_alignment", "id": "Line", "start": [500, 0]})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "Base", "Top"]})
        top, base = [next(e for e in model.by_type("IfcCourse") if e.Name == n) for n in ("Top", "Base")]
        cs = run(model, {"tool": "transform_elements", "ids": [top.GlobalId], "dx": 3})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "Base"]})
        self.assertEqual([("IfcRelPositions" in n, "place_along" in n) for n in cs.notes if "was moved" in n], [(True, False)], cs.notes)
        run(model, {"tool": "copy_elements", "ids": [base.GlobalId], "dx": 0, "dy": 5})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A", "Base"]}, "a copy beside the line is not placed by it")
        run(model, {"tool": "delete_elements", "ids": [base.GlobalId], "confirm": True})
        self.assertEqual(self.related(model), {"Line": ["0+000.000", "A"]})
        self.assertEqual(rule_errors(model), [])

    def test_another_programs(self):
        """An element with a local placement that a file relates to the line, and one related to a station."""
        model, ids = self.two()
        run(model, dict(self.COLUMN, name="D", at=[7, 7]))
        d, a = [next(e for e in model.by_type("IfcColumn") if e.Name == n) for n in "DA"]
        line = next(x for x in model.by_type("IfcAlignment") if x.Name == "Line")
        rel = line.Positions[0]
        rel.RelatedProducts = list(rel.RelatedProducts) + [d]
        mark = next(r for r in model.by_type("IfcReferent") if r.Name == "0+500.000")
        model.create_entity("IfcRelPositions", GlobalId=ifcopenshell.guid.new(), RelatingPositioningElement=mark, RelatedProducts=[a])
        cs = run(model, {"tool": "rotate_elements", "ids": [d.GlobalId], "angle": 20, "about": [7, 7]})
        self.assertIn("D", self.related(model)["Line"], "turned where it stands")
        cs = run(model, {"tool": "transform_elements", "ids": [d.GlobalId], "dx": 1})
        self.assertNotIn("D", self.related(model)["Line"])
        self.assertTrue(any("IfcRelPositions" in n for n in cs.notes), cs.notes)
        run(model, {"tool": "place_along", "ids": [a.GlobalId], "alignment": "Line", "distance": 30})
        self.assertEqual([r.RelatingPositioningElement.Name for r in a.PositionedRelativeTo], ["Line"], "no longer at the other line's station")
        self.assertEqual(rule_errors(model), [])


class PlaceTest(Close):
    COLUMN = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [1, 1], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.2, "depth": 6}}

    def test_along_the_track(self):
        """Every lean, offsets and a turn: IfcOpenShell puts them where their CartesianPosition says."""
        for milli in (False, True):
            model = model_in(milli)
            run(model, alignment(start_height=12, vertical=PROFILE, cant=CANT, rail_head_distance=1.5))
            for follow in ("plan", "profile", "cant"):
                for turn in (0, 90):
                    n = len(model.by_type("IfcColumn"))
                    run(model, self.COLUMN, self.COLUMN, {"tool": "place_along", "ids": ["new-1", "new-2"], "alignment": "Line", "distance": 20, "spacing": 140, "offset_lateral": 3.5, "offset_vertical": 0.4,
                                                          "rotation": turn, "follow": follow})
                    for e in model.by_type("IfcColumn")[n:]:
                        got, back = placed(e), core._cs_placement(e.ObjectPlacement)
                        s = 0.001 if milli else 1
                        self.near(got[0], [c * s for c in back[3]], 1e-5, (follow, turn))
                        for i in range(3):
                            self.near(got[i + 1], back[i], 2e-5, (follow, turn, i))
                        if follow == "plan":
                            self.near(got[3], (0, 0, 1), msg="plumb")
                        # A turn is a placement of its own beneath the line's, which has no RefDirection (1.97.0).
                        pl = e.ObjectPlacement
                        self.assertEqual(pl.is_a(), "IfcLocalPlacement" if turn else "IfcLinearPlacement")
                        self.assertIsNone(core._al_placement(e).RelativePlacement.RefDirection)
                        self.assertEqual(core._al_placement(e), pl.PlacementRelTo if turn else pl)
                        refused(self, model, "place_along", {"tool": "rotate_elements", "ids": [e.GlobalId], "angle": 10, "about": [0, 0]})
            self.assertEqual(rule_errors(model), [])
            self.assertEqual(self.unused(model), [])
            [guid] = [e.GlobalId for e in model.by_type("IfcColumn")][:1]
            run(model, {"tool": "place_along", "ids": [guid], "alignment": "Line", "distance": 0})
            self.near(placed(model.by_guid(guid))[0], (100, 200, 12))
            self.assertEqual(self.unused(model), [])
            refused(self, model, "place_along", {"tool": "transform_elements", "ids": [guid], "dx": 1})

    def test_refusals(self):
        model = model_in()
        run(model, straight(), self.COLUMN, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3},
            {"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 4], "thickness": 0.2, "height": 3})
        c, w = model.by_type("IfcColumn")[0].GlobalId, model.by_type("IfcWall")[0].GlobalId
        for words, fields in (("give one of distance", {}), ("give one of distance", {"distance": 1, "station": 1}), ("need spacing", {"ids": [c, w], "distance": 0}), ("would stand 120 m", {"distance": 120}),
                              ("no cant to follow", {"distance": 1, "follow": "cant"}), ("joined to other walls", {"ids": [w], "distance": 1}), ("has no stations", {"station": 1}),
                              ("no alignment", {"alignment": "Other", "distance": 1})):
            with self.subTest(words):
                refused(self, model, words, dict({"tool": "place_along", "ids": [c], "alignment": "Line"}, **fields))


@unittest.skipUnless(importlib.util.find_spec("ifc5d"), "needs ifc5d")
class VolumeTest(Close):
    """What IfcOpenShell measures of a solid along an alignment, against volumes reckoned by hand, near the origin and at map coordinates
    (1.99.0): 0.9.0.post1 leaves two faces inside each such solid."""
    PLACES = ((0, 0), (672345.678, 6580123.456))
    BESIDE = [[2, 0], [3.5, -0.05], [3.5, -0.3], [2, -0.2]]
    CLASSES = ("IfcBuildingElementProxy", "IfcSlab", "IfcCourse")  # measured on the kernel's triangles, those and one the core reckons itself

    def swept(self, at, ifc_class, outline, plan):
        model = model_in()
        run(model, alignment(plan=plan, start=list(at), direction=0, start_height=10, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]),
            {"tool": "create_element", "ifc_class": ifc_class, "name": "Layer", "shape": {"profile": "polygon", "outline": outline, "alignment": {"id": "Line"}}})
        return model, model.by_type(ifc_class)[0]

    def volumes(self, e):
        return [v for q in el.get_psets(e, qtos_only=True).values() for k, v in q.items() if k in ("GrossVolume", "NetVolume", "Volume")]

    def cases(self):
        area = turn = 0.0
        for (a, b), (c, d) in zip(self.BESIDE, self.BESIDE[1:] + self.BESIDE[:1]):
            area, turn = area + (a * d - c * b) / 2, turn + (a + c) * (a * d - c * b) / 6
        road = [{"type": "line", "length": 40}, {"type": "arc", "length": 45, "start_radius": 70}]
        # the section's area times the way its centre goes: 40 m straight on, then 45 m of an arc of 70 m to the left, nearer its middle
        yield self.BESIDE, road, abs(area) * (40 + 45 * (1 - turn / area / 70))
        yield [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], road, 2 * 85  # with its middle on the line
        yield [[-2, -0.5], [2, -0.5], [2, 0.5], [-2, 0.5]], [{"type": "line", "length": 50}, {"type": "line", "length": 50, "turn": 60}], 400  # mitred

    def test_measured(self):
        for outline, plan, volume in self.cases():
            surfaces = set()
            for at in self.PLACES:
                for ifc_class in self.CLASSES:
                    with self.subTest(volume=volume, at=at, ifc_class=ifc_class):
                        model, e = self.swept(at, ifc_class, outline, plan)
                        run(model, {"tool": "compute_quantities", "ids": None})
                        got = self.volumes(e)
                        self.assertTrue(got)
                        for v in got + [core.ChangeSet.solid_volume(e)]:
                            self.assertLess(abs(v - volume), 0.002 * volume, v)
                        self.assertEqual(core.volumes_along(model), [])
                        if ifc_class == "IfcBuildingElementProxy":
                            surfaces.add(round(el.get_psets(e, qtos_only=True)["Qto_BuildingElementProxyQuantities"]["NetSurfaceArea"], 2))
                        triangles = core.ChangeSet.triangles_of(e)
                        a = triangles[0][0]
                        total = sum(core._cs_dot(*[[q - r for q, r in zip(p, a)] for p in t[:1]], core._cs_cross(*[[q - r for q, r in zip(p, a)] for p in t[1:]])) for t in triangles) / 6
                        self.assertLess(abs(abs(total) - volume), 0.002 * volume)
            self.assertEqual(len(surfaces), 1, "the same surface wherever it lies")

    def test_the_measures_are_put_back(self):
        import ifcopenshell.util.shape as shape_util
        before = shape_util.get_faces, shape_util.get_volume
        with self.assertRaises(ValueError), core._measuring(model_in()):
            raise ValueError
        self.assertEqual((shape_util.get_faces, shape_util.get_volume), before)

    def test_a_volume_from_before_is_found(self):
        import ifcopenshell.api.pset as pset
        outline, plan, volume = next(self.cases())
        right = None  # whether the kernel's own volume is
        for at in self.PLACES:
            for ifc_class in ("IfcSlab", "IfcCourse"):
                model, e = self.swept(at, ifc_class, outline, plan)
                raw = abs(core._plain_volume(ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), e).geometry))
                if right is None:  # as at the origin since IfcOpenShell 0.9.1; far from it the raw sum has lost some decimals
                    right = abs(raw - core.ChangeSet.solid_volume(e)) < 1e-6 * raw
                for was in (raw, volume * 1.02, volume):
                    pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": was, "Count": 1})
                    found = core.volumes_along(model)
                    if abs(was - volume) < 1e-3 or was == raw and right:
                        self.assertEqual(found, [])
                        continue
                    self.assertEqual([(r["id"], r["guid"], r["qto"], r["quantity"], r["was"]) for r in found], [(e.id(), e.GlobalId, "Own", "NetVolume", was)])
                    self.near([found[0]["now"]], [volume], 0.002 * volume)
                    self.assertEqual((core.volumes_along(model, ids=[e.id()]), core.volumes_along(model, ids=[])), (found, []))

    def test_with_a_cylinder_or_a_cone(self):
        """A solid along a line beside a cylinder or a cone, of which IfcOpenShell makes nothing: the volume measured with it is not told as wrong, one without it is (Dataspatium P-1994, P-1976)."""
        import ifcopenshell.api.pset as pset
        outline, plan = [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], [{"type": "line", "length": 10}]
        for kind, more in (("IfcRightCircularCylinder", math.pi * 0.64 * 2), ("IfcRightCircularCone", math.pi * 0.64 * 2 / 3)):
            with self.subTest(kind=kind):
                model, e = self.swept((0, 0), "IfcCourse", outline, plan)
                body = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
                tool = model.create_entity(kind, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((50.0, 50.0, 0.0))), 2.0, 0.8)
                body.Items, body.RepresentationType = [body.Items[0], model.createIfcCsgSolid(tool)], "SolidModel"
                run(model, {"tool": "compute_quantities", "ids": None})
                for v in self.volumes(e):
                    self.assertLess(abs(v - 20 - more), 0.1, "measured")
                self.assertEqual(core.volumes_along(model), [], "the right volume is not told as wrong")
                pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": 20.0})
                self.assertEqual([(r["qto"], r["was"]) for r in core.volumes_along(model)], [("Own", 20.0)], "the volume without it is")

    def drilled(self, model, e, at, voids):
        """A hole of radius 0.8 m plumb through an element at a place in the world, cut out of its body or by an opening."""
        unit = ifcopenshell.util.unit.calculate_unit_scale(model)
        point = lambda *c: model.createIfcCartesianPoint(tuple(float(v) for v in c))  # noqa: E731
        up, at = model.createIfcDirection((0.0, 0.0, 1.0)), [v / unit for v in at]
        tool = lambda c: model.createIfcExtrudedAreaSolid(model.createIfcCircleProfileDef("AREA", None, model.createIfcAxis2Placement2D(point(0, 0)), 0.8 / unit), model.createIfcAxis2Placement3D(point(*c)), up, 8.0 / unit)  # noqa: E731
        body = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
        if not voids:
            local = core._cs_at(core._cs_invert(core._cs_placement(e.ObjectPlacement)), at)
            body.Items, body.RepresentationType = [model.createIfcBooleanResult("DIFFERENCE", body.Items[0], tool(local))], "CSG"
            return
        shape = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(body.ContextOfItems, "Body", "SweptSolid", [tool((0, 0, 0))])])
        o = model.create_entity("IfcOpeningElement", GlobalId=ifcopenshell.guid.new(), Representation=shape,
                                ObjectPlacement=model.createIfcLocalPlacement(None, model.createIfcAxis2Placement3D(point(*at))))
        model.create_entity("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(), RelatingBuildingElement=e, RelatedOpeningElement=o)

    def test_with_a_hole(self):
        """A hole in a solid along a line, cut out of the body or by an opening (1.123.0): 0.9.0 gave 13.7 or 93.4 of 18.0 m3 for the first."""
        outline, hole = [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], math.pi * 0.64
        for at in self.PLACES:
            for ifc_class in ("IfcCourse", "IfcWall", "IfcBuildingElementProxy"):
                for x, plan in ((3.3, [{"type": "line", "length": 10}]), (5.0, [{"type": "line", "length": 10}]), (5.0, [{"type": "line", "length": 8}, {"type": "arc", "length": 12, "start_radius": 40}])):
                    for voids in (False, True):
                        with self.subTest(at=at, ifc_class=ifc_class, x=x, plan=len(plan), voids=voids):
                            model, e = self.swept(at, ifc_class, outline, plan)
                            self.drilled(model, e, [at[0] + x, at[1], 6.0], voids)
                            want = 2 * sum(p["length"] for p in plan) - hole
                            cs = run(model, {"tool": "compute_quantities", "ids": None})
                            got = el.get_psets(e, qtos_only=True)
                            net = [v for q in got.values() for k, v in q.items() if k in ("NetVolume", "Volume") or not voids and k == "GrossVolume"]
                            self.assertTrue(net, (got, cs.notes))
                            for v in net + [core.ChangeSet.solid_volume(e)]:
                                self.assertAlmostEqual(v, want, delta=0.03)
                            self.assertEqual(core.volumes_along(model), [])
                            if not voids:
                                a = core.ChangeSet.triangles_of(e)
                                o = a[0][0]
                                total = sum(core._cs_dot([q - r for q, r in zip(t[0], o)], core._cs_cross(*[[q - r for q, r in zip(p, o)] for p in t[1:]])) for t in a) / 6
                                self.assertAlmostEqual(abs(total), want, delta=0.03)

    def test_a_wrong_volume_of_a_drilled_one_is_found(self):
        import ifcopenshell.api.pset as pset
        model, e = self.swept((0, 0), "IfcCourse", [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], [{"type": "line", "length": 10}])
        self.drilled(model, e, [5.0, 0.0, 6.0], False)
        pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": 13.6667})
        found = [r for r in core.volumes_along(model) if r["qto"] == "Own"]
        self.assertEqual([r["was"] for r in found], [13.6667])
        self.assertAlmostEqual(found[0]["now"], 20 - math.pi * 0.64, 2)

    def test_a_hole_in_a_wall(self):
        """The same hole in walls of the core's forms and one swept along a curve otherwise: those the kernel measures right."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            for more in ({}, {"through": [2, 1.5]}):
                for voids in (False, True):
                    with self.subTest(schema=schema, curved=bool(more), voids=voids):
                        model = base_model(schema)
                        run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, dict({"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 2.0, "height": 3, "name": None}, **more))
                        e = model.by_type("IfcWall")[0]
                        whole = core.ChangeSet.solid_volume(e)
                        x, y = (2.0, 1.5) if more else (2.0, 0.0)
                        self.drilled(model, e, [x, y, -1.0], voids)
                        run(model, {"tool": "compute_quantities", "ids": None})
                        want = whole - math.pi * 0.64 * 3
                        net = [v for q in el.get_psets(e, qtos_only=True).values() for k, v in q.items() if k == "NetVolume"]
                        self.assertTrue(net)
                        for v in net + [core.ChangeSet.solid_volume(e)]:
                            self.assertAlmostEqual(v, want, delta=0.05)

    def test_a_hole_in_a_wall_swept_along_a_curve(self):
        """And one whose body is a profile swept along an arc (IfcFixedReferenceSweptAreaSolid) or an axis turned about (IfcRevolvedAreaSolid)."""
        for kind in ("IfcFixedReferenceSweptAreaSolid", "IfcRevolvedAreaSolid"):
            for voids in (False, True):
                with self.subTest(kind=kind, voids=voids):
                    model, e = self.swept((0, 0), "IfcWall", [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], [{"type": "line", "length": 10}])
                    point = lambda *c: model.createIfcCartesianPoint(tuple(float(v) for v in c))  # noqa: E731
                    way = lambda *c: model.createIfcDirection(tuple(float(v) for v in c))  # noqa: E731
                    profile = model.createIfcRectangleProfileDef("AREA", None, None, 2.0, 1.0)  # 2 m along the radius, 1 m up
                    if kind == "IfcRevolvedAreaSolid":  # a quarter of a ring of radius 10 m about the z axis, from the x axis
                        at = model.createIfcAxis2Placement3D(point(10, 0, 0), way(0, -1, 0), way(1, 0, 0))
                        solid = model.create_entity(kind, profile, at, model.createIfcAxis1Placement(point(-10, 0, 0), way(0, 1, 0)), math.pi / 2)
                    else:
                        arc = model.createIfcIndexedPolyCurve(model.createIfcCartesianPointList3D([[10.0, 0.0, 0.0], [10 * math.sqrt(0.5)] * 2 + [0.0], [0.0, 10.0, 0.0]]),
                                                              [model.createIfcArcIndex((1, 2, 3))])
                        solid = model.create_entity(kind, SweptArea=model.createIfcRectangleProfileDef("AREA", None, None, 1.0, 2.0), Directrix=arc, FixedReference=way(0, 0, 1))
                    body = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
                    body.Items, body.RepresentationType = [solid], "AdvancedSweptSolid"
                    whole = core.ChangeSet.solid_volume(e)
                    self.assertAlmostEqual(whole, 2 * 10 * math.pi / 2, delta=0.1)
                    mid = core._cs_at(core._cs_placement(e.ObjectPlacement), [10 * math.sqrt(0.5)] * 2 + [-3.0])
                    self.drilled(model, e, mid, voids)
                    self.assertAlmostEqual(core.ChangeSet.solid_volume(e), whole - math.pi * 0.64, delta=0.03)

    def test_faces_that_do_not_close(self):
        """Then the volume is neither written nor left from before, and a note says so."""
        from unittest import mock
        model, e = self.swept((0, 0), "IfcCourse", [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], [{"type": "line", "length": 10}])
        self.drilled(model, e, [5.0, 0.0, 6.0], False)
        run(model, {"tool": "compute_quantities", "ids": None})
        had = {"Qto_CourseBaseQuantities." + k: v for k, v in el.get_psets(e, qtos_only=True)["Qto_CourseBaseQuantities"].items() if k.endswith("Volume")}
        self.assertTrue(self.volumes(e))
        before = model.to_string().encode()
        with mock.patch.object(core, "_mesh_open", lambda *_: True):
            cs = run(model, {"tool": "compute_quantities", "ids": None})
            self.assertIsNone(core.ChangeSet.solid_volume(e))
        self.assertEqual(self.volumes(e), [])
        self.assertTrue(any("could not be counted" in n for n in cs.notes), cs.notes)
        self.assertIn(e.id(), cs.changed)  # what went is told: the element is among the changed, and the versions give what it had (1.125.0)
        self.assertTrue(any(e.id() in step["changed"] for step in cs.step_log), cs.step_log)
        [told] = core.compare_versions(before, model.to_string().encode())["changed"]
        self.assertEqual((told["guid"], {a["path"]: a["old"] for a in told["attributes"] if a["new"] is None}), (e.GlobalId, had))

    def test_open_and_closed(self):
        import numpy as np
        v = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float) + 1e6
        f = np.array([[0, 1, 3], [0, 3, 2], [4, 7, 5], [4, 6, 7], [0, 5, 1], [0, 4, 5], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        self.assertFalse(core._mesh_open(v, f))
        self.assertTrue(core._mesh_open(v, f[1:]))
        self.assertAlmostEqual(core._mesh_volume(v, f), 1, 6)
        parted = np.vstack([v, [(v[0] + v[1]) / 2]])  # one side has a corner in the middle of an edge, the other has not
        g = np.vstack([f[1:], [[0, 8, 3], [8, 1, 3]]])
        self.assertFalse(core._mesh_open(parted, g))

    def test_with_a_kernel_that_is_right(self):
        """The volume that IfcOpenShell 0.9.0 gave is found also with a kernel that draws no stray faces, as the browser's (P-1930, 1.102.0)."""
        import types
        import ifcopenshell.api.pset as pset
        from unittest import mock
        real = ifcopenshell.geom.create_shape

        def mended(settings, e):
            held = real(settings, e)
            g, along = held.geometry, core._solids_along(e.file)
            items, faces = np.asarray(g.item_ids), np.asarray(g.faces).reshape(-1, 3)
            keep = np.ones(len(faces), dtype=bool)
            for i in along & set(items.tolist()):
                rows = np.flatnonzero(items == i)
                keep[rows] = ~core._stray_caps(np.asarray(g.verts).reshape(-1, 3), faces[rows])
            return types.SimpleNamespace(held=held, geometry=types.SimpleNamespace(verts=g.verts, faces=tuple(faces[keep].ravel().tolist()), item_ids=tuple(items[keep].tolist())))
        for outline, plan, volume in self.cases():
            for at in ((0, 0), (5, -3), self.PLACES[1]):
                model, e = self.swept(at, "IfcCourse", outline, plan)
                shape = real(ifcopenshell.geom.settings(), e)
                strays = len(core._kernel_mesh(shape.geometry, core._solids_along(model))[1]) * 3 < len(shape.geometry.faces)
                if not strays:
                    self.skipTest("the kernel here draws none")
                raws = [abs(core._plain_volume(shape.geometry)), core._mesh_volume(*core._kernel_mesh(shape.geometry, ()))]
                with mock.patch.object(ifcopenshell.geom, "create_shape", mended):
                    for was in raws:
                        pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": was})
                        self.assertEqual([r["was"] for r in core.volumes_along(model)], [was])
                        if abs(was - volume) > 0.001 * volume:  # its curves divided otherwise, as another kernel does
                            pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": was * (1 + 1e-4)})
                            self.assertEqual(len(core.volumes_along(model)), 1)
                    pset.edit_qto(model, qto=pset.add_qto(model, product=e, name="Own"), properties={"NetVolume": volume * 1.001})
                    self.assertEqual(core.volumes_along(model), [], "another program's rounding is not it")
        # A later kernel draws a straight stretch in one piece; 0.9.0 left its second face a step along it.
        model, e = self.swept((5, -3), "IfcCourse", [[-1, -0.5], [1, -0.5], [1, 0.5], [-1, 0.5]], [{"type": "line", "length": 30.2}])
        raw = real(ifcopenshell.geom.settings(), e).geometry
        ends = [[(x, -3 + y, 10 + z) for y, z in ((1, -0.5), (-1, -0.5), (-1, 0.5), (1, 0.5))] for x in (5, 35.2)]
        faces = [(1, 0, 3), (1, 3, 2), (4, 5, 7), (5, 6, 7)] + [t for i in range(4) for j in [(i + 1) % 4] for t in ((i, j, i + 4), (j, j + 4, i + 4))]
        block = types.SimpleNamespace(verts=[c for p in ends[0] + ends[1] for c in p], faces=[i for t in faces for i in t], item_ids=[next(iter(core._solids_along(model)))] * 12)
        self.assertAlmostEqual(core._mesh_volume(np.array(ends).reshape(-1, 3), np.array(faces)), 60.4, 6)
        for was in (abs(core._plain_volume(raw)), core._mesh_volume(*core._kernel_mesh(raw, ()))):
            self.assertTrue(any(abs(v - was) < 1e-6 * was for v in core._caps_back(model, block, core._solids_along(model))), was)


class SweepTest(Close):
    """create_element with shape.alignment."""
    OUTLINE = [[0, 0], [3, 0], [0, 1]]

    def swept(self, e):
        """The corners of a swept body in the world, in metres."""
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
        return [tuple(v[i:i + 3]) for i in range(0, len(v), 3)]

    def course(self, name="Course", **fields):
        return {"tool": "create_element", "storey": "Road", "ifc_class": "IfcCourse", "name": name, "shape": {"profile": "polygon", "outline": self.OUTLINE, "alignment": dict({"id": "Line"}, **fields)}}

    def test_a_course_and_a_kerb(self):
        for milli in (False, True):
            model = model_in(milli)
            run(model, straight(start_height=5, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}]),
                {"tool": "create_spatial", "ifc_class": "IfcRoad", "name": "Road", "parent": "Site", "at": [7, 8], "elevation": 2, "rotation": 30},
                self.course(to=30), self.course("Kerb", **{"from": 90, "offset_lateral": 4, "offset_vertical": 0.5}))
            a, b = model.by_type("IfcCourse")
            self.assertEqual(a.ContainedInStructure[0].RelatingStructure.is_a(), "IfcRoad")
            pts = self.swept(a)
            self.near([f(p[i] for p in pts) for i in range(3) for f in (min, max)], (0, 30, 0, 3, 5, 6), 1e-5, "x to the left of the line, y up, wherever the road is placed")
            self.near([f(p[i] for p in self.swept(b)) for i in range(3) for f in (min, max)], (90, 100, 4, 7, 5.5, 6.5))
            self.assertEqual(rule_errors(model), [])
            run(model, {"tool": "edit_alignment", "id": "Line", "direction": 90, "start_height": 7})
            self.near([f(p[i] for p in self.swept(a)) for i in range(3) for f in (min, max)], (-3, 0, 0, 30, 7, 8), 1e-5, "it follows the line")
            refused(self, model, "IfcCourse", {"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 60}], "vertical": []})
            self.assertEqual(self.unused(model), [])
            run(model, {"tool": "delete_elements", "ids": [a.GlobalId, b.GlobalId], "confirm": True})
            self.assertEqual((len(model.by_type("IfcSectionedSolidHorizontal")), self.unused(model)), (0, []))

    def test_a_rail_on_a_curve(self):
        model = model_in()
        cs = run(model, alignment(start_height=12, vertical=PROFILE, cant=CANT, rail_head_distance=1.5),
                 {"tool": "create_element", "ifc_class": "IfcRail", "predefined_type": "RAIL", "name": "Left", "shape": {"profile": "i", "x": 0.15, "y": 0.172, "wall": 0.0165, "flange": 0.03, "alignment": {"id": "new-1", "offset_lateral": 0.75, "offset_vertical": -0.086, "follow": "cant"}}})
        [e] = model.by_type("IfcRail")
        line, pts = cs.alignment_line(model.by_type("IfcAlignment")[0]), self.swept(e)
        end = line.frame(350, "cant", 0.75, -0.086)[3]
        near = [p for p in pts if sum((a - b) ** 2 for a, b in zip(p, end)) < 0.2 ** 2]
        self.assertTrue(near, "the rail's end stands at the line's")
        self.near([(max(p[i] for p in near) + min(p[i] for p in near)) / 2 for i in range(3)], end, 0.01)
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = model_in()
        run(model, straight(), {"tool": "create_spatial", "ifc_class": "IfcRoad", "name": "Road", "parent": "Site"})
        for words, fields in (("not a stretch", {"to": 120}), ("not a stretch", {"from": 50, "to": 50}), ("no cant to follow", {"follow": "cant"}), ("no alignment", {"id": "Other"})):
            refused(self, model, words, self.course(**fields))
        refused(self, model, "leave at, shape.depth null", dict(self.course(), at=[1, 1], shape=dict(self.course()["shape"], depth=3)))
        refused(self, model, "not in the project", dict(self.course(), storey="project"))
        refused(self, base_model("IFC4"), "needs IFC 4.3", self.course())


if __name__ == "__main__":
    unittest.main()
