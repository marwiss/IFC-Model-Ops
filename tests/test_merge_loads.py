# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the structural loads in global axes when merge_models lays a model anew by the map (1.56.0, P-574): in IFC2X3 their
values are turned with the model, in IFC4 and IFC 4.3 the axes are the analysis model's SharedPlacement, which is turned, and what
cannot be turned rightly keeps its values and is reported. The right direction is told by a wall of the same model: a load along it
before is along it after.

Skipped without IfcOpenShell (the EXPRESS rules need pytest too):
    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import importlib.util
import math
import os
import sys
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_merge_georef import model_of  # noqa: E402

E, N = 674032.0, 6580822.0


def owner(model):
    return next(iter(model.by_type("IfcOwnerHistory")), None)


def guid(text):
    """The same GlobalId for the same text, so that two files can have the same objects."""
    return ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, text).hex)


def activity(model, load, name, cls="IfcStructuralPointAction", coords="GLOBAL_COORDS", **kw):
    if cls != "IfcStructuralPointReaction" and model.schema == "IFC2X3":
        kw.setdefault("DestabilizingLoad", False)
    if cls == "IfcStructuralLinearAction" and model.schema != "IFC2X3":
        kw.setdefault("PredefinedType", "CONST")
    a = model.create_entity(cls, GlobalId=guid(name), OwnerHistory=owner(model), Name=name, AppliedLoad=load, GlobalOrLocal=coords, **kw)
    item = model.create_entity("IfcStructuralSurfaceMember", GlobalId=guid(name + " item"), OwnerHistory=owner(model), Name=name + " item", PredefinedType="SHELL")
    model.create_entity("IfcRelConnectsStructuralActivity", GlobalId=guid(name + " rel"), OwnerHistory=owner(model), RelatingElement=item, RelatedStructuralActivity=a)
    return a


