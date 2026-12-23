# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pipes and ducts along paths, round bends, split segments and fittings, 1.62.0, catalogue 1.53.0."""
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
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, edit, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

TUBE = {"profile": "circle_hollow", "radius": 0.05, "wall": 0.005}
DUCT = {"profile": "rectangle_hollow", "x": 0.4, "y": 0.2, "wall": 0.002}
RING = math.pi * (0.05 ** 2 - 0.045 ** 2)
FULL = math.pi * 0.05 ** 2


def pipe(path, shape=TUBE, cls="IfcPipeSegment", **more):
    return dict({"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "shape": dict(shape, path=[list(p) for p in path])}, **more)


def cls_of(schema, cls="IfcPipeSegment"):
    return "IfcFlowSegment" if schema == "IFC2X3" else cls


def volume(e):
    return measure(e)[0]


def ports(cs, e):
    """{name: (flow, place, the names of the elements it is connected to)} of an element's ports."""
    out = {}
    for p in cs.own_ports(e):
        m = core._cs_placement(p.ObjectPlacement)
        there = [cs.port_owner(r.RelatedPort if r.RelatingPort == p else r.RelatingPort).id() for r in cs.port_links(p)]
        out[p.Name] = (p.FlowDirection, [round(c * cs.scale, 4) + 0.0 for c in m[3]], there)
    return out


class PathTest(unittest.TestCase):
    def test_round_bends(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, pipe([(1, 1, 2), (4, 1, 2), (4, 3, 2), (4, 3, 0)], dict(TUBE, bend=0.1), cls_of(schema))).refs["new-1"]
                length = 7 - 4 * 0.1 + 2 * 0.1 * math.pi / 2
                got = core.ChangeSet(model).run_of(e)
                self.assertAlmostEqual(got["length"], length, 6)
                self.assertAlmostEqual(got["bend"], 0.1, 6)
                self.assertEqual([[round(c, 4) for c in p] for p in got["pts"]], [[0, 0, 0], [3, 0, 0], [3, 2, 0], [3, 2, -2]])
                self.assertAlmostEqual(volume(e), RING * length, delta=RING * length * 0.012)
                kinds = [i.is_a() for i in e.Representation.Representations[0].Items]
                self.assertEqual(kinds, ["IfcExtrudedAreaSolid", "IfcRevolvedAreaSolid"] * 2 + ["IfcExtrudedAreaSolid"])
                self.assertEqual(e.Representation.Representations[1].Items[0].is_a(), "IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve")
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "Length"), length, 4)
                    self.assertAlmostEqual(quantity(e, "GrossCrossSectionArea"), FULL, 6)
                    self.assertAlmostEqual(quantity(e, "NetCrossSectionArea"), RING, 6)
                self.assertEqual(rule_errors(model), [])

    def test_a_duct_a_ring_and_a_beam(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 2), (3, 0, 2), (3, 0, 4), (3, 3, 4)], dict(DUCT, bend=0.5), "IfcDuctSegment"),
                 pipe([(0, 5), (2, 5), (2, 7), (0, 7), (0, 5)], {"profile": "rectangle", "x": 0.05, "y": 0.1, "bend": 0.2}, "IfcBeam"))
        duct, ring = cs.refs["new-1"], cs.refs["new-2"]
        area = 0.4 * 0.2 - 0.396 * 0.196
        self.assertAlmostEqual(volume(duct), area * (8 - 4 * 0.5 + 2 * 0.5 * math.pi / 2), delta=0.0003)
        self.assertAlmostEqual(volume(ring), 0.005 * (8 - 8 * 0.2 + 2 * 0.2 * math.pi), delta=0.0002)
        self.assertEqual(rule_errors(model), [])

    def test_mirrored_and_mitred(self):
        model = house("IFC4")
        cs = run(model, pipe([(1, 1, 2), (4, 1, 2), (4, 3, 2.5)], dict(TUBE, bend=0.1)), pipe([(1, 5, 2), (4, 5, 2), (4, 7, 2), (4, 7, 0)]))
        a, b = cs.refs["new-1"], cs.refs["new-2"]
        before = volume(a)
        run(model, {"tool": "mirror_elements", "ids": [a.GlobalId], "start": [0, 0], "end": [0, 1]})
        self.assertEqual([round(c, 6) for c in cs.world_run(a)["pts"][1]], [-4, 1, 2])
        self.assertAlmostEqual(volume(a), before, 6)
        self.assertAlmostEqual(volume(b), RING * 7, delta=RING * 7 * 0.01)
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        refused(self, model, "too tight", pipe([(0, 0), (3, 0), (3, 3)], dict(TUBE, bend=0.04)))
        refused(self, model, "shorter than", pipe([(0, 0), (3, 0), (3, 0.3)], dict(TUBE, bend=0.5)))
        refused(self, model, "leave it null without a path", {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 1, "bend": 1}})
        refused(self, model, "shape.path is not for IfcWall", pipe([(0, 0), (3, 0)], cls="IfcWall"))
        refused(self, model, "ports.system_type must be one of", pipe([(0, 0), (3, 0)], ports={"system_type": "WATER"}))
        refused(self, model, "ports are for", pipe([(0, 0), (3, 0)], cls="IfcBeam", ports={}))


