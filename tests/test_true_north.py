# SPDX-License-Identifier: AGPL-3.0-or-later
"""TrueNorth beside a map conversion says true north, not the map's (P-1081, 1.82.0). The expected values come from a transverse Mercator
of the test's own: the meridian arc integrated numerically and continued into the complex plane, with the convergence as the way the
projected point goes when it moves north, so nothing of the core's series is used."""
import cmath
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402

A, F = 6378137.0, 1 / 298.257222101
E2 = F * (2 - F)
E = math.sqrt(E2)
# EPSG code: (central meridian, scale, false easting, false northing), from EPSG's register and Lantmateriet's GRS 80 parameters for RT 90.
SYSTEMS = {3006: (15, 0.9996, 500000, 0), 3011: (18, 1, 150000, 0), 3018: (23.25, 1, 150000, 0), 3012: (14.25, 1, 150000, 0), 3067: (27, 0.9996, 500000, 0), 25832: (9, 0.9996, 500000, 0),
           32634: (21, 0.9996, 500000, 0), 3879: (25, 1, 25500000, 0),
           3019: (11.30625, 1.000006, 1500025.141, -667.282), 3020: (13.5562666667, 1.0000058, 1500044.695, -667.13),
           3021: (15.806284529, 1.00000561024, 1500064.274, -667.711), 3022: (18.0563, 1.0000054, 1500083.521, -668.844),
           3023: (20.3063166667, 1.0000052, 1500102.765, -670.706), 3024: (22.5563333333, 1.0000049, 1500121.846, -672.557)}


def arc(phi, n=400):
    """The meridian arc from the equator to a complex latitude (Simpson)."""
    f = lambda p: A * (1 - E2) * (1 - E2 * cmath.sin(p) ** 2) ** -1.5
    h = phi / n
    return h / 3 * (f(0) + f(phi) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, n)))


def project(system, lat, lon):
    """(eastings, northings) of a point in degrees."""
    centre, k, east, north = system
    s = math.sin(math.radians(lat))
    w = math.atanh(s) - E * math.atanh(E * s) + 1j * math.radians(lon - centre)
    phi = complex(math.radians(lat))
    for _ in range(60):  # the complex latitude of the isometric one
        phi = cmath.asin(cmath.tanh(w + E * cmath.atanh(E * cmath.sin(phi))))
    m = arc(phi)
    return east + k * m.imag, north + k * m.real


def convergence(system, lat, lon):
    a, b = project(system, lat - 1e-3, lon), project(system, lat + 1e-3, lon)
    return -math.degrees(math.atan2(b[0] - a[0], b[1] - a[1]))


KIRUNA, HAPARANDA, GOTHENBURG = (67.8558, 20.2253), (65.8355, 24.1368), (57.7089, 11.9746)


class ConvergenceTest(unittest.TestCase):
    def test_the_projection_of_the_test(self):
        """The arc to 45 degrees north on GRS 80 is 4 984 944.378 m, and near the middle the convergence is dlon sin(lat)."""
        self.assertAlmostEqual(arc(math.pi / 4).real, 4984944.378, 2)
        self.assertAlmostEqual(convergence(SYSTEMS[3006], 60, 15.1), 0.1 * math.sin(math.radians(60)), 5)

    def test_systems(self):
        for code, system in SYSTEMS.items():
            for place in (KIRUNA, HAPARANDA, GOTHENBURG):
                with self.subTest("%d %s" % (code, place)):
                    self.assertAlmostEqual(core.meridian_convergence("EPSG:%d" % code, *project(system, *place)), convergence(system, *place), 4)

    def test_signs_and_sizes(self):
        self.assertAlmostEqual(core.meridian_convergence("EPSG:3006", *project(SYSTEMS[3006], *KIRUNA)), 4.84, 1)
        self.assertAlmostEqual(core.meridian_convergence("EPSG:3006", *project(SYSTEMS[3006], *HAPARANDA)), 8.34, 1)
        self.assertLess(core.meridian_convergence("EPSG:3006", *project(SYSTEMS[3006], *GOTHENBURG)), -2.5)
        # Norway's NTM 10 with the origin at 58 N, and Iceland's cone round 65 N 19 W, whose convergence is dlon times about sin 65.
        x, y = project((10.5, 1, 100000, 0), 63.43, 10.0)
        self.assertAlmostEqual(core.meridian_convergence("EPSG:5110", x, y - arc(math.radians(58)).real + 1000000), convergence((10.5, 1, 0, 0), 63.43, 10.0), 4)
        self.assertAlmostEqual(core.meridian_convergence("EPSG:3057", 357000, 408000), -2.94 * math.sin(math.radians(65)), 1)

    def test_names_and_unknown(self):
        at = project(SYSTEMS[3006], *KIRUNA)
        for name in ("EPSG:3006", "SWEREF 99 TM", "SWEREF99 TM", "EPSG:5845", "urn:ogc:def:crs:EPSG::3006"):
            self.assertAlmostEqual(core.meridian_convergence(name, *at), convergence(SYSTEMS[3006], *KIRUNA), 4, name)
        self.assertAlmostEqual(core.meridian_convergence("SWEREF 99 18 00", *project(SYSTEMS[3011], *GOTHENBURG)), convergence(SYSTEMS[3011], *GOTHENBURG), 4)
        for name, x, y in (("EPSG:2154", 700000, 6600000), ("A local grid", 0, 0), (None, 0, 0), ("EPSG:3006", at[0] * 1000, at[1] * 1000), ("EPSG:3006", math.nan, 0), ("EPSG:3006", None, 0),
                           ("EPSG:3006", 1e12, 1e12), ("EPSG:3057", 357000000, 408000000)):
            self.assertIsNone(core.meridian_convergence(name, x, y), (name, x, y))


