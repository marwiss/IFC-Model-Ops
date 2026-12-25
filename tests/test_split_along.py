# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of split_along (1.112.0): what is swept along an alignment cut into stretches of its own.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_split_along
"""
import math
import unittest

from test_pavement import LINE, PAVEMENT, courses
from test_planning import HAS_IFCOPENSHELL, Case, core, rule_errors

KERB = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcKerb", "name": "Kerb",
        "shape": {"profile": "rectangle", "x": 0.2, "y": 0.4, "alignment": {"id": "Line", "from": 10, "to": 90, "offset_lateral": 3}}}
CORNER = dict(LINE, horizontal=[{"type": "line", "length": 50}, {"type": "line", "length": 50, "turn": 40}])


class NamesTest(unittest.TestCase):
    def test_no_part_hides_another(self):
        """The parts a change set is made of share one namespace: a method of one must not take the place of another's.
        declare does the same in both places it is written."""
        parts, had, twice = [c for c in core.ChangeSet.__mro__ if c is not object], {}, []
        for c in parts:
            for name in vars(c):
                if callable(getattr(c, name)) and not name.startswith("__") and name != "declare":
                    if name in had:
                        twice.append((name, had[name], c.__name__))
                    had[name] = c.__name__
        self.assertEqual(twice, [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class SplitAlongTest(Case):
    def kerb(self, *more, line=LINE):
        model, cs = self.start("IFC4X3_ADD2", [line, KERB] + list(more))
        return model, cs, model.by_type("IfcKerb")[0]

    def refused(self, cs, op, words):
        before = cs.m.to_string()
        super().refused(cs, op, words)
        self.assertEqual(cs.m.to_string(), before)

    def qto(self, e):
        import ifcopenshell.util.element as el
        return next(iter(el.get_psets(e, qtos_only=True).values()))

    def runs(self, cs, parts):
        return [tuple(round(cs.swept_along(p)[k], 6) for k in ("from", "to")) for p in parts]

    def ends(self, e):
        """The corners of the body's first and last section, drawn by IfcOpenShell itself, in metres."""
        import ifcopenshell.geom
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
        return {tuple(round(c, 4) for c in v[i:i + 3]) for i in range(0, len(v), 3)}

    def test_parts_meet_in_an_arc_and_on_a_slope(self):
        model, cs, e = self.kerb({"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_KerbCommon", "properties": {"Upstand": 0.12}})
        cs.base_quantities()
        guid, whole = e.GlobalId, self.qto(e)
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [80, 40]}])
        cs.base_quantities()
        parts = [e, cs.refs["new-3"], cs.refs["new-4"]]
        self.assertEqual(self.runs(cs, parts), [(10, 40), (40, 80), (80, 90)])
        self.assertEqual(e.GlobalId, guid)
        self.assertEqual(len({p.GlobalId for p in parts}), 3)
        self.assertEqual({(p.is_a(), p.Name, p.ContainedInStructure[0].RelatingStructure.Name) for p in parts}, {("IfcKerb", "Kerb", "Plan 1")})
        import ifcopenshell.util.element as el
        self.assertEqual([el.get_psets(p)["Pset_KerbCommon"]["Upstand"] for p in parts], [0.12] * 3)
        got = [self.qto(p) for p in parts]
        for k in ("Length", "GrossVolume") if "GrossVolume" in whole else ("Length",):
            self.assertAlmostEqual(sum(q[k] for q in got), whole[k], 6)
        self.assertEqual(len({p.Representation.Representations[0].Items[0].Directrix for p in parts}), 1)
        self.assertEqual({p.id() for r in model.by_type("IfcRelPositions") for p in r.RelatedProducts} & {p.id() for p in parts}, {p.id() for p in parts})
        a, b, c = (self.ends(p) for p in parts)
        self.assertEqual((len(a & b), len(b & c)), (4, 4))  # the four corners of each cut, in both parts
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_volume_of_a_course(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE] + courses())
        cs.base_quantities()
        e = cs.refs["new-3"]
        before = self.qto(e)["GrossVolume"]
        cs.apply([{"tool": "split_along", "id": "new-3", "at": [33.3, 61, 77]}])
        cs.base_quantities()
        self.assertAlmostEqual(sum(self.qto(cs.refs[r])["GrossVolume"] for r in ("new-3", "new-5", "new-6", "new-7")), before, 6)

    def test_a_pavement_with_its_courses(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE] + courses() + [PAVEMENT])
        cs.base_quantities()
        p = cs.refs["new-5"]
        before = self.qto(p)
        cs.apply([{"tool": "split_along", "id": "new-5", "at": [30, 70]}])
        cs.base_quantities()
        parts = [p, cs.refs["new-6"], cs.refs["new-7"]]
        self.assertEqual([x.is_a() for x in parts], ["IfcPavement"] * 3)
        self.assertEqual([[c.Name for c in cs.direct_parts(x)] for x in parts], [["Wearing", "Base", "Subbase"]] * 3)
        self.assertEqual([set(self.runs(cs, cs.direct_parts(x))) for x in parts], [{(0, 30)}, {(30, 70)}, {(70, 100)}])
        got = [self.qto(x) for x in parts]
        for k in ("Length", "GrossVolume"):
            self.assertAlmostEqual(sum(q[k] for q in got), before[k], 6)
        self.assertEqual([round(q["Depth"] * cs.scale, 6) for q in got], [0.6] * 3)
        self.assertEqual({x.PredefinedType for x in parts}, {"FLEXIBLE"})
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_markings_follow_their_part(self):
        dash = lambda x: [[x, -0.05, 5], [x + 3, -0.05, 5], [x + 3, 0.05, 5], [x, 0.05, 5]]  # noqa: E731
        mark = lambda name, *at: {"tool": "create_surface_feature", "name": name, "element": "new-2", "kind": "LINEMARKING", "faces": [dash(x) for x in at]}  # noqa: E731
        model, cs = self.start("IFC4X3_ADD2", [LINE, courses()[0], mark("near", 5), mark("far", 40), mark("across", 5, 40)])
        e = cs.refs["new-2"]
        ids = {f.Name: f.GlobalId for f in model.by_type("IfcSurfaceFeature")}
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [20]}])
        self.assertEqual({f.Name for f in cs.surface_features_of(e)}, {"near", "across"})
        self.assertEqual({f.Name for f in cs.surface_features_of(cs.refs["new-6"])}, {"far", "across"})
        self.assertEqual({f.Name: f.GlobalId for f in model.by_type("IfcSurfaceFeature") if f in cs.surface_features_of(e) or f.Name == "far"}, ids, "the first part keeps its GlobalId")
        self.assertIn("1 marking on %s is divided at the cuts, so that each part keeps what lies on it" % cs.element_label(e), cs.notes)
        self.assertFalse(any("across a cut" in n for n in cs.notes), "each dash lies in one part")
        self.assertEqual(rule_errors(model), [])

    def painted(self, cs, e):
        """[(from, to)] along the line for each face of a marking, its Area and its Length in metres (None without)."""
        import ifcopenshell.util.element as el
        line = cs.alignment_line(cs.m.by_type("IfcAlignment")[0])
        rings = cs.marking_rings(e)
        at = [[line.nearest(p, 0.0, line.length) for p in ring] for ring in rings]
        q = el.get_psets(e, qtos_only=True)["Qto_SurfaceFeatureBaseQuantities"]
        return sorted((round(min(d), 3), round(max(d), 3)) for d in at), q["Area"], q["Length"] * cs.scale if "Length" in q else None

    def stripe(self, cs, a, b, lateral, width, step=1.0):
        """A stripe from a to b along the line as triangles, the way the app draws one."""
        line = cs.alignment_line(cs.m.by_type("IfcAlignment")[0])
        n = max(1, math.ceil((b - a) / step))
        ds = [a + (b - a) * i / n for i in range(n + 1)]
        side = lambda d, s: [round(c, 6) for c in line.frame(d, "profile", lateral + s * width / 2.0)[3]]  # noqa: E731
        out = []
        for c, d in zip(ds, ds[1:]):
            p, q, r, s = side(c, -1), side(d, -1), side(d, 1), side(c, 1)
            out += [[p, q, r], [p, r, s]]
        return out

    def test_a_line_is_divided_at_the_cuts(self):
        """An edge line all along the road, in a bend and on a slope: when the middle is taken for a junction, the line on both sides stays."""
        import ifcopenshell.util.element as el
        model, cs = self.start("IFC4X3_ADD2", [LINE] + courses() + [PAVEMENT])
        faces = self.stripe(cs, 2, 98, 2.8, 0.1)
        cs.apply([{"tool": "create_surface_feature", "name": "Edge line", "element": "new-2", "kind": "LINEMARKING", "faces": faces, "length": 96},
                  {"tool": "set_properties", "ids": ["new-6"], "pset": "Pset_RoadMarkingCommon", "properties": {"MaterialColour": "White"}}])
        e = cs.refs["new-6"]
        style = model.create_entity("IfcSurfaceStyle", Name="White", Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", SurfaceColour=model.createIfcColourRgb(None, 1.0, 1.0, 1.0))])
        model.create_entity("IfcStyledItem", Item=e.Representation.Representations[0].Items[0], Styles=[style])
        guid, (_, area, _) = e.GlobalId, self.painted(cs, e)
        cs.apply([{"tool": "split_along", "id": "new-5", "at": [40.25, 71.5]}])
        self.assertEqual(rule_errors(model), [])
        lines = sorted(model.by_type("IfcSurfaceFeature"), key=lambda f: self.painted(cs, f)[0])
        self.assertEqual(lines[0].GlobalId, guid)
        got = [self.painted(cs, f) for f in lines]
        self.assertEqual([(s[0][0], max(b for _, b in s)) for s, _, _ in got], [(2, 40.25), (40.25, 71.5), (71.5, 98)])
        self.assertAlmostEqual(sum(a for _, a, _ in got), area, 5)
        self.assertAlmostEqual(sum(n for _, _, n in got), 96, 6)
        for (_, _, n), want in zip(got, (38.25, 31.25, 26.5)):
            self.assertAlmostEqual(n, want, 0)
        for f in lines:
            self.assertEqual((f.Name, f.PredefinedType, el.get_psets(f)["Pset_RoadMarkingCommon"]["MaterialColour"]), ("Edge line", "LINEMARKING", "White"))
            self.assertEqual([x.Styles[0] for x in f.Representation.Representations[0].Items[0].StyledByItem], [style])
            self.assertEqual(f.ObjectPlacement.PlacementRelTo, f.AdheresToElement[0].RelatingElement.ObjectPlacement)
            self.assertEqual(len(f.AdheresToElement), 1)
        self.assertEqual([f.AdheresToElement[0].RelatingElement.Decomposes[0].RelatingObject for f in lines], [cs.refs[r] for r in ("new-5", "new-7", "new-8")])
        cs.apply([{"tool": "delete_elements", "ids": ["new-7"], "confirm": True}])
        self.assertEqual({f.GlobalId for f in model.by_type("IfcSurfaceFeature")}, {lines[0].GlobalId, lines[2].GlobalId})
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_a_dash_across_a_cut(self):
        """The dash is cut and told of; the others, and the gaps, stay as they were."""
        dash = lambda x: [[x, -0.05, 5], [x + 3, -0.05, 5], [x + 3, 0.05, 5], [x, 0.05, 5]]  # noqa: E731
        model, cs = self.start("IFC4X3_ADD2", [LINE, courses()[0], {"tool": "create_surface_feature", "name": "Middle", "element": "new-2", "kind": "LINEMARKING",
                                                                    "faces": [dash(x) for x in (0, 12, 24, 36)], "length": 12}])
        e = cs.refs["new-3"]
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [13, 30]}])
        got = sorted(self.painted(cs, f) for f in model.by_type("IfcSurfaceFeature"))
        self.assertEqual([s for s, _, _ in got], [[(0, 3), (12, 13)], [(13, 15), (24, 27)], [(36, 39)]])
        self.assertEqual([round(a, 6) for _, a, _ in got], [0.4, 0.5, 0.3])
        self.assertEqual([round(n, 6) for _, _, n in got], [4, 5, 3])
        self.assertEqual(self.painted(cs, e)[0][0], (0, 3))
        self.assertTrue(any(n.startswith("1 face of markings on") and "lay across a cut and is cut there" in n for n in cs.notes))
        self.assertEqual(rule_errors(model), [])

    def test_what_is_not_divided(self):
        """A symbol goes whole; so does a shape that is not read; each with why. A Length that is not along the road is taken away."""
        box = lambda a, b, c=-0.5, d=0.5: [[a, c, 5], [b, c, 5], [b, d, 5], [a, d, 5]]  # noqa: E731
        mark = lambda name, kind, faces, n=None: {"tool": "create_surface_feature", "name": name, "element": "new-2", "kind": kind, "faces": faces, "length": n}  # noqa: E731
        model, cs = self.start("IFC4X3_ADD2", [LINE, courses()[0], mark("Arrow", "SYMBOLMARKING", [box(16, 21)]), mark("Hatch", "HATCHMARKING", [box(18, 23)], 40), mark("Curved", "LINEMARKING", [box(18, 25)], 7)])
        rep = cs.refs["new-5"].Representation.Representations[0]
        line = model.createIfcPolyline([model.createIfcCartesianPoint((0.0, 0.0)), model.createIfcCartesianPoint((cs.u(7.0), 0.0))])
        rep.Items = [model.createIfcSurfaceOfLinearExtrusion(model.createIfcArbitraryOpenProfileDef("CURVE", None, line), None, model.createIfcDirection((0.0, 0.0, 1.0)), cs.u(0.1))]
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [20]}])
        on = [sorted(f.Name for f in cs.surface_features_of(cs.refs[r])) for r in ("new-2", "new-6")]
        self.assertEqual(on, [["Arrow", "Curved", "Hatch"], ["Hatch"]])
        self.assertEqual([self.painted(cs, f)[2] for f in model.by_type("IfcSurfaceFeature") if f.Name == "Hatch"], [None, None])
        notes = " | ".join(cs.notes)
        self.assertIn("goes whole with the part its middle lies on, since a symbol is not cut in two", notes)
        self.assertIn("how much of the Length of", notes)
        self.assertEqual(sum(1 for f in model.by_type("IfcSurfaceFeature")), 4)

    def test_other_programs_faces(self):
        """Markings as triangulated and polygonal face sets, from IFC's other face sets and in a place of their own."""
        for kind in ("triangles", "polygons", "faces"):
            with self.subTest(kind=kind):
                ring = [[15, -0.05, 5], [25, -0.05, 5], [25, 0.05, 5], [15, 0.05, 5]]
                model, cs = self.start("IFC4X3_ADD2", [LINE, courses()[0], {"tool": "create_surface_feature", "name": "Line", "element": "new-2", "kind": "LINEMARKING", "faces": [ring], "length": 10}])
                e = cs.refs["new-3"]
                e.ObjectPlacement = cs.placement(None, cs.u(15.0), 0.0, 0.0)
                pts = [[float(cs.u(x - 15)), float(cs.u(y)), float(cs.u(z))] for x, y, z in ring]
                corners = model.createIfcCartesianPointList3D(pts)
                if kind == "triangles":
                    item = model.createIfcTriangulatedFaceSet(corners, None, None, [(1, 2, 3), (1, 3, 4)], None)
                elif kind == "polygons":
                    item = model.createIfcPolygonalFaceSet(corners, None, [model.createIfcIndexedPolygonalFace((1, 2, 3, 4))], None)
                else:
                    loop = model.createIfcPolyLoop([model.createIfcCartesianPoint(p) for p in pts])
                    item = model.createIfcFaceBasedSurfaceModel([model.createIfcConnectedFaceSet([model.createIfcFace([model.createIfcFaceOuterBound(loop, True)])])])
                rep = e.Representation.Representations[0]
                rep.Items, rep.RepresentationType = [item], "SurfaceModel" if kind == "faces" else "Tessellation"
                cs.apply([{"tool": "split_along", "id": "new-2", "at": [22]}])
                got = sorted(self.painted(cs, f) for f in model.by_type("IfcSurfaceFeature"))
                self.assertEqual([(min(a for a, _ in s), max(b for _, b in s)) for s, _, _ in got], [(15, 22), (22, 25)])
                self.assertEqual([round(n, 6) for _, _, n in got], [7, 3])
                self.assertEqual(rule_errors(model), [])

    def test_a_marking_on_the_whole_pavement(self):
        """One that adheres to the pavement and not to a course of it."""
        model, cs = self.start("IFC4X3_ADD2", [LINE] + courses() + [PAVEMENT, {"tool": "create_surface_feature", "name": "Line", "element": "new-5", "kind": "LINEMARKING",
                                                                               "faces": [[[5, -0.05, 5], [45, -0.05, 5], [45, 0.05, 5], [5, 0.05, 5]]], "length": 40}])
        cs.apply([{"tool": "split_along", "id": "new-5", "at": [30]}])
        self.assertEqual([[self.painted(cs, f)[0] for f in cs.surface_features_of(cs.refs[r])] for r in ("new-5", "new-7")], [[[(5, 30)]], [[(30, 45)]]])
        self.assertEqual([len(f.AdheresToElement) for f in model.by_type("IfcSurfaceFeature")], [1, 1])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def opening(self, cs, e, d):
        """A box 1 m along the line with its middle at d, as another program would make it."""
        import ifcopenshell.guid
        m, u = cs.m, cs.u
        x, y, z = cs.alignment_line(m.by_type("IfcAlignment")[0]).frame(d, "plan", 3)[3]
        o = m.create_entity("IfcOpeningElement", GlobalId=ifcopenshell.guid.new(), Name="Gully %g" % d, PredefinedType="OPENING")
        at = m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((u(x), u(y), u(z - 1))), None, None)
        o.ObjectPlacement = m.createIfcLocalPlacement(e.ObjectPlacement, at)
        box = m.createIfcExtrudedAreaSolid(m.createIfcRectangleProfileDef("AREA", None, None, u(1.0), u(0.1)), None, m.createIfcDirection((0.0, 0.0, 1.0)), u(2.0))
        o.Representation = m.createIfcProductDefinitionShape(None, None, [m.createIfcShapeRepresentation(cs.body(), "Body", "SweptSolid", [box])])
        m.create_entity("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(), RelatingBuildingElement=e, RelatedOpeningElement=o)
        return o

    def test_openings_go_with_their_part(self):
        model, cs, e = self.kerb()
        first, second = self.opening(cs, e, 30), self.opening(cs, e, 75)
        self.refused(cs, {"tool": "split_along", "id": "new-2", "at": [50, 75.2]}, "reaches across the cut at 75.2 m")
        ids = {first.GlobalId, second.GlobalId}
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [50]}])
        new = cs.refs["new-3"]
        self.assertEqual([[r.RelatedOpeningElement for r in x.HasOpenings] for x in (e, new)], [[first], [second]])
        self.assertEqual({o.GlobalId for o in model.by_type("IfcOpeningElement")}, ids)
        self.assertEqual(second.ObjectPlacement.PlacementRelTo, new.ObjectPlacement)

    def test_ports_go_with_their_part(self):
        duct = dict(KERB, ifc_class="IfcCableCarrierSegment", name="Duct", shape={"profile": "circle", "radius": 0.05, "alignment": {"id": "Line"}})
        port = lambda name, at: {"tool": "create_port", "element": "new-2", "name": name, "flow_direction": "SOURCEANDSINK", "at": at}  # noqa: E731
        model, cs = self.start("IFC4X3_ADD2", [LINE, duct, port("start", [0, 0, 5]), port("end", [99.7, 4, 7])])
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [50]}])
        self.assertEqual([[p.Name for p in cs.own_ports(cs.refs[r])] for r in ("new-2", "new-5")], [["start"], ["end"]])
        self.assertEqual(len(model.by_type("IfcDistributionPort")), 2)

    def test_corners(self):
        model, cs, e = self.kerb(line=CORNER)
        cs.base_quantities()
        self.assertEqual(len(e.Representation.Representations[0].Items), 4)
        self.refused(cs, {"tool": "split_along", "id": "new-2", "at": [50]}, "corner of the line at 50 m")
        self.refused(cs, {"tool": "split_along", "id": "new-2", "at": [30, 50.5]}, "corner of the line at 50 m")
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [30]}])
        self.assertEqual([len(x.Representation.Representations[0].Items) for x in (e, cs.refs["new-3"])], [1, 4])
        self.assertEqual(self.runs(cs, (e, cs.refs["new-3"])), [(10, 30), (30, 90)])

    def test_refusals(self):
        model, cs, e = self.kerb({"tool": "create_wall", "storey": "Plan 1", "start": [0, 20], "end": [5, 20], "height": 2.5, "thickness": 0.2})
        for at in ([5], [10], [90], [40, 40], [40, math.nan], [], "40", [True]):
            self.refused(cs, {"tool": "split_along", "id": "new-2", "at": at}, "at must")
        self.refused(cs, {"tool": "split_along", "id": "new-3", "at": [2]}, "not swept along")

    def test_the_parts_follow_the_line(self):
        model, cs, e = self.kerb({"tool": "split_along", "id": "new-2", "at": [50]})
        parts = [e, cs.refs["new-3"]]
        cs.apply([{"tool": "edit_alignment", "id": "new-1", "horizontal": [{"type": "line", "length": 30}, {"type": "arc", "length": 70, "start_radius": -150}]}])
        a, b = (self.ends(p) for p in parts)
        self.assertEqual(len(a & b), 4)

    def test_looks_and_type_go_along(self):
        model, cs, e = self.kerb({"tool": "split_along", "id": "new-2", "at": [50]})
        style = model.create_entity("IfcSurfaceStyle", Name="Grey", Side="BOTH", Styles=[model.createIfcSurfaceStyleShading(model.createIfcColourRgb(None, 0.5, 0.5, 0.5))])
        model.create_entity("IfcStyledItem", Item=e.Representation.Representations[0].Items[0], Styles=[style])
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [30]}])
        for x in (e, cs.refs["new-4"]):
            self.assertEqual([s.Name for i in x.Representation.Representations[0].Items for l in i.StyledByItem for s in l.Styles], ["Grey"])


if __name__ == "__main__":
    unittest.main()
