# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of georeferencing (1.54.0, catalogue 1.46.0, B-201): normalize_georeference moves the site's placement into the map
conversion without moving anything on the map, in IFC4, IFC 4.3 and IFC2X3 (ePSet_MapConversion); set_site keeps TrueNorth with
the conversion; georeference_report reads the georeferencing and flags what apps get wrong.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
import importlib.util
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
from test_core import base_model, rule_errors  # noqa: E402

WALLS = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
         {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [12, 0], "thickness": 0.3, "height": 3, "name": "W1"},
         {"tool": "create_wall", "storey": "Plan 1", "start": [12, 0], "end": [12, 8], "thickness": 0.3, "height": 3, "name": "W2"}]


def placed_model(schema):
    """base_model with the site placed at the origin and the building relative to it, as exporters write them."""
    model = base_model(schema)
    site, building = model.by_type("IfcSite")[0], model.by_type("IfcBuilding")[0]
    origin = model.createIfcCartesianPoint([0.0, 0.0, 0.0])
    site.ObjectPlacement = model.createIfcLocalPlacement(None, model.createIfcAxis2Placement3D(origin, None, None))
    building.ObjectPlacement = model.createIfcLocalPlacement(site.ObjectPlacement, model.createIfcAxis2Placement3D(origin, None, None))
    return model


def turn_site(model, degrees, x, y, z=0.0, tilt=False):
    """Give the site's placement a turn about z and an offset (file units), as Archicad and MagiCAD export it."""
    a = math.radians(degrees)
    site = model.by_type("IfcSite")[0]
    axis = model.createIfcDirection([0.0, math.sin(0.2), math.cos(0.2)] if tilt else [0.0, 0.0, 1.0])
    site.ObjectPlacement.RelativePlacement = model.createIfcAxis2Placement3D(
        model.createIfcCartesianPoint([float(x), float(y), float(z)]), axis, model.createIfcDirection([math.cos(a), math.sin(a), 0.0]))


def on_map(model, e):
    """The map coordinates (eastings, northings, height) of an element's placement origin and of a point 1 m along its x axis,
    computed with the model's map conversion (IfcMapConversion or ePSet_MapConversion)."""
    conv = core._geo_conversion(model)
    m = core._cs_placement(e.ObjectPlacement)
    s, a = conv["scale"], math.radians(conv["rotation"])
    out = []
    for p in (m[3], [m[3][i] + m[0][i] for i in range(3)]):
        out.append((conv["eastings"] + s * (math.cos(a) * p[0] - math.sin(a) * p[1]),
                    conv["northings"] + s * (math.sin(a) * p[0] + math.cos(a) * p[1]), conv["height"] + s * p[2]))
    return out


