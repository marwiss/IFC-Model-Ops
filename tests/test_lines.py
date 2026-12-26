# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of lines in space and of zones that belong to a site or a road (1.108.0; Dataspatium's P-1962): the way the water runs, and its catchment.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_lines
"""
import unittest

from test_planning import HAS_IFCOPENSHELL, SCHEMAS, Case, rule_errors

WALL = {"tool": "create_wall", "storey": None, "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 3}
LINE = {"tool": "create_line", "name": "Water", "points": [[10, 3, 1.5], [16, 3, 1.2], [16, 11, 1]]}
RING = [[0, 0], [30, 0], [30, 20], [0, 20]]


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class LineTest(Case):
    def world(self, cs, e):
        """The points of a line in metres in the project's coordinates."""
        import ifcopenshell.util.placement as place
        curve = e.Representation.Representations[0].Items[0].Elements[0]
        pts = [p.Coordinates for p in curve.Points] if curve.is_a("IfcPolyline") else curve.Points.CoordList
        at = (getattr(place, "get_local_placement", None) or place.get_placement)(e.ObjectPlacement)[:3, 3]
        return [[round((at[i] + p[i]) * cs.scale, 6) for i in range(3)] for p in pts]

    def test_a_line_and_what_it_belongs_to(self):
        import ifcopenshell.util.element as el
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL])
                before = len(list(model))
                cs.apply([dict(LINE, description="To the gully", object_type="Flow path"), dict(LINE, element="new-1"), dict(LINE, element=model.by_type("IfcBuildingStorey")[0].GlobalId)])
                a, b, c = (cs.refs["new-%d" % i] for i in (2, 3, 4))
                self.assertGreater(len(list(model)), before)
                for e in (a, b, c):
                    self.assertEqual(self.world(cs, e), LINE["points"])
                    self.assertEqual(e.Representation.Representations[0].ContextOfItems.ContextType or "Model", "Model")
                self.assertEqual((a.Name, a.Description, a.ObjectType), ("Water", "To the gully", "Flow path"))
                if schema == "IFC4X3_ADD2":
                    self.assertEqual((a.PredefinedType, b.PredefinedType), ("USERDEFINED", "NOTDEFINED"))
                self.assertEqual([el.get_container(e).is_a() for e in (a, b, c)], ["IfcSite", "IfcBuildingStorey", "IfcBuildingStorey"])
                self.assertEqual([[r.RelatingProduct for r in e.HasAssignments] for e in (a, b, c)], [[], [cs.refs["new-1"]], []])
                self.assertIn("falls 0.5 m", " ".join(cs.notes))
                self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
                cs.apply([{"tool": "delete_elements", "ids": ["new-3"], "confirm": True}])
                self.assertEqual(rule_errors(model), [], "no assignment of nothing is left")
                self.assertEqual(len(model.by_type("IfcRelAssignsToProduct")), 0)

    def test_refused_with_nothing_changed(self):
        _, cs = self.start("IFC4X3_ADD2", [WALL])
        self.refused(cs, dict(LINE, points=[[0, 0, 0]]), "2 to 500 points")
        self.refused(cs, dict(LINE, points=[[0, 0], [1, 1]]), "must be [x, y, z]")
        self.refused(cs, dict(LINE, points=[[0, 0, 0], [0, 0, 0]]), "less than 1 mm apart")
        self.refused(cs, dict(LINE, name=" "), "needs a name")
        self.refused(cs, dict(LINE, element="project"), "the project holds no annotation")

    def test_points_and_an_area(self):
        """create_annotation (1.128.0): surveyed points, and the ground a vehicle sweeps, assigned to the vehicle."""
        import ifcopenshell.util.element as el
        import ifcopenshell.util.placement as place
        points, faces = [[10, 3, 1.5], [16, 3, 1.2], [16, 3, 1.2], [16, 11, 1]], [[[0, 0, 0], [8, 0, 0], [8, 3, 0], [0, 3, 0]], [[8, 0, 0], [12, 2, 0.5], [8, 3, 0]]]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.start(schema, [WALL])
                vehicle = "IfcVehicle" if schema == "IFC4X3_ADD2" else "IfcBuildingElementProxy"
                cs.apply([{"tool": "create_element", "ifc_class": vehicle, "name": "Lorry", "at": [20, 20], "shape": {"profile": "rectangle", "x": 10, "y": 2.55, "depth": 4}},
                          {"tool": "create_annotation", "name": "Heights", "kind": "survey", "points": points, "description": "Before the work"},
                          {"tool": "create_annotation", "name": "Turn", "faces": faces, "object_type": "Swept path", "element": "new-2"}])
                a, b = cs.refs["new-3"], cs.refs["new-4"]
                shapes = [e.Representation.Representations[0] for e in (a, b)]
                self.assertEqual([(s.RepresentationIdentifier, s.RepresentationType) for s in shapes], [("Annotation", "GeometricSet"), ("Annotation", "SurfaceModel")])
                at = (getattr(place, "get_local_placement", None) or place.get_placement)(a.ObjectPlacement)[:3, 3]
                self.assertEqual([[round((at[i] + p.Coordinates[i]) * cs.scale, 6) for i in range(3)] for p in shapes[0].Items[0].Elements], points)
                if schema == "IFC4X3_ADD2":
                    self.assertEqual((a.PredefinedType, a.ObjectType, b.PredefinedType), ("SURVEY", None, "USERDEFINED"))
                    cs.apply([{"tool": "set_properties", "ids": ["new-3"], "pset": "Pset_AnnotationSurveyArea", "properties": {"AcquisitionMethod": "GPS"}},
                              dict(LINE, name="Sight", object_type="Line of sight", points=[[0, 0, 1.1], [80, 5, 0.6]]),
                              {"tool": "set_properties", "ids": ["new-5"], "pset": "Pset_AnnotationLineOfSight", "properties": {"SetbackDistance": 5, "RoadVisibleDistanceLeft": 80}}])
                    self.assertEqual(el.get_psets(cs.refs["new-5"])["Pset_AnnotationLineOfSight"]["SetbackDistance"], 5 / cs.scale)
                else:
                    self.assertEqual(a.ObjectType, "SURVEY")
                self.assertEqual((a.Description, b.ObjectType, b.HasAssignments[0].RelatingProduct), ("Before the work", "Swept path", cs.refs["new-2"]))
                self.assertIn("'Heights' has 4 points", " ".join(cs.notes))
                self.assertIn("'Turn' has an area of 30.", " ".join(cs.notes))
                self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
                for more, words in (({}, "give points or faces"), ({"points": points, "faces": faces}, "give points or faces"), ({"points": []}, "1 to 5000 points"),
                                    ({"points": [[0, 0]]}, "must be \\[x, y, z\\]"), ({"points": points, "kind": "other"}, "kind"), ({"faces": [[[0, 0, 0], [1, 0, 0]]]}, "face 1 must be 3 to"),
                                    ({"points": points, "element": "project"}, "the project holds no annotation")):
                    self.refused(cs, dict({"tool": "create_annotation", "name": "X"}, **more), words.replace("\\", ""))

    def test_a_zone_of_a_site_or_a_road(self):
        """The zone lies under the project and is referenced in what it belongs to; it may belong to more, and lets go again."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.start(schema, [])
                site = model.by_type("IfcSite")[0]
                home = site
                if schema == "IFC4X3_ADD2":
                    cs.apply([{"tool": "create_spatial", "ifc_class": "IfcRoad", "parent": site.GlobalId, "name": "Road 1", "at": [5, 6], "elevation": 2}])
                    home = cs.refs["new-1"]
                cs.apply([{"tool": "create_spatial", "ifc_class": "IfcSpatialZone", "parent": home.GlobalId, "name": "Catchment 1", "outline": RING, "height": 1}])
                zone = cs.refs["new-%d" % cs.n_created]
                self.assertEqual(el.get_aggregate(zone), model.by_type("IfcProject")[0])
                self.assertEqual([r.RelatingStructure for r in model.by_type("IfcRelReferencedInSpatialStructure") if zone in r.RelatedElements], [home])
                self.assertIn("belongs to", " ".join(cs.notes))
                self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
                self.refused(cs, {"tool": "move_spatial", "id": zone.GlobalId, "parent": site.GlobalId}, "reference_elements makes it belong")
                self.refused(cs, {"tool": "create_spatial", "ifc_class": "IfcSpatialZone", "parent": home.GlobalId, "name": "catchment 1"}, "already")
                building = model.by_type("IfcBuilding")[0]
                cs.apply([{"tool": "reference_elements", "ids": [zone.GlobalId], "structures": [building.GlobalId]},
                          {"tool": "reference_elements", "ids": [zone.GlobalId], "structures": [home.GlobalId], "remove": True}, dict(LINE, element=zone.GlobalId)])
                self.assertEqual([r.RelatingStructure for r in cs.reference_rels(zone)], [building])
                line = cs.refs["new-%d" % cs.n_created]
                self.assertEqual(([r.RelatingProduct for r in line.HasAssignments], el.get_container(line)), ([zone], site))
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "delete_elements", "ids": [zone.GlobalId], "confirm": True}])
                self.assertEqual((len(model.by_type("IfcSpatialZone")), len(model.by_type("IfcRelReferencedInSpatialStructure")), rule_errors(model)), (0, 0, []))


if __name__ == "__main__":
    unittest.main()
