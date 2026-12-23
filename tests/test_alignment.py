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
import ifcopenshell.api.unit  # noqa: E402
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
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
            self.assertTrue(any("corner in plan where these horizontal segments begin: 2 (30.0 degrees), 4 (-45.0 degrees)" in n for n in cs.notes), cs.notes)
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
        self.assertTrue(any("the new ones give no turn: 2 (30.0 degrees), 4 (-45.0 degrees)" in n for n in cs.notes), cs.notes)
        cs = run(model, {"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 140}]})
        self.assertFalse(any("corner" in n for n in cs.notes), cs.notes)

    def test_a_rounding_is_no_corner(self):
        model, a, _ = self.line()
        third = model.by_type("IfcAlignmentHorizontalSegment")[2]
        third.StartDirection = third.StartDirection + 5e-5
        self.assertEqual([t is None for t in self.turns(model)], [True, False, True, False])

    def test_a_profile_swept_past_a_corner(self):
        model, _, _ = self.line()
        cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCourse", "name": "Course", "shape": {"profile": "rectangle", "x": 4, "y": 1, "alignment": {"id": "Line", "to": 80}}})
        self.assertTrue(any("past a corner of the line, 50 m along it" in n for n in cs.notes), cs.notes)
        cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCourse", "name": "Next", "shape": {"profile": "rectangle", "x": 4, "y": 1, "alignment": {"id": "Line", "from": 50, "to": 80}}})
        self.assertFalse(any("corner" in n for n in cs.notes), cs.notes)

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

    def test_deleted(self):
        model, a = self.track()
        run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 6}},
            {"tool": "place_along", "ids": ["new-1"], "alignment": "Line", "distance": 120, "rotation": 90})
        [e] = model.by_type("IfcColumn")
        before = placed(e)
        cs = run(model, {"tool": "delete_elements", "ids": [a.GlobalId], "confirm": True})
        self.assertEqual([len(model.by_type(c)) for c in ("IfcLinearElement", "IfcReferent", "IfcAlignmentSegment", "IfcCompositeCurve", "IfcRelNests", "IfcAlignment")], [0] * 6)
        self.assertEqual(e.ObjectPlacement.is_a(), "IfcLocalPlacement")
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
