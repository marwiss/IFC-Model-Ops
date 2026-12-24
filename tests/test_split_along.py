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
        self.assertEqual({f.Name: f.GlobalId for f in model.by_type("IfcSurfaceFeature")}, ids)
        self.assertEqual({f.Name for f in cs.surface_features_of(e)}, {"near"})
        self.assertEqual({f.Name for f in cs.surface_features_of(cs.refs["new-6"])}, {"far", "across"})
        self.assertTrue(any("across a cut" in n for n in cs.notes))
        self.assertEqual(rule_errors(model), [])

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