class NormalizeTest(unittest.TestCase):
    def model(self, schema, turn=30.0, offset=(40.0, -25.0, 2.0), site=True):
        model = placed_model(schema)
        cs = core.ChangeSet(model)
        cs.apply(list(WALLS))
        if site:
            cs = core.ChangeSet(model)
            cs.apply([{"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10, "crs": "EPSG:3006", "eastings": 674000,
                       "northings": 6580000, "rotation": 5.0, "site_name": None}])
        turn_site(model, turn, *offset)
        return model

    def check_kept(self, model, before):
        for e in model.by_type("IfcWall"):
            for p, q in zip(before[e.GlobalId], on_map(model, e)):
                for a, b in zip(p, q):
                    self.assertAlmostEqual(a, b, delta=1e-6)

    def check_identity(self, model):
        site = model.by_type("IfcSite")[0]
        m = core._cs_placement(site.ObjectPlacement)
        self.assertEqual([[round(c, 12) for c in v] for v in m], [[1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 0, 0]])

    def test_ifc4_and_ifc43(self):
        """The site turned 30 degrees and moved goes into the conversion: each wall stays on the map, the site's placement is the
        identity, the building square in the project, every context's conversion and TrueNorth agree, the report is clean of it."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                model = self.model(schema)
                before = {e.GlobalId: on_map(model, e) for e in model.by_type("IfcWall")}
                report = core.georeference_report(model)
                codes = {i["code"] for i in report["issues"]}
                self.assertIn("site_rotated", codes)
                self.assertIn("site_offset", codes)
                self.assertAlmostEqual(report["site"]["rotation"], 30.0, places=9)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "normalize_georeference", "crs": None, "eastings": None, "northings": None, "height": None}])
                self.assertTrue(any("turned the model 30.0000 degrees" in n for n in cs.notes), cs.notes)
                findings, errors = cs.findings()
                self.assertEqual(errors, 0, findings[:5])
                self.assertIsNotNone(model.by_type("IfcBuildingStorey")[0].ObjectPlacement.PlacementRelTo, "relative to the building")
                self.check_kept(model, before)
                self.check_identity(model)
                conv = core._geo_conversion(model)
                self.assertAlmostEqual(conv["rotation"], 35.0, places=9)
                for c in model.by_type("IfcGeometricRepresentationContext"):
                    if not c.is_a("IfcGeometricRepresentationSubContext"):
                        self.assertAlmostEqual(core._geo_north_rotation(c), 35.0 - 2.6313, places=3)  # less the convergence there (test_true_north)
                        self.assertEqual(len(c.TrueNorth.DirectionRatios), 2)
                report = core.georeference_report(model)
                self.assertEqual([i["code"] for i in report["issues"] if i["severity"] != "info"], [], report["issues"])
                self.assertTrue(report["true_north"]["agrees"])
                self.assertEqual(report["level"], 50)
                again = ifcopenshell.file.from_string(model.to_string())
                self.assertAlmostEqual(core._geo_conversion(again)["eastings"], conv["eastings"], places=6)

    def test_absolute_placement_kept(self):
        """A placement relative to nothing other than the site's is turned back with the site, so it keeps its place too."""
        model = self.model("IFC4")
        wall = model.by_type("IfcWall")[0]
        world = core._cs_placement(wall.ObjectPlacement)
        cs = core.ChangeSet(model)
        wall.ObjectPlacement = cs.m.createIfcLocalPlacement(None, cs.axis_of(world))
        before = on_map(model, wall)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "normalize_georeference", "crs": None, "eastings": None, "northings": None, "height": None}])
        self.assertNotIn(wall.id(), cs.changed, "not changed: it stays, so nothing is made anew for it")
        self.assertIn(wall.id(), cs.step_log[0]["changed"], "but its placement is in the step's record")
        for p, q in zip(before, on_map(model, wall)):
            for a, b in zip(p, q):
                self.assertAlmostEqual(a, b, delta=1e-6)

    def test_second_site_kept(self):
        """With two top sites the first one's placement goes into the conversion and the second keeps its place on the map."""
        model = self.model("IFC4X3_ADD2")
        core.ChangeSet(model).apply([{"tool": "create_site", "name": "North plot", "long_name": None, "at": [0, 80], "elevation": 1.5}])
        second = [s for s in model.by_type("IfcSite") if s.Name == "North plot"][0]
        before = on_map(model, second)
        core.ChangeSet(model).apply([{"tool": "normalize_georeference"}])
        self.check_identity(model)
        for p, q in zip(before, on_map(model, second)):
            for a, b in zip(p, q):
                self.assertAlmostEqual(a, b, delta=1e-6)

    def test_without_conversion(self):
        """Without a conversion crs, eastings and northings make one (the project's origin on the map); without them it is refused."""
        model = self.model("IFC4X3_ADD2", site=False)
        with self.assertRaisesRegex(core.DataspatiumError, "no map conversion"):
            core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": None, "eastings": None, "northings": None, "height": None}])
        walls = model.by_type("IfcWall")
        ref = {e.GlobalId: core._cs_placement(e.ObjectPlacement)[3] for e in walls}
        core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": "EPSG:3006", "eastings": 674000, "northings": 6580000, "height": 12}])
        self.check_identity(model)
        conv = core._geo_conversion(model)
        self.assertEqual(conv["crs"], "EPSG:3006")
        for e in walls:  # the old project coordinates were the map's offset by the origin
            (east, north, height), _ = on_map(model, e)
            self.assertAlmostEqual(east, 674000 + ref[e.GlobalId][0], delta=1e-6)
            self.assertAlmostEqual(north, 6580000 + ref[e.GlobalId][1], delta=1e-6)
            self.assertAlmostEqual(height, 12 + ref[e.GlobalId][2], delta=1e-6)

    def test_ifc2x3_psets(self):
        """IFC2X3 has no IfcMapConversion: the conversion is ePSet_MapConversion on the IfcProject, with ePSet_ProjectedCRS."""
        model = self.model("IFC2X3", site=False)
        before = {e.GlobalId: core._cs_placement(e.ObjectPlacement)[3] for e in model.by_type("IfcWall")}
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "normalize_georeference", "crs": "EPSG:3006", "eastings": 674000, "northings": 6580000, "height": None}])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        import ifcopenshell.util.element
        project = model.by_type("IfcProject")[0]
        conv = ifcopenshell.util.element.get_pset(project, "ePSet_MapConversion")
        self.assertAlmostEqual(math.degrees(math.atan2(conv["XAxisOrdinate"], conv["XAxisAbscissa"])), 30.0, places=9)
        self.assertEqual(ifcopenshell.util.element.get_pset(project, "ePSet_ProjectedCRS")["Name"], "EPSG:3006")
        self.check_identity(model)
        for e in model.by_type("IfcWall"):
            (east, north, _), _ = on_map(model, e)
            self.assertAlmostEqual(east, 674000 + before[e.GlobalId][0], delta=1e-6)
            self.assertAlmostEqual(north, 6580000 + before[e.GlobalId][1], delta=1e-6)
        self.assertEqual(core.georeference_report(model)["conversion"]["source"], "ePSet_MapConversion")
        # a second step, with the set there now, keeps the map too
        turn_site(model, -60.6, 5.0, 7.0)
        before = {e.GlobalId: on_map(model, e) for e in model.by_type("IfcWall")}
        core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": None, "eastings": None, "northings": None, "height": None}])
        self.check_kept(model, before)
        self.assertAlmostEqual(core._geo_conversion(model)["rotation"], 30.0 - 60.6, places=9)

    def test_refusals(self):
        model = self.model("IFC4")
        turn_site(model, 10, 0, 0, tilt=True)
        with self.assertRaisesRegex(core.DataspatiumError, "tilted"):
            core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": None, "eastings": None, "northings": None, "height": None}])
        model = self.model("IFC4")
        with self.assertRaisesRegex(core.DataspatiumError, "has a map conversion already"):
            core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": "EPSG:3006", "eastings": 1, "northings": 2, "height": None}])