class TypeTest(unittest.TestCase):
    def test_a_type_with_a_profile(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "define_type", "kind": "pipe_segment", "name": "CU 54", "predefined_type": "RIGIDSEGMENT", "material": "Copper", "profile": dict(TUBE, section="54x1,5")},
                         pipe([(0, 0), (3, 0), (3, 2)], {"profile": "type", "bend": 0.2}, type="new-1", ports={"flow": "along", "system_type": "DOMESTICCOLDWATER"}))
                t, e = cs.refs["new-1"], cs.refs["new-2"]
                self.assertEqual(ports(cs, e), {"Start": ("SINK", [0, 0, 0], []), "End": ("SOURCE", [3, 2, 0], [])})
                self.assertEqual({(p.PredefinedType, p.SystemType) for p in cs.own_ports(e)}, {("PIPE", "DOMESTICCOLDWATER")})
                run(model, {"tool": "edit_type", "id": t.GlobalId, "profile": dict(TUBE, radius=0.06)})
                self.assertEqual({i.SweptArea.Radius for i in e.Representation.Representations[0].Items}, {60.0 if schema == "IFC4X3" and cs.scale < 0.01 else 0.06 / cs.scale})
                part = run(model, {"tool": "split_segment", "id": e.GlobalId, "at": 1}).refs["new-1"]
                self.assertEqual({i.SweptArea.id() for x in (e, part) for i in x.Representation.Representations[0].Items}, {t.HasAssociations[0].RelatingMaterial.MaterialProfiles[0].Profile.id()})
                self.assertEqual(rule_errors(model), [])
        model = house("IFC2X3")
        cs = run(model, {"tool": "define_type", "kind": "pipe_segment", "name": "CU 54", "material": "Copper"}, pipe([(0, 0), (3, 0)], cls="IfcFlowSegment", type="new-1", ports={"flow": "both"}))
        self.assertEqual(cs.refs["new-1"].is_a(), "IfcPipeSegmentType")
        self.assertEqual(rule_errors(model), [])


