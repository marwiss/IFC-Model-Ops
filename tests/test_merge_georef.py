# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of merge_models' placing by the map (1.55.0, P-470): files with different map conversions (IfcMapConversion, IFC2X3's
ePSet_MapConversion) are laid in the first file so that every corner of every shape keeps its map coordinates, to a millimetre at
real SWEREF 99 TM values; the first file's georeferencing stays the only one and no geometry changes; what cannot be right is
refused with a code, and placement="origin" lays the files origin to origin. The map coordinates are computed by IfcOpenShell's own
geometry kernel and ifcopenshell.util.geolocation, not by the core.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
import contextlib
import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.api.context  # noqa: E402
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element  # noqa: E402
import ifcopenshell.util.geolocation as geolocation  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_georef import placed_model, turn_site  # noqa: E402
from test_merge import SCHEMAS, copy, reopened  # noqa: E402

MM = 0.001
NORTH = 2.63194  # the meridian convergence at SITE in degrees, by the projection of test_true_north


def walls(prefix):
    return [{"tool": "create_storeys_and_grid", "storeys": [{"name": prefix + " 1", "elevation": 0}, {"name": prefix + " 2", "elevation": 3}], "grid": None},
            {"tool": "create_wall", "storey": prefix + " 1", "start": [0, 0], "end": [12, 0], "thickness": 0.3, "height": 3, "name": prefix + "W1"},
            {"tool": "create_wall", "storey": prefix + " 2", "start": [12, 0], "end": [12, 8], "thickness": 0.3, "height": 3, "name": prefix + "W2"}]


def put(model, e, n, height, rotation, crs="EPSG:3006", vertical=None):
    """The model given a map conversion: IfcMapConversion, in IFC2X3 the property sets."""
    if model.schema != "IFC2X3":
        core.ChangeSet(model).map_conversion(crs, e, n, height, rotation, vertical)
    else:
        core.ChangeSet(model).apply([{"tool": "normalize_georeference", "crs": crs, "eastings": e, "northings": n, "height": height, "rotation": rotation}])
    return model


def model_of(schema, prefix, place=None):
    model = placed_model(schema)
    core.ChangeSet(model).apply(walls(prefix))
    return put(model, *place) if place else model


def millimetres(model):
    """The same model with its lengths in millimetres, the map conversion still in metres."""
    scale = model.by_type("IfcMapConversion")[0]
    keep = (scale.Eastings, scale.Northings, scale.OrthogonalHeight)
    out = ifcopenshell.util.unit.convert_file_length_units(model, "MILLIMETRE")
    for c in out.by_type("IfcMapConversion"):  # one a context, since a wall's Axis is in the Plan context (1.82.0)
        c.Eastings, c.Northings, c.OrthogonalHeight = keep
        c.Scale = 0.001
    metre = c.TargetCRS.MapUnit
    if metre is None or getattr(metre, "Prefix", None):
        c.TargetCRS.MapUnit = out.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    return out


def on_map(model, prefix=""):
    """{name: map coordinates (E, N, H) of every corner of the wall's body}, by IfcOpenShell's kernel and geolocation."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    unit = ifcopenshell.util.unit.calculate_unit_scale(model)
    out = {}
    for wall in model.by_type("IfcWall"):
        if wall.Name.startswith(prefix):
            v = ifcopenshell.geom.create_shape(settings, wall).geometry.verts
            out[wall.Name] = sorted(geolocation.auto_xyz2enh(model, *(c / unit for c in v[i:i + 3])) for i in range(0, len(v), 3))
    return out


def farthest(before, after):
    """The most any corner moved on the map, in metres (corners matched by nearness, as a turn changes their order)."""
    worst = 0.0
    for name, corners in before.items():
        for p in corners:
            worst = max(worst, min(math.dist(p, q) for q in after[name]))
    return worst


def geometry(model):
    """The numbers of the shapes: every representation item's text without STEP ids, sorted."""
    return sorted(str(p.Coordinates) for r in model.by_type("IfcShapeRepresentation") for x in model.traverse(r) if x.is_a("IfcCartesianPoint") for p in [x])