def analysis(model, loads, **kw):
    """An analysis model with the model's members and, through a load group, the loads."""
    group = model.create_entity("IfcStructuralLoadGroup", GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner(model), Name="G",
                                PredefinedType="LOAD_GROUP", ActionType="VARIABLE_Q", ActionSource="WIND_W")
    a = model.create_entity("IfcStructuralAnalysisModel", GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner(model), Name="A",
                            PredefinedType="LOADING_3D", LoadedBy=[group], **kw)
    for objects, to in ((loads, group), (model.by_type("IfcStructuralMember"), a)):
        model.create_entity("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner(model), RelatedObjects=list(objects), RelatingGroup=to)
    return a


def named(model, name):
    return next(e for e in model.by_type("IfcProduct") if e.Name == name)


def axis(placement):
    return core._cs_placement(placement)[0][:2]


class LoadsTest(unittest.TestCase):
    def merged(self, base, other, **kw):
        self.assertEqual(rule_errors(other), [])
        before = other.to_string()
        result, report = core.merge_models(base, [other], **kw)
        self.assertEqual(other.to_string(), before, "the input stays as it was")
        self.assertEqual(report["issues"], [])
        result = ifcopenshell.file.from_string(result.to_string())
        self.assertEqual(rule_errors(result), [])
        return result, report["inputs"][-1]["loads"]

    def pair(self, schema, rotation=30.0):
        return model_of(schema, "A", (E, N, 10.0, 0.0)), model_of(schema, "B", (E + 40, N + 5, 10.0, rotation))

    def near(self, got, want):
        for a, b in zip(got, want):
            self.assertAlmostEqual(a, b, places=6)

    def test_ifc2x3_values(self):
        base, o = self.pair("IFC2X3")
        shared = o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0, None, -5000.0, 0.0, 200.0, 7.0)
        plane = o.createIfcAxis2Placement3D(o.createIfcCartesianPoint([1.0, 0.0, 0.0]))
        a = analysis(o, [activity(o, shared, "global"), activity(o, shared, "local", coords="LOCAL_COORDS"),
                         activity(o, shared, "reaction", "IfcStructuralPointReaction"),
                         activity(o, o.create_entity("IfcStructuralLoadLinearForce", "Q", None, 300.0, -10.0), "line", "IfcStructuralLinearAction", ProjectedOrTrue="TRUE_LENGTH"),
                         activity(o, o.create_entity("IfcStructuralLoadSingleForce", "V", None, None, -9.0), "vertical"),
                         activity(o, o.create_entity("IfcStructuralLoadTemperature", "T", 20.0, 1.0, 2.0), "warm", "IfcStructuralLinearAction", ProjectedOrTrue="TRUE_LENGTH")])
        a.PredefinedType, a.OrientationOf2DPlane = "IN_PLANE_LOADING_2D", plane
        result, loads = self.merged(base, o)
        self.assertEqual({**loads, "not_turned": []}, {"global": 5, "turned": 3, "with_placement": 0, "not_turned": []})
        self.assertEqual(loads["not_turned"], [])
        along = axis(named(result, "BW1").ObjectPlacement)
        self.assertGreater(abs(along[1]), 0.4)
        for name in ("global", "reaction"):
            f = named(result, name).AppliedLoad
            self.near((f.ForceX, f.ForceY, f.ForceZ), (1000 * along[0], 1000 * along[1], -5000))
            self.near((f.MomentX, f.MomentY, f.MomentZ), (-200 * along[1], 200 * along[0], 7))
        f = named(result, "local").AppliedLoad
        self.assertEqual((f.ForceX, f.ForceY, f.MomentY), (1000.0, None, 200.0))
        q = named(result, "line").AppliedLoad
        self.near((q.LinearForceX, q.LinearForceY, q.LinearForceZ), (-300 * along[1], 300 * along[0], -10))
        self.assertIsNone(q.LinearMomentX)
        self.assertIsNone(named(result, "vertical").AppliedLoad.ForceX)
        self.assertEqual(named(result, "warm").AppliedLoad.is_a(), "IfcStructuralLoadTemperature")
        self.near(core._cs_axes(result.by_type("IfcStructuralAnalysisModel")[0].OrientationOf2DPlane)[0][:2], along)
        self.assertEqual(len(result.by_type("IfcStructuralLoadSingleForce")), 3, "one turned for both, the local one's and the vertical")

    def test_ifc2x3_that_cannot(self):
        def build(rotation):
            base, o = self.pair("IFC2X3", rotation)
            activity(o, o.create_entity("IfcStructuralLoadPlanarForce", "S", 100.0, 0.0, -50.0), "wind", "IfcStructuralPlanarAction", ProjectedOrTrue="PROJECTED_LENGTH")
            activity(o, o.create_entity("IfcStructuralLoadPlanarForce", "S", None, None, -50.0), "snow", "IfcStructuralPlanarAction", ProjectedOrTrue="PROJECTED_LENGTH")
            activity(o, o.create_entity("IfcStructuralLoadSingleDisplacement", "D", 0.01), "settled")
            return self.merged(base, o)
        result, loads = build(30.0)
        self.assertEqual({x["name"]: x["why"] for x in loads["not_turned"]}, {"wind": "projected", "settled": "partial_displacement"})
        self.assertEqual((loads["global"], loads["turned"]), (3, 0))
        self.assertIn("DisplacementY", loads["not_turned"][1]["message"])
        self.assertEqual(named(result, "wind").AppliedLoad.PlanarForceX, 100.0)
        result, loads = build(90.0)
        self.assertEqual((loads["turned"], loads["not_turned"]), (2, []))
        d, w = named(result, "settled").AppliedLoad, named(result, "wind").AppliedLoad
        along = axis(named(result, "BW1").ObjectPlacement)
        self.assertIsNone(d.DisplacementX)
        self.assertAlmostEqual(d.DisplacementY, 0.01 * along[1])
        self.near((w.PlanarForceX, w.PlanarForceY), (0.0, 100 * along[1]))

    def test_ifc4_axes(self):
        for schema in ("IFC4", "IFC4X3_ADD2"):
            for given in (False, True):
                with self.subTest(schema=schema, given=given):
                    base, o = self.pair(schema)
                    load = activity(o, o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0), "global")
                    a = analysis(o, [load])
                    if given:
                        a.SharedPlacement = load.ObjectPlacement = o.createIfcLocalPlacement(None, o.createIfcAxis2Placement3D(o.createIfcCartesianPoint([0.0, 0.0, 0.0])))
                    result, loads = self.merged(base, o)
                    self.assertEqual(loads, {"global": 1, "turned": 0, "with_placement": 1, "not_turned": []})
                    a, load = result.by_type("IfcStructuralAnalysisModel")[0], named(result, "global")
                    self.assertEqual((load.AppliedLoad.ForceX, load.AppliedLoad.ForceY), (1000.0, None), "the values are the analysis model's axes'")
                    self.near(axis(a.SharedPlacement), axis(named(result, "BW1").ObjectPlacement))
                    self.assertEqual(load.ObjectPlacement, a.SharedPlacement)

    def test_ifc4_without_axes(self):
        base, o = self.pair("IFC4")
        a = activity(o, o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0), "global")
        a.ObjectPlacement = named(o, "BW1").ObjectPlacement
        b = activity(o, o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0), "other")
        b.ObjectPlacement = named(o, "BW2").ObjectPlacement
        analysis(o, [a, b])
        result, loads = self.merged(base, o)
        self.assertEqual([x["why"] for x in loads["not_turned"]], ["no_shared_placement"] * 2)
        self.assertEqual(loads["with_placement"], 0)
        self.assertIsNone(result.by_type("IfcStructuralAnalysisModel")[0].SharedPlacement)

    def test_no_turn(self):
        for schema in ("IFC2X3", "IFC4"):
            for kw, rotation in (({}, 0.0), ({"placement": "origin"}, 30.0)):
                with self.subTest(schema=schema, **kw):
                    base, o = self.pair(schema, rotation)
                    activity(o, o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0), "global")
                    result, loads = self.merged(base, o, **kw)
                    self.assertEqual(named(result, "global").AppliedLoad.ForceX, 1000.0)
                    self.assertIsNone(named(result, "global").AppliedLoad.ForceY)
                    self.assertEqual(loads and (loads["turned"], loads["not_turned"]), None if kw else (0, []))

    def test_the_same_load_is_one(self):
        """The same file turned the other way: its load becomes the base's to the digit, and they are one."""
        base, o = self.pair("IFC2X3")
        activity(o, o.create_entity("IfcStructuralLoadSingleForce", "P", 1000.0, 0.0, -1.0), "global")
        t = math.radians(axis_angle(self.merged(base, o)[0]))
        activity(base, base.create_entity("IfcStructuralLoadSingleForce", "P", 1000 * math.cos(t), 1000 * math.sin(t), -1.0), "global")
        result, loads = self.merged(base, o)
        self.assertEqual(loads["turned"], 1)
        self.assertEqual(len(result.by_type("IfcStructuralPointAction")), 1)


def axis_angle(result):
    x, y = axis(named(result, "BW1").ObjectPlacement)
    return math.degrees(math.atan2(y, x))


if __name__ == "__main__":
    unittest.main()