class SplitTest(unittest.TestCase):
    def test_split(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, pipe([(0, 0, 2), (3, 0, 2), (3, 3, 2)], dict(TUBE, bend=0.2), cls_of(schema), ports={"flow": "along"}), pipe([(3, 3, 2), (5, 3, 2)], TUBE, cls_of(schema), ports={"flow": "along"}))
                a, next_ = cs.refs["new-1"], cs.refs["new-2"]
                run(model, {"tool": "connect_ports", "port": cs.own_ports(a)[1].GlobalId, "other": cs.own_ports(next_)[0].GlobalId})
                long = cs.run_of(a)["length"]
                b = run(model, {"tool": "split_segment", "id": a.GlobalId, "at": 1}).refs["new-1"]
                self.assertEqual(ports(cs, a), {"Start": ("SINK", [0, 0, 2], []), "End": ("SOURCE", [1, 0, 2], [b.id()])})
                self.assertEqual(ports(cs, b), {"End": ("SOURCE", [3, 3, 2], [next_.id()]), "Start": ("SINK", [1, 0, 2], [a.id()])})
                self.assertAlmostEqual(cs.run_of(a)["length"] + cs.run_of(b)["length"], long, 6)
                c = run(model, {"tool": "split_segment", "id": b.GlobalId, "at": cs.run_of(b)["length"] - 1, "gap": 0.2}).refs["new-1"]
                self.assertEqual([[round(x, 4) for x in p] for p in cs.world_run(c)["pts"]], [[3, 2.1, 2], [3, 3, 2]])
                self.assertAlmostEqual(volume(b) + volume(c), RING * (long - 1.2), delta=RING * 0.05)
                refused(self, model, "in a bend", {"tool": "split_segment", "id": b.GlobalId, "at": 1.9})
                refused(self, model, "must leave some", {"tool": "split_segment", "id": a.GlobalId, "at": 1})
                self.assertEqual(rule_errors(model), [])