class MigratedTest(unittest.TestCase):
    """IFC2X3's map conversion in property sets becomes IFC4's own classes when the file gets a later schema (1.77.0)."""
    def model(self, **sets):
        model = placed_model("IFC2X3")
        core.ChangeSet(model).apply([dict(SetSiteSetsTest.STEP)] + WALLS)
        import ifcopenshell.api.pset as api
        import ifcopenshell.util.element as el
        for name, values in sets.items():
            api.edit_pset(model, pset=model.by_id(el.get_pset(model.by_type("IfcProject")[0], name)["id"]), properties=values)
        return model

    def test_conversion_becomes_its_own_classes(self):
        import ifcopenshell.util.element as el
        old = self.model(ePSet_ProjectedCRS={"Remark": "Measured"})
        places = {e.GlobalId: on_map(old, e) for e in old.by_type("IfcWall")}
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                new, report = core.migrate_schema(old, schema)
                (crs,), conversions = new.by_type("IfcProjectedCRS"), new.by_type("IfcMapConversion")
                self.assertEqual((crs.Name, crs.VerticalDatum, crs.MapZone, crs.MapUnit.Name), ("EPSG:3006", "RH 2000", "TM", "METRE"))
                self.assertEqual({c.SourceCRS.id() for c in conversions}, {c.id() for c in core._geo_parent_contexts(new)})
                self.assertEqual({(c.Eastings, c.Northings, c.OrthogonalHeight, c.Scale, c.TargetCRS.id()) for c in conversions}, {(674000, 6580000, 10, 1, crs.id())})
                self.assertEqual(el.get_psets(new.by_type("IfcProject")[0], psets_only=True).keys(), {"ePSet_ProjectedCRS"}, "the set with a property of another kind stays with that one")
                self.assertEqual([p.Name for p in new.by_type("IfcPropertySet")[0].HasProperties], ["Remark"])
                self.assertEqual({e.GlobalId: on_map(new, e) for e in new.by_type("IfcWall")}, places)
                self.assertEqual((report["mapped"]["ePSet_ProjectedCRS > IfcProjectedCRS"], report["lost"], len(report["guids"]["missing"])), (1, {}, 2), "the empty set and its relationship")
                said = core.georeference_report(new)
                self.assertEqual((said["level"], [i for i in said["issues"] if i["severity"] != "info"]), (50, []))
                self.assertEqual(rule_errors(new), [])

    def test_units_and_what_cannot_be_moved(self):
        for unit, metres in (("MILLIMETRE", 0.001), ("US survey foot", 1200 / 3937), ("Foot", 0.3048), (None, None)):
            new, _report = core.migrate_schema(self.model(ePSet_ProjectedCRS={"MapUnit": unit}), "IFC4")
            made = core._geo_unit_metres(new.by_type("IfcProjectedCRS")[0].MapUnit)
            self.assertTrue(made == metres or abs(made - metres) < 1e-7, (unit, made))
            self.assertEqual(rule_errors(new), [])
        for left in ({"Name": None}, {"MapUnit": "rod"}):
            new, report = core.migrate_schema(self.model(ePSet_ProjectedCRS=left), "IFC4")
            self.assertEqual((len(new.by_type("IfcMapConversion")), report["guids"]["missing"], len(core._geo_psets(new))), (0, [], 2), "as it was")