SITE = (674032.418, 6580821.973, 12.4, 0.0)
HOUSE = (674187.105, 6580903.664, 14.85, 33.7)


class MapPlacementTest(unittest.TestCase):
    def check(self, base, others, limit=MM, **kw):
        before = {}
        for m in [base] + others:
            before.update(on_map(m))
        texts = [m.to_string() for m in [base] + others]
        merged, report = core.merge_models(base, others, **kw)
        self.assertEqual([m.to_string() for m in [base] + others], texts, "the inputs stay as they were")
        self.assertEqual(report["issues"], [])
        merged = reopened(merged)
        self.assertEqual(rule_errors(merged), [])
        self.assertLess(farthest(before, on_map(merged)), limit)
        return merged, report

    def test_different_conversions(self):
        """A site model and a building 175 m apart, 2.45 m in height and 33.7 degrees: every corner keeps its place on the map."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                site, house = model_of(schema, "S", SITE), model_of(schema, "H", HOUSE)
                merged, report = self.check(site, [house])
                [one] = report["inputs"]
                self.assertEqual(one["placement"]["by"], "map")
                self.assertAlmostEqual(one["placement"]["rotation"], 33.7, places=6)
                for got, want in zip(one["placement"]["offset"], (154.687, 81.691, 2.45)):
                    self.assertAlmostEqual(got, want, places=6)
                self.assertEqual(sorted(geometry(site) + geometry(house)), geometry(merged), "no shape changed")
                conv = core._geo_conversion(merged)
                self.assertEqual([round(conv[k], 6) for k in ("eastings", "northings", "height", "rotation")], list(SITE))
                self.assertEqual(conv["crs"], "EPSG:3006")
                if schema == "IFC2X3":
                    sets = [p.Name for p in merged.by_type("IfcPropertySet") if p.Name.lower().startswith("epset_")]
                    self.assertEqual(sorted(sets), ["ePSet_MapConversion", "ePSet_ProjectedCRS"], "the first file's alone")
                else:
                    self.assertEqual(len(merged.by_type("IfcMapConversion")), 2, "the Model's and the Plan's")
                    self.assertEqual(len(merged.by_type("IfcProjectedCRS")), 1)
                for c in merged.by_type("IfcGeometricRepresentationContext", include_subtypes=False):
                    self.assertAlmostEqual(core._geo_north_rotation(c), -NORTH, places=3, msg="the site turns nothing, so only the convergence is left")

    def test_turned_base_and_turned_site(self):
        """A base that is turned on the map itself, and another model that is turned both in its IfcSite and in its conversion."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                base = model_of(schema, "S", (674032.418, 6580821.973, 12.4, -112.25))
                house = model_of(schema, "H")
                turn_site(house, -60.6, 41.5, -7.25, 0.35)
                if schema == "IFC2X3":
                    donor = model_of(schema, "D", HOUSE)  # a conversion beside a turned site, as exporters write them
                    project = house.by_type("IfcProject")[0]
                    for name in ("ePSet_MapConversion", "ePSet_ProjectedCRS"):
                        values = {k: v for k, v in ifcopenshell.util.element.get_pset(donor.by_type("IfcProject")[0], name).items() if k != "id"}
                        pset = ifcopenshell.api.pset.add_pset(house, product=project, name=name)
                        ifcopenshell.api.pset.edit_pset(house, pset=pset, properties=values)
                else:
                    put(house, *HOUSE)
                merged, report = self.check(base, [house])
                self.assertAlmostEqual(report["inputs"][0]["placement"]["rotation"], 145.95, places=6)
                if schema != "IFC2X3":
                    north = merged.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0].TrueNorth
                    self.assertAlmostEqual(core._geo_north_rotation(merged.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0]), -112.25 - NORTH, places=3)
                    self.assertEqual(len(north.DirectionRatios), 2, "the base's own TrueNorth stays")

    def test_millimetres_and_grid_scale(self):
        """Files in millimetres (Scale 0.001), and metre files with SWEREF 99 TM's grid scale factor in Scale, and in 4.3's factors."""
        base, house = (millimetres(model_of("IFC4", p, w)) for p, w in (("S", SITE), ("H", HOUSE)))
        _, report = self.check(base, [house])
        self.assertAlmostEqual(report["inputs"][0]["placement"]["offset"][0], 154.687, places=6, msg="the report is in metres")
        base, house = model_of("IFC4", "S", SITE), model_of("IFC4", "H", HOUSE)
        for m in (base, house):
            for c in m.by_type("IfcMapConversion"):
                c.Scale = 0.99962
        _, report = self.check(base, [house])
        self.assertAlmostEqual(report["inputs"][0]["placement"]["offset"][0], 154.687 / 0.99962, places=6)
        base, house = model_of("IFC4X3_ADD2", "S", SITE), model_of("IFC4X3_ADD2", "H", HOUSE)
        for m in (base, house):
            for c in m.by_type("IfcMapConversion"):
                values = {k: getattr(c, k) for k in ("SourceCRS", "TargetCRS", "Eastings", "Northings", "OrthogonalHeight", "XAxisAbscissa", "XAxisOrdinate", "Scale")}
                m.remove(c)
                m.create_entity("IfcMapConversionScaled", **values, FactorX=0.99962, FactorY=0.99962, FactorZ=1.0)
        self.check(base, [house])

    def test_map_coordinates_in_the_geometry(self):
        """A site model drawn in map coordinates (its conversion moves nothing), added to a house with an origin of its own."""
        site, house = model_of("IFC4", "S"), model_of("IFC4", "H", HOUSE)
        turn_site(site, 0, *SITE[:3])
        put(site, 0.0, 0.0, 0.0, 0.0)
        self.check(house, [site])
        self.check(site, [house])

    def test_three_models(self):
        """Each other model goes by its own conversion to the first file's."""
        site = model_of("IFC4", "S", SITE)
        _, report = self.check(site, [model_of("IFC4", "H", HOUSE), model_of("IFC4", "G", (673950.5, 6580750.25, 11.1, -8.0)), model_of("IFC4", "K", SITE)])
        self.assertEqual([i["placement"]["why"] for i in report["inputs"]], ["moved", "moved", "same"])

    def test_shared_storeys(self):
        """Two disciplines' files of one house (its site, building and storeys by the same GlobalIds), the engineer's with another
        origin: one building in the base's place, and the engineer's wall, placed relative to the base's storey, where the map has it."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                arch = model_of(schema, "H")
                struct = copy(arch)
                core.ChangeSet(struct).apply([{"tool": "delete_elements", "ids": [w.GlobalId for w in struct.by_type("IfcWall")], "confirm": True}])
                core.ChangeSet(struct).apply([{"tool": "create_wall", "storey": "H 2", "start": [2, 1], "end": [2, 7], "thickness": 0.2, "height": 3, "name": "C1"}])
                put(arch, *HOUSE)
                put(struct, HOUSE[0] - 20.0, HOUSE[1] + 4.0, HOUSE[2] - 1.0, 0.0)
                merged, report = self.check(arch, [struct])
                self.assertEqual([len(merged.by_type(c)) for c in ("IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcWall")], [1, 1, 2, 3])
                wall = next(w for w in merged.by_type("IfcWall") if w.Name == "C1")
                self.assertEqual([x.Name for x in wall.ObjectPlacement.PlacementRelTo.PlacesObject], ["H 2"], "relative to its storey")
                self.assertEqual([p for p in merged.by_type("IfcLocalPlacement") if not p.PlacesObject], [], "no placement left without an object")

    def test_same_place_written_two_ways(self):
        """The same house, its turn in the IfcSite in one file and in the conversion in the other: the shared walls are still one."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema=schema):
                arch = model_of(schema, "H")
                turn_site(arch, 30.0, 41.5, -7.25, 0.35)
                put(arch, *HOUSE)
                other = copy(arch)
                core.ChangeSet(other).apply([{"tool": "normalize_georeference"}])
                _, report = self.check(arch, [other])
                self.assertEqual(report["inputs"][0]["products_added"], 0)
                self.assertEqual([c for c in report["conflicts"] if c["resolution"] != "merged"], [])

    def test_shape_without_a_placement(self):
        site, house = model_of("IFC4", "S", SITE), model_of("IFC4", "H", HOUSE)
        wall = house.by_type("IfcWall")[0]
        wall.ObjectPlacement = None
        merged, _ = self.check(site, [house])
        self.assertIsNotNone(merged.by_guid(wall.GlobalId).ObjectPlacement)

    def test_context_that_comes_along(self):
        """A Plan context only the other model has gets the first file's conversion and TrueNorth, not the other's (GRF001)."""
        base = placed_model("IFC4")  # without walls, and so without a Plan context
        core.ChangeSet(base).apply(walls("S")[:1])
        put(base, 674032.418, 6580821.973, 12.4, 5.0)
        house = model_of("IFC4", "H")
        plan = next(c for c in house.by_type("IfcGeometricRepresentationContext", include_subtypes=False) if c.ContextType == "Plan")
        line = house.createIfcPolyline([house.createIfcCartesianPoint([0.0, 0.0]), house.createIfcCartesianPoint([12.0, 0.0])])
        shape = house.by_type("IfcWall")[0].Representation
        shape.Representations = shape.Representations + (house.createIfcShapeRepresentation(plan, "FootPrint", "Curve2D", [line]),)
        put(house, *HOUSE)
        merged, report = self.check(base, [house])
        self.assertEqual(report["inputs"][0]["contexts_added"], 1)
        self.assertEqual({c.Eastings for c in merged.by_type("IfcMapConversion")}, {674032.418})
        self.assertEqual(len(merged.by_type("IfcMapConversion")), 2)
        self.assertEqual({round(core._geo_north_rotation(c), 3) for c in merged.by_type("IfcGeometricRepresentationContext", include_subtypes=False)}, {round(5.0 - NORTH, 3)})

    def refused(self, code, base, others):
        with self.assertRaises(core.ModelOpsError) as caught:
            core.merge_models(base, others)
        self.assertEqual(getattr(caught.exception, "code", None), code, str(caught.exception))
        self.assertIn('placement="origin"', str(caught.exception))
        _, report = core.merge_models(base, others, placement="origin")
        self.assertEqual((report["placement"], report["inputs"][0]["placement"]["why"]), ("origin", "chosen"))

    def test_refusals_and_origin(self):
        site, house = model_of("IFC4", "S", SITE), model_of("IFC4", "H", HOUSE)
        self.refused("georef_missing", site, [model_of("IFC4", "H")])
        self.refused("georef_missing", model_of("IFC4", "S"), [house])
        self.refused("georef_missing", model_of("IFC2X3", "S", SITE), [model_of("IFC2X3", "H")])
        self.refused("georef_crs", site, [model_of("IFC4", "H", HOUSE + ("EPSG:3011",))])
        self.refused("georef_vertical", site, [model_of("IFC4", "H", HOUSE + ("EPSG:3006", "RH 70"))])
        scaled = copy(house)
        scaled.by_type("IfcMapConversion")[0].Scale = 0.99962
        self.refused("georef_scale", site, [scaled])
        both = copy(site)
        both.by_type("IfcMapConversion")[0].Scale = 1000.0
        scaled.by_type("IfcMapConversion")[0].Scale = 1000.0
        self.refused("georef_scale", both, [scaled])
        moved = copy(house)
        next(iter(moved.by_type("IfcGeometricRepresentationContext"))).WorldCoordinateSystem = moved.createIfcAxis2Placement3D(moved.createIfcCartesianPoint([5.0, 0.0, 0.0]), None, None)
        self.refused("georef_wcs", site, [moved])
        rigid = model_of("IFC4X3_ADD2", "H", HOUSE)
        c = rigid.by_type("IfcMapConversion")[0]
        rigid.create_entity("IfcRigidOperation", SourceCRS=c.SourceCRS, TargetCRS=c.TargetCRS, FirstCoordinate=rigid.createIfcLengthMeasure(1.0), SecondCoordinate=rigid.createIfcLengthMeasure(1.0))
        rigid.remove(c)
        self.refused("georef_operation", model_of("IFC4X3_ADD2", "S", SITE), [rigid])
        with self.assertRaises(core.ModelOpsError):
            core.merge_models(site, [house], placement="somewhere")

    def test_origin_keeps_the_first_georeferencing(self):
        """Origin to origin on request: nothing is moved, and the first file's conversion is the only one, in IFC2X3 too."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                site, house = model_of(schema, "S", SITE), model_of(schema, "H", HOUSE)
                merged, _ = core.merge_models(site, [house], placement="origin")
                wall = next(w for w in house.by_type("IfcWall"))
                self.assertEqual(core._cs_placement(merged.by_guid(wall.GlobalId).ObjectPlacement), core._cs_placement(wall.ObjectPlacement))
                self.assertAlmostEqual(core._geo_conversion(merged)["eastings"], SITE[0], places=6)
                self.assertEqual(len([p for p in merged.by_type("IfcPropertySet") if p.Name == "ePSet_MapConversion"]), 1 if schema == "IFC2X3" else 0)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [os.path.join(folder, n) for n in ("site.ifc", "house.ifc", "out.ifc")]
            model_of("IFC4", "S", SITE).write(paths[0])
            model_of("IFC4", "H").write(paths[1])
            for extra, code in (([], 1), (["--placement", "origin"], 0)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(cli.main(["merge", paths[0], paths[1], "-o", paths[2]] + extra), code)
                report = json.loads(out.getvalue())
                if code:
                    self.assertEqual(report["errors"][0]["code"], "georef_missing")
                    self.assertIn("--placement origin", report["errors"][0]["hint"])
                else:
                    self.assertEqual(report["placement"], "origin")

    def test_the_same_system_by_two_names(self):
        """EPSG:5845 is EPSG:3006 with RH 2000; a system that is not named is trusted to be the same, and said."""
        site = model_of("IFC4", "S", SITE)
        self.check(site, [model_of("IFC4", "H", HOUSE + ("EPSG:5845",))])
        unnamed = model_of("IFC2X3", "H", HOUSE)
        next(p for p in unnamed.by_type("IfcPropertySet") if p.Name == "ePSet_ProjectedCRS").Name = "Other"
        _, report = self.check(model_of("IFC2X3", "S", SITE), [unnamed])
        self.assertTrue(report["inputs"][0]["placement"]["crs_unknown"])

    WKT = ('PROJCS["SWEREF99 TM",GEOGCS["SWEREF99",DATUM["SWEREF99",SPHEROID["GRS 1980",6378137,298.257222101]],AUTHORITY["EPSG","4619"]],'
           'PROJECTION["Transverse_Mercator"],AUTHORITY["EPSG","3006"]]')
    URL = "http://www.opengis.net/def/crs/EPSG/0/"

    def test_what_a_name_stands_for(self):
        """A CRS and a height system are known by what the name stands for, whole, as Dataspatium's data/geo reads them (tests/crs.test.js)."""
        for name in ("EPSG:3006", "EPSG 3006", "epsg3006", "3006", "urn:ogc:def:crs:EPSG::3006", "urn:ogc:def:crs:EPSG:9.8.2:3006", self.URL + "3006", "SWEREF 99 TM", "SWEREF99_TM",
                     "SWEREF99 TM (EPSG:3006)", self.WKT, 'PROJCRS["Own name",BASEGEOGCRS["SWEREF99",ID["EPSG",4619]],ID["EPSG",3006]]'):
            self.assertEqual(core._crs_identity(name), (3006, None), name)
        for name, want in {"EPSG 3879": (3879, None), "ETRS89 / GK25FIN": (3879, None), "SWEREF 99 18 00": (3011, None), "ETRS89 / UTM 33N": (25833, None), "RT90 2.5 gon V": (3021, None),
                           "EUREF89 UTM sone 32": (25832, None), "EPSG:5845": (3006, 5613), "EPSG:5857": (3018, 5613), "EPSG:5973": (25833, 5941), "EPSG:7416": (25832, 5799),
                           "SWEREF 99 TM + RH 2000": (3006, 5613), "EPSG:3006 + RH2000": (3006, 5613), "EPSG:3006+EPSG:5613": (3006, 5613), "ETRS89 / UTM 33N + NN2000 height": (25833, 5941),
                           "https://www.opengis.net/def/crs-compound?1=http%3A%2F%2Fwww.opengis.net%2Fdef%2Fcrs%2FEPSG%2F0%2F3006&2=http%3A%2F%2Fwww.opengis.net%2Fdef%2Fcrs%2FEPSG%2F0%2F5613": (3006, 5613),
                           'COMPD_CS["SWEREF99 TM + RH2000 height",%s,VERT_CS["RH2000 height",AUTHORITY["EPSG","5613"]]]' % self.WKT: (3006, 5613),
                           "SWEREF 99": (None, None), "UTM 33N": (None, None), "SWEREF 99 18 00 (EPSG:3006)": (None, None), "EPSG:3006 / EPSG:3011": (None, None), "Local": (None, None),
                           "EPSG:5613": (None, None), "": (None, None), None: (None, None), "Undefined Cartesian SRS": (None, None)}.items():
            self.assertEqual(core._crs_identity(name), want, name)
        for name, want in {"RH 2000": 5613, "RH2000 height": 5613, "5613": 5613, "urn:ogc:def:crs:EPSG::5613": 5613, "Rikets h\u00f6jdsystem 2000": 5613, "EPSG:5845": 5613,
                           'VERT_CS["RH2000 height",AUTHORITY["EPSG","5613"]]': 5613, "RH 70": 5718, "NN2000": 5941, "N2000": 3900, "DVR90": 5799, "ISH2004": 8089, "": None, "MSL": None,
                           "RH 70 (EPSG:5613)": None, "EPSG:3006": None}.items():
            self.assertEqual(core._crs_height_code(name), want, name)

    def test_merged_by_what_the_names_stand_for(self):
        def named(prefix, place, crs, vertical):
            model = model_of("IFC4", prefix, place)
            target = model.by_type("IfcProjectedCRS")[0]
            target.Name, target.VerticalDatum = crs, vertical
            return model
        site = named("S", SITE, "SWEREF 99 TM", "Rikets h\u00f6jdsystem 2000")
        for crs, vertical in (("urn:ogc:def:crs:EPSG::3006", "EPSG:5613"), (self.URL + "3006", "RH2000 height"), (self.WKT, None), ("EPSG:5845", None)):
            _, report = self.check(site, [named("H", HOUSE, crs, vertical)])
            self.assertFalse(report["inputs"][0]["placement"]["crs_unknown"])
        self.check(named("S", SITE, "Local grid", "Own zero"), [named("H", HOUSE, "local-grid", "own zero")])
        self.refused("georef_vertical", named("S", SITE, "EPSG:25835", "N2000"), [named("H", HOUSE, "EPSG:25835", "NN2000")])
        self.refused("georef_vertical", named("S", SITE, "EPSG:25833", "N2000"), [named("H", HOUSE, "EPSG:5973", None)])
        self.refused("georef_crs", site, [named("H", HOUSE, "SWEREF 99", None)])


if __name__ == "__main__":
    unittest.main()