class FittingTest(unittest.TestCase):
    def test_a_bend(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, pipe([(0, 0, 2), (3, 0, 2)], TUBE, cls_of(schema), ports={"flow": "along"}), pipe([(3.2, 0.3, 2), (3.2, 2, 2)], TUBE, cls_of(schema)),
                         {"tool": "create_fitting", "kind": "bend", "segments": ["new-1", "new-2"], "radius": 0.15})
                a, b, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                self.assertEqual(cs.world_run(a)["pts"][1], [3.05, 0, 2])
                self.assertEqual([round(c, 6) for c in cs.world_run(b)["pts"][0]], [3.2, 0.15, 2])
                self.assertAlmostEqual(volume(f), RING * 0.15 * math.pi / 2, delta=RING * 0.01)
                self.assertEqual(f.is_a(), "IfcFlowFitting" if schema == "IFC2X3" else "IfcPipeFitting")
                self.assertEqual(f.ObjectType if schema == "IFC2X3" else f.PredefinedType, "BEND")
                self.assertEqual(ports(cs, f), {"In": ("SINK", [3.05, 0, 2], [a.id()]), "Out": ("NOTDEFINED", [3.2, 0.15, 2], [b.id()])})
                self.assertEqual(rule_errors(model), [])

    def test_transitions(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cls = cls_of(schema, "IfcDuctSegment")
                cs = run(model, pipe([(0, 0, 2), (3, 0, 2)], DUCT, cls), pipe([(3.5, 0, 2), (6, 0, 2)], {"profile": "circle_hollow", "radius": 0.1, "wall": 0.002}, cls),
                         pipe([(10, 0.05, 2), (6, 0.05, 2)], dict(DUCT, x=0.3), cls),
                         {"tool": "create_fitting", "kind": "transition", "segments": ["new-1", "new-2"]},
                         {"tool": "create_fitting", "kind": "transition", "segments": ["new-2", "new-3"], "length": 0.4})
                f, g = cs.refs["new-4"], cs.refs["new-5"]
                corners = measure(f)[1]
                self.assertEqual([round(max(p[k] for p in corners) - min(p[k] for p in corners), 3) for k in range(3)], [0.5, 0.4, 0.2])
                self.assertAlmostEqual(cs.world_run(cs.refs["new-3"])["pts"][1][0], 6.4, 6)
                for x in (f, g):
                    self.assertGreater(volume(x), 0.0005)
                    self.assertLess(volume(x), 0.002)
                self.assertEqual(rule_errors(model), [])
        cs = run(model, pipe([(0, 5), (1, 5)], {"profile": "circle", "radius": 0.1}), pipe([(1.3, 5), (2, 5)], {"profile": "circle", "radius": 0.05}),
                 {"tool": "create_fitting", "kind": "transition", "segments": ["new-1", "new-2"]})
        cone = math.pi * 0.3 / 3 * (0.01 + 0.005 + 0.0025)
        self.assertAlmostEqual(volume(cs.refs["new-3"]), cone, delta=cone * 0.005)

    def test_tees(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], TUBE, cls_of(schema), ports={"flow": "along"}), pipe([(3, 2, 2), (3, 0.5, 2)], dict(TUBE, radius=0.03), cls_of(schema), name="Tap"),
                         {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-2"], "length": 0.2})
                a, tap, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                rest, = [x for x in model.by_type(cls_of(schema)) if x not in (a, tap)]
                self.assertEqual((cs.world_run(a)["pts"][1][0], cs.world_run(rest)["pts"][0][0]), (2.9, 3.1))
                self.assertAlmostEqual(cs.world_run(tap)["pts"][1][1], 0.05 + 0.07, 6)
                hole = math.pi * 0.025 ** 2 * 0.005
                arm = math.pi * (0.03 ** 2 - 0.025 ** 2) * 0.07
                self.assertAlmostEqual(volume(f), RING * 0.2 - hole + arm, delta=0.00002)
                self.assertEqual({k: (v[0], v[2]) for k, v in ports(cs, f).items()}, {"In": ("SINK", [a.id()]), "Out": ("SOURCE", [rest.id()]), "Branch": ("NOTDEFINED", [tap.id()])})
                self.assertEqual(ports(cs, rest)["End"][:2], ("SOURCE", [6, 0, 2]))
                self.assertEqual(rule_errors(model), [])

    def test_a_slanting_duct_tee_between_two_parts(self):
        model = house("IFC4X3")
        s = math.sqrt(0.5)
        cs = run(model, pipe([(0, 0, 2), (3, 0, 2)], DUCT, "IfcDuctSegment"), pipe([(3, 0, 2), (6, 0, 2)], DUCT, "IfcDuctSegment"),
                 pipe([(3 + 2 * s, 2 * s, 2), (3 + s, s, 2)], dict(DUCT, x=0.2, y=0.1), "IfcDuctSegment"),
                 {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-2", "new-3"], "name": "T1"})
        f = cs.refs["new-4"]
        least = 0.1 / s + 0.2
        self.assertAlmostEqual(cs.world_run(cs.refs["new-1"])["pts"][1][0], 3 - least - 0.05, 5)
        self.assertGreater(volume(f), 0.001)
        self.assertEqual(len(cs.own_ports(f)), 3)
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 2), (3, 0, 2)]), pipe([(3.2, 0.3, 2.1), (3.2, 2, 2.1)]), pipe([(4, 0, 2), (6, 0, 2)]), pipe([(3, 0.5, 2), (3, 2, 2)], dict(TUBE, radius=0.08)), pipe([(0, 9, 2), (3, 9, 2)], cls="IfcBeam"))
        a, b, c, d, beam = (cs.refs["new-%d" % i].GlobalId for i in range(1, 6))
        fit = lambda kind, *x, **k: dict({"tool": "create_fitting", "kind": kind, "segments": list(x)}, **k)  # noqa: E731
        refused(self, model, "pass 0.1 m from each other", fit("bend", a, b))
        refused(self, model, "so no bend joins them", fit("bend", a, c))
        refused(self, model, "the same section in one line", fit("transition", a, c))
        refused(self, model, "different sections at the bend", fit("bend", a, d))
        refused(self, model, "is wider than", fit("tee", a, d))
        refused(self, model, "must name a pipe", fit("bend", a, beam))
        refused(self, model, "radius is for a bend", fit("tee", a, d, radius=1))
        refused(self, model, "segments must name", fit("bend", a, b, c))


if __name__ == "__main__":
    unittest.main()