class SetSiteSetsTest(unittest.TestCase):
    """set_site in IFC2X3 (1.56.0): ePSet_MapConversion and ePSet_ProjectedCRS, as bSI's guide has them."""
    STEP = {"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10, "crs": "EPSG:3006", "eastings": 674000,
            "northings": 6580000, "rotation": 20.0, "site_name": None}

    def apply(self, model, **fields):
        cs = core.ChangeSet(model)
        cs.apply([dict(self.STEP, **fields)])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        return cs

    def test_written_and_read_back(self):
        import ifcopenshell.util.element as el
        import ifcopenshell.util.geolocation as geolocation
        model = placed_model("IFC2X3")
        cs = self.apply(model)
        self.assertEqual([n for n in cs.notes if "skipped" in n], [])
        project = model.by_type("IfcProject")[0]
        crs, conv = el.get_pset(project, "ePSet_ProjectedCRS"), el.get_pset(project, "ePSet_MapConversion")
        self.assertEqual({k: v for k, v in crs.items() if k != "id"},
                         {"Name": "EPSG:3006", "Description": "SWEREF 99 TM + RH 2000", "GeodeticDatum": "SWEREF99", "VerticalDatum": "RH 2000",
                          "MapProjection": "Transverse Mercator", "MapZone": "TM", "MapUnit": "METRE"})
        self.assertEqual({p.Name: p.NominalValue.is_a() for p in model.by_id(conv["id"]).HasProperties},
                         {"Eastings": "IfcLengthMeasure", "Northings": "IfcLengthMeasure", "OrthogonalHeight": "IfcLengthMeasure",
                          "XAxisAbscissa": "IfcReal", "XAxisOrdinate": "IfcReal", "Scale": "IfcReal"})
        report = core.georeference_report(ifcopenshell.file.from_string(model.to_string()))
        got = report["conversion"]
        self.assertEqual((got["source"], got["on"], got["eastings"], got["northings"], got["height"], got["scale"], got["expected_scale"]),
                         ("ePSet_MapConversion", "IfcProject", 674000, 6580000, 10, 1, 1))
        self.assertAlmostEqual(got["rotation"], 20.0, places=9)
        self.assertEqual((report["level"], report["crs"]["name"], report["true_north"]["agrees"]), (50, "EPSG:3006", True))
        self.assertEqual([i for i in report["issues"] if i["severity"] != "info"], [])
        east, north, height = geolocation.auto_xyz2enh(model, 10, 0, 0)  # IfcOpenShell reads the same
        self.assertAlmostEqual(east, 674000 + 10 * math.cos(math.radians(20)), places=6)
        self.assertAlmostEqual(north, 6580000 + 10 * math.sin(math.radians(20)), places=6)
        self.assertEqual(core.facts(model)["georeferencing"], [{"crs": "EPSG:3006", "vertical_datum": "RH 2000", "eastings": 674000, "northings": 6580000,
                                                                "height": 10, "rotation": 20.0, "scale": 1}])

    def test_a_second_call_replaces_the_first(self):
        """No set twice, and a fact the new CRS does not have (a compound code names its heights itself) is taken away."""
        import ifcopenshell.util.element as el
        model = placed_model("IFC2X3")
        self.apply(model)
        self.apply(model, crs="EPSG:5850", eastings=153900, rotation=0)
        sets = [p.Name for p in model.by_type("IfcPropertySet")]
        self.assertEqual(sorted(sets), ["ePSet_MapConversion", "ePSet_ProjectedCRS"])
        crs = el.get_pset(model.by_type("IfcProject")[0], "ePSet_ProjectedCRS")
        self.assertEqual((crs["Name"], crs["MapZone"], "VerticalDatum" in crs), ("EPSG:5850", "18 00", False))
        self.assertEqual(core.georeference_report(model)["conversion"]["eastings"], 153900)
        self.assertEqual(model.by_type("IfcPropertySingleValue").__len__(), len({p.id() for s in model.by_type("IfcPropertySet") for p in s.HasProperties}))

    def test_where_the_model_has_them(self):
        """Sets an exporter wrote on the IfcSite are updated there, not doubled on the project."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        model = placed_model("IFC2X3")
        site = model.by_type("IfcSite")[0]
        pset = ifcopenshell.api.pset.add_pset(model, product=site, name="ePset_MapConversion")
        ifcopenshell.api.pset.edit_pset(model, pset=pset, properties={"Eastings": 1.0, "Northings": 2.0})
        self.apply(model)
        self.assertEqual(el.get_pset(site, "ePset_MapConversion")["Eastings"], 674000)
        self.assertEqual(sorted(el.get_psets(model.by_type("IfcProject")[0])), ["ePSet_ProjectedCRS"])

    def test_millimetres(self):
        """A file in millimetres: Scale 0.001 fits MapUnit METRE, so the report has nothing against it; normalize_georeference too."""
        import ifcopenshell.util.unit
        for tool in ("set_site", "normalize_georeference"):
            with self.subTest(tool=tool):
                model = ifcopenshell.util.unit.convert_file_length_units(placed_model("IFC2X3"), "MILLIMETRE")
                if tool == "set_site":
                    self.apply(model)
                else:
                    core.ChangeSet(model).apply([{"tool": tool, "crs": "EPSG:3006", "eastings": 674000, "northings": 6580000}])
                report = core.georeference_report(model)
                self.assertAlmostEqual(report["conversion"]["scale"], 0.001)
                self.assertEqual([i["code"] for i in report["issues"] if i["severity"] != "info"], [])


class SetSiteNorthTest(unittest.TestCase):
    def test_true_north_follows_the_rotation(self):
        """set_site's rotation is written to TrueNorth too, less the meridian convergence (2.6307 degrees there), so the two never disagree."""
        model = placed_model("IFC4")
        step = {"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10, "crs": "EPSG:3006", "eastings": 674000,
                "northings": 6580000, "rotation": 0.0, "site_name": None}
        core.ChangeSet(model).apply([step])
        self.assertAlmostEqual(core._geo_north_rotation(core._geo_model_context(model)), -2.6307, places=3)
        core.ChangeSet(model).apply([dict(step, rotation=-12.5)])
        self.assertAlmostEqual(core._geo_north_rotation(core._geo_model_context(model)), -12.5 - 2.6307, places=3)
        self.assertTrue(core.georeference_report(model)["true_north"]["agrees"])


