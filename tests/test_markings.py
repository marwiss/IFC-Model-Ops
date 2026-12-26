# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of create_surface_feature (1.110.0): markings that adhere to an element, move and are copied with it and go with it.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_markings
"""
import math
import unittest

from test_planning import HAS_IFCOPENSHELL, Case, rule_errors

SLAB = {"tool": "create_slab", "storey": None, "outline": [[0, 0], [130, 0], [130, 8], [0, 8]], "thickness": 0.2}


def dash(x, y=4.0, z=0.0, length=3.0, width=0.1):
    return [[x, y - width / 2, z], [x + length, y - width / 2, z], [x + length, y + width / 2, z], [x, y + width / 2, z]]


MARK = {"tool": "create_surface_feature", "name": "Lane line", "element": "new-1", "kind": "LINEMARKING", "faces": [dash(12.0 * i) for i in range(10)], "length": 30}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class MarkingTest(Case):
    def corners(self, cs, e):
        """The corners of each face in metres in the project's coordinates."""
        import ifcopenshell.util.placement as place
        m = (getattr(place, "get_local_placement", None) or place.get_placement)(e.ObjectPlacement)
        out = []
        for shell in e.Representation.Representations[0].Items[0].SbsmBoundary:
            for f in shell.CfsFaces:
                out.append([[round(float(sum(m[i, j] * p.Coordinates[j] for j in range(3)) + m[i, 3]) * cs.scale, 5) + 0.0 for i in range(3)] for p in f.Bounds[0].Bound.Polygon])
        return out

    def test_ten_dashes(self):
        """A dash of 3 m and a gap of 9 m over 120 m gives ten dashes of 0.1 m."""
        import ifcopenshell.util.element as el
        model, cs = self.start("IFC4X3_ADD2", [SLAB, MARK])
        slab, e = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual((e.is_a(), e.PredefinedType, e.Name), ("IfcSurfaceFeature", "LINEMARKING", "Lane line"))
        self.assertEqual([r.RelatingElement for r in e.AdheresToElement], [slab])
        self.assertEqual(len(e.ContainedInStructure), 0)
        rep = e.Representation.Representations[0]
        self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, len(rep.Items[0].SbsmBoundary)), ("Body", "SurfaceModel", 10))
        self.assertEqual(self.corners(cs, e), MARK["faces"])
        q = el.get_psets(e, qtos_only=True)["Qto_SurfaceFeatureBaseQuantities"]
        self.assertAlmostEqual(q["Area"], 3.0, 6)
        self.assertAlmostEqual(q["Length"] * cs.scale, 30.0, 6)
        self.assertIn("3 m² in 10 parts", " ".join(cs.notes))
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
        cs.apply([{"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_RoadMarkingCommon", "properties": {"MaterialColour": "White"}}, dict(MARK, name="Stop", kind="PAVEMENTSURFACEMARKING", length=None, faces=[dash(125, length=0.5, width=3)])])
        self.assertEqual(len(model.by_type("IfcRelAdheresToElement")), 1, "one relationship for what lies on one element")
        self.assertEqual(rule_errors(model), [])

    def test_faces_that_hang_together(self):
        """A stripe on a warped surface is given as triangles, one shell with common corners; a face given from below is turned."""
        a, b, c, d = [0, 4, 0], [5, 4, 0.1], [5, 4.5, 0.2], [0, 4.5, 0]
        model, cs = self.start("IFC4X3_ADD2", [SLAB])
        self.refused(cs, dict(MARK, faces=[[a, b, c, d]]), "divide it into triangles")
        cs.apply([dict(MARK, faces=[[a, b, c], [a, d, c]], length=None)])
        shells = cs.refs["new-2"].Representation.Representations[0].Items[0].SbsmBoundary
        self.assertEqual([len(s.CfsFaces) for s in shells], [2])
        self.assertEqual(len(model.by_type("IfcSurfaceFeature")), 1)
        self.assertEqual(self.corners(cs, cs.refs["new-2"])[1], [c, d, a])
        self.assertEqual(rule_errors(model), [])

    def test_it_follows_its_element(self):
        model, cs = self.start("IFC4X3_ADD2", [SLAB, MARK])
        e = cs.refs["new-2"]
        cs.apply([{"tool": "transform_elements", "ids": ["new-1"], "dx": 1, "dy": 2, "dz": 0.5}])
        moved = [[[x + 1, y + 2, z + 0.5] for x, y, z in f] for f in MARK["faces"]]
        self.assertEqual(self.corners(cs, e), moved)
        cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 20, "dz": 0}])
        twins = [f for f in model.by_type("IfcSurfaceFeature") if f != e]
        self.assertEqual(len(twins), 1)
        host = twins[0].AdheresToElement[0].RelatingElement
        self.assertNotIn(host, (None, cs.refs["new-1"]))
        self.assertEqual([len(r.RelatedSurfaceFeatures) for r in model.by_type("IfcRelAdheresToElement")], [1, 1])
        self.assertEqual(self.corners(cs, twins[0]), [[[x, y + 20, z] for x, y, z in f] for f in moved])
        self.assertEqual(self.corners(cs, e), moved, "the first stays")
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
        cs.apply([{"tool": "delete_elements", "ids": [host.GlobalId], "confirm": True}])
        self.assertEqual((list(model.by_type("IfcSurfaceFeature")), len(model.by_type("IfcRelAdheresToElement"))), ([e], 1))
        cs.apply([{"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual((len(model.by_type("IfcRelAdheresToElement")), len(model.by_type("IfcFace")), len(model.by_type("IfcSlab"))), (0, 0, 1))
        self.assertEqual(rule_errors(model), [])

    def test_it_goes_with_a_whole_whose_part_it_lies_on(self):
        """A lane line on a pavement's course goes when the pavement does and is told of (1.130.0), as when a junction takes away a piece of the road."""
        layer = {"tool": "create_surface_layer", "storey": None, "ifc_class": "IfcCourse", "predefined_type": "PAVEMENT", "name": "Wearing course",
                 "surface": {"points": [[0, 0, 0], [40, 0, 0], [40, 8, 0], [0, 8, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}, "thickness": 0.05}
        pave = {"tool": "create_pavement", "ids": ["new-1"], "name": "Pavement"}
        model, cs = self.start("IFC4X3_ADD2", [layer, pave, dict(MARK, faces=[dash(1)], length=3)])
        whole, line = cs.refs["new-2"].id(), cs.refs["new-3"]
        self.assertEqual(line.AdheresToElement[0].RelatingElement, cs.refs["new-1"])
        mark = line.GlobalId
        cs.apply([{"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual([len(model.by_type(c)) for c in ("IfcPavement", "IfcCourse", "IfcSurfaceFeature", "IfcRelAdheresToElement")], [0, 0, 0, 0])
        told = [d for d in cs.deleted if d["guid"] == mark]
        self.assertEqual([(d["ifc_class"], d["name"], d["with"]) for d in told], [("IfcSurfaceFeature", "Lane line", whole)])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_it_is_copied_turned_and_mirrored(self):
        model, cs = self.start("IFC4X3_ADD2", [SLAB, dict(MARK, faces=[dash(1)], length=3)])
        e = cs.refs["new-2"]
        cs.apply([{"tool": "copy_elements", "ids": ["new-2"], "dx": 10, "dy": 0, "dz": 0}])
        twin = next(f for f in model.by_type("IfcSurfaceFeature") if f != e)
        self.assertEqual([r.RelatingElement for r in twin.AdheresToElement], [cs.refs["new-1"]], "a copy lies on the same element")
        self.assertEqual(self.corners(cs, twin), [dash(11)])
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "rotate_elements", "ids": ["new-1"], "angle": 90, "about": [0, 0]}])
        self.assertEqual(self.corners(cs, e), [[[-y + 0.0, x, z] for x, y, z in dash(1)]])
        self.assertEqual(rule_errors(model), [])
        self.refused(cs, {"tool": "mirror_elements", "ids": ["new-1"], "start": [0, 0], "end": [0, 1]}, "a marking is not mirrored")

    def test_another_programs_marking(self):
        """One placed in the site and not in its element still moves, is copied, once, and goes with it."""
        model, cs = self.start("IFC4X3_ADD2", [SLAB, dict(MARK, faces=[dash(1)])])
        e = cs.refs["new-2"]
        e.ObjectPlacement = cs.placement(None, 1.0 / cs.scale, 3.95 / cs.scale, 0.0)
        cs.apply([{"tool": "transform_elements", "ids": ["new-1"], "dx": 1, "dy": 0, "dz": 0}])
        self.assertEqual(self.corners(cs, e), [dash(2)])
        for ids in (["new-1"], ["new-1", "new-2"], ["new-2", "new-1"]):
            cs.apply([{"tool": "copy_elements", "ids": ids, "dx": 0, "dy": 20, "dz": 0}])
            slab = max(model.by_type("IfcSlab"), key=lambda x: x.id())
            (twin,) = slab.HasSurfaceFeatures[0].RelatedSurfaceFeatures
            self.assertEqual(self.corners(cs, twin), [dash(2, 24)])
        self.assertEqual((len(model.by_type("IfcSurfaceFeature")), rule_errors(model)), (4, []))

    def test_on_a_road_along_a_line(self):
        """A road swept along an alignment takes markings; when the line changes they stay, and a note says so."""
        line = {"tool": "create_alignment", "name": "Line", "start": [0, 0], "direction": 0, "start_height": 0, "horizontal": [{"type": "line", "length": 100}], "vertical": [{"type": "gradient", "length": 100, "start_gradient": 0}]}
        road = {"tool": "create_element", "storey": None, "ifc_class": "IfcCourse", "name": "Top", "predefined_type": "PAVEMENT", "shape": {"profile": "rectangle", "x": 7, "y": 0.1, "alignment": {"id": "Line"}}}
        model, cs = self.start("IFC4X3_ADD2", [line, road])
        course = model.by_type("IfcCourse")[0]
        cs.apply([dict(MARK, element=course.GlobalId, faces=[dash(10, 0, 0.05)], length=3)])
        e = model.by_type("IfcSurfaceFeature")[0]
        self.assertEqual(self.corners(cs, e), [dash(10, 0, 0.05)])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
        cs.apply([{"tool": "edit_alignment", "id": "Line", "horizontal": [{"type": "line", "length": 120}], "vertical": [{"type": "gradient", "length": 120, "start_gradient": 0}]}])
        self.assertIn("1 marking on", " ".join(cs.notes))
        self.assertEqual(self.corners(cs, e), [dash(10, 0, 0.05)])

    def test_refused_with_nothing_changed(self):
        model, cs = self.start("IFC4X3_ADD2", [SLAB])
        for given, why in ((dict(faces=[]), "faces must be 1 to 5000"), (dict(faces=[[[0, 0, 0], [1, 0, 0]]]), "face 1 must be 3 to 500 corners"),
                           (dict(faces=[[[0, 0], [1, 0], [1, 1]]]), "[x, y, z]"), (dict(faces=[[[0, 0, 0], [1, 0, 0], [2, 0, 0]]]), "encloses no area"),
                           (dict(faces=[[[0, 0, 0], [2, 1, 0], [2, 0, 0], [0, 2, 0]]]), "face 1 crosses itself"),
                           (dict(faces=[[[0, 0, 0], [0, 0, 0], [2, 0, 0], [0, 2, 0]]]), "less than 1 mm apart"),
                           (dict(kind="USERDEFINED"), "USERDEFINED needs ObjectType"), (dict(kind="STRIPE"), "is not a PredefinedType"), (dict(name=" "), "needs a name"),
                           (dict(faces=[[[math.nan, 0, 0], [2, 1, 0], [2, 0, 0]]]), "[x, y, z]"),
                           (dict(element=model.by_type("IfcBuildingStorey")[0].GlobalId), "element is what the feature lies on")):
            with self.subTest(why):
                self.refused(cs, dict(MARK, **given), why)
        for schema in ("IFC4", "IFC2X3"):
            _, cs = self.start(schema, [SLAB])
            self.refused(cs, MARK, "needs IFC 4.3")

    def test_drawn_anew_in_place(self):
        """edit_surface_feature (1.119.0): the shape goes, and what is said of the marking stays."""
        import ifcopenshell.util.element as el
        model, cs = self.start("IFC4X3_ADD2", [SLAB, dict(MARK, description="Edge")])
        slab, e = cs.refs["new-1"], cs.refs["new-2"]
        cs.apply([{"tool": "assign", "ids": ["new-2"], "storey": None, "material": "Paint", "category": None},
                  {"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_RoadMarkingCommon", "properties": {"MaterialColour": "White"}}])
        style = model.create_entity("IfcSurfaceStyle", Name="White", Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", SurfaceColour=model.createIfcColourRgb(None, 1.0, 1.0, 1.0))])
        model.create_entity("IfcStyledItem", Item=e.Representation.Representations[0].Items[0], Styles=[style])
        guid, count = e.GlobalId, {c: len(model.by_type(c)) for c in ("IfcFace", "IfcPolyLoop", "IfcOpenShell", "IfcRelAdheresToElement", "IfcLocalPlacement", "IfcStyledItem", "IfcElementQuantity")}
        faces = [dash(12.0 * i + 1, y=5.0, z=0.1) for i in range(10)]
        cs.apply([{"tool": "edit_surface_feature", "id": guid, "faces": faces, "length": 30}])
        self.assertEqual((e.GlobalId, e.Name, e.Description, e.PredefinedType, e.AdheresToElement[0].RelatingElement), (guid, "Lane line", "Edge", "LINEMARKING", slab))
        self.assertEqual(self.corners(cs, e), faces)
        self.assertEqual({c: len(model.by_type(c)) for c in count}, count, "nothing of the old shape is left")
        self.assertEqual((el.get_material(e).Name, el.get_psets(e)["Pset_RoadMarkingCommon"]["MaterialColour"]), ("Paint", "White"))
        self.assertEqual([s.Styles[0] for s in e.Representation.Representations[0].Items[0].StyledByItem], [style])
        q = el.get_psets(e, qtos_only=True)["Qto_SurfaceFeatureBaseQuantities"]
        self.assertAlmostEqual(q["Area"], 3.0, 6)
        self.assertAlmostEqual(q["Length"] * cs.scale, 30.0, 6)
        self.assertIn(e.id(), [r["id"] for r in cs.changed.values()] + [r["id"] for r in cs.created])
        cs.apply([{"tool": "edit_surface_feature", "id": guid, "faces": [dash(1, width=0.2)], "length": None, "name": "Stop", "description": ""}])
        q = el.get_psets(e, qtos_only=True)["Qto_SurfaceFeatureBaseQuantities"]
        self.assertAlmostEqual(q["Area"], 0.6, 6)
        self.assertNotIn("Length", q)
        self.assertIn("is taken away", " ".join(cs.notes))
        self.assertEqual((e.Name, e.Description, len(model.by_type("IfcFace"))), ("Stop", None, 1 + count["IfcFace"] - 10))
        cs.apply([{"tool": "transform_elements", "ids": ["new-1"], "dx": 1, "dy": 0, "dz": 0}])
        self.assertEqual(self.corners(cs, e), [dash(2, width=0.2)])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_a_shared_shape_stays_with_the_other(self):
        model, cs = self.start("IFC4X3_ADD2", [SLAB, MARK, dict(MARK, name="Twin")])
        a, b = cs.refs["new-2"], cs.refs["new-3"]
        b.Representation = a.Representation
        cs.apply([{"tool": "edit_surface_feature", "id": "new-2", "faces": [dash(1)], "length": 3}])
        self.assertEqual((self.corners(cs, a), self.corners(cs, b)), ([dash(1)], MARK["faces"]))

    def test_refused_and_as_it_was(self):
        model, cs = self.start("IFC4X3_ADD2", [SLAB, MARK])
        e = cs.refs["new-2"]
        step = {"tool": "edit_surface_feature", "id": "new-2", "faces": [dash(1)], "length": 3}
        n = len(list(model))
        for more, words in (({"id": "new-1"}, "must name a surface feature"), ({"faces": []}, "1 to 5000"), ({"faces": [[[0, 0, 0], [1, 0, 0], [1, 1, 0.1], [0, 1, 0]]]}, "divide it into triangles"),
                            ({"length": 0}, "length"), ({"name": " "}, "name")):
            self.refused(cs, dict(step, **more), words)
        self.assertEqual((len(list(model)), self.corners(cs, e)), (n, MARK["faces"]))
        rep = e.Representation.Representations[0]
        e.Representation.Representations = [rep, model.createIfcShapeRepresentation(rep.ContextOfItems, "Axis", "Curve3D", [model.createIfcPolyline([model.createIfcCartesianPoint((0.0, 0.0, 0.0)), model.createIfcCartesianPoint((1.0, 0.0, 0.0))])])]
        self.refused(cs, step, "other representations than its body")


if __name__ == "__main__":
    unittest.main()
