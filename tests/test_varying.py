# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of shape.alignment.sections (1.113.0): a polygon that changes along an alignment.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_varying
"""
import unittest

from test_planning import HAS_IFCOPENSHELL, Case, rule_errors

LINE = {"tool": "create_alignment", "name": "Line", "start": [0, 0], "direction": 0, "start_height": 5, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0}],
        "horizontal": [{"type": "line", "length": 60}, {"type": "arc", "length": 60, "start_radius": 100}]}


def across(left, right, fall_left=0.025, fall_right=0.025, thick=0.5):
    """A layer from its crown out to both edges, as thick everywhere."""
    top = [[left, -left * fall_left], [0, 0], [-right, -right * fall_right]]
    return [[x, y - thick] for x, y in top[::-1]] + top


SECTIONS = [{"distance": d, "outline": across(*a)} for d, a in ((10, (3, 3)), (40, (3, 3)), (60, (3, 4, 0.025, -0.04)), (90, (5, 4, 0.05, -0.04)), (110, (3, 3)))]


def layer(sections=SECTIONS, name="Layer", **fields):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCourse", "predefined_type": "PAVEMENT", "name": name,
            "shape": {"profile": "polygon", "x": None, "y": None, "radius": None, "outline": None, "depth": None, "along": "z", "alignment": dict({"id": "Line", "sections": sections}, **fields)}}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class VaryingTest(Case):
    def qto(self, cs, e):
        import ifcopenshell.util.element as el
        cs.base_quantities()
        return el.get_psets(e, qtos_only=True)["Qto_CourseBaseQuantities"]

    def slices(self, cs, sections, line, lateral=0.0):
        """The volume by many thin slices, each its area times how far its centre goes round the bend."""
        out = 0.0
        for a, b in zip(sections, sections[1:]):
            n = 4000
            for i in range(n):
                t = (i + 0.5) / n
                d = a["distance"] + (b["distance"] - a["distance"]) * t
                pts = [[p + (q - p) * t for p, q in zip(v, w)] for v, w in zip(a["outline"], b["outline"])]
                k = [(p[0] * q[1] - q[0] * p[1], p[0] + q[0]) for p, q in zip(pts, pts[1:] + pts[:1])]
                area, moment = sum(c for c, _ in k) / 2, sum(c * x for c, x in k) / 6
                out += (area - (moment + area * lateral) / line(d) if line(d) else area) * (b["distance"] - a["distance"]) / n
        return abs(out)

    def test_a_road_that_widens_and_leans(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer()])
        e = cs.refs["new-2"]
        [solid] = e.Representation.Representations[0].Items
        self.assertEqual((solid.is_a(), len(solid.CrossSections), len({p.id() for p in solid.CrossSections})), ("IfcSectionedSolidHorizontal", 5, 5))
        self.assertEqual([p.Location.DistanceAlong.wrappedValue * cs.scale for p in solid.CrossSectionPositions], [10, 40, 60, 90, 110])
        q = self.qto(cs, e)
        self.assertAlmostEqual(q["GrossVolume"], self.slices(cs, SECTIONS, lambda d: 100.0 if d > 60 else 0), 4)
        self.assertAlmostEqual(q["Length"] * cs.scale, 100, 3)
        self.assertAlmostEqual(q["Thickness"] * cs.scale, 0.5, 6)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_as_one_that_does_not_change(self):
        """Sections that all are alike have the volume of the profile swept, also beside the line and in a slope with a transition."""
        plan = [{"type": "line", "length": 30}, {"type": "clothoid", "length": 40, "end_radius": -60}, {"type": "arc", "length": 40, "start_radius": -60}]
        line = dict(LINE, horizontal=plan, vertical=[{"type": "gradient", "length": 30, "start_gradient": 0.05}, {"type": "parabola", "length": 60, "end_gradient": -0.05}, {"type": "gradient", "length": None}])
        plain = layer(None, "Plain", offset_lateral=2, offset_vertical=-1, to=110)
        plain["shape"]["outline"] = across(3, 4)
        plain["shape"]["alignment"].pop("sections")
        plain["shape"]["alignment"]["from"] = 0
        model, cs = self.start("IFC4X3_ADD2", [line, layer([{"distance": d, "outline": across(3, 4)} for d in (0, 50, 110)], offset_lateral=2, offset_vertical=-1), plain])
        a, b = (self.qto(cs, cs.refs[r])["GrossVolume"] for r in ("new-2", "new-3"))
        self.assertLess(abs(a / b - 1), 2e-6)

    def test_it_follows_the_line(self):
        """The line changed: the sections stay at their distances; with a corner the shape is mitred there, and one again without it."""
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer()])
        e = cs.refs["new-2"]
        was = cs.swept_along(e)["sections"]
        edit = {"tool": "edit_alignment", "id": "Line", "start_height": 5, "vertical": LINE["vertical"]}
        cs.apply([dict(edit, horizontal=[{"type": "line", "length": 50}, {"type": "line", "length": 70, "turn": 30}])])
        items = e.Representation.Representations[0].Items
        self.assertEqual([i.is_a() for i in items].count("IfcFacetedBrep"), 2)
        now = cs.swept_along(e)["sections"]
        self.assertEqual([(round(d, 6), pts) for d, _, pts in now], [(d, pts) for d, _, pts in was], "what was drawn for the mitre is not read as a section")
        bent = self.qto(cs, e)["GrossVolume"]
        cs.apply([dict(edit, horizontal=[{"type": "line", "length": 120}])])
        self.assertEqual(len(e.Representation.Representations[0].Items), 1)
        self.assertEqual([round(d, 6) for d, _, _ in cs.swept_along(e)["sections"]], [10, 40, 60, 90, 110])
        straight = self.qto(cs, e)["GrossVolume"]
        self.assertAlmostEqual(straight, self.slices(cs, SECTIONS, lambda d: 0), 4)
        self.assertLess(abs(bent - straight), 0.5)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_layers_in_a_pavement(self):
        under = [{"distance": s["distance"], "outline": [[x, y - 0.5] for x, y in s["outline"]]} for s in SECTIONS]
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer(), layer(under, "Under"), {"tool": "create_pavement", "ids": ["new-2", "new-3"], "name": "Road"}])
        import ifcopenshell.util.element as el
        cs.base_quantities()
        q = el.get_psets(cs.refs["new-4"], qtos_only=True)["Qto_PavementBaseQuantities"]
        self.assertAlmostEqual(q["Depth"] * cs.scale, 1.0, 6)
        self.assertAlmostEqual(q["GrossVolume"], sum(self.qto(cs, cs.refs[r])["GrossVolume"] for r in ("new-2", "new-3")), 6)

    def test_cut_by_split_along(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer()])
        whole = self.qto(cs, cs.refs["new-2"])["GrossVolume"]
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [50, 60, 75]}])
        made = [cs.refs["new-2"]] + [e for e in model.by_type("IfcCourse") if e != cs.refs["new-2"]]
        at = [[p.Location.DistanceAlong.wrappedValue * cs.scale for p in e.Representation.Representations[0].Items[0].CrossSectionPositions] for e in made]
        self.assertEqual(sorted(at), [[10, 40, 50], [50, 60], [60, 75], [75, 90, 110]])
        self.assertAlmostEqual(sum(self.qto(cs, e)["GrossVolume"] for e in made), whole, 6)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_other_sections_in_place(self):
        """edit_sections (1.119.0): the shape is another, and what is said of the course and what it is a part of stays."""
        import ifcopenshell.util.element as el
        plain = layer(None, "Plain", **{"from": 0, "to": 100, "offset_vertical": -0.5})
        plain["shape"].update(profile="rectangle", x=6, y=0.5)
        plain["shape"]["alignment"].pop("sections")
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer(), plain, {"tool": "create_pavement", "ids": ["new-2", "new-3"], "name": "Road"},
                                               {"tool": "set_properties", "ids": ["new-3"], "pset": "Pset_CourseApplicationConditions", "properties": {"WeatherConditions": "Dry"}}])
        e, road = cs.refs["new-3"], cs.refs["new-4"]
        cs.base_quantities()
        self.assertIn("Width", el.get_psets(e, qtos_only=True)["Qto_CourseBaseQuantities"])
        guid, placement, n = e.GlobalId, e.ObjectPlacement, len(model.by_type("IfcProfileDef"))
        cs.apply([{"tool": "edit_sections", "id": guid, "sections": SECTIONS}])
        self.assertEqual((e.GlobalId, e.ObjectPlacement, cs.whole_of(e), el.get_psets(e)["Pset_CourseApplicationConditions"]["WeatherConditions"]), (guid, placement, road, "Dry"))
        self.assertEqual(len(model.by_type("IfcProfileDef")), n + 4, "the old profile is gone")
        got = cs.swept_along(e)
        self.assertEqual((got["from"], got["to"], got["vertical"], len(got["sections"])), (10, 110, -0.5, 5))
        q = self.qto(cs, e)
        self.assertNotIn("Width", q)
        self.assertTrue(any("Width" in x and "old shape" in x for x in cs.notes), cs.notes)
        self.assertAlmostEqual(q["GrossVolume"], self.slices(cs, SECTIONS, lambda d: 100.0 if d > 60 else 0), 4)
        self.assertAlmostEqual(q["Length"] * cs.scale, 100, 3)
        both = el.get_psets(road, qtos_only=True)["Qto_PavementBaseQuantities"]
        self.assertAlmostEqual(both["GrossVolume"], 2 * q["GrossVolume"], 6)
        # the line gets a corner and a longer end, and the sections are given anew after it
        cs.apply([{"tool": "edit_alignment", "id": "Line", "start_height": 5, "vertical": LINE["vertical"], "horizontal": [{"type": "line", "length": 50}, {"type": "line", "length": 100, "turn": 30}]},
                  {"tool": "edit_sections", "id": guid, "sections": [{"distance": 0, "outline": across(3, 3)}, {"distance": 140, "outline": across(5, 3)}]}])
        self.assertEqual([i.is_a() for i in e.Representation.Representations[0].Items].count("IfcFacetedBrep"), 2)
        self.assertEqual([round(d, 6) for d, _, _ in cs.swept_along(e)["sections"]], [0, 140])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_openings_and_markings_when_the_sections_change(self):
        ground = {"tool": "create_surface_feature", "element": "new-2", "kind": "LINEMARKING", "name": "Edge", "faces": [[[20, 1, 5], [30, 1, 5], [30, 1.1, 5], [20, 1.1, 5]]]}
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer(), ground])
        e = cs.refs["new-2"]
        o = cs.root("IfcOpeningElement", "Shaft")
        o.ObjectPlacement = cs.project_placement(e.ObjectPlacement, 30, 0, 4)
        solid = model.createIfcExtrudedAreaSolid(model.createIfcRectangleProfileDef("AREA", None, None, cs.u(1), cs.u(1)), None, model.createIfcDirection((0.0, 0.0, 1.0)), cs.u(2))
        o.Representation = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(cs.body(), "Body", "SweptSolid", [solid])])
        import ifcopenshell.guid
        model.createIfcRelVoidsElement(ifcopenshell.guid.new(), None, None, None, e, o)
        self.refused(cs, {"tool": "edit_sections", "id": "new-2", "sections": SECTIONS[1:]}, "lies from 29.50 to 30.50 m along the line, and the sections go from 40 to 110 m")
        cs.apply([{"tool": "edit_sections", "id": "new-2", "sections": SECTIONS[:3]}])
        self.assertEqual([r.RelatedOpeningElement for r in e.HasOpenings], [o])
        self.assertTrue(any("1 marking on" in n and "edit_surface_feature" in n for n in cs.notes), cs.notes)
        self.assertEqual(len(cs.surface_features_of(e)), 1)

    def test_other_sections_refused(self):
        wall = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 20], "end": [5, 20], "height": 3, "thickness": 0.2}
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer(), layer(name="Under"), {"tool": "create_pavement", "ids": ["new-2", "new-3"], "name": "Road"}, wall])
        n = len(list(model))
        for i, sections, words in (("new-4", SECTIONS, "each of its parts"), ("new-5", SECTIONS, "is not swept along an alignment"), ("new-2", SECTIONS[:1], "sections must be 2 to 500"),
                                   ("new-2", [SECTIONS[0], dict(SECTIONS[1], distance=200)], "is not a stretch of the line")):
            self.refused(cs, {"tool": "edit_sections", "id": i, "sections": sections}, words)
        self.assertEqual(len(list(model)), n)

    @staticmethod
    def pipe(r, wall, x=0.0):
        """A tube of three arcs with a hole of three, r inside."""
        half = lambda k: [[x + k, 0, x + k * 0.6, k * 0.8], [x, k, x - k * 0.6, k * 0.8], [x - k, 0, x, -k]]  # noqa: E731
        return {"outline": half(r + wall), "holes": [half(r)]}

    def test_arcs_and_holes(self):
        """A culvert that widens and shifts (1.120.0): its volume, read back as it was drawn, mitred at a corner, and cut."""
        import math
        rows = [dict(self.pipe(1.0, 0.2), distance=10), dict(self.pipe(1.0, 0.2), distance=40), dict(self.pipe(2.0, 0.3, 1.5), distance=100)]
        culvert = layer(rows, "Culvert")
        model, cs = self.start("IFC4X3_ADD2", [LINE, culvert])
        e = cs.refs["new-2"]
        [solid] = e.Representation.Representations[0].Items
        self.assertEqual({p.is_a() for p in solid.CrossSections}, {"IfcArbitraryProfileDefWithVoids"})
        got = cs.swept_along(e)["sections"]
        self.assertEqual([d for d, _, _ in got], [10, 40, 100])
        # rings of r + wall and r whose centre goes from 0 to 1.5 to the left, on a line and then on a bend of 100 m to the left
        area = lambda t: 48 * math.sin(math.pi / 48) * math.cos(math.pi / 48) * ((1.2 + 1.1 * t) ** 2 - (1.0 + 1.0 * t) ** 2)  # noqa: E731
        n, want = 6000, area(0) * 30
        for i in range(n):
            t = (i + 0.5) / n
            want += area(t) * 60 / n * (1 - 1.5 * t / 100 if 40 + 60 * t > 60 else 1)
        self.assertLess(abs(self.qto(cs, e)["GrossVolume"] / want - 1), 1e-5)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
        # read and given again, it is the same
        again = [{"distance": d, "outline": [[c * cs.scale for c in p] for p in r[0]], "holes": [[[c * cs.scale for c in p] for p in h] for h in r[1:]]} for d, _, r in got]
        was = self.qto(cs, e)["GrossVolume"]
        cs.apply([{"tool": "edit_sections", "id": "new-2", "sections": again}])
        self.assertAlmostEqual(self.qto(cs, e)["GrossVolume"], was, 6)
        for a, b in zip(got, cs.swept_along(e)["sections"]):
            for r, q in zip(a[2], b[2]):
                for v, w in zip(r, q):
                    for x, y in zip(v, w):
                        self.assertAlmostEqual(x, y, 6)
        cs.apply([{"tool": "split_along", "id": "new-2", "at": [70]}])
        parts = [x for x in model.by_type("IfcCourse")]
        self.assertAlmostEqual(sum(self.qto(cs, x)["GrossVolume"] for x in parts), was, 4)
        cs.apply([{"tool": "edit_alignment", "id": "Line", "start_height": 5, "vertical": LINE["vertical"], "horizontal": [{"type": "line", "length": 55}, {"type": "line", "length": 80, "turn": 30}]}])
        [brep, other] = [i for i in e.Representation.Representations[0].Items if i.is_a("IfcFacetedBrep")]
        self.assertEqual(sum(len(f.Bounds) for f in brep.Outer.CfsFaces), len(brep.Outer.CfsFaces) + 2, "both ends have the hole")
        self.assertEqual([d for d, _, _ in cs.swept_along(e)["sections"]], [10, 40, 70])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_arcs_and_holes_drawn_by_the_kernel(self):
        """What IfcOpenShell draws has the volume that is counted, so that the culvert is seen: a profile with arcs is not drawn at all."""
        import ifcopenshell.geom
        import ifcopenshell.util.shape as shape
        rows = [dict(self.pipe(1.0, 0.2), distance=0), dict(self.pipe(2.0, 0.3), distance=60)]
        model, cs = self.start("IFC4X3_ADD2", [LINE, layer(rows, "Culvert")])
        e = cs.refs["new-2"]
        settings = ifcopenshell.geom.settings()
        drawn = shape.get_volume(ifcopenshell.geom.create_shape(settings, e).geometry)
        self.assertLess(abs(drawn / self.qto(cs, e)["GrossVolume"] - 1), 0.01, drawn)

    def test_arcs_and_holes_refused(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE])
        n = len(list(model))
        a, b = dict(self.pipe(1.0, 0.2), distance=0), dict(self.pipe(1.0, 0.2), distance=50)
        for more, words in (({"holes": None}, "has 0 holes and the first one 1"), ({"outline": [b["outline"][0], b["outline"][1], [-1.2, 0]], "holes": [[[0.3, 0.2], [0, 0.5], [-0.3, 0.2]]]}, "an arc where the first section has a straight side"),
                            (self.pipe(1.0, -0.1), "must lie inside the outline"), ({"holes": b["holes"] * 2}, "apart from it and from each other"),
                            ({"holes": [b["holes"][0][:2]]}, "at least three"), ({"holes": [[[0.1, -0.1], [0.1, 0.1], [-0.1, 0.1], [-0.1, -0.1]]]}, "hole 1 of section 2 has 4 corners and the first one 3"),
                            ({"holes": 5}, "at most 20 outlines")):
            self.refused(cs, layer([a, dict(b, **more)]), words)
        # each section is whole, and the shape between them is not
        square = lambda x: [[x, -0.2], [x + 0.4, -0.2], [x + 0.4, 0.2], [x, 0.2]]  # noqa: E731
        box = [[-3, -1], [3, -1], [3, 1], [-3, 1]]
        self.refused(cs, layer([{"distance": 0, "outline": box, "holes": [square(-2), square(1)]}, {"distance": 9, "outline": box, "holes": [square(1), square(-2)]}]), "the shape between section 1 and section 2")
        self.assertEqual(len(list(model)), n)

    def test_refused_with_nothing_changed(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE])
        n = len(list(model))
        a, b = SECTIONS[0], SECTIONS[1]
        for sections, fields, words in (([a], {}, "sections must be 2 to 500"), ([a, dict(b, distance=10)], {}, "at least 0.01 m further"), ([a, dict(b, outline=b["outline"][:5])], {}, "has 5 corners and the first one 6"),
                                        ([a, dict(b, outline=b["outline"][::-1])], {}, "the other way"), ([a, dict(b, distance=200)], {}, "is not a stretch of the line"),
                                        ([a, dict(b, outline=[[0, 0], [1, 1], [1, 0], [0, 1], [2, 2], [3, 0]])], {}, "crosses itself"), ([a, b], {"to": 30}, "leave from and to null"),
                                        ([a, {"distance": 30, "outline": None}], {}, "at least three")):
            self.refused(cs, layer(sections, **fields), words)
        drawn = layer()
        drawn["shape"]["outline"] = a["outline"]
        self.refused(cs, drawn, "leave shape.outline null")
        self.assertEqual(len(list(model)), n)


if __name__ == "__main__":
    unittest.main()