class ReportTest(unittest.TestCase):
    def test_double_rotation_and_site_rotation(self):
        """A TrueNorth that turns the model on top of the conversion's turn is flagged, and so is a turned site with a conversion."""
        model = placed_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10, "crs": "EPSG:3006",
                                      "eastings": 674000, "northings": 6580000, "rotation": 20.0, "site_name": None}])
        context = core._geo_model_context(model)
        context.TrueNorth = model.createIfcDirection([math.sin(math.radians(-40)), math.cos(math.radians(-40))])
        turn_site(model, -60.6, 10, 10)
        report = core.georeference_report(model)
        codes = {i["code"]: i["severity"] for i in report["issues"]}
        self.assertEqual(codes.get("double_rotation"), "error")
        self.assertEqual(codes.get("site_rotated"), "warning")
        self.assertAlmostEqual(report["true_north"]["difference"], -40 - (20 - 2.6307), places=3)
        self.assertFalse(report["true_north"]["agrees"])
        self.assertEqual(report["levels"], [20, 30, 40, 50])

    def test_scale_and_far(self):
        """A millimetre file with Scale 1 (map coordinates a thousand times too large) and a building 5 km from the origin."""
        model = placed_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10, "crs": "EPSG:3006",
                                      "eastings": 674000, "northings": 6580000, "rotation": 0.0, "site_name": None}])
        model.by_type("IfcMapConversion")[0].Scale = 1000.0
        building = model.by_type("IfcBuilding")[0]
        building.ObjectPlacement.RelativePlacement = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint([5000.0, 0.0, 0.0]), None, None)
        codes = {i["code"] for i in core.georeference_report(model)["issues"]}
        self.assertIn("scale_unit", codes)
        self.assertIn("far_from_origin", codes)

    def test_true_north_repeats_site(self):
        """MagiCAD's export: no conversion, the site turned -60.6 degrees and TrueNorth turned as much. The report warns; with
        rotation 0 the conversion takes the site's turn alone, as the architect's model of the same building has it."""
        model = placed_model("IFC4")
        core.ChangeSet(model).apply(list(WALLS))
        turn_site(model, -60.6, 0, 0)
        a = math.radians(-60.6)
        core._geo_model_context(model).TrueNorth = model.createIfcDirection([math.sin(a), math.cos(a)])
        report = core.georeference_report(model)
        self.assertIn("true_north_repeats_site", {i["code"] for i in report["issues"]})
        core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": "EPSG:3879", "eastings": 25493950, "northings": 6677600,
                                      "height": None, "rotation": 0}])
        self.assertAlmostEqual(core._geo_conversion(model)["rotation"], -60.6, places=9)
        self.assertAlmostEqual(core._geo_north_rotation(core._geo_model_context(model)), -60.6, places=9)
        self.assertEqual([i["code"] for i in core.georeference_report(model)["issues"] if i["severity"] != "info"], [])

    def test_without_georeference(self):
        report = core.georeference_report(placed_model("IFC2X3"))
        self.assertIsNone(report["conversion"])
        self.assertIn("no_map_conversion", {i["code"] for i in report["issues"]})


if __name__ == "__main__":
    unittest.main()
