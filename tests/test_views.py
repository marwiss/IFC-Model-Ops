# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copies after the Reference View 1.2 and the Design Transfer View (P-1513 and P-1514, 1.84.0)."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_shapes import house, quantity, run  # noqa: E402

LAYERS = [{"material": "Brick", "thickness": 0.1}, {"material": "Wool", "thickness": 0.2}]


def building(prefix=None):
    """A storey with a typed wall and a window, a wall joined to it, a slab with an arc and a hole, a roof and a room."""
    model = house("IFC4")
    next(u for u in model.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT").Prefix = prefix
    got = run(model, {"tool": "define_type", "kind": "wall", "name": "Outer", "layers": LAYERS},
              {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": None, "height": 2.7, "name": "W", "type": "new-1"},
              {"tool": "create_opening", "wall_id": "new-2", "offset": 2.5, "width": 1, "height": 1, "sill": 1, "fill": "window"},
              {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 5], "thickness": None, "height": 2.7, "name": "E", "type": "new-1"},
              {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0, 8, 2.5], [6, 5], [0, 5]], "thickness": 0.2, "name": "S"},
              {"tool": "create_slab_opening", "slab_id": "new-5", "at": [1, 1], "width": 1, "length": 2},
              {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [6, 0], [6, 5], [0, 5]], "pitch": 30, "overhang": 0.4, "thickness": 0.2, "ridge": "x", "base": 2.7, "name": "R"},
              {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "thickness": 0.2, "height": 2.5, "name": "Plain"})
    return model, got.refs


def volume(e):
    """The volume the kernel gives an element's body, without openings taken away by anyone but the body itself."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("disable-opening-subtractions", True)
    held = ifcopenshell.geom.create_shape(settings, e)
    v, f = held.geometry.verts, held.geometry.faces
    p = [v[i:i + 3] for i in range(0, len(v), 3)]
    return abs(sum(core._cs_dot(p[f[i]], core._cs_cross(p[f[i + 1]], p[f[i + 2]])) for i in range(0, len(f), 3))) / 6.0


def body(e):
    return next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")


class ReferenceViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.refs = building()
        cls.said = cls.model.to_string()
        cls.copy, cls.report = core.to_view(cls.model)

    def of(self, ref):
        return self.copy.by_guid(self.refs[ref].GlobalId)

    def test_only_classes_of_the_view(self):
        self.assertEqual({e.is_a() for e in self.copy} - core.RV_CLASSES, set())
        self.assertEqual(self.report["left"], [])
        self.assertEqual(self.report["header"], "ReferenceView_V1.2")
        self.assertIn("ViewDefinition [ReferenceView_V1.2]", self.copy.header.file_description.description)
        self.assertTrue(self.report["unchecked"])
        self.assertIn("IfcRelConnectsPathElements", [r["kind"] for r in self.report["removed"]])
        self.assertEqual(rule_errors(self.copy), [])

    def test_the_model_is_not_changed(self):
        self.assertEqual(self.model.to_string(), self.said)
        for e in self.model.by_type("IfcElement"):
            self.assertEqual(self.copy.by_guid(e.GlobalId).is_a(), e.is_a())

    def test_the_hole_is_in_the_body(self):
        wall, plain, slab = self.of("new-2"), self.of("new-8"), self.of("new-5")
        self.assertEqual(body(wall).RepresentationType, "Tessellation")
        self.assertAlmostEqual(volume(wall), quantity(wall, "NetVolume"), 5)
        self.assertAlmostEqual(quantity(wall, "GrossVolume") - quantity(wall, "NetVolume"), 0.3, 6)
        self.assertEqual(body(plain).RepresentationType, "SweptSolid")
        self.assertTrue(body(plain).Items[0].SweptArea.OuterCurve.is_a("IfcIndexedPolyCurve"))
        self.assertAlmostEqual(volume(plain), 4 * 0.2 * 2.5, 6)
        self.assertAlmostEqual(volume(slab), quantity(slab, "NetVolume"), 1)
        for o in self.copy.by_type("IfcOpeningElement"):
            self.assertEqual([r.RepresentationIdentifier for r in o.Representation.Representations], ["Reference"])

    def test_a_hole_drilled_with_a_cylinder(self):
        """The kernel leaves such a hole out without a word (P-1994, 1.128.0): the copy has it, with the body's own style, and so has its volume."""
        import math
        from ifcopenshell.util.representation import get_context
        for name, less in (("IfcRightCircularCylinder", math.pi * 0.25 * 4), ("IfcRightCircularCone", math.pi * 0.25 * 7 / 3 * (1 - (3 / 7) ** 3))):
            with self.subTest(name):
                model, refs = building("MILLI")
                plain, k = refs["new-8"], 1 / core.ChangeSet(model).scale
                point = lambda *p: model.create_entity("IfcAxis2Placement3D", model.create_entity("IfcCartesianPoint", tuple(float(c * k) for c in p)))  # noqa: E731
                block = model.create_entity("IfcBlock", point(0, 0, 0), 3 * k, 4 * k, 4 * k)
                tool = model.create_entity(name, point(1.5, 2, 0), 7 * k, 0.5 * k)
                [shape] = [r for r in plain.Representation.Representations if r.RepresentationIdentifier == "Body"]
                item = model.create_entity("IfcBooleanResult", "DIFFERENCE", block, tool)
                shape.Items, shape.RepresentationType, shape.ContextOfItems = [item], "CSG", get_context(model, "Model", "Body", "MODEL_VIEW")
                style = model.create_entity("IfcSurfaceStyle", "Red", "BOTH", [model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0))])
                model.create_entity("IfcStyledItem", item, [style], None)
                self.assertAlmostEqual(core._view_volume(plain, False), 48 - less, 1)
                copy, report = core.to_view(model)
                made = copy.by_guid(plain.GlobalId)
                self.assertEqual((body(made).RepresentationType, report["left"]), ("Tessellation", []))
                self.assertAlmostEqual(volume(made), 48 - less, 1)
                self.assertEqual(body(made).Items[0].StyledByItem[0].Styles[0].Name, "Red")

    def test_in_millimetres(self):
        model, refs = building("MILLI")
        copy, report = core.to_view(model)
        wall = copy.by_guid(refs["new-2"].GlobalId)
        self.assertEqual((report["left"], rule_errors(copy)), ([], []))
        self.assertAlmostEqual(volume(wall), quantity(wall, "NetVolume"), 5)
        self.assertAlmostEqual(max(p[0] for p in body(wall).Items[0].Coordinates.CoordList), 6150, 3)

    def test_layers_are_constituents(self):
        wall = self.of("new-2")
        got = [r.RelatingMaterial for r in wall.HasAssociations if r.is_a("IfcRelAssociatesMaterial")][0]
        self.assertEqual([(c.Name, c.Material.Name, round(c.Fraction, 6)) for c in sorted(got.MaterialConstituents, key=lambda c: c.Fraction)], [("Brick", "Brick", 0.333333), ("Wool", "Wool", 0.666667)])