@unittest.skipIf(importlib.util.find_spec("ifcopenshell") is None, "needs IfcOpenShell")
class ModelTest(unittest.TestCase):
    def site(self, crs, x, y, rotation, lat=60, lon=18):
        return {"tool": "set_site", "latitude": lat, "longitude": lon, "elevation": 10, "crs": crs, "eastings": x, "northings": y, "rotation": rotation, "site_name": None}

    def norths(self, model):
        return [core._geo_north_rotation(c) for c in model.by_type("IfcGeometricRepresentationContext", include_subtypes=False)]

    def test_kiruna_and_haparanda(self):
        from test_georef import placed_model, turn_site
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            for place in (KIRUNA, HAPARANDA):
                for rotation in (0, 30):
                    with self.subTest("%s %s %s" % (schema, place, rotation)):
                        model = placed_model(schema)
                        gamma = convergence(SYSTEMS[3006], *place)
                        core.ChangeSet(model).apply([self.site("EPSG:3006", *project(SYSTEMS[3006], *place), rotation, *place)])
                        for north in self.norths(model):
                            self.assertAlmostEqual(north, rotation - gamma, 4)
                        report = core.georeference_report(model)["true_north"]
                        self.assertTrue(report["agrees"])
                        self.assertAlmostEqual(report["expected"], rotation - gamma, 4)
                        # The turn of the site goes into the conversion, and true north turns with it.
                        turn_site(model, 20, 0, 0)
                        core.ChangeSet(model).apply([{"tool": "normalize_georeference"}])
                        self.assertAlmostEqual(self.norths(model)[0], rotation + 20 - gamma, 4)

    def test_from_true_north(self):
        """A new conversion from the model's TrueNorth counts from the map's north."""
        from test_georef import placed_model
        model = placed_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "set_true_north", "angle": 12}, {"tool": "normalize_georeference", "crs": "EPSG:3006", **dict(zip(("eastings", "northings"), project(SYSTEMS[3006], *KIRUNA)))}])
        self.assertAlmostEqual(core._geo_conversion(model)["rotation"], 12 + convergence(SYSTEMS[3006], *KIRUNA), 4)
        self.assertAlmostEqual(self.norths(model)[0], 12, 9)

    def test_map_north_is_told_of(self):
        """What earlier versions wrote is told of, not called wrong, and set right by normalize_georeference and set_true_north."""
        from test_georef import placed_model
        model = placed_model("IFC4")
        core.ChangeSet(model).apply([self.site("EPSG:3006", *project(SYSTEMS[3006], *KIRUNA), 30)])
        c = core._geo_model_context(model)
        c.TrueNorth = model.createIfcDirection([0.5, math.sqrt(3) / 2])
        self.assertEqual([i["severity"] for i in core.georeference_report(model)["issues"] if i["code"] == "true_north_is_grid"], ["info"])
        with self.assertRaisesRegex(core.DataspatiumError, "true north lies"):
            core.ChangeSet(model).apply([{"tool": "set_true_north", "angle": 30}])
        core.ChangeSet(model).apply([{"tool": "normalize_georeference"}])
        self.assertAlmostEqual(self.norths(model)[0], 30 - convergence(SYSTEMS[3006], *KIRUNA), 4)

    def test_unknown_system(self):
        """Without a known convergence no TrueNorth is made up; one that is there turns with the project."""
        from test_georef import placed_model, turn_site
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = placed_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.site("EPSG:2154", 700000, 6600000, 20)])
                self.assertEqual(self.norths(model), [None])
                self.assertTrue(any("TrueNorth was not reckoned" in n for n in cs.notes))
                core.ChangeSet(model).apply([{"tool": "set_true_north", "angle": 19}])
                self.assertIsNone(core.georeference_report(model)["true_north"]["agrees"])
                core.ChangeSet(model).apply([self.site("EPSG:2154", 700000, 6600000, 25)])
                self.assertAlmostEqual(self.norths(model)[0], 24, 9)
                turn_site(model, 10, 0, 0)
                core.ChangeSet(model).apply([{"tool": "normalize_georeference"}])
                self.assertAlmostEqual(self.norths(model)[0], 34, 9)


if __name__ == "__main__":
    unittest.main()
