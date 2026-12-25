# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of create_surface_layer and mark_junction: the courses and kerbs of a junction, and its mark on the lines that meet in it.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_junction
"""
import copy
import unittest

from test_pavement import LINE
from test_planning import HAS_IFCOPENSHELL, Case, rule_errors

SIDE = {"tool": "create_alignment", "name": "Side", "start": [40, 0], "direction": 90, "horizontal": [{"type": "line", "length": 50}],
        "start_height": 5.8, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.01}]}
ROAD = {"tool": "create_spatial", "ifc_class": "IfcRoad", "name": "Road", "parent": None}
PART = {"tool": "create_spatial", "ifc_class": "IfcRoadPart", "predefined_type": "INTERSECTION", "name": "Junction", "parent": "Road", "usage_type": "LONGITUDINAL"}
# A warped square with a hole of 2 by 2 in its middle, on far coordinates.
X, Y = 150000.0, 6580000.0
RING = [[0, 0, 10], [6, 0, 10.3], [6, 6, 10.4], [0, 6, 10]] + [[2, 2, 10.1], [4, 2, 10.2], [4, 4, 10.25], [2, 4, 10.1]]
SURFACE = {"points": [[X + x, Y + y, z] for x, y, z in RING],
           "triangles": [t for i in range(4) for t in ([i, (i + 1) % 4, 4 + (i + 1) % 4], [i, 4 + (i + 1) % 4, 4 + i])]}
LAYER = {"tool": "create_surface_layer", "storey": "Plan 1", "ifc_class": "IfcCourse", "predefined_type": "PAVEMENT", "name": "Wearing", "surface": SURFACE, "thickness": 0.05}
MARK = {"tool": "mark_junction", "part": "Junction", "lines": [{"alignment": "Line", "distance": 40}, {"alignment": "Side", "distance": 0}]}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class SurfaceLayerTest(Case):
    def qto(self, e):
        import ifcopenshell.util.element as el
        return {k: v for k, v in next(iter(el.get_psets(e, qtos_only=True).values())).items() if k != "id"}

    def shape(self, e):
        """(the volume, the lowest and the highest corner), drawn by IfcOpenShell itself."""
        import ifcopenshell.geom
        import ifcopenshell.util.shape as us
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        g = ifcopenshell.geom.create_shape(settings, e).geometry
        v = g.verts
        near = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), e).geometry  # a volume far from the origin loses its digits
        return us.get_volume(near), [min(v[k::3]) for k in range(3)], [max(v[k::3]) for k in range(3)]

    def test_a_course_with_a_hole(self):
        model, cs = self.start("IFC4X3_ADD2", [LAYER])
        cs.base_quantities()
        e = model.by_type("IfcCourse")[0]
        self.assertEqual((e.Name, e.PredefinedType, cs.container(e).Name), ("Wearing", "PAVEMENT", "Plan 1"))
        q = self.qto(e)
        self.assertAlmostEqual(q["Thickness"], 0.05, 6)
        self.assertAlmostEqual(q["Volume"], 32 * 0.05, 6)
        volume, low, high = self.shape(e)
        self.assertAlmostEqual(volume, 1.6, 4)
        for got, want in zip(low + high, [X, Y, 9.95, X + 6, Y + 6, 10.4]):
            self.assertAlmostEqual(got, want, 3)
        item = e.Representation.Representations[0].Items[0]
        self.assertTrue(item.Closed)
        ways = {}
        for f in item.CoordIndex:
            for a, b in zip(f, f[1:] + f[:1]):
                ways[(a, b)] = ways.get((a, b), 0) + 1
        self.assertTrue(all(n == 1 and ways.get((b, a)) == 1 for (a, b), n in ways.items()))
        self.assertEqual(rule_errors(model), [])

    def test_the_courses_of_a_pavement(self):
        lower = copy.deepcopy(LAYER)
        lower.update(name="Base", thickness=0.15, surface={"points": [[x, y, z - 0.05] for x, y, z in SURFACE["points"]], "triangles": SURFACE["triangles"]})
        model, cs = self.start("IFC4X3_ADD2", [LAYER, lower, {"tool": "create_pavement", "ids": ["new-1", "new-2"], "name": "Pavement"}])
        cs.base_quantities()
        q = self.qto(model.by_type("IfcPavement")[0])
        self.assertAlmostEqual(q["GrossVolume"], 6.4, 6)
        self.assertNotIn("Length", q)
        cs.apply([{"tool": "transform_elements", "ids": [model.by_type("IfcPavement")[0].GlobalId], "dx": 1, "dy": 0, "dz": 0}])
        cs.base_quantities()
        self.assertAlmostEqual(self.shape(model.by_type("IfcCourse")[0])[1][0], X + 1, 3)

    def test_a_kerb_says_its_length(self):
        model, cs = self.start("IFC4X3_ADD2", [dict(LAYER, ifc_class="IfcKerb", predefined_type=None, name="Kerb", length=16, thickness=0.3)])
        cs.base_quantities()
        q = self.qto(model.by_type("IfcKerb")[0])
        self.assertEqual((round(q["Length"], 6), round(q["Height"], 6), round(q["Volume"], 6)), (16, 0.3, 9.6))

    def test_a_slab_in_ifc4(self):
        model, cs = self.start("IFC4", [dict(LAYER, ifc_class="IfcSlab", predefined_type="FLOOR", name="Ramp")])
        self.assertAlmostEqual(self.shape(model.by_type("IfcSlab")[0])[0], 1.6, 4)

    def test_sides_that_slope(self):
        """A frustum with its hole: 0.2 m thick, wider below by 0.3 m on every side, on far coordinates, and its volume as IfcOpenShell draws it."""
        def out(c, middle, by):
            return c + (by if c > middle else -by)
        under = [[X + out(x, 3, 0.3 if i < 4 else -0.3), Y + out(y, 3, 0.3 if i < 4 else -0.3), 9.8] for i, (x, y, _) in enumerate(RING)]
        level = [[X + x, Y + y, 10] for x, y, _ in RING]
        op = dict(LAYER, surface={"points": level, "triangles": SURFACE["triangles"]}, thickness=0.2, underside=under)
        model, cs = self.start("IFC4X3_ADD2", [op])
        cs.base_quantities()
        e, q = model.by_type("IfcCourse")[0], self.qto(model.by_type("IfcCourse")[0])
        frustum = lambda a, b: 0.2 / 3 * (a * a + a * b + b * b)  # noqa: E731
        want = frustum(6, 6.6) - frustum(2, 1.4)
        self.assertAlmostEqual(q["Thickness"], 0.2, 6)
        self.assertAlmostEqual(q["Volume"], want, 6)
        volume, low, high = self.shape(e)
        self.assertAlmostEqual(volume, want, 4)
        for got, there in zip(low + high, [X - 0.3, Y - 0.3, 9.8, X + 6.3, Y + 6.3, 10]):
            self.assertAlmostEqual(got, there, 3)
        cs.base_quantities()
        self.assertEqual(self.qto(e), q)
        self.assertEqual(rule_errors(model), [])

    def test_a_plumb_underside_is_the_thickness(self):
        given = [[x, y, z - 0.05] for x, y, z in SURFACE["points"]]
        shapes = []
        for op in (LAYER, dict(LAYER, underside=given), dict(LAYER, underside=None)):
            model, cs = self.start("IFC4X3_ADD2", [op])
            cs.base_quantities()
            e = model.by_type("IfcCourse")[0]
            shapes.append((e.Representation.Representations[0].Items[0].Coordinates.CoordList, self.qto(e)))
        self.assertEqual(shapes[0], shapes[1])
        self.assertEqual(shapes[0], shapes[2])

    def test_edited_in_place(self):
        """edit_surface_layer (1.123.0): another surface, and what is said of the course and what it is a part of stays."""
        moved = {"points": [[x + 1, y, z + 0.5] for x, y, z in SURFACE["points"][:4]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        cs_steps = [dict(LAYER, length=6), {"tool": "create_pavement", "ids": ["new-1"], "name": "Pavement"}, {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_Condition", "properties": {"AssessmentType": "Visual"}}]
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                steps = cs_steps if schema == "IFC4X3_ADD2" else [dict(LAYER, ifc_class="IfcSlab", predefined_type="FLOOR")]
                model, cs = self.start(schema, steps)
                cs.base_quantities()
                e = cs.refs["new-1"]
                guid, place = e.GlobalId, e.ObjectPlacement.id()
                cs = self.changes(model)
                cs.apply([{"tool": "edit_surface_layer", "id": guid, "surface": moved, "thickness": None}])
                cs.base_quantities()
                self.assertEqual((e.GlobalId, e.ObjectPlacement.id(), e.Name), (guid, place, "Wearing"))
                volume, low, high = self.shape(e)
                self.assertAlmostEqual(volume, 36 * 0.05, 4)
                for got, want in zip(low + high, [X + 1, Y, 10.45, X + 7, Y + 6, 10.9]):
                    self.assertAlmostEqual(got, want, 3)
                if schema == "IFC4X3_ADD2":
                    q = self.qto(e)
                    self.assertAlmostEqual(q["Volume"], 1.8, 6)
                    self.assertNotIn("Length", q)
                    self.assertTrue(any("Length" in n and "taken away" in n for n in cs.notes), cs.notes)
                    self.assertEqual(e.Decomposes[0].RelatingObject.Name, "Pavement")
                    self.assertAlmostEqual(self.qto(model.by_type("IfcPavement")[0])["GrossVolume"], 1.8, 6)
                    import ifcopenshell.util.element as el
                    self.assertEqual(el.get_psets(e, psets_only=True)["Pset_Condition"]["AssessmentType"], "Visual")
                    under = [[x + dx, y + dy, z - 0.1] for (x, y, z), dx, dy in zip(moved["points"], (-0.1, 0.1, 0.1, -0.1), (-0.1, -0.1, 0.1, 0.1))]
                    cs = self.changes(model)
                    cs.apply([{"tool": "edit_surface_layer", "id": guid, "surface": moved, "thickness": 0.1, "underside": under, "length": 7}])
                    cs.base_quantities()
                    q = self.qto(e)
                    self.assertEqual((round(q["Length"], 6), round(q["Thickness"], 6)), (7, 0.1))
                    self.assertAlmostEqual(q["Volume"], self.shape(e)[0], 4)
                    self.edit_refused(model, "the sides of .* slope", id=guid, surface=SURFACE)
                    cs = self.changes(model)
                    lower = [[x, y, z - 0.2] for x, y, z in moved["points"]]
                    cs.apply([{"tool": "edit_surface_layer", "id": guid, "surface": dict(moved, points=lower), "underside": [[x, y, z - 0.2] for x, y, z in under], "length": 7}])
                    cs.base_quantities()
                    self.assertAlmostEqual(self.qto(e)["Thickness"], 0.1, 6)
                self.assertEqual(rule_errors(model), [])

    def changes(self, model):
        import ifc_model_ops as core
        return core.ChangeSet(model)

    def edit_refused(self, model, words, **fields):
        before = model.to_string()
        with self.assertRaisesRegex(Exception, words):
            self.changes(model).apply([dict({"tool": "edit_surface_layer"}, **fields)])
        self.assertEqual(model.to_string(), before)

    def test_edits_that_are_refused(self):
        model, cs = self.start("IFC4X3_ADD2", [LAYER, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3, "name": None},
                                               {"tool": "create_pavement", "ids": ["new-1"], "name": "Pavement"}])
        course, w, pavement = (cs.refs[r].GlobalId for r in ("new-1", "new-2", "new-3"))
        self.edit_refused(model, "is not a layer under a surface of triangles", id=w, surface=SURFACE)
        self.edit_refused(model, "each of its parts by itself", id=pavement, surface=SURFACE)
        self.edit_refused(model, "three indices", id=course, surface=dict(SURFACE, triangles=[[0, 1, 99]]))
        self.edit_refused(model, "must lie below", id=course, surface=SURFACE, underside=SURFACE["points"])
        self.edit_refused(model, "thickness must be", id=course, surface=SURFACE, thickness=0.0001)

    def test_a_marking_on_it_is_told_of(self):
        model, cs = self.start("IFC4X3_ADD2", [LAYER])
        course = model.by_type("IfcCourse")[0]
        z = lambda x, y: next(p[2] for p in SURFACE["points"] if (p[0], p[1]) == (x, y))  # noqa: E731
        a, b, c = ((X + x, Y + y) for x, y in ((0, 0), (6, 0), (4, 2)))
        cs.apply([{"tool": "create_surface_feature", "name": "Line", "element": course.GlobalId, "kind": "LINEMARKING", "faces": [[[*p, z(*p)] for p in (a, b, c)]]}])
        cs = self.changes(model)
        cs.apply([{"tool": "edit_surface_layer", "id": course.GlobalId, "surface": SURFACE, "thickness": 0.1}])
        self.assertTrue(any("1 marking on" in n for n in cs.notes), cs.notes)

    def test_undersides_that_are_refused(self):
        model, cs = self.start("IFC4X3_ADD2", [])
        flat = {"points": [[0, 0, 0], [4, 0, 0], [4, 4, 0], [0, 4, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        ridge = {"points": [[0, 0, 0], [4, 0, 2], [4, 4, 2], [0, 4, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        twice = {"points": flat["points"] + [[0, 0, 0]], "triangles": [[0, 1, 2], [4, 2, 3]]}
        bent = {"points": [[0, 0, 0], [4, 0, 3], [4, 4, 1], [0, 4, 5]], "triangles": flat["triangles"]}
        below = [[x, y, -0.1] for x, y, _ in flat["points"]]
        for surface, under, words in ((flat, below[:3], "as many points as the surface: 4, not 3"), (flat, 7, "as many points"), (flat, below[:3] + [[0, 4]], r"must be \[x, y, z\]"),
                                      (flat, below[:3] + [[0, 4, 0]], "must lie below the surface"), (flat, [below[2], below[1], below[0], below[3]], "folded"),
                                      # each point lies lower than its own, and the underside still comes up through the slope beside it
                                      (ridge, [[-2, 0, -0.1], [1, 0, 1.9], [1, 4, 1.9], [-2, 4, -0.1]], "it does not at"),
                                      # every point of both is clear of the other one, but not where their edges cross (1.127.0)
                                      (bent, [[2, -2, -1], [6, -1, 1], [6, 2, 0.5], [1, 5, 4]], r"it does not at \(1.5, 1.5, 1.5\)"),
                                      (twice, below + [[0.5, 0, -0.1]], "one point at")):
            before = model.to_string()
            with self.assertRaisesRegex(Exception, words):
                cs.apply([dict(LAYER, surface=surface, underside=under)])
            self.assertEqual(model.to_string(), before)

    def test_what_is_refused(self):
        model, cs = self.start("IFC4X3_ADD2", [])
        with_surface = lambda pts, tris, **more: dict(LAYER, surface={"points": pts, "triangles": tris}, **more)  # noqa: E731
        flat = [[0, 0, 0], [4, 0, 0], [4, 4, 0], [0, 4, 0], [1, 3, 0]]
        for op, words in ((with_surface(flat, [[0, 1, 2], [0, 1, 4]]), "folds back"),
                          (with_surface([[0, 0, 0], [4, 0, 0], [4, 0, 2]], [[0, 1, 2]]), "no area"),
                          (with_surface(flat, [[0, 1, 9]]), "three indices"),
                          (dict(LAYER, ifc_class="IfcPavement"), "made of parts"),
                          (dict(LAYER, ifc_class="IfcKerb", predefined_type="PAVEMENT"), "PAVEMENT"),
                          (dict(LAYER, ifc_class="IfcColumn", predefined_type=None, thickness=0), "thickness")):
            before = model.to_string()
            self.refused(cs, op, words)
            self.assertEqual(model.to_string(), before)


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class MarkJunctionTest(Case):
    def junction(self, *more):
        model, cs = self.start("IFC4X3_ADD2", [LINE, SIDE, ROAD, PART, MARK] + list(more))
        return model, cs, model.by_type("IfcRoadPart")[0]

    def marks(self, model):
        return {r.Nests[0].RelatingObject.Name: r for r in model.by_type("IfcReferent") if r.PredefinedType == "INTERSECTION"}

    def test_marked_on_both_lines(self):
        model, cs, part = self.junction({"tool": "set_stationing", "id": "Line", "referents": [{"distance": 0, "station": 1000}, {"distance": 50, "station": 1050}]},
                                        {"tool": "set_line_events", "id": "Line", "width": [{"distance": 10, "side": "BOTH", "value": 3}]})
        by = self.marks(model)
        self.assertEqual(sorted(by), ["Line", "Side"])
        for name, r in by.items():
            self.assertEqual(r.Name, "Junction")
            self.assertTrue(r.ObjectPlacement.is_a("IfcLinearPlacement"))
            self.assertIn(name, [x.RelatingPositioningElement.Name for x in r.PositionedRelativeTo])
        self.assertEqual({x.RelatingPositioningElement for x in part.PositionedRelativeTo}, set(by.values()))
        line = model.by_type("IfcAlignment")[0]
        self.assertEqual([r.PredefinedType for r in cs.alignment_nested(line, "IfcReferent")], ["STATION", "STATION", "WIDTHEVENT", "INTERSECTION"])
        facts = cs.alignment_facts("Line")
        self.assertEqual(facts["junctions"], [{"distance": 40.0, "name": "Junction", "parts": [part.GlobalId]}])
        self.assertEqual([r["station"] for r in facts["referents"]], [1000, 1050])
        self.assertEqual(rule_errors(model), [])

    def test_kept_when_the_line_is_changed(self):
        model, cs, _ = self.junction()
        guid = self.marks(model)["Line"].GlobalId
        cs.apply([{"tool": "edit_alignment", "id": "Line", "start_height": 7}])
        r = self.marks(model)["Line"]
        self.assertEqual(r.GlobalId, guid)
        self.assertAlmostEqual(r.ObjectPlacement.CartesianPosition.Location.Coordinates[2] * cs.scale, 7.8, 6)

    def test_moved_and_taken_away(self):
        model, cs, part = self.junction()
        guid = self.marks(model)["Line"].GlobalId
        cs.apply([dict(MARK, lines=[{"alignment": "Line", "distance": 45}])])
        by = self.marks(model)
        self.assertEqual({k: v.GlobalId for k, v in by.items()}, {"Line": guid})
        self.assertEqual(cs.alignment_facts("Line")["junctions"][0]["distance"], 45)
        self.assertEqual(len(part.PositionedRelativeTo), 1)
        cs.apply([dict(MARK, lines=[])])
        self.assertEqual((self.marks(model), len(part.PositionedRelativeTo)), ({}, 0))

    def test_gone_with_a_line(self):
        model, cs, part = self.junction()
        cs.apply([{"tool": "delete_elements", "ids": [next(a for a in model.by_type("IfcAlignment") if a.Name == "Side").GlobalId], "confirm": True}])
        self.assertEqual(sorted(self.marks(model)), ["Line"])
        self.assertEqual(len(part.PositionedRelativeTo), 1)
        self.assertEqual(rule_errors(model), [])

    def test_gone_with_the_part(self):
        model, cs, part = self.junction()
        cs.apply([{"tool": "delete_elements", "ids": [part.GlobalId], "confirm": True}])
        self.assertEqual(self.marks(model), {})
        self.assertEqual(rule_errors(model), [])

    def test_what_is_refused(self):
        model, cs, _ = self.junction()
        for op, words in ((dict(MARK, part="Road"), "part of a road"), (dict(MARK, part="None such"), "part of a road"),
                          (dict(MARK, lines=[{"alignment": "Line", "distance": 400}]), "not on the alignment"),
                          (dict(MARK, lines=[{"alignment": "Line", "distance": 4}, {"alignment": "Line", "distance": 5}]), "twice")):
            before = model.to_string()
            self.refused(cs, op, words)
            self.assertEqual(model.to_string(), before)


if __name__ == "__main__":
    unittest.main()
