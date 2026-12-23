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
