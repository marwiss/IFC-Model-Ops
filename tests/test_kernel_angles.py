# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shapes with an angle in a file with a project library, of which IfcOpenShell reads no units (1.149.0, P-2886):
the core measures them as in the same file without the library."""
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
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.representation as rep  # noqa: E402
from test_core import base_model  # noqa: E402

DEGREES = {"tool": "set_units", "length": "mm", "area": "m2", "volume": "m3", "angle": "deg", "convert": True}


def shapes(schema, library=None, angle="deg"):
    """{what: an element} with a bent, an arched and a tapering body, in millimetres and the unit of angle, and a project library without units
    (False) or with the project's (True)."""
    m = base_model(schema)
    core.ChangeSet(m).apply([dict(DEGREES, angle=angle)])
    right = 90.0 if angle == "deg" else math.pi / 2
    c, body = m.create_entity, rep.get_context(m, "Model", "Body", "MODEL_VIEW")
    axes = c("IfcAxis2Placement3D", c("IfcCartesianPoint", (0.0, 0.0, 0.0)))
    flat = c("IfcAxis2Placement2D", c("IfcCartesianPoint", (0.0, 0.0)))
    up = c("IfcDirection", (0.0, 0.0, 1.0))
    arc = c("IfcTrimmedCurve", c("IfcCircle", flat, 1000.0), [c("IfcParameterValue", 0.0)], [c("IfcParameterValue", right)], True, "PARAMETER")
    chord = c("IfcPolyline", [c("IfcCartesianPoint", p) for p in ((0.0, 1000.0), (0.0, 0.0), (1000.0, 0.0))])
    pie = c("IfcCompositeCurve", [c("IfcCompositeCurveSegment", "CONTINUOUS", True, x) for x in (arc, chord)], False)
    items = {"bend": c("IfcRevolvedAreaSolid", c("IfcRectangleProfileDef", "AREA", None, flat, 200.0, 200.0), axes,
                       c("IfcAxis1Placement", c("IfcCartesianPoint", (600.0, 0.0, 0.0)), c("IfcDirection", (0.0, 1.0, 0.0))), right),
             "arc": c("IfcExtrudedAreaSolid", c("IfcArbitraryClosedProfileDef", "AREA", None, pie), axes, up, 1000.0),
             "flange": c("IfcExtrudedAreaSolid", c("IfcUShapeProfileDef", "AREA", None, flat, 200.0, 100.0, 10.0, 12.0, None, None, right / 18), axes, up, 1000.0)}
    out = {}
    for name, item in items.items():
        out[name] = c("IfcBuildingElementProxy", ifcopenshell.guid.new(), Name=name, ObjectPlacement=c("IfcLocalPlacement", None, axes),
                      Representation=c("IfcProductDefinitionShape", None, None, [c("IfcShapeRepresentation", body, "Body", "SweptSolid", [item])]))
    if library is not None:
        c("IfcProjectLibrary", ifcopenshell.guid.new(), Name="L", UnitsInContext=m.by_type("IfcProject")[0].UnitsInContext if library else None)
    return m, out


class KernelAnglesTest(unittest.TestCase):
    def test_measured_as_without_the_library(self):
        want = {"bend": 0.2 * 0.2 * 0.6 * math.pi / 2, "arc": math.pi / 4}
        for schema in ("IFC4", "IFC4X3_ADD2"):
            kept, plain = shapes(schema)  # the elements are gone with their file
            volumes = {k: core.ChangeSet.solid_volume(e) for k, e in plain.items()}
            self.assertEqual(len(kept.by_type("IfcBuildingElementProxy")), 3)
            for k, v in want.items():
                self.assertAlmostEqual(volumes[k], v, delta=v * 0.01)
            for library, angle in ((False, "deg"), (True, "deg"), (True, "rad")):
                with self.subTest(schema=schema, library=library, angle=angle):
                    m, made = shapes(schema, library, angle)
                    was = m.to_string()
                    for k, e in made.items():
                        self.assertAlmostEqual(core.ChangeSet.solid_volume(e), volumes[k], delta=volumes[k] * 0.01, msg=k)
                        a, b = ([[f(p[i] for t in core.ChangeSet.triangles_of(x, True) for p in t) for i in range(3)] for f in (min, max)] for x in (plain[k], e))
                        for p, q in zip(a, b):
                            self.assertLess(math.dist(p, q), 0.01, k)
                    bodies, unread = core._read_bodies(m, list(made.values()))
                    self.assertEqual((len(bodies), unread), (3, 0))
                    self.assertAlmostEqual(bodies[made["arc"].id()].hi, 1.0, 3, "metres")
                    self.assertEqual(m.to_string(), was, "the model itself is not changed")

    def test_only_where_it_is_needed(self):
        m, made = shapes("IFC4")
        self.assertIs(core._csg_copy(m), m)
        self.assertIs(core._by_itself(made["bend"])[1], made["bend"])
        m, made = shapes("IFC4", True)
        drawn = core._csg_copy(m)
        self.assertIsNot(drawn, m)
        self.assertEqual((len(drawn.by_type("IfcProjectLibrary")), core._kernel_scale(drawn.by_id(made["bend"].id()))), (0, 1.0))
        self.assertIs(core._csg_copy(drawn), drawn)


if __name__ == "__main__":
    unittest.main()
