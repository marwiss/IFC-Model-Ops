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


class FollowTest(unittest.TestCase):
    """What is connected to a segment that moves (P-974, 1.82.0)."""

    def run_of_three(self, schema):
        """Two pipes along y with a third across them along x, and the bends between."""
        model, c = house(schema), cls_of(schema)
        cs = run(model, pipe([(0, 0, 2), (0, 3, 2)], TUBE, c, name="A"), pipe([(0, 3, 2), (4, 3, 2)], TUBE, c, name="B"), pipe([(4, 3, 2), (4, 6, 2)], TUBE, c, name="C", ports={"flow": "along"}),
                 {"tool": "create_fitting", "kind": "bend", "segments": ["new-1", "new-2"], "radius": 0.15, "name": "F1"},
                 {"tool": "create_fitting", "kind": "bend", "segments": ["new-2", "new-3"], "radius": 0.15, "name": "F2"})
        return model, cs, [cs.refs["new-%d" % i] for i in range(1, 6)]

    def meet(self, cs, elements):
        """Every connection's two ports at one place, and each segment's ports at its ends."""
        for e in elements:
            for p, q, _ in cs.flow_links(e):
                a, b = ([c * cs.scale for c in core._cs_placement(x.ObjectPlacement)[3]] for x in (p, q))
                self.assertLess(math.dist(a, b), 1e-6)
            if e.is_a("IfcFlowSegment"):
                for p in cs.own_ports(e):
                    at = [c * cs.scale for c in core._cs_placement(p.ObjectPlacement)[3]]
                    self.assertLess(min(math.dist(at, x) for x in (cs.world_run(e)["pts"][0], cs.world_run(e)["pts"][-1])), 1e-6)

    def ends(self, cs, e):
        return [[round(c, 6) + 0.0 for c in p] for p in cs.world_run(e)["pts"]]

    def test_the_rest_of_the_run_stays(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, (a, b, c, f, g) = self.run_of_three(schema)
                self.meet(cs, (a, b, c, f, g))
                got = run(model, {"tool": "transform_elements", "ids": [b.GlobalId], "dx": 0, "dy": 1, "dz": 0, "follow": True})
                self.assertEqual(self.ends(cs, a), [[0, 0, 2], [0, 3.85, 2]])
                self.assertEqual(self.ends(cs, b), [[0.15, 4, 2], [3.85, 4, 2]])
                self.assertEqual(self.ends(cs, c), [[4, 4.15, 2], [4, 6, 2]])
                self.meet(cs, (a, b, c, f, g))
                self.assertAlmostEqual(volume(a), RING * 3.85, delta=RING * 0.05)
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(a, "Length"), 3.85, 4)
                self.assertTrue(any("became longer or shorter" in n and "'A'" in n and "'C'" in n for n in got.notes), got.notes)
                self.assertTrue(any("went along" in n and "'F1'" in n for n in got.notes), got.notes)
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs, (a, b, c, f, g) = self.run_of_three("IFC4")
        move = lambda e, dx, dy, dz=0, **k: dict({"tool": "transform_elements", "ids": [e.GlobalId], "dx": dx, "dy": dy, "dz": dz, "follow": True}, **k)  # noqa: E731
        refused(self, model, "too short to follow", move(b, 0, -2.9))
        cs2 = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal", "at": [4, 6], "name": "Tap", "shape": {"profile": "circle", "radius": 0.1, "depth": 0.2}},
                  {"tool": "create_port", "element": "new-1", "name": "In", "at": [0, 0, 2]})
        tap = cs2.refs["new-1"]
        run(model, {"tool": "connect_ports", "port": cs2.refs["new-2"].GlobalId, "other": next(p for p in cs.own_ports(c) if not cs.port_links(p)).GlobalId})
        refused(self, model, "keeps its place, so the connection would come apart", move(c, 0, 1))
        run(model, move(tap, 0, 1))  # the tap itself moves, and the pipe follows it
        self.assertEqual(self.ends(cs, c), [[4, 3.15, 2], [4, 7, 2]])
        self.meet(cs, (a, b, c, f, g, tap))

    def test_without_follow_the_gap_is_told(self):
        model, cs, (a, b, c, f, g) = self.run_of_three("IFC4")
        got = run(model, {"tool": "transform_elements", "ids": [b.GlobalId], "dx": 0, "dy": 1, "dz": 0})
        self.assertEqual(self.ends(cs, a), [[0, 0, 2], [0, 2.85, 2]])
        self.assertTrue(any("'F1'" in n and "no longer meets what moved" in n for n in got.notes), got.notes)
        model, cs, all_ = self.run_of_three("IFC4")
        got = run(model, {"tool": "transform_elements", "ids": [e.GlobalId for e in all_], "dx": 1, "dy": 1, "dz": 0})
        self.assertEqual(got.notes, [])
        self.meet(cs, all_)

    def test_a_drawn_path_follows_in_its_last_stretches(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 0), (0, 0, 2), (3, 0, 2)], dict(TUBE, bend=0.1), ports={"flow": "along"}, name="P"), pipe([(3, 0, 2), (5, 0, 2)], ports={"flow": "along"}, name="Q"))
        p, q = cs.refs["new-1"], cs.refs["new-2"]
        run(model, {"tool": "connect_ports", "port": cs.own_ports(p)[1].GlobalId, "other": cs.own_ports(q)[0].GlobalId})
        run(model, {"tool": "transform_elements", "ids": [q.GlobalId], "dx": 0.5, "dy": 0, "dz": 0.7, "follow": True})
        self.assertEqual(self.ends(cs, p), [[0, 0, 0], [0, 0, 2.7], [3.5, 0, 2.7]])
        self.assertAlmostEqual(cs.run_of(p)["bend"], 0.1, 6)
        self.meet(cs, (p, q))
        run(model, {"tool": "transform_elements", "ids": [q.GlobalId], "dx": 0, "dy": 1, "dz": 0, "follow": True})  # in none of its stretches: it goes along whole
        self.assertEqual(self.ends(cs, p), [[0, 1, 0], [0, 1, 2.7], [3.5, 1, 2.7]])
        self.meet(cs, (p, q))
        self.assertEqual(rule_errors(model), [])

    def test_a_tee_goes_along_its_straight_run(self):
        model = house("IFC4X3")
        cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], ports={"flow": "along"}), pipe([(3, 2, 2), (3, 0.5, 2)], dict(TUBE, radius=0.03), name="Tap"),
                 {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-2"], "length": 0.2})
        a, tap, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
        rest, = [x for x in model.by_type("IfcPipeSegment") if x not in (a, tap)]
        run(model, {"tool": "transform_elements", "ids": [tap.GlobalId], "dx": 1, "dy": 0, "dz": 0, "follow": True})
        self.assertEqual((self.ends(cs, a)[1][0], self.ends(cs, rest)), (3.9, [[4.1, 0, 2], [6, 0, 2]]))
        self.meet(cs, (a, tap, f, rest))


def move(e, dx, dy, dz=0, *more):
    return {"tool": "transform_elements", "ids": [x.GlobalId for x in (e,) + more], "dx": dx, "dy": dy, "dz": dz, "follow": True}


class NetworkTest(unittest.TestCase):
    """A move that goes on through the network until a segment along it takes it up (1.86.0)."""
    meet, ends = FollowTest.meet, FollowTest.ends

    def chain(self, schema, *lines, closed=False, **shape):
        """Pipes P1, P2 ... each connected straight to the next, without fittings."""
        model = house(schema)
        cs = run(model, *[pipe(pts, dict(TUBE, **shape), cls_of(schema), name="P%d" % i, ports={"flow": "along"}) for i, pts in enumerate(lines, 1)])
        pipes = [cs.refs["new-%d" % i] for i in range(1, len(lines) + 1)]
        for a, b in list(zip(pipes, pipes[1:])) + ([(pipes[-1], pipes[0])] if closed else []):
            run(model, {"tool": "connect_ports", "port": cs.own_ports(a)[1].GlobalId, "other": cs.own_ports(b)[0].GlobalId})
        return model, cs, pipes

    def test_an_angled_run(self):
        """What lies across the move goes along whole, with its bends; the first pipe along it takes it up, and what is beyond stays."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                lines = [[(0, 0, 2), (0, 3, 2)], [(0, 3, 2), (4, 3, 2)], [(4, 3, 2), (4, 6, 2)], [(4, 6, 2), (8, 6, 2)], [(8, 6, 2), (8, 9, 2)]]
                cs = run(model, *[pipe(pts, TUBE, c, name="P%d" % i) for i, pts in enumerate(lines, 1)],
                         *[{"tool": "create_fitting", "kind": "bend", "segments": ["new-%d" % i, "new-%d" % (i + 1)], "radius": 0.15, "name": "F%d" % i} for i in range(1, 5)])
                all_ = [cs.refs["new-%d" % i] for i in range(1, 10)]
                p1, p2, p3, p4, p5 = all_[:5]
                beyond = [self.ends(cs, p5), cs.world_run(p4)["pts"][1]]
                got = run(model, move(p2, 1, 0))
                self.assertEqual([self.ends(cs, x) for x in (p1, p3, p4)], [[[1, 0, 2], [1, 2.85, 2]], [[5, 3.15, 2], [5, 5.85, 2]], [[5.15, 6, 2], [7.85, 6, 2]]])
                self.assertEqual([self.ends(cs, p5), cs.world_run(p4)["pts"][1]], beyond)
                self.meet(cs, all_)
                along, = [n for n in got.notes if "went along" in n]
                self.assertTrue(all("'%s'" % n in along for n in ("P1", "P3", "F1", "F2", "F3")) and "'P4'" not in along and "'F4'" not in along, along)
                self.assertTrue(any("became longer or shorter" in n and "'P4'" in n for n in got.notes), got.notes)
                self.assertTrue({x.id() for x in (p1, p2, p3, p4)} <= set(got.changed), got.changed)
                refused(self, model, "'P4' is connected to what moves and is", move(p2, 2.8, 0))
                run(model, move(p2, 0, 0, 0.5))  # across every pipe: the whole run rises
                self.assertEqual({round(z, 6) for x in all_[:5] for _, _, z in cs.world_run(x)["pts"]}, {2.5})
                self.meet(cs, all_)
                self.assertEqual(rule_errors(model), [])

    def test_a_tee(self):
        """A branch drawn out of its line takes the tee and both parts of the main along, and the pipe beyond the main takes it up."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], TUBE, c, name="Main", ports={"flow": "along"}), pipe([(3, 2, 2), (3, 0.5, 2)], dict(TUBE, radius=0.03), c, name="Tap"),
                         pipe([(6, 0, 2), (6, -3, 2)], TUBE, c, name="Riser"),
                         {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-2"], "length": 0.2})
                main, tap, riser, tee = (cs.refs["new-%d" % i] for i in (1, 2, 3, 4))
                rest, = [x for x in model.by_type(c) if x not in (main, tap, riser)]
                free = lambda e, at: next(p for p in cs.own_ports(e) if math.dist([k * cs.scale for k in core._cs_placement(p.ObjectPlacement)[3]], at) < 1e-6)  # noqa: E731
                run(model, {"tool": "create_port", "element": riser.GlobalId, "name": "Top", "at": [0, 0, 0]}, {"tool": "connect_ports", "port": free(rest, [6, 0, 2]).GlobalId, "other": "new-1"})
                run(model, move(tap, 0, 1))
                self.assertEqual([self.ends(cs, x) for x in (main, rest, riser)], [[[0, 1, 2], [2.9, 1, 2]], [[3.1, 1, 2], [6, 1, 2]], [[6, 1, 2], [6, -3, 2]]])
                self.meet(cs, (main, tap, riser, tee, rest))
                self.assertEqual(rule_errors(model), [])

    def test_a_loop(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                square = [[(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (4, 3, 2)], [(4, 3, 2), (0, 3, 2)], [(0, 3, 2), (0, 0, 2)]]
                model, cs, all_ = self.chain(schema, *square, closed=True)
                a, b, c, d = all_
                run(model, move(a, 0, -1))  # the sides take it up
                self.assertEqual([self.ends(cs, x) for x in (b, c, d)], [[[4, -1, 2], [4, 3, 2]], [[4, 3, 2], [0, 3, 2]], [[0, 3, 2], [0, -1, 2]]])
                run(model, change(a, end=[5, -1], follow=True))  # the pipe over against it takes it up
                self.assertEqual([self.ends(cs, x) for x in (b, c, d)], [[[5, -1, 2], [5, 3, 2]], [[5, 3, 2], [0, 3, 2]], [[0, 3, 2], [0, -1, 2]]])
                run(model, move(a, 1, 0))  # nothing stays, so the whole loop goes
                self.assertEqual([self.ends(cs, x)[0] for x in all_], [[1, -1, 2], [6, -1, 2], [6, 3, 2], [1, 3, 2]])
                self.meet(cs, all_)
                self.assertEqual(rule_errors(model), [])
                model, cs, all_ = self.chain(schema, [(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (2, 3, 2)], [(2, 3, 2), (0, 0, 2)], closed=True)
                refused(self, model, "'P3' is connected to both ends of", change(all_[0], end=[5, 0], follow=True))  # it comes round to the end that stays

    def test_equipment_at_the_end(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, (a, b, c) = self.chain(schema, [(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (4, 3, 2)], [(4, 3, 2), (7, 3, 2)])
                boiler = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal" if schema == "IFC2X3" else "IfcBoiler", "at": [7.2, 3], "name": "Boiler", "shape": {"profile": "circle", "radius": 0.2, "depth": 2.5}},
                             {"tool": "create_port", "element": "new-1", "name": "Out", "at": [-0.2, 0, 2]}, {"tool": "connect_ports", "port": "new-2", "other": cs.own_ports(c)[1].GlobalId}).refs["new-1"]
                was = [self.ends(cs, x) for x in (a, b, c)]
                refused(self, model, "'Boiler' is connected to what moves and keeps its place", move(a, 0, 0, 0.005))  # no room for two bends
                refused(self, model, "'Boiler' is connected to what moves and keeps its place", move(c, 0, 1))
                self.assertEqual([self.ends(cs, x) for x in (a, b, c)], was)
                run(model, move(a, 1, 0))  # the last pipe takes it up before the boiler
                self.assertEqual(self.ends(cs, c), [[5, 3, 2], [7, 3, 2]])
                run(model, move(b, 0, 1, 0, boiler))
                self.assertEqual([self.ends(cs, x) for x in (a, b, c)], [[[1, 1, 2], [5, 1, 2]], [[5, 1, 2], [5, 4, 2]], [[5, 4, 2], [7, 4, 2]]])
                self.meet(cs, (a, b, c, boiler))
                self.assertEqual(rule_errors(model), [])

    def test_an_offset_with_two_bends(self):
        """The last pipe before what keeps its place stays there and gets an offset (P-1567, 1.96.0)."""
        for schema in SCHEMAS:
            for by, angle in (((0, 1, 0), 90), ((0, 1, 0.5), 90), ((0, 0.12, 0), 45), ((-0.5, -0.25, 0), 60)):
                for back in (False, True):
                    with self.subTest(schema, by=by, back=back):
                        last = [(4, 3, 2), (7, 3, 2)]
                        model, cs, (a, b) = self.chain(schema, [(0, 3, 2), (4, 3, 2)], last)
                        if back:  # the last pipe drawn the other way
                            model = house(schema)
                            cs = run(model, pipe([(0, 3, 2), (4, 3, 2)], TUBE, cls_of(schema), name="P1", ports={"flow": "along"}), pipe(last[::-1], TUBE, cls_of(schema), name="P2", ports={"flow": "against"}))
                            a, b = cs.refs["new-1"], cs.refs["new-2"]
                            run(model, {"tool": "connect_ports", "port": cs.own_ports(a)[1].GlobalId, "other": cs.own_ports(b)[1].GlobalId})
                        boiler = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal" if schema == "IFC2X3" else "IfcBoiler", "at": [7.2, 3], "name": "Boiler", "shape": {"profile": "circle", "radius": 0.2, "depth": 2.5}},
                                     {"tool": "create_port", "element": "new-1", "name": "Out", "at": [-0.2, 0, 2]}, {"tool": "connect_ports", "port": "new-2", "other": cs.own_ports(b)[0 if back else 1].GlobalId},
                                     {"tool": "create_coverings", "ids": [b.GlobalId], "predefined_type": "INSULATION", "thickness": 0.03}).refs["new-1"]
                        old = {x.id() for x in model.by_type("IfcFlowSegment")}
                        # P1 lies along x: moved across itself it takes P2 along, which the boiler holds
                        got = run(model, move(a, *by))
                        new = [x for x in model.by_type("IfcFlowSegment") if x.id() not in old]
                        bends = list(model.by_type("IfcFlowFitting"))
                        self.assertEqual((len(new), len(bends)), (2, 2))
                        self.meet(cs, [a, b, boiler] + new + bends)
                        parts = [b] + new
                        ends = [p for x in parts for p in (self.ends(cs, x)[0], self.ends(cs, x)[-1])]
                        self.assertTrue([7, 3, 2] in ends and [round(4 + by[0], 6), round(3 + by[1], 6), round(2 + by[2], 6)] in ends, ends)
                        for f in bends:
                            self.assertEqual(len(cs.flow_links(f)), 2)
                            line = cs.world_run(f)["pts"]
                            ways = [core._cs_unit([q - p for p, q in zip(*x)]) for x in (line[:2], line[1:])]
                            self.assertAlmostEqual(math.degrees(math.acos(core._cs_dot(*ways))), angle, 3)
                            self.assertEqual(len(cs.insulations(f)), 1)
                        # one way through, from P1 to the boiler, and every port has its flow
                        seen, at = [], a
                        while at is not None and len(seen) < 9:
                            seen.append(at)
                            at = next((o for p, _, o in cs.flow_links(at) if p.FlowDirection == "SOURCE"), None)
                        self.assertEqual((len(seen), seen[-1]), (7, boiler))
                        self.assertTrue(any("offset with two bends of %g degrees" % angle in n and "'Boiler' keeps its place" in n for n in got.notes), got.notes)
                        self.assertEqual(rule_errors(model), [])

    def test_the_flow_along_the_run(self):
        """edit_port's along carries a flow on through the run, to a branch or equipment (P-1466, 1.96.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, pipes = self.chain(schema, [(0, 0, 2), (2, 0, 2)], [(2, 0, 2), (4, 0, 2)], [(4, 0, 2), (9, 0, 2)])
                tap = run(model, pipe([(7, 2, 2), (7, 0.5, 2)], dict(TUBE, radius=0.03), cls_of(schema), name="Tap"),
                          {"tool": "create_fitting", "kind": "tee", "segments": [pipes[2].GlobalId, "new-1"], "length": 0.2, "name": "T"}).refs["new-1"]
                flows = lambda e: [p.FlowDirection for p in cs.own_ports(e)]  # noqa: E731
                was, axis = [flows(x) for x in pipes], [round(c, 6) for c in core._cs_placement(cs.own_ports(pipes[0])[0].ObjectPlacement)[2]]
                self.assertEqual(was, [["SINK", "SOURCE"]] * 3)
                tapped, link = flows(tap), next(r for r in cs.port_links(cs.own_ports(pipes[0])[1]))
                got = run(model, {"tool": "edit_port", "port": cs.own_ports(pipes[1])[0].GlobalId, "flow_direction": "SOURCE", "along": True})
                self.assertEqual([flows(x) for x in pipes], [["SOURCE", "SINK"]] * 3)
                self.assertEqual(flows(tap), tapped)
                self.assertEqual((link.RelatingPort.FlowDirection, link.RelatedPort.FlowDirection), ("SOURCE", "SINK"))
                self.assertEqual([round(c, 6) for c in core._cs_placement(cs.own_ports(pipes[0])[0].ObjectPlacement)[2]], [-c for c in axis])  # its Axis is the way the flow goes
                self.assertTrue(any("not carried on past" in n and "'T'" in n for n in got.notes), got.notes)
                self.assertTrue(any("carried on to" in n and "'P1'" in n and "'P3'" in n for n in got.notes), got.notes)
                refused(self, model, "give flow_direction too", {"tool": "edit_port", "port": cs.own_ports(tap)[0].GlobalId, "name": "X", "along": True})
                self.assertEqual(rule_errors(model), [])

    def test_an_offset_before_a_fitting_that_stays(self):
        """A bend that sits on the boiler stays with it, and the pipe before the bend gets the offset."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                cs = run(model, pipe([(0, 0, 2), (0, 3, 2)], TUBE, c, name="P1", ports={"flow": "along"}), pipe([(0, 3, 2), (4, 3, 2)], TUBE, c, name="P2"), pipe([(4, 3, 2), (4, 3, 1.6)], TUBE, c, name="P3", ports={"flow": "along"}),
                         {"tool": "create_fitting", "kind": "bend", "segments": ["new-1", "new-2"], "radius": 0.15, "name": "F1"},
                         {"tool": "create_fitting", "kind": "bend", "segments": ["new-2", "new-3"], "radius": 0.15, "name": "F2"})
                p1, p2, p3, f1, f2 = (cs.refs["new-%d" % i] for i in range(1, 6))
                tank = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal" if schema == "IFC2X3" else "IfcTank", "at": [4, 3], "name": "Tank", "shape": {"profile": "circle", "radius": 0.3, "depth": 1.6}},
                           {"tool": "create_port", "element": "new-1", "name": "In", "at": [0, 0, 1.6]}, {"tool": "connect_ports", "port": "new-2", "other": next(p for p in cs.own_ports(p3) if not cs.port_links(p)).GlobalId}).refs["new-1"]
                was = self.ends(cs, p3)
                run(model, move(p1, -0.5, 0.6))  # P3 has no room for one, so P3 and F2 stay with the tank
                self.assertEqual(len(model.by_type("IfcFlowFitting")), 4)
                self.assertEqual(self.ends(cs, p3)[1], was[1])
                self.meet(cs, [*model.by_type("IfcFlowSegment"), *model.by_type("IfcFlowFitting"), tank])
                self.assertEqual(rule_errors(model), [])

    def test_what_another_party_answers_for(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, (a, b, c) = self.chain(schema, [(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (4, 3, 2)], [(4, 3, 2), (7, 3, 2)])
                own = lambda name, *ids: {"tool": "assign_actor", "ids": [x.GlobalId for x in ids], "organization": name, "role": "CONTRACTOR", "user_role": None, "remove": None}  # noqa: E731
                run(model, own("Pipes Ltd", a, b), own("Heat Ltd", c))
                refused(self, model, "'P3' is connected to what moves and Heat Ltd answers for it", move(a, 1, 0))
                run(model, move(a, 0, 1))  # P2 lies along it and is their own
                run(model, own("Pipes Ltd", c), move(a, 1, 0))
                self.assertEqual(self.ends(cs, c), [[5, 3, 2], [7, 3, 2]])
                self.meet(cs, (a, b, c))
                self.assertEqual(rule_errors(model), [])

    def test_a_fall_that_changes_is_told(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, (a, b, c) = self.chain(schema, [(0, 0, 1), (0, 4, 1)], [(0, 4, 1), (5, 4, 0.95)], [(5, 4, 0.95), (5, 8, 0.91)])
                got = run(model, move(a, -1.25, 0))
                self.assertEqual([self.ends(cs, x) for x in (b, c)], [[[-1.25, 4, 1], [5, 4, 0.95]], [[5, 4, 0.95], [5, 8, 0.91]]])
                self.assertTrue(any("the fall of" in n and "'P2'" in n and "from 10 to 8 per mille" in n for n in got.notes), got.notes)
                got = run(model, move(c, 0, 1))  # a pipe that goes along whole keeps its fall
                self.assertEqual((self.ends(cs, b), [n for n in got.notes if "fall" in n]), ([[-1.25, 5, 1], [5, 5, 0.95]], []))
                self.meet(cs, (a, b, c))
                self.assertEqual(rule_errors(model), [])

    def test_what_is_in_a_wall_and_what_is_on_the_side(self):
        model, cs, (a, b, c) = self.chain("IFC4", [(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (4, 3, 2)], [(4, 3, 2), (7, 3, 2)])
        wall = run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [3, 1.5], "end": [6, 1.5], "height": 3, "thickness": 0.2}).refs["new-1"]
        run(model, {"tool": "nest_elements", "ids": [b.GlobalId], "host": wall.GlobalId})
        refused(self, model, "'P2' is connected to what moves and keeps its place", move(a, 1, 0))
        model, cs, (a, b) = self.chain("IFC4", [(0, 0, 2), (4, 0, 2)], [(4, 0, 2), (6, 0, 2)])
        tap = run(model, pipe([(3, 0.05, 2), (3, 2, 2)], dict(TUBE, radius=0.02), name="Tap", ports={"flow": "along"})).refs["new-1"]
        port = run(model, {"tool": "create_port", "element": a.GlobalId, "name": "Side", "at": [3, 0.05, 0]}).refs["new-1"]
        run(model, {"tool": "connect_ports", "port": port.GlobalId, "other": cs.own_ports(tap)[0].GlobalId})
        refused(self, model, "'P1' is connected to what moves and is", move(b, -1.5, 0))
        run(model, move(b, -0.5, 0))
        self.assertEqual((self.ends(cs, a), self.ends(cs, tap)), ([[0, 0, 2], [3.5, 0, 2]], [[3, 0.05, 2], [3, 2, 2]]))
        run(model, change(a, base=2.5, follow=True))  # across itself, with what is on its side
        self.assertEqual((self.ends(cs, b)[0], self.ends(cs, tap)[0]), ([3.5, 0, 2.5], [3, 0.05, 2.5]))
        self.assertEqual(rule_errors(model), [])


def change(e, **fields):
    return dict({"tool": "edit_element", "id": e.GlobalId}, **fields)


class LengthTest(unittest.TestCase):
    """The ports of a pipe that edit_element changes, and what is connected to them (P-1576, 1.82.1)."""
    run_of_three, meet, ends = FollowTest.run_of_three, FollowTest.meet, FollowTest.ends

    def pair(self, schema):
        model, c = house(schema), cls_of(schema)
        cs = run(model, dict(pipe([(0, 0, 2), (3.925, 0, 2)], TUBE, c, name="A", ports={"flow": "along"})), pipe([(3.925, 0, 2), (8, 0, 2)], TUBE, c, name="B", ports={"flow": "along"}))
        a, b = cs.refs["new-1"], cs.refs["new-2"]
        run(model, {"tool": "connect_ports", "port": cs.own_ports(a)[1].GlobalId, "other": cs.own_ports(b)[0].GlobalId})
        return model, cs, a, b

    def test_the_port_goes_with_its_end(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, pipe([(1, 1, 2), (4.925, 1, 2)], TUBE, cls_of(schema), ports={"flow": "along"}))
                a = cs.refs["new-1"]
                run(model, {"tool": "create_port", "element": a.GlobalId, "name": "Drain", "at": [3.5, 0, -0.05]})
                run(model, change(a, shape={"depth": 5.0}))
                self.assertEqual(sorted(v[1] for v in ports(cs, a).values()), [[1, 1, 2], [4.5, 1, 1.95], [6, 1, 2]])
                got = run(model, change(a, start=[1, 2], end=[1, 5], base=2.5))
                self.assertEqual(sorted(v[1] for v in ports(cs, a).values()), [[1, 2, 2.5], [1, 5, 2.5], [1, 5.5, 2.45]])
                self.assertTrue(any("'Drain'" in n and "beyond its new end" in n for n in got.notes), got.notes)
                self.assertEqual(rule_errors(model), [])

    def test_a_standing_pipe(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls_of(schema), "at": [2, 2], "z": 0.5, "shape": dict(TUBE, depth=2.0), "ports": {"flow": "along"}})
                a = cs.refs["new-1"]
                run(model, change(a, shape={"depth": 2.6}))
                self.assertEqual(sorted(v[1] for v in ports(cs, a).values()), [[2, 2, 0.5], [2, 2, 3.1]])
                run(model, change(a, base=0))
                self.assertEqual(sorted(v[1] for v in ports(cs, a).values()), [[2, 2, 0], [2, 2, 2.6]])

    def test_what_is_connected_follows(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = self.pair(schema)
                got = run(model, change(a, shape={"depth": 5.0}, follow=True))
                self.assertEqual((self.ends(cs, a), self.ends(cs, b)), ([[0, 0, 2], [5, 0, 2]], [[5, 0, 2], [8, 0, 2]]))
                self.meet(cs, (a, b))
                self.assertTrue(any("'B'" in n and "became longer or shorter" in n for n in got.notes), got.notes)
                self.assertFalse(any("nothing here does" in n for n in got.notes), got.notes)
                self.assertEqual(rule_errors(model), [])

    def test_a_transition_goes_along(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                cs = run(model, pipe([(0, 0, 2), (3, 0, 2)], TUBE, c, name="A"), pipe([(3, 0, 2), (6, 0, 2)], dict(TUBE, radius=0.03), c, name="B"),
                         {"tool": "create_fitting", "kind": "transition", "segments": ["new-1", "new-2"], "length": 0.2})
                a, b, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                was = self.ends(cs, a)[1][0]
                run(model, change(a, shape={"depth": was + 0.5}, follow=True))
                self.assertEqual((self.ends(cs, a)[1][0], self.ends(cs, b)), (was + 0.5, [[round(was + 0.7, 6), 0, 2], [6, 0, 2]]))
                self.meet(cs, (a, b, f))
                run(model, change(a, base=2.4))  # the ports go with the pipe
                self.assertEqual({v[1][2] for v in ports(cs, a).values()}, {2.4})

    def test_without_follow_it_is_told(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = self.pair(schema)
                got = run(model, change(a, shape={"depth": 5.0}))
                self.assertEqual(self.ends(cs, b), [[3.925, 0, 2], [8, 0, 2]])
                self.assertTrue(any("'B'" in n and "no longer meets what moved" in n for n in got.notes), got.notes)
                got = run(model, change(b, name="C"))
                self.assertEqual(got.notes, [])

    def test_refused(self):
        model, cs, a, b = self.pair("IFC4")
        run(model, change(a, end=[3.925, 1], follow=True))  # the next pipe lies across the way its end goes, and goes along whole
        self.assertEqual((self.ends(cs, b)[0][1], self.ends(cs, b)[1]), (1, [8, 1, 2]))  # a bend is put in where they ran on in one line (1.87.0)
        self.meet(cs, (a, b))
        self.assertEqual(len(model.by_type("IfcPipeFitting")), 1)
        model, cs, all_ = self.run_of_three("IFC4")
        run(model, change(all_[1], end=[5, 3], follow=True))
        self.assertEqual((self.ends(cs, all_[0]), self.ends(cs, all_[2])), ([[0, 0, 2], [0, 2.85, 2]], [[5.15, 3.15, 2], [5.15, 6, 2]]))
        self.meet(cs, all_)
        run(model, change(all_[1], end=[4.85, 3.5], follow=True))  # it turns: the bends get their new angle, and the next pipe keeps its line
        self.assertEqual([self.ends(cs, x)[k][:1] for x, k in ((all_[0], 0), (all_[0], 1), (all_[2], 0), (all_[2], 1))], [[0], [0], [5.15], [5.15]])
        self.meet(cs, all_)


def turn(e, angle, about, *more, follow=True):
    return {"tool": "rotate_elements", "ids": [x.GlobalId for x in (e,) + more], "angle": angle, "about": list(about), "follow": follow}


class TurnTest(unittest.TestCase):
    """What is connected to a pipe that turns (P-1567, 1.87.0)."""
    run_of_three, ends, pair = FollowTest.run_of_three, FollowTest.ends, LengthTest.pair

    def meet(self, cs, elements):
        """As FollowTest.meet, and the connected ports turned alike."""
        FollowTest.meet(self, cs, elements)
        for e in elements:
            for p, q, _ in cs.flow_links(e):
                a, b = (core._cs_placement(x.ObjectPlacement) for x in (p, q))
                if {p.FlowDirection, q.FlowDirection} == {"SOURCE", "SINK"}:
                    self.assertLess(math.dist(a[2], b[2]), 1e-6)

    def test_the_bends_get_their_new_angle(self):
        t = 2 * math.tan(math.radians(10))
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, all_ = self.run_of_three(schema)
                a, b, c, f, g = all_
                ids = [x.GlobalId for x in all_]
                got = run(model, turn(b, 10, (2, 3)))
                near = 0.15 * math.tan(math.radians(40))
                for x, k, y in ((a, 1, 3 - t - near), (c, 0, 3 + t + near)):
                    self.assertAlmostEqual(self.ends(cs, x)[k][1], y, 5)
                self.assertEqual([self.ends(cs, a)[0], self.ends(cs, c)[1], self.ends(cs, a)[1][0], self.ends(cs, c)[0][0]], [[0, 0, 2], [4, 6, 2], 0, 4])
                self.assertAlmostEqual(cs.world_run(b)["length"], 4 / math.cos(math.radians(10)) - 2 * near, 5)
                self.meet(cs, all_)
                for x in (f, g):
                    self.assertAlmostEqual(cs.world_run(x)["length"], 0.15 * math.radians(80), 6)
                    self.assertAlmostEqual(volume(x), RING * 0.15 * math.radians(80), delta=RING * 0.006)
                self.assertEqual([x.GlobalId for x in all_], ids)
                self.assertTrue(any("'F1'" in n and "turns 80 degrees, 90 before" in n for n in got.notes), got.notes)
                self.assertTrue({x.id() for x in all_} <= set(got.changed))
                self.assertEqual(rule_errors(model), [])
                run(model, turn(b, -10, (2, 3)))
                self.assertEqual([self.ends(cs, x) for x in (a, b, c)], [[[0, 0, 2], [0, 2.85, 2]], [[0.15, 3, 2], [3.85, 3, 2]], [[4, 3.15, 2], [4, 6, 2]]])
                got = run(model, turn(a, 30, (0, 0), b, c, f, g))
                self.assertEqual(got.notes, [])
                self.meet(cs, all_)

    def test_a_bend_is_put_in(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = self.pair(schema)
                got = run(model, turn(b, 30, (3.925, 0)))
                f, = [e for e in model.by_type("IfcFlowFitting")]
                self.assertEqual((f.is_a(), self.ends(cs, a)[0], self.ends(cs, a)[1][1]), ("IfcFlowFitting" if schema == "IFC2X3" else "IfcPipeFitting", [0, 0, 2], 0))
                self.assertAlmostEqual(self.ends(cs, a)[1][0], 3.925 - 0.15 * math.tan(math.radians(15)), 5)
                self.meet(cs, (a, b, f))
                self.assertEqual([len(cs.flow_links(x)) for x in (a, b, f)], [1, 1, 2])
                self.assertTrue(any("was put in between" in n for n in got.notes), got.notes)
                self.assertNotIn("new-1", got.refs)
                self.assertEqual(rule_errors(model), [])
                model, cs, a, b = self.pair(schema)
                run(model, turn(b, 30, (5.925, 0)))  # about a point in it: the next pipe cannot meet it in its own line, and goes along
                y = -2 * math.sin(math.radians(30))
                self.assertAlmostEqual(self.ends(cs, a)[0][1], y, 5)
                self.assertAlmostEqual(self.ends(cs, a)[0][0], 2 - 2 * math.cos(math.radians(30)), 5)
                self.meet(cs, (a, b) + tuple(model.by_type("IfcFlowFitting")))

    def test_about_a_riser(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": c, "at": [1, 1], "z": 0, "name": "Riser", "shape": dict(DUCT, x=0.2, y=0.4, depth=2.0), "ports": {"flow": "along"}},
                         pipe([(1, 1, 2), (4, 1, 2)], DUCT, c, name="Out"), {"tool": "create_fitting", "kind": "bend", "segments": ["new-1", "new-2"], "radius": 0.3, "name": "F"})
                r, o, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                was = self.ends(cs, r), volume(f)
                run(model, turn(r, 45, (1, 1), o))  # the bend between them goes along
                self.meet(cs, (r, o, f))
                self.assertEqual(self.ends(cs, r), was[0])
                self.assertAlmostEqual(volume(f), was[1], 6)
                self.assertAlmostEqual(self.ends(cs, o)[1][0], 1 + 3 * math.cos(math.radians(45)), 5)
                self.assertEqual(rule_errors(model), [])
                refused(self, model, "section", turn(o, 45, (1, 1)))  # the change set is refused, and this model thrown away
                model = house(schema)
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": c, "at": [1, 1], "z": 0, "name": "Riser", "shape": dict(TUBE, depth=2.0), "ports": {"flow": "along"}},
                         pipe([(1, 1, 2), (4, 1, 2)], TUBE, c, name="Out"), {"tool": "create_fitting", "kind": "bend", "segments": ["new-1", "new-2"], "radius": 0.15, "name": "F"})
                r, o, f = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                was = self.ends(cs, r)
                got = run(model, turn(o, 90, (1, 1)))
                self.meet(cs, (r, o, f))
                self.assertEqual((self.ends(cs, r), self.ends(cs, o)), (was, [[1, 1.15, 2], [1, 4, 2]]))
                self.assertEqual(got.notes, [])

    def test_refused(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema)
                cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], TUBE, c, name="Main"), pipe([(3, 2, 2), (3, 0.5, 2)], dict(TUBE, radius=0.03), c, name="Tap"),
                         {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-2"], "length": 0.2, "name": "T"})
                tap = cs.refs["new-2"]
                refused(self, model, "'T', connected to it, would no longer lie in its line", turn(tap, 10, (3, 0)))
                got = run(model, turn(tap, 10, (3, 0), follow=False))
                self.assertTrue(any("'T'" in n and "no longer meets what moved" in n for n in got.notes), got.notes)
                got = run(model, turn(run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [9, 9], "shape": {"profile": "circle", "radius": 0.2, "depth": 2.5}}).refs["new-1"], 10, (0, 0)))
                self.assertTrue(any("nothing here does" in n for n in got.notes), got.notes)
                model, cs, a, b = self.pair(schema)
                refused(self, model, "bend turns 0.5 to", turn(b, 170, (3.925, 0)))
                model, cs, a, b = self.pair(schema)
                cs2 = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal" if schema == "IFC2X3" else "IfcBoiler", "at": [8.2, 0], "name": "Boiler", "shape": {"profile": "circle", "radius": 0.2, "depth": 2.5}},
                          {"tool": "create_port", "element": "new-1", "name": "Out", "at": [-0.2, 0, 2]}, {"tool": "connect_ports", "port": "new-2", "other": cs.own_ports(b)[1].GlobalId})
                refused(self, model, "'Boiler' is connected to what moves and keeps its place", turn(b, 10, (3.925, 0)))
                boiler = cs2.refs["new-1"]
                run(model, turn(b, 10, (3.925, 0), boiler))
                FollowTest.meet(self, cs, (a, b, boiler) + tuple(model.by_type("IfcFlowFitting")))

    def test_edited(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, all_ = self.run_of_three(schema)
                a, b, c, f, g = all_
                run(model, change(b, end=[3.85, 4], follow=True))
                self.meet(cs, all_)
                self.assertEqual([self.ends(cs, a)[1][0], self.ends(cs, c)[0][0], self.ends(cs, c)[1]], [0, 4, [4, 6, 2]])
                run_b = cs.world_run(b)["pts"]
                self.assertAlmostEqual((run_b[1][1] - run_b[0][1]) / (run_b[1][0] - run_b[0][0]), 1 / 3.7, 6)  # the line that was given
                self.assertEqual(rule_errors(model), [])


class FlowTest(unittest.TestCase):
    """The flow directions of what is copied or cut, and of what it is connected to (P-1577, 1.82.1)."""

    def flows(self, cs, *elements):
        return [[p.FlowDirection for p in cs.own_ports(e)] for e in elements]

    def test_copies(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = LengthTest.pair(self, schema)
                was = self.flows(cs, a, b)
                self.assertEqual(was, [["SINK", "SOURCE"], ["SINK", "SOURCE"]])
                before = {e.id() for e in model.by_type("IfcFlowSegment")}
                run(model, {"tool": "copy_elements", "ids": [a.GlobalId], "dx": 0, "dy": 3, "dz": 0})
                run(model, {"tool": "copy_elements", "ids": [a.GlobalId, b.GlobalId], "dx": 0, "dy": 6, "dz": 0})
                self.assertEqual(self.flows(cs, a, b), was)
                new = [e for e in model.by_type("IfcFlowSegment") if e.id() not in before]
                self.assertEqual(self.flows(cs, *new), [["SINK", "SOURCE"]] * 3)
                self.assertEqual([len([1 for p in cs.own_ports(e) for r in cs.port_links(p)]) for e in [a, b] + new], [1, 1, 0, 1, 1])
                self.assertEqual(rule_errors(model), [])

    def test_a_cut(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = LengthTest.pair(self, schema)
                got = run(model, {"tool": "split_segment", "id": a.GlobalId, "at": 2})
                new = got.refs["new-1"]
                self.assertEqual(self.flows(cs, b), [["SINK", "SOURCE"]])
                self.assertEqual(sorted(self.flows(cs, a, new)[0] + self.flows(cs, new)[0]), ["SINK", "SINK", "SOURCE", "SOURCE"])
                run(model, pipe([(6, 2, 2), (6, 0.5, 2)], dict(TUBE, radius=0.03), cls_of(schema), name="Tap"), {"tool": "create_fitting", "kind": "tee", "segments": [b.GlobalId, "new-1"], "length": 0.2})
                self.assertEqual(sorted(p.FlowDirection for p in cs.own_ports(b)), ["SINK", "SOURCE"])
                self.assertEqual(sorted(p.FlowDirection for p in cs.own_ports(new)), ["SINK", "SOURCE"])
                self.assertEqual([p for p in model.by_type("IfcDistributionPort") if p.FlowDirection is None], [])

    def test_every_other_way_to_copy(self):
        """Each step that copies through copy_product (1.85.0): the originals, the neighbour that is not copied and the copies keep their flows."""
        building = {"tool": "copy_building", "name": "House 2", "at": [40, 0], "elevation": 0}
        ways = {"turned": lambda a, b: {"tool": "copy_elements", "ids": [a], "dx": 0, "dy": 3, "dz": 0, "angle": 30, "about": [0, 0]},
                "in a row": lambda a, b: {"tool": "array_elements", "ids": [a], "count": 3, "dx": 0, "dy": 3, "dz": 0},
                "to a storey": lambda a, b: {"tool": "copy_elements", "ids": [a], "storeys": ["Plan 2"]},
                "with a gap": lambda a, b: {"tool": "split_segment", "id": a, "at": 1, "gap": 0.2},
                "the neighbour's own cut": lambda a, b: {"tool": "split_segment", "id": b, "at": 1},
                "a building": lambda a, b: dict(building, id="Building"), "a building mirrored": lambda a, b: dict(building, id="Building", mirror=True)}
        for schema in SCHEMAS:
            for way, step in ways.items():
                with self.subTest(schema=schema, way=way):
                    model, cs, a, b = LengthTest.pair(self, schema)
                    if way == "to a storey":
                        run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 2", "elevation": 3}], "grid": None})
                    for x in model.by_type("IfcBuilding"):
                        x.Name = "Building"
                    was, names = {p.id(): p.FlowDirection for p in model.by_type("IfcDistributionPort")}, (a.GlobalId, b.GlobalId)
                    run(model, step(*names))
                    now = {p.id(): p.FlowDirection for p in model.by_type("IfcDistributionPort")}
                    self.assertGreater(len(now), len(was), "ports were copied")
                    self.assertEqual({i: now[i] for i in was if i in now}, was)
                    for e in model.by_type("IfcFlowSegment"):
                        self.assertEqual(sorted(str(p.FlowDirection) for p in cs.own_ports(e)), ["SINK", "SOURCE"])
                    self.assertEqual(rule_errors(model), [])


class PortAxesTest(unittest.TestCase):
    """A port's Axis points the way the flow goes and its RefDirection along the profile's x (IFC4 and IFC 4.3's IfcDistributionPort, 1.83.0)."""

    def axes(self, cs, p):
        m = core._cs_placement(p.ObjectPlacement)
        return [[round(c, 6) + 0.0 for c in m[k]] for k in (2, 0)]

    def named(self, cs, e):
        return {p.Name: self.axes(cs, p) for p in cs.own_ports(e)}

    def test_the_ends(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema, "IfcDuctSegment")
                cs = run(model, pipe([(0, 0, 2), (0, 4, 2)], DUCT, c, ports={"flow": "along"}), pipe([(1, 0, 2), (1, 4, 2)], DUCT, c, ports={"flow": "against"}),
                         pipe([(2, 0, 2), (2, 4, 2), (4, 4, 2)], dict(DUCT, bend=0.5), c, ports={"flow": "along"}))
                a, b, bent = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                x = self.named(cs, a)["Start"][1]
                self.assertEqual(self.named(cs, a), {"Start": [[0, 1, 0], x], "End": [[0, 1, 0], x]})
                self.assertEqual({n: v[0] for n, v in self.named(cs, b).items()}, {"Start": [0, -1, 0], "End": [0, -1, 0]})
                self.assertEqual({n: v[0] for n, v in self.named(cs, bent).items()}, {"Start": [0, 1, 0], "End": [1, 0, 0]})
                run(model, {"tool": "create_port", "element": a.GlobalId, "name": "Side", "at": [1, 0.2, 0]}, {"tool": "create_port", "element": a.GlobalId, "name": "Low", "at": [1, 0, -0.1], "flow_direction": "SINK"})
                self.assertEqual((self.named(cs, a)["Side"][0], self.named(cs, a)["Low"][0]), ([-1, 0, 0], [0, 0, 1]))
                run(model, {"tool": "mirror_elements", "ids": [bent.GlobalId], "start": [6, 0], "end": [6, 1]})
                self.assertEqual({n: v[0] for n, v in self.named(cs, bent).items()}, {"Start": [0, 1, 0], "End": [-1, 0, 0]})
                self.assertEqual(rule_errors(model), [])

    def test_a_cut_and_a_tee(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, c = house(schema), cls_of(schema, "IfcDuctSegment")
                cs = run(model, pipe([(0, 0, 2), (8, 0, 2)], DUCT, c, ports={"flow": "along"}), pipe([(6, 3, 2), (6, 0.5, 2)], dict(DUCT, x=0.2), c, name="Branch"),
                         {"tool": "split_segment", "id": "new-1", "at": 2}, {"tool": "create_fitting", "kind": "tee", "segments": ["new-3", "new-2"], "length": 0.4})
                self.assertEqual(rule_errors(model), [])
                seen = 0
                for r in model.by_type("IfcRelConnectsPorts"):
                    (z, x), (z2, x2) = self.axes(cs, r.RelatingPort), self.axes(cs, r.RelatedPort)
                    ways = {r.RelatingPort.FlowDirection, r.RelatedPort.FlowDirection}
                    self.assertEqual(z2, z if ways == {"SOURCE", "SINK"} else [-c + 0.0 for c in z])
                    self.assertEqual(x2, x)
                    seen += 1
                self.assertEqual(seen, 4)

    def test_another_programs_ports_stay(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 2), (3, 0, 2)], ports={"flow": "along"}), pipe([(3, 0, 2), (6, 0, 2)], ports={"flow": "along"}))
        a, b = cs.refs["new-1"], cs.refs["new-2"]
        for p in cs.own_ports(a) + cs.own_ports(b):  # as the core wrote them before: the element's axes
            p.ObjectPlacement.RelativePlacement.Axis = p.ObjectPlacement.RelativePlacement.RefDirection = None
        run(model, {"tool": "connect_ports", "port": cs.own_ports(a)[1].GlobalId, "other": cs.own_ports(b)[0].GlobalId}, change(a, shape={"depth": 4.0}, follow=True))
        self.assertEqual({tuple(self.axes(cs, p)[0]) for p in cs.own_ports(a) + cs.own_ports(b)}, {(0, 0, 1)})
        run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowTerminal", "at": [1, 1], "name": "Box", "shape": {"profile": "rectangle", "x": 0.4, "y": 0.4, "depth": 0.2}})
        box = model.by_type("IfcFlowTerminal")[-1]
        run(model, {"tool": "create_port", "element": box.GlobalId, "name": "Top", "at": [0.1, 0, 0.2]}, {"tool": "create_port", "element": box.GlobalId, "name": "Side", "at": [0, -0.2, 0.1]},
            {"tool": "create_port", "element": box.GlobalId, "name": "Origin"})
        self.assertEqual({n: v[0] for n, v in self.named(cs, box).items()}, {"Top": [0, 0, 1], "Side": [0, -1, 0], "Origin": [0, 0, 1]})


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