def room(model, name, faces, closed=True, brep=False):
    """An IfcSpace on the first storey, of faces given by their corners in the model's units: a face set of polygons, or a brep."""
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.geometry
    import ifcopenshell.api.root
    at = {p: i for i, p in enumerate(dict.fromkeys(p for f in faces for p in f), 1)}
    if brep:
        points = {p: model.createIfcCartesianPoint(tuple(float(v) for v in p)) for p in at}
        shell = model.createIfcClosedShell([model.createIfcFace([model.createIfcFaceOuterBound(model.createIfcPolyLoop([points[p] for p in f]), True)]) for f in faces])
        item = model.createIfcFacetedBrep(shell)
    else:
        item = model.createIfcPolygonalFaceSet(model.createIfcCartesianPointList3D([tuple(float(v) for v in p) for p in at]), closed, [model.createIfcIndexedPolygonalFace([at[p] for p in f]) for f in faces], None)
    e = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSpace", name=name)
    ifcopenshell.api.aggregate.assign_object(model, products=[e], relating_object=model.by_type("IfcBuildingStorey")[0])
    ifcopenshell.api.geometry.edit_object_placement(model, product=e)
    context = next(c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
    e.Representation = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(context, "Body", "Brep" if brep else "Tessellation", [item])])
    return e, item


def prism(outline, low, high, top=None):
    """The faces of a solid between two levels; `top` the outline up there when it is another."""
    top = top or outline
    n = len(outline)
    faces = [[(x, y, low) for x, y in outline[::-1]], [(x, y, high) for x, y in top]]
    return faces + [[(*outline[i], low), (*outline[(i + 1) % n], low), (*top[(i + 1) % n], high), (*top[i], high)] for i in range(n)]


class RoomTest(unittest.TestCase):
    """The view describes extruded bodies alone for a room (1.124.0)."""
    ELL = [(0, 0), (2, 0), (5, 0), (5, 2), (3, 2), (3, 4), (0, 4)]  # the second corner lies in the middle of a side

    def test_straight_ones_are_extruded(self):
        for prefix, k in ((None, 1), ("MILLI", 1000)):
            for brep in (False, True):
                with self.subTest(prefix=prefix, brep=brep):
                    model = house("IFC4")
                    next(u for u in model.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT").Prefix = prefix
                    e, item = room(model, "L", prism([(x * k, y * k) for x, y in self.ELL], 0.1 * k, 2.6 * k), brep=brep)
                    look = model.createIfcSurfaceStyle("Blue", "BOTH", [model.createIfcSurfaceStyleShading(model.createIfcColourRgb(None, 0, 0, 1), None)])
                    model.createIfcStyledItem(item, [look], None)
                    before = model.to_string()
                    copy, report = core.to_view(model)
                    self.assertEqual(model.to_string(), before)
                    made = body(copy.by_guid(e.GlobalId))
                    solid, = made.Items
                    self.assertEqual((made.RepresentationType, solid.is_a(), round(solid.Depth / k, 6), round(solid.Position.Location.Coordinates[2] / k, 6)), ("SweptSolid", "IfcExtrudedAreaSolid", 2.5, 0.1))
                    self.assertEqual(len(solid.SweptArea.OuterCurve.Points.CoordList), 6)
                    self.assertAlmostEqual(volume(copy.by_guid(e.GlobalId)), 16 * 2.5, 5)
                    self.assertEqual([s.Styles[0].Name for s in solid.StyledByItem], ["Blue"])
                    self.assertIn({"kind": "room extruded", "n": 1}, report["changed"])
                    self.assertEqual((report["header"], rule_errors(copy)), ("ReferenceView_V1.2", []))
                    self.assertFalse(copy.by_type("IfcFacetedBrep") + copy.by_type("IfcTessellatedFaceSet") + copy.by_type("IfcCartesianPointList3D"))

    def test_round_a_shaft(self):
        """A hole of the outline stays one: the room goes round it."""
        model = house("IFC4")
        ring = lambda a, b: [(a, a), (b, a), (b, b), (a, b)]  # noqa: E731
        out, hole = ring(0, 6), ring(2, 3)
        flat = lambda z, up: [[(x, y, z) for x, y in (q if up else q[::-1])] for q in ([out[i], out[(i + 1) % 4], hole[(i + 1) % 4], hole[i]] for i in range(4))]  # noqa: E731
        side = lambda r, turn: [[(*r[i], 0), (*r[(i + 1) % 4], 0), (*r[(i + 1) % 4], 3), (*r[i], 3)][::turn] for i in range(4)]  # noqa: E731
        e, _ = room(model, "Ring", flat(0, False) + flat(3, True) + side(out, 1) + side(hole, -1))
        copy, report = core.to_view(model)
        area = body(copy.by_guid(e.GlobalId)).Items[0].SweptArea
        self.assertEqual((area.is_a(), len(area.InnerCurves), len(area.OuterCurve.Points.CoordList)), ("IfcArbitraryProfileDefWithVoids", 1, 4))
        self.assertAlmostEqual(volume(copy.by_guid(e.GlobalId)), 35 * 3, 6)
        self.assertEqual(rule_errors(copy), [])

    def test_others_stay_triangles(self):
        """Under a sloping roof, leaning, narrowing or open: triangles, and told of; never an extruded solid of another form."""
        box = [(0, 0), (4, 0), (4, 3), (0, 3)]
        slope = prism(box, 0, 2)
        slope = [[(x, y, z + (x / 4 if z == 2 else 0)) for x, y, z in f] for f in slope]
        for name, faces in (("slope", slope), ("leaning", prism(box, 0, 2, top=[(x + 1, y) for x, y in box])), ("narrow", prism(box, 0, 2, top=[(1, 1), (3, 1), (3, 2), (1, 2)])), ("open", prism(box, 0, 2)[:-1])):
            with self.subTest(name):
                model = house("IFC4")
                e, _ = room(model, name, faces, closed=name != "open")
                copy, report = core.to_view(model)
                made = body(copy.by_guid(e.GlobalId))
                self.assertEqual({i.is_a("IfcTessellatedFaceSet") for i in made.Items}, {True})
                self.assertIn({"kind": "room as triangles", "n": 1}, report["changed"])
                if name != "open":
                    self.assertAlmostEqual(volume(copy.by_guid(e.GlobalId)), volume(e), 6)


class QuantityTest(unittest.TestCase):
    """What the file says wrong of its base quantities (P-1706, 1.88.0)."""

    def spoil(self, model, e, name, value, method="BaseQuantities"):
        qto = next(r.RelatingPropertyDefinition for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcElementQuantity"))
        qto.MethodOfMeasurement = method
        q = next(q for q in qto.Quantities if q.Name == name)
        was, q[3] = q[3], value
        return was

    def test_a_right_model_says_nothing(self):
        for prefix in (None, "MILLI"):
            self.assertEqual(core.to_view(building(prefix)[0])[1]["quantities"], [])

    def test_a_wrong_net_volume(self):
        for prefix in (None, "MILLI"):
            for view in core.VIEWS:
                with self.subTest(prefix=prefix, view=view):
                    model, refs = building(prefix)
                    wall = refs["new-2"]
                    right = self.spoil(model, wall, "NetVolume", quantity(wall, "GrossVolume"))
                    said = model.to_string()
                    copy, report = core.to_view(model, view)
                    self.assertEqual(model.to_string(), said)
                    self.assertAlmostEqual(quantity(copy.by_guid(wall.GlobalId), "NetVolume"), right, 6)
                    row, = report["quantities"]
                    self.assertEqual((row["guid"], row["name"], row["qto"], row["quantity"], row["written"]), (wall.GlobalId, "W", "Qto_WallBaseQuantities", "NetVolume", True))
                    self.assertAlmostEqual(row["was"] - row["now"], 0.3, 6)
                    self.assertIn({"kind": "wrong quantities", "n": 1}, report["changed"])
                    self.assertEqual(rule_errors(copy), [])

    def test_of_another_form(self):
        """A wall drawn as a brep: its volumes on the geometry."""
        model, refs = building()
        wall = refs["new-2"]
        held = core._ChangeSet(model)
        rep = body(wall)
        s, w, h = rep.Items[0], 0.3, 2.7
        xs, ys = zip(*[(float(p[0]), float(p[1])) for p in core._cs_profile_points(s.SweptArea)])
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        a, b = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 0.0
        low, top = [(x, y, b) for x, y in a], [(x, y, h) for x, y in a]
        faces = [low[::-1], top] + [[low[i], low[(i + 1) % 4], top[(i + 1) % 4], top[i]] for i in range(4)]
        rep.Items, rep.RepresentationType = [held.facets_brep(faces)], "Brep"
        self.spoil(model, wall, "NetVolume", 9.0)
        copy, report = core.to_view(model)
        self.assertEqual({r["quantity"] for r in report["quantities"]} & {"NetVolume"}, {"NetVolume"})
        got = copy.by_guid(wall.GlobalId)
        self.assertAlmostEqual(quantity(got, "NetVolume"), (x1 - x0) * w * h - 0.3, 5)

    def test_another_method_and_a_shared_set(self):
        model, refs = building()
        wall, plain = refs["new-2"], refs["new-8"]
        self.spoil(model, wall, "NetVolume", 9.0, "A standard of our own")
        copy, report = core.to_view(model)
        self.assertEqual([(r["quantity"], r["written"]) for r in report["quantities"]], [("NetVolume", False)])
        self.assertEqual(quantity(copy.by_guid(wall.GlobalId), "NetVolume"), 9.0)
        rel = next(r for r in wall.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcElementQuantity"))
        self.spoil(model, wall, "NetVolume", 9.0)
        old = next(r for r in plain.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcElementQuantity"))
        rel.RelatedObjects = [wall, plain]
        model.remove(old)
        copy, report = core.to_view(model)
        self.assertEqual({r["name"] for r in report["quantities"]}, {"W", "Plain"})
        self.assertAlmostEqual(quantity(copy.by_guid(plain.GlobalId), "NetVolume"), 2.0, 6)
        self.assertNotAlmostEqual(quantity(copy.by_guid(wall.GlobalId), "NetVolume"), 9.0, 2)
        self.assertEqual(rule_errors(copy), [])


class ReferenceViewSchemaTest(unittest.TestCase):
    """What the view's schema takes out of the entities it has: units of single values, attributes, measures and sets of sets (P-1646)."""
    @classmethod
    def setUpClass(cls):
        import ifcopenshell.guid
        cls.model, cls.refs = building("MILLI")
        m, new = cls.model, ifcopenshell.guid.new
        v = m.create_entity
        cls.wall = m.by_guid(cls.refs["new-2"].GlobalId)
        storey = m.by_type("IfcBuildingStorey")[0]
        context = next(c for c in m.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
        cm, kw = v("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE"), v("IfcSIUnit", UnitType="POWERUNIT", Prefix="KILO", Name="WATT")
        cls.warm = v("IfcSIUnit", UnitType="THERMODYNAMICTEMPERATUREUNIT", Name="DEGREE_CELSIUS")
        flow = v("IfcDerivedUnit", Elements=[v("IfcDerivedUnitElement", Unit=v("IfcSIUnit", UnitType="VOLUMEUNIT", Prefix="DECI", Name="CUBIC_METRE"), Exponent=1),
                                             v("IfcDerivedUnitElement", Unit=v("IfcSIUnit", UnitType="TIMEUNIT", Name="SECOND"), Exponent=-1)], UnitType="VOLUMETRICFLOWRATEUNIT")
        odd = v("IfcContextDependentUnit", Dimensions=v("IfcDimensionalExponents", 0, 0, 0, 0, 0, 0, 0), UnitType="USERDEFINED", Name="pieces")
        single = lambda n, t, x, u=None: v("IfcPropertySingleValue", Name=n, NominalValue=v(t, x), Unit=u)  # noqa: E731
        made = [single("Width", "IfcPositiveLengthMeasure", 12.0, cm), single("Bare", "IfcReal", 3.0, cm), single("Power", "IfcPowerMeasure", 2.5, kw), single("Flow", "IfcVolumetricFlowRateMeasure", 35.0, flow),
                single("Warm", "IfcThermodynamicTemperatureMeasure", 20.0, cls.warm), single("Heavy", "IfcMassPerLengthMeasure", 7.5), single("Clock", "IfcTime", "12:00:00"),
                v("IfcPropertyBoundedValue", Name="Range", UpperBoundValue=v("IfcLengthMeasure", 30.0), LowerBoundValue=v("IfcLengthMeasure", 10.0), Unit=cm),
                v("IfcPropertyListValue", Name="List", ListValues=[v("IfcLengthMeasure", 1.0), v("IfcLengthMeasure", 2.0)], Unit=cm)]
        v("IfcRelDefinesByProperties", GlobalId=new(), RelatedObjects=[cls.wall], RelatingPropertyDefinition=v("IfcPropertySet", GlobalId=new(), Name="Made", HasProperties=made))
        v("IfcRelDefinesByProperties", GlobalId=new(), RelatedObjects=[cls.wall], RelatingPropertyDefinition=v("IfcElementQuantity", GlobalId=new(), Name="Lengths", Quantities=[v("IfcQuantityLength", Name="L", Unit=cm, LengthValue=250.0)]))
        cls.odd = odd

        def box(size, name):
            ring = v("IfcPolyline", [v("IfcCartesianPoint", p) for p in ((0.0, 0.0), (size, 0.0), (size, size), (0.0, size), (0.0, 0.0))])
            at, p = v("IfcAxis2Placement3D", v("IfcCartesianPoint", (0.0, 0.0, 0.0))), v("IfcArbitraryClosedProfileDef", "AREA", None, ring)
            return v("IfcShapeRepresentation", context, name, "SweptSolid", [v("IfcExtrudedAreaSolid", p, at, v("IfcDirection", (0.0, 0.0, 1.0)), size)])

        def put(kind, *reps, **more):
            return v(kind, GlobalId=new(), Name=kind, ObjectPlacement=v("IfcLocalPlacement", storey.ObjectPlacement, v("IfcAxis2Placement3D", v("IfcCartesianPoint", (20000.0, 0.0, 0.0)))),
                     Representation=v("IfcProductDefinitionShape", None, None, reps), **more)
        inside = [put("IfcBoiler", box(500.0, "Body"), box(900.0, "Clearance")), put("IfcStairFlight", box(500.0, "Body"), NumberOfRisers=15, NumberOfTreads=14, RiserHeight=170.0, TreadLength=280.0),
                  put("IfcReinforcingBar", box(16.0, "Body"), SteelGrade="B500B", NominalDiameter=16.0, BarLength=1000.0), put("IfcFurniture", box(300.0, "Body"))]
        v("IfcRelContainedInSpatialStructure", GlobalId=new(), RelatedElements=inside, RelatingStructure=storey)
        v("IfcRelAssignsToGroup", GlobalId=new(), RelatedObjects=inside[:1], RelatedObjectsType="PRODUCT", RelatingGroup=v("IfcSystem", GlobalId=new(), Name="Heat"))
        look = v("IfcSurfaceStyle", "Shiny", "BOTH", [v("IfcSurfaceStyleRendering", SurfaceColour=v("IfcColourRgb", None, 0.5, 0.5, 0.5), SpecularHighlight=v("IfcSpecularRoughness", 0.2), ReflectanceMethod="NOTDEFINED")])
        v("IfcStyledItem", inside[3].Representation.Representations[0].Items[0], [look], None)
        lines = [v("IfcPolyline", [v("IfcCartesianPoint", p) for p in ((0.0, 0.0, 0.0), (6000.0, 0.0, 0.0), (6000.0, 5000.0, 0.0), (0.0, 0.0, 0.0))])]
        storey.Representation = v("IfcProductDefinitionShape", None, None, [v("IfcShapeRepresentation", context, "FootPrint", "GeometricCurveSet", [v("IfcGeometricCurveSet", lines)])])
        cls.copy, cls.report = core.to_view(cls.model)

    def made(self, kind):
        return self.copy.by_type(kind)[0]

    def test_nothing_that_the_schema_takes_out(self):
        self.assertEqual((self.report["left"], self.report["header"]), ([], "ReferenceView_V1.2"))
        self.assertEqual(rule_errors(self.copy), [])
        for kind, names in core.RV_EMPTY.items():
            for e in self.copy.by_type(kind):
                self.assertEqual([getattr(e, n) for n in names], [None] * len(names), kind)
        for p in self.copy.by_type("IfcSimpleProperty") + self.copy.by_type("IfcPhysicalSimpleQuantity"):
            self.assertIsNone(getattr(p, "Unit", None), str(p))
        self.assertFalse([x for x in core.RV_NO_VALUES if "%s(" % x.upper() in self.copy.to_string().upper()])

    def test_values_are_in_the_projects_units(self):
        import ifcopenshell.util.element as el
        got = el.get_pset(self.copy.by_guid(self.wall.GlobalId), "Made")
        self.assertEqual([got[n] for n in ("Width", "Bare", "Power", "Flow", "Heavy", "Clock")], [120.0, 30.0, 2500.0, 0.035, 7.5, "12:00:00"])
        said = {p.Name: p for p in self.copy.by_type("IfcProperty")}
        self.assertEqual((said["Bare"].NominalValue.is_a(), said["Heavy"].NominalValue.is_a(), said["Heavy"].Description.split(",")[0]), ("IfcLengthMeasure", "IfcReal", "IfcMassPerLengthMeasure"))
        self.assertEqual([said["Range"].UpperBoundValue.wrappedValue, said["Range"].LowerBoundValue.wrappedValue], [300.0, 100.0])
        self.assertEqual([x.wrappedValue for x in said["List"].ListValues], [10.0, 20.0])
        self.assertEqual(next(q for q in self.copy.by_type("IfcQuantityLength") if q.Name == "L").LengthValue, 2500.0)
        # The project had no unit for flow, power and temperature: SI's are there now, and twenty degrees are 293.15 kelvin or still twenty degrees.
        unit = {u.UnitType: u for u in self.copy.by_type("IfcProject")[0].UnitsInContext.Units}
        self.assertTrue(unit["POWERUNIT"].Prefix is None and "VOLUMETRICFLOWRATEUNIT" in unit)
        self.assertAlmostEqual(said["Warm"].NominalValue.wrappedValue, 20.0 if unit["THERMODYNAMICTEMPERATUREUNIT"].Name == "DEGREE_CELSIUS" else 293.15, 6)

    def test_what_is_kept_elsewhere(self):
        import ifcopenshell.util.element as el
        steps = el.get_pset(self.made("IfcStairFlight"), "Pset_StairFlightCommon")
        self.assertEqual([steps[n] for n in ("NumberOfRiser", "NumberOfTreads", "RiserHeight", "TreadLength")], [15, 14, 170.0, 280.0])
        self.assertEqual([r.RepresentationIdentifier for r in self.made("IfcBoiler").Representation.Representations], ["Body", "Clearance"])
        foot = self.made("IfcBuildingStorey").Representation.Representations[0].Items[0].Elements[0]
        self.assertEqual((foot.is_a(), [tuple(s.wrappedValue) for s in foot.Segments]), ("IfcIndexedPolyCurve", [(1, 2, 3, 1)]))
        self.assertIn("IfcReinforcingBar.NominalDiameter", [r["kind"] for r in self.report["removed"]])

    def test_a_unit_without_a_size_names_no_view(self):
        import ifcopenshell
        model = ifcopenshell.file.from_string(self.model.to_string())
        next(p for p in model.by_type("IfcPropertySingleValue") if p.Name == "Bare").Unit = model.by_id(self.odd.id())
        copy, report = core.to_view(model)
        self.assertEqual((report["header"], [(r["kind"], r["n"]) for r in report["left"] if r["kind"] == "other unit"]), ("notYetAssigned", [("other unit", 1)]))


class ReferenceViewLeftoversTest(unittest.TestCase):
    """What newer operations write and the view lacks: arcs of a grid, values over time, and the place on the map of a plan that is left out (P-1646)."""
    def setUp(self):
        self.model, self.refs = building()
        self.v = self.model.create_entity

    def copied(self):
        copy, report = core.to_view(self.model)
        self.assertEqual((report["left"], report["header"], rule_errors(copy)), ([], "ReferenceView_V1.2", []))
        return copy, {r["kind"]: r["n"] for r in report["removed"]}, {r["kind"]: r["n"] for r in report["changed"]}

    def test_circular_axes(self):
        import math
        import ifcopenshell.guid
        v = self.v
        dot = lambda *p: v("IfcCartesianPoint", p)  # noqa: E731
        circle = lambda r: v("IfcCircle", v("IfcAxis2Placement2D", dot(1.0, 2.0), v("IfcDirection", (0.0, 1.0))), r)  # noqa: E731  (its zero lies on the grid's y)
        unit = next((u for u in self.model.by_type("IfcProject")[0].UnitsInContext.Units if getattr(u, "UnitType", None) == "PLANEANGLEUNIT"), None)
        turn = (lambda a: math.radians(a)) if unit is None or unit.is_a("IfcSIUnit") else (lambda a: a)
        by = lambda r, a, b: v("IfcTrimmedCurve", circle(r), [v("IfcParameterValue", turn(a))], [v("IfcParameterValue", turn(b))], True, "PARAMETER")  # noqa: E731
        curves = [circle(4.0), by(5.0, 0.0, 90.0), by(6.0, 350.0, 260.0), v("IfcTrimmedCurve", circle(7.0), [dot(8.0, 2.0)], [dot(1.0, -5.0)], False, "CARTESIAN")]
        axes = [v("IfcGridAxis", "ABCD"[n], c, True) for n, c in enumerate(curves)]
        cross = [v("IfcGridAxis", "1", v("IfcPolyline", [dot(1.0, 2.0), dot(9.0, 2.0)]), True)]
        context = next(c for c in self.model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
        foot = v("IfcProductDefinitionShape", None, None, [v("IfcShapeRepresentation", context, "FootPrint", "GeometricCurveSet", [v("IfcGeometricCurveSet", curves)])])
        grid = v("IfcGrid", GlobalId=ifcopenshell.guid.new(), Name="Round", ObjectPlacement=v("IfcLocalPlacement", None, v("IfcAxis2Placement3D", v("IfcCartesianPoint", (0.0, 0.0, 0.0)))), UAxes=axes, VAxes=cross, Representation=foot)
        v("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), RelatedElements=[grid], RelatingStructure=self.model.by_type("IfcBuildingStorey")[0])
        copy, removed, changed = self.copied()
        got = copy.by_guid(grid.GlobalId)
        self.assertEqual((changed["grid axis"], changed["footprint"]), (5, 4))
        # each arc's start and end about the centre, and how many arcs; IfcCircle's zero is turned a quarter
        for lines in ([a.AxisCurve for a in got.UAxes], got.Representation.Representations[0].Items[0].Elements):
            for c, (r, start, sweep) in zip(lines, ((4.0, 90, 360), (5.0, 90, 90), (6.0, 80, 270), (7.0, 0, -90))):
                pts, at = c.Points.CoordList, [i - 1 for s in c.Segments for i in s.wrappedValue]
                self.assertEqual(len(c.Segments), 2 if abs(sweep) > 180 else 1)
                step = sweep / (2 * len(c.Segments))
                want = [start + step * k for s in range(len(c.Segments)) for k in range(2 * s, 2 * s + 3)]
                for i, a in zip(at, want):
                    self.assertAlmostEqual(pts[i][0], 1.0 + r * math.cos(math.radians(a)), 6)
                    self.assertAlmostEqual(pts[i][1], 2.0 + r * math.sin(math.radians(a)), 6)

    def test_values_over_time(self):
        import ifcopenshell.guid
        import ifcopenshell.util.element as el
        v, new, wall = self.v, ifcopenshell.guid.new, self.model.by_guid(self.refs["new-2"].GlobalId)
        for name, more in (("Mixed", [v("IfcPropertySingleValue", Name="Kept", NominalValue=v("IfcLabel", "yes"))]), ("Only", [])):
            series = v("IfcIrregularTimeSeries", Name="Heat", StartTime="2026-01-01T00:00:00", EndTime="2026-12-31T00:00:00", TimeSeriesDataType="DISCRETE", DataOrigin="MEASURED",
                       Values=[v("IfcIrregularTimeSeriesValue", TimeStamp="2026-12-31T00:00:00", ListValues=[v("IfcReal", 5.0)])])
            held = v("IfcPropertySet", GlobalId=new(), Name=name, HasProperties=[v("IfcPropertyReferenceValue", Name="Heat", PropertyReference=series)] + more)
            v("IfcRelDefinesByProperties", GlobalId=new(), RelatedObjects=[wall], RelatingPropertyDefinition=held)
        history = v("IfcPerformanceHistory", GlobalId=new(), Name="Use", LifeCyclePhase="OPERATION")
        own = v("IfcPropertySet", GlobalId=new(), Name="Of the history", HasProperties=[v("IfcPropertySingleValue", Name="A", NominalValue=v("IfcLabel", "b"))])
        v("IfcRelDefinesByProperties", GlobalId=new(), RelatedObjects=[history], RelatingPropertyDefinition=own)
        copy, removed, _ = self.copied()
        self.assertEqual((removed["IfcPropertyReferenceValue"], removed["IfcPerformanceHistory"]), (2, 1))
        sets = el.get_psets(copy.by_guid(wall.GlobalId))
        self.assertEqual((sets["Mixed"]["Kept"], "Only" in sets), ("yes", False))
        self.assertFalse([s for s in copy.by_type("IfcPropertySet") if s.Name in ("Only", "Of the history")], "what described only what is gone goes with it")

    def test_the_place_of_a_plan_that_goes(self):
        v = self.v
        plan = v("IfcGeometricRepresentationContext", ContextType="Plan", CoordinateSpaceDimension=2, WorldCoordinateSystem=v("IfcAxis2Placement2D", v("IfcCartesianPoint", (0.0, 0.0))))
        solid = next(c for c in self.model.by_type("IfcGeometricRepresentationContext", include_subtypes=False) if c.id() != plan.id())
        crs = v("IfcProjectedCRS", Name="EPSG:3006")
        project = self.model.by_type("IfcProject")[0]
        project.RepresentationContexts = list(project.RepresentationContexts) + [plan]
        v("IfcMapConversion", plan, crs, 1000.0, 2000.0, 3.0)
        alone, _, _ = self.copied()
        v("IfcMapConversion", solid, crs, 1000.0, 2000.0, 3.0)
        both, _, _ = self.copied()
        for copy in (alone, both):  # the model's own place stays, and the plan's is not lost when it was the only one
            self.assertEqual([(c.SourceCRS.ContextType, c.Eastings) for c in copy.by_type("IfcMapConversion")], [("Model", 1000.0)])


class ReferenceViewOperationsTest(unittest.TestCase):
    def test_every_operation(self):
        """What the catalogue's examples write one after another is within the view when it is copied, so that a new operation cannot leave something outside it unseen (P-1646)."""
        from test_versions import base_model, examples
        model, done = base_model("IFC4"), set()
        cs = core.ChangeSet(model)
        for op in examples():
            try:
                cs.apply([op])
            except core.ModelOpsError:
                continue
            done.add(op["tool"])
        self.assertGreater(len(done), 100)
        copy, report = core.to_view(model)
        self.assertEqual((report["left"], report["header"], rule_errors(copy)), ([], "ReferenceView_V1.2", []))


class TransferViewTest(unittest.TestCase):
    def test_no_name_is_made_up(self):
        model, refs = building()
        copy, report = core.to_view(model, "DesignTransferView")
        self.assertEqual(report["header"], "notYetAssigned")
        self.assertIn("draft", report["why"])
        self.assertIn("ViewDefinition [notYetAssigned]", copy.header.file_description.description)
        self.assertEqual(len(copy.by_type("IfcMaterialLayerSetUsage")), len(model.by_type("IfcMaterialLayerSetUsage")))
        wall = copy.by_guid(refs["new-2"].GlobalId)
        self.assertAlmostEqual(quantity(wall, "GrossVolume") - quantity(wall, "NetVolume"), 0.3, 6)
        self.assertAlmostEqual(volume(wall), quantity(wall, "GrossVolume"), 5)

    def test_refused(self):
        for schema in ("IFC2X3", "IFC4X3"):
            with self.assertRaises(core.ModelOpsError):
                core.to_view(house(schema))
        with self.assertRaises(core.ModelOpsError):
            core.to_view(house("IFC4"), "CoordinationView")


if __name__ == "__main__":
    unittest.main()
