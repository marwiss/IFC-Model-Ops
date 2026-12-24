# SPDX-License-Identifier: AGPL-3.0-or-later
"""Networks of pipes and ducts: crosses, caps, what is put in a segment, another section and a fall, 1.89.0, catalogue 1.77.0."""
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
from test_pipes import DUCT, TUBE, cls_of, pipe, volume  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

BIG, SMALL = dict(TUBE, radius=0.08), dict(TUBE, radius=0.03, wall=0.003)


def fit(kind, *segments, **more):
    return dict({"tool": "create_fitting", "kind": kind, "segments": list(segments)}, **more)


def resize(shape, *ids, **more):
    return dict({"tool": "resize_run", "ids": list(ids), "shape": shape}, **more)


def fall(rate, **more):
    return dict({"tool": "set_run_fall", "per_mille": rate}, **more)


def box(schema, cls, name, at=(9, 9), z=2.0, depth=0.1):
    """A lying cylinder along x, such as a valve."""
    cls = {"IfcValve": "IfcFlowController", "IfcBoiler": "IfcEnergyConversionDevice", "IfcSanitaryTerminal": "IfcFlowTerminal"}[cls] if schema == "IFC2X3" else cls
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "name": name, "at": list(at), "z": z, "shape": {"profile": "circle", "radius": 0.06, "depth": depth, "along": "x"}}


class Case(unittest.TestCase):
    def meet(self, model):
        """Every connection holds, and its two ports face the same way."""
        cs = core.ChangeSet(model)
        for r in model.by_type("IfcRelConnectsPorts"):
            a, b = (core._cs_placement(p.ObjectPlacement) for p in (r.RelatingPort, r.RelatedPort))
            what = [cs.full_label(cs.port_owner(p)) for p in (r.RelatingPort, r.RelatedPort)]
            self.assertLess(math.dist(a[3], b[3]) * cs.scale, 0.0006, what)
            way = -1 if {r.RelatingPort.FlowDirection, r.RelatedPort.FlowDirection} != {"SOURCE", "SINK"} else 1  # without a flow both face out
            self.assertGreater(way * core._cs_dot(a[2], b[2]), 0.999, what)  # equipment keeps its port where a pipe gets a fall
            self.assertNotEqual(r.RelatingPort.FlowDirection, "SINK")
        self.assertEqual(rule_errors(model), [])

    def named(self, model):
        return {e.Name: e for e in model.by_type("IfcElement") if e.Name}

    def ends(self, model, e):
        return [[round(c, 4) + 0.0 for c in p] for p in (lambda r: (r["pts"][0], r["pts"][-1]))(core.ChangeSet(model).world_run(e))]

    def three(self, schema, shape=TUBE):
        """A (0,0,2) to (4,0,2), a bend, B to (4,3,2), a bend, C to (8,3,2)."""
        model = house(schema)
        cls = cls_of(schema)
        run(model, pipe([(0, 0, 2), (4, 0, 2)], shape, cls, name="A", ports={"flow": "along"}), pipe([(4, 0, 2), (4, 3, 2)], shape, cls, name="B", ports={"flow": "along"}),
            pipe([(4, 3, 2), (8, 3, 2)], shape, cls, name="C", ports={"flow": "along"}))
        n = self.named(model)
        run(model, fit("bend", n["A"].GlobalId, n["B"].GlobalId, radius=0.15, name="F"), fit("bend", n["B"].GlobalId, n["C"].GlobalId, radius=0.15, name="G"))
        self.meet(model)
        return model, self.named(model)


class FittingTest(Case):
    def test_a_cross(self):
        for schema in SCHEMAS:
            for shape in (TUBE, {"profile": "circle", "radius": 0.05}):
                with self.subTest(schema, profile=shape["profile"]):
                    model, cls = house(schema), cls_of(schema)
                    run(model, pipe([(0, 9, 2), (6, 9, 2)], shape, cls), pipe([(3, 9.3, 2), (3, 11, 2)], shape, cls), fit("tee", "new-1", "new-2"))  # full ones too
                    cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], shape, cls), pipe([(3, 0.3, 2), (3, 2, 2)], shape, cls), pipe([(3, -2, 2), (3, -0.2, 2)], dict(shape, radius=0.03), cls), fit("cross", "new-1", "new-2", "new-3", name="X"))
                    x = cs.refs["new-4"]
                    self.assertEqual(sorted(p.Name for p in cs.own_ports(x)), ["Branch", "Branch 2", "In", "Out"])
                    self.assertEqual(len(model.by_type("IfcRelConnectsPorts")), 3 + 4)
                    self.assertGreater(volume(x), 0.0001)
                    if schema != "IFC2X3":
                        self.assertEqual((x.is_a(), x.PredefinedType), ("IfcPipeFitting", "CROSS" if "CROSS" in str(core._ifc_enum_items(cs.check_class("IfcPipeFitting"))) else "JUNCTION"))
                    self.assertEqual(core.ChangeSet(model).joint_kind(x), "cross")
                    self.meet(model)
        model = house("IFC4")
        run(model, pipe([(0, 0, 2), (6, 0, 2)], name="R"), pipe([(3, 0.3, 2), (3, 2, 2)], name="P"), pipe([(3.4, -2, 2), (3.4, -0.2, 2)], name="Q"))
        n = self.named(model)
        refused(self, model, "a cross needs them to meet it at one point", fit("cross", n["R"].GlobalId, n["P"].GlobalId, n["Q"].GlobalId))

    def test_a_cap(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                cs = run(model, fit("cap", n["A"].GlobalId))
                cap = cs.refs["new-1"]
                self.assertAlmostEqual(volume(cap), math.pi * 0.05 ** 2 * 0.005, delta=1e-6)
                self.assertEqual(core.ChangeSet(model).joint_kind(cap), "cap")
                self.meet(model)
                refused(self, model, "has no open end", fit("cap", n["A"].GlobalId))
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 2), (6, 0, 2)], DUCT, "IfcDuctSegment"))
        d = cs.refs["new-1"].GlobalId
        refused(self, model, "two open ends", fit("cap", d))
        refused(self, model, "end is for a cap", fit("bend", d, d, end="end") if False else dict(fit("tee", d, run(model, pipe([(3, 0.3, 2), (3, 2, 2)], dict(DUCT, x=0.1, y=0.1), "IfcDuctSegment")).refs["new-1"].GlobalId), end="end"))
        run(model, fit("cap", d, end="end", length=0.01))
        self.meet(model)


class HeldTest(Case):
    def test_a_cut_shares_what_is_on_it(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                a = n["A"]
                cs = run(model, dict(box(schema, "IfcValve", "V1", (1, 0), 2.05, 0.05)), dict(box(schema, "IfcValve", "V2", (3, 0), 2.05, 0.05)))
                v = [cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId]
                if schema == "IFC2X3":
                    v = []  # it nests nothing in an element of another class
                run(model, *([{"tool": "nest_elements", "ids": v, "host": a.GlobalId}] if v else []),
                    {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCovering", "predefined_type": "INSULATION", "name": "I", "host": a.GlobalId,
                     "shape": dict(TUBE, radius=0.08, wall=0.03, path=[[0.2, 0, 2], [3.7, 0, 2]])})
                was = {g: core._cs_placement(model.by_guid(g).ObjectPlacement)[3] for g in v}
                count = len(model.by_type("IfcElement"))
                new = run(model, {"tool": "split_segment", "id": a.GlobalId, "at": 2}).refs["new-1"]
                self.assertEqual(len(model.by_type("IfcElement")), count + 2)  # the segment and its covering
                cs = core.ChangeSet(model)
                self.assertEqual([cs.nest_of(model.by_guid(g)) for g in v], [a, new][:len(v)])
                for g in v:
                    self.assertLess(math.dist(was[g], core._cs_placement(model.by_guid(g).ObjectPlacement)[3]) * cs.scale, 1e-6)
                covers = sorted(self.ends(model, c) for c in model.by_type("IfcCovering"))
                self.assertEqual([[round(p[0], 3) for p in c] for c in covers], [[0.2, 2], [2, 3.7]])
                self.meet(model)

    def test_a_covering_on_one_part(self):
        for schema in SCHEMAS:
            for span, on in (((0.5, 1.5), 0), ((2.5, 3.5), 1)):
                with self.subTest(schema, span=span):
                    model = house(schema)
                    a = run(model, pipe([(0, 0, 2), (4, 0, 2)], cls=cls_of(schema))).refs["new-1"]
                    c = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCovering", "predefined_type": "INSULATION", "host": a.GlobalId,
                                    "shape": dict(TUBE, radius=0.08, wall=0.03, path=[[span[0], 0, 2], [span[1], 0, 2]])}).refs["new-1"].GlobalId
                    new = run(model, {"tool": "split_segment", "id": a.GlobalId, "at": 2}).refs["new-1"]
                    self.assertEqual([x.GlobalId for x in model.by_type("IfcCovering")], [c])
                    self.assertEqual([p[0] for p in self.ends(model, model.by_guid(c))], list(span))
                    cs = core.ChangeSet(model)
                    self.assertEqual([len(cs.parts_of(e)) + len(cs.coverings_of(e)) for e in (a, new)], [1 - on, on])
                    self.meet(model)


class InsertTest(Case):
    def test_a_valve(self):
        for schema in SCHEMAS:
            for flows in ((None, None), ("SINK", "SOURCE"), ("SOURCE", "SINK")):
                with self.subTest(schema, flows=flows):
                    model, n = self.three(schema)
                    steps = [box(schema, "IfcValve", "V")]
                    if flows[0]:
                        steps += [{"tool": "create_port", "element": "new-1", "name": "P%d" % k, "flow_direction": f, "at": at} for k, (f, at) in enumerate(zip(flows, ([0, 0, 0], [0.1, 0, 0])))]
                    v = run(model, *steps).refs["new-1"]
                    cs = run(model, {"tool": "insert_in_segment", "id": n["B"].GlobalId, "at": 1, "element": v.GlobalId})
                    rest = cs.refs["new-1"]
                    self.assertTrue(rest.is_a("IfcFlowSegment"))
                    here = [o.id() for _, _, o in cs.flow_links(v)]
                    self.assertEqual(sorted(here), sorted([n["B"].id(), rest.id()]))
                    self.assertAlmostEqual(self.ends(model, rest)[0][1] - self.ends(model, n["B"])[1][1], 0.1, 4)
                    self.assertGreater(core._cs_placement(v.ObjectPlacement)[2][2], 0.999)
                    x = core._cs_placement(v.ObjectPlacement)[0][1]
                    self.assertAlmostEqual(x, -1 if flows[0] == "SOURCE" else 1, 6)
                    self.assertEqual(sorted(p.FlowDirection for p in cs.own_ports(v)), ["SINK", "SOURCE"])
                    self.meet(model)

    def test_standing_and_refused(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 0), (0, 0, 3)]), box("IFC4", "IfcValve", "V"), {"tool": "insert_in_segment", "id": "new-1", "at": 1.5, "element": "new-2"})
        self.assertAlmostEqual(core._cs_placement(cs.refs["new-2"].ObjectPlacement)[0][2], 1, 6)
        self.meet(model)
        model, n = self.three("IFC4")
        v = run(model, box("IFC4", "IfcValve", "V")).refs["new-1"].GlobalId
        put = lambda i, at, e, **k: dict({"tool": "insert_in_segment", "id": i, "at": at, "element": e}, **k)  # noqa: E731
        refused(self, model, "at must be from", put(n["A"].GlobalId, 0.01, v))
        refused(self, model, "element must name what is put in", put(n["A"].GlobalId, 1, n["C"].GlobalId))
        run(model, {"tool": "create_port", "element": v, "name": "One", "at": [0, 0, 0]})
        refused(self, model, "has 1 port", put(n["A"].GlobalId, 1, v))
        run(model, {"tool": "create_port", "element": v, "name": "Two", "at": [0.05, 0.06, 0]})
        refused(self, model, "do not face away from each other", put(n["A"].GlobalId, 1, v))


class ResizeTest(Case):
    def test_one_of_three(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                guids = {k: e.GlobalId for k, e in n.items()}
                cs = run(model, resize(BIG, guids["B"]))
                kinds = sorted(cs.joint_kind(f) for f in model.by_type("IfcFlowFitting"))
                self.assertEqual(kinds, ["bend", "bend", "transition", "transition"])
                run(model, resize(SMALL, guids["B"]))  # its transitions are made anew
                self.assertEqual(sorted(cs.joint_kind(f) for f in model.by_type("IfcFlowFitting")), kinds)
                self.meet(model)
                run(model, resize(BIG, guids["B"]))
                self.assertEqual({k: self.named(model)[k].GlobalId for k in guids}, guids)
                self.assertAlmostEqual(cs.section(cs.world_run(n["B"])["profile"], "")["x"], 0.08, 6)
                self.assertTrue(any("got the section 160 mm" in x for x in cs.notes), cs.notes)
                self.meet(model)
                cs = run(model, resize(TUBE, guids["B"]))  # and back: the transitions go
                self.assertEqual(sorted(cs.joint_kind(f) for f in model.by_type("IfcFlowFitting")), ["bend", "bend"])
                self.assertEqual(self.ends(model, n["B"]), [[4, 0.15, 2], [4, 2.85, 2]])
                self.meet(model)

    def test_a_transition_goes(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cls = house(schema), cls_of(schema)
                run(model, pipe([(0, 0, 2), (3, 0, 2)], name="A", cls=cls), pipe([(3.2, 0, 2), (6, 0, 2)], BIG, cls, name="B"), fit("transition", "new-1", "new-2", name="T"))
                n = self.named(model)
                run(model, resize(SMALL, n["A"].GlobalId))
                self.assertEqual(self.named(model)["T"].GlobalId, n["T"].GlobalId)
                self.meet(model)
                cs = run(model, resize(BIG, n["A"].GlobalId))
                self.assertEqual(len(model.by_type("IfcFlowFitting")), 0)
                self.assertEqual(len(cs.deleted), 1)
                self.assertEqual(self.ends(model, n["A"])[1], self.ends(model, n["B"])[0])
                self.assertEqual(len(model.by_type("IfcRelConnectsPorts")), 1)
                self.meet(model)

    def system(self, schema):
        """The three with a tee and a branch D on A, a valve in C and a boiler at its end."""
        model, n = self.three(schema)
        run(model, pipe([(2, 0.5, 2), (2, 3, 2)], SMALL, cls_of(schema), name="D"), fit("tee", n["A"].GlobalId, "new-1", name="T"), box(schema, "IfcValve", "V"),
            {"tool": "insert_in_segment", "id": n["C"].GlobalId, "at": 2, "element": "new-3"}, box(schema, "IfcBoiler", "Boiler", (8, 3), 2, 0.3), {"tool": "create_port", "element": "new-5", "name": "In", "at": [0, 0, 0]})
        cs = core.ChangeSet(model)
        end = next(p for e in model.by_type("IfcFlowSegment") for p in cs.own_ports(e) if math.dist(cs.port_place(p), [8, 3, 2]) < 0.001)
        port = cs.own_ports(self.named(model)["Boiler"])[0]
        run(model, {"tool": "connect_ports", "port": end.GlobalId, "other": port.GlobalId})
        self.meet(model)
        return model, self.named(model)

    def test_a_run_and_a_system(self):
        for schema in SCHEMAS:
            for extent, sized in (("run", 5), ("system", 6)):
                with self.subTest(schema, extent=extent):
                    model, n = self.system(schema)
                    cs = run(model, resize(BIG, n["B"].GlobalId, extent=extent, radius=0.3))
                    size = [round(cs.section(cs.world_run(e)["profile"], "")["x"], 4) for e in model.by_type("IfcFlowSegment")]
                    self.assertEqual((len(size), size.count(0.08)), (6, sized))
                    self.assertEqual(sorted(cs.joint_kind(f) for f in model.by_type("IfcFlowFitting")), ["bend", "bend", "tee"])
                    self.assertAlmostEqual(cs.round_bend(n["F"])["bend"], 0.3, 6)
                    text = " ".join(cs.notes)
                    self.assertIn("'V'", text)
                    self.assertRegex(text, "'Boiler'.*is where the run ends")
                    self.meet(model)

    def test_ducts(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cls = house(schema), cls_of(schema, "IfcDuctSegment")
                run(model, pipe([(0, 0, 2), (4, 0, 2)], DUCT, cls, name="A"), pipe([(4, 0, 2), (4, 4, 2)], DUCT, cls, name="B"), fit("bend", "new-1", "new-2", radius=0.4, name="F"), fit("cap", "new-2", name="K"))
                n = self.named(model)
                run(model, resize({"profile": "rectangle_hollow", "x": 0.5, "y": 0.25, "wall": 0.002}, n["A"].GlobalId, extent="run"))
                self.assertEqual(len(model.by_type("IfcFlowFitting")), 2)
                self.meet(model)
                refused(self, model, "cannot be made anew", resize({"profile": "rectangle_hollow", "x": 1.2, "y": 0.25, "wall": 0.002}, n["A"].GlobalId, extent="run"))
                run(model, resize({"profile": "circle_hollow", "radius": 0.2, "wall": 0.002}, n["B"].GlobalId))
                self.assertEqual(len(model.by_type("IfcFlowFitting")), 3)
                self.meet(model)

    def test_insulation_goes_with_it(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCovering", "predefined_type": "INSULATION", "name": "I", "host": n["A"].GlobalId,
                            "shape": dict(TUBE, radius=0.08, wall=0.03, path=[[0, 0, 2], [3.85, 0, 2]])})
                cs = run(model, resize(BIG, n["A"].GlobalId))
                cover = model.by_type("IfcCovering")[0]
                s = cs.section(cs.world_run(cover)["profile"], "")
                self.assertEqual([round(s[k], 5) for k in ("x", "wall")], [0.11, 0.03])
                self.assertEqual(self.ends(model, cover), self.ends(model, n["A"]))
                self.meet(model)

    def test_refusals(self):
        model, n = self.three("IFC4")
        refused(self, model, "have that section already", resize(TUBE, n["A"].GlobalId))
        refused(self, model, "radius must be at least half", resize(dict(TUBE, radius=0.2), n["A"].GlobalId, extent="run"))
        refused(self, model, "extent must be", resize(BIG, n["A"].GlobalId, extent="all"))
        refused(self, model, "ids must name pipe", resize(BIG, n["F"].GlobalId))
        refused(self, model, "takes no field outline", resize({"profile": "polygon", "outline": [[0, 0], [1, 0], [0, 1]]}, n["A"].GlobalId))


class PortSizeTest(Case):
    """The sizes in the standard's sets of the ports the core makes (P-2061, 1.104.0)."""
    PIPE, DUCT = "Pset_DistributionPortTypePipe", "Pset_DistributionPortTypeDuct"
    OLD, NEW = {"OuterDiameter": 100.0, "InnerDiameter": 90.0}, {"OuterDiameter": 160.0, "InnerDiameter": 150.0}

    def sizes(self, model, e, name=PIPE):
        """{port's name: its sizes, millimetres} of an element."""
        import ifcopenshell.util.element as el
        cs = core.ChangeSet(model)
        return {p.Name: {k: round(v * cs.scale * 1000, 4) for k, v in (el.get_pset(p, name) or {}).items() if k != "id"} for p in cs.own_ports(e)}

    def every(self, model, *names):
        n = self.named(model)
        return [s for k in names for s in self.sizes(model, n[k]).values()]

    def test_made_and_resized(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model, n = self.three(schema)
                first = [x for e in model.by_type("IfcFlowSegment") + model.by_type("IfcFlowFitting") for x in self.sizes(model, e).values()]
                self.assertTrue(first and all(x == self.OLD for x in first), first)
                run(model, resize(dict(TUBE, radius=0.08), n["A"].GlobalId))
                cs = core.ChangeSet(model)
                for f in model.by_type("IfcFlowFitting"):
                    for p, _, o in cs.flow_links(f):
                        if o.is_a("IfcFlowSegment"):
                            self.assertEqual(self.sizes(model, f)[p.Name]["OuterDiameter"], round(2000 * cs.flow_section(o)["x"], 4))
                self.assertTrue(all(x == self.NEW for x in self.every(model, "A")))
                self.assertTrue(all(x == self.OLD for x in self.every(model, "B")))
                self.assertEqual(rule_errors(model), [])

    def test_a_whole_run(self):
        model, n = self.three("IFC4")
        run(model, resize(dict(TUBE, radius=0.08), n["A"].GlobalId, extent="system"))
        got = [x for e in model.by_type("IfcFlowSegment") + model.by_type("IfcFlowFitting") for x in self.sizes(model, e).values()]
        self.assertTrue(got and all(x == self.NEW for x in got), got)

    def test_split_and_valve(self):
        model, n = self.three("IFC4")
        v = run(model, box("IFC4", "IfcValve", "V")).refs["new-1"]
        cs = run(model, {"tool": "insert_in_segment", "id": n["B"].GlobalId, "at": 1, "element": v.GlobalId})
        self.assertEqual(list(self.sizes(model, v).values()), [self.OLD] * 2)
        self.assertEqual(list(self.sizes(model, cs.refs["new-1"]).values()), [self.OLD] * 2)
        run(model, resize(dict(TUBE, radius=0.08), n["B"].GlobalId, extent="run"))
        self.assertEqual(list(self.sizes(model, v).values()), [self.OLD] * 2)  # the valve keeps its size, so the check can tell
        self.assertEqual(list(self.sizes(model, n["B"]).values()), [self.NEW] * 2)

    def test_ducts_change_form(self):
        model = house("IFC4X3")
        a = run(model, pipe([(0, 0, 2), (4, 0, 2)], DUCT, "IfcDuctSegment", ports={"flow": "along"})).refs["new-1"]
        self.assertEqual(self.sizes(model, a, self.DUCT)["End"], {"NominalWidth": 400, "NominalHeight": 200, "NominalThickness": 2})
        cs = run(model, resize({"profile": "circle", "radius": 0.1}, a.GlobalId))
        self.assertEqual(self.sizes(model, a, self.DUCT)["End"], {"NominalWidth": 200})
        told = {i for step in cs.step_log for i in step["changed"]}
        self.assertLessEqual({p.id() for p in cs.own_ports(a)}, told)  # a port that lost its height is told of (1.125.0)
        run(model, {"tool": "edit_element", "id": a.GlobalId, "shape": {"profile": "rectangle_hollow", "x": 0.3, "y": 0.2, "wall": 0.001}})
        self.assertEqual(self.sizes(model, a, self.DUCT)["Start"], {"NominalWidth": 300, "NominalHeight": 200, "NominalThickness": 1})
        self.assertEqual(rule_errors(model), [])

    def test_a_type_and_another_ones_nominal_size(self):
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "define_type", "kind": "pipe_segment", "name": "DN 90", "predefined_type": "RIGIDSEGMENT", "material": "Copper", "profile": TUBE})
                t, u = cs.refs["new-1"], cs.scale
                e = run(model, pipe([(0, 0), (3, 0)], {"profile": "type"}, type=t.GlobalId, ports={"flow": "along"})).refs["new-1"]
                self.assertEqual(self.sizes(model, e)["End"], self.OLD)
                run(model, {"tool": "edit_type", "id": t.GlobalId, "profile": dict(TUBE, radius=0.08)})
                self.assertEqual(self.sizes(model, e), {"Start": self.NEW, "End": self.NEW})
                run(model, {"tool": "set_properties", "ids": [p.GlobalId for p in cs.own_ports(e)], "pset": self.PIPE, "properties": {"NominalDiameter": 0.15 / u}})
                notes = run(model, {"tool": "edit_type", "id": t.GlobalId, "profile": TUBE}).notes
                self.assertEqual(self.sizes(model, e)["End"], dict(self.OLD, NominalDiameter=150))
                self.assertIn("keeps NominalDiameter in", " ".join(notes))

    def test_another_ones_value_stays(self):
        model, n = self.three("IFC4")
        cs = core.ChangeSet(model)
        port = cs.own_ports(n["A"])[0]
        run(model, {"tool": "set_properties", "ids": [port.GlobalId], "pset": self.PIPE, "properties": {"OuterDiameter": 0.11 / cs.scale}})
        cs = run(model, resize(dict(TUBE, radius=0.08), n["A"].GlobalId))
        self.assertEqual(self.sizes(model, n["A"])[port.Name], {"OuterDiameter": 110, "InnerDiameter": 150})
        self.assertRegex(" ".join(cs.notes), "keeps OuterDiameter in Pset_DistributionPortTypePipe")

    def bare(self, model):
        """The model with its ports as they were made before 1.104.0, without sizes, and what they said: {port's GlobalId: its sizes}."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        said = {}
        for p in model.by_type("IfcDistributionPort"):
            for name in (self.PIPE, self.DUCT):
                s = el.get_pset(p, name)
                if s:
                    said[p.GlobalId] = {k: v for k, v in s.items() if k != "id"}
                    ifcopenshell.api.pset.remove_pset(model, product=p, pset=model.by_id(s["id"]))
        return said

    def test_given_to_old_ports(self):
        """set_port_sizes gives a segment's and a bend's ports all they had, and another fitting's what its body shows (1.105.0)."""
        import ifcopenshell.util.element as el
        outer = ("OuterDiameter", "NominalWidth", "NominalHeight")
        for schema, shape, cls in (("IFC4", TUBE, "IfcPipeSegment"), ("IFC4X3", TUBE, "IfcPipeSegment"), ("IFC4", DUCT, "IfcDuctSegment")):
            with self.subTest(schema, cls=cls):
                model = house(schema)
                small = dict(shape, radius=0.03, wall=0.003) if "radius" in shape else dict(shape, x=0.2, y=0.1)
                run(model, pipe([(0, 0, 2), (6, 0, 2)], shape, cls, name="A"), pipe([(3, 0, 2), (3, 3, 2)], small, cls, name="B"), pipe([(6, 0, 2), (6, 4, 2)], shape, cls, name="C"),
                    pipe([(6, 5, 2), (6, 8, 2)], small, cls, name="D"), fit("bend", "new-1", "new-3"), fit("transition", "new-3", "new-4"), fit("tee", "new-1", "new-2"), fit("cap", "new-4"))
                said = self.bare(model)
                cs = run(model, {"tool": "set_port_sizes", "ids": None})
                self.assertGreater(len(said), 12)
                self.assertIn("%d ports got their sizes" % len(said), cs.notes)
                for p in model.by_type("IfcDistributionPort"):
                    owner, name = cs.port_owner(p), self.PIPE if cls == "IfcPipeSegment" else self.DUCT
                    got, want = {k: v for k, v in (el.get_pset(p, name) or {}).items() if k != "id"}, said[p.GlobalId]
                    whole = owner.is_a("IfcFlowSegment") or cs.round_bend(owner) is not None
                    want = want if whole else {k: v for k, v in want.items() if k in outer}
                    self.assertEqual({k: round(v, 6) for k, v in got.items()}, {k: round(v, 6) for k, v in want.items()}, cs.port_label(p))
                self.assertEqual(rule_errors(model), [])
                self.assertRegex(" ".join(run(model, {"tool": "set_port_sizes", "ids": None}).notes), "none of the [0-9]+ ports lacks a size")
                refused(self, model, "ids must be a list", {"tool": "set_port_sizes", "ids": []})

    def test_what_does_not_fit_is_not_said_to(self):
        model, n = self.three("IFC4")
        run(model, {"tool": "edit_element", "id": n["A"].GlobalId, "shape": {"profile": "circle_hollow", "radius": 0.07, "wall": 0.005}})
        self.bare(model)
        cs = core.ChangeSet(model)
        port = cs.own_ports(n["B"])[0]
        run(model, {"tool": "set_properties", "ids": [port.GlobalId], "pset": self.PIPE, "properties": {"OuterDiameter": 0.11 / cs.scale}})
        cs = run(model, {"tool": "set_port_sizes"})
        self.assertEqual(list(self.sizes(model, n["F"]).values()), [self.OLD] * 2)
        self.assertEqual({x["OuterDiameter"] for x in self.sizes(model, n["A"]).values()}, {140})
        self.assertEqual(self.sizes(model, n["B"])[port.Name], {"OuterDiameter": 110})
        self.assertRegex(" ".join(cs.notes), "says another OuterDiameter in Pset_DistributionPortTypePipe than its drawing does")
        refused(self, model, "ids must name ports", {"tool": "set_port_sizes", "ids": [model.by_type("IfcBuildingStorey")[0].GlobalId]})
        refused(self, house("IFC2X3"), "IFC2X3's ports have no set", {"tool": "set_port_sizes"})

    def test_create_port(self):
        model = house("IFC4")
        cs = run(model, pipe([(0, 0, 2), (4, 0, 2)]), *({"tool": "create_port", "element": "new-1", "name": k, "predefined_type": kind, "at": at} for k, kind, at in (
            ("End", "PIPE", [4, 0, 0]), ("Side", "PIPE", [2, 0.05, 0]), ("Odd", None, [0, 0, 0]))))
        self.assertEqual(self.sizes(model, cs.refs["new-1"]), {"End": self.OLD, "Side": {}, "Odd": {}})
        old = self.three("IFC2X3")[0]
        self.assertFalse([p for p in old.by_type("IfcPropertySet") if str(p.Name).startswith("Pset_DistributionPort")])
        self.assertEqual(rule_errors(model), [])


class FallTest(Case):
    def heights(self, model, *names):
        n = self.named(model)
        return [[p[2] for p in self.ends(model, n[k])] for k in names]

    def test_three_with_bends(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                guids = {k: e.GlobalId for k, e in n.items()}
                cs = run(model, fall(10, ids=[guids[k] for k in "ABC"]))  # C flows out
                a, b, c = self.heights(model, "A", "B", "C")
                self.assertEqual(c[1], 2)
                self.assertAlmostEqual(a[0], 2 + 0.01 * 11, 4)
                self.assertAlmostEqual(c[0], 2 + 0.01 * (4 - 0.15), 3)
                self.assertTrue(any("the fall is 10 per mille" in x and "from 2.000 to 2.110 m" in x for x in cs.notes), cs.notes)
                self.assertEqual({k: self.named(model)[k].GlobalId for k in guids}, guids)
                self.meet(model)
                refused(self, model, "falls so already", fall(10, outlet=guids["C"]))
                run(model, fall(0, outlet=guids["C"]))
                self.assertEqual([self.ends(model, n[k]) for k in "A"], [[[0, 0, 2], [3.85, 0, 2]]])
                self.meet(model)

    def test_with_transitions_beside_the_bends(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                run(model, resize(BIG, n["B"].GlobalId))
                run(model, fall(15, outlet=n["C"].GlobalId))
                self.assertAlmostEqual(self.heights(model, "A")[0][0], 2 + 0.015 * 11, 3)
                self.meet(model)

    def test_a_system(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = ResizeTest.system(self, schema)
                before = self.ends(model, n["D"])
                run(model, fall(20, outlet=n["Boiler"].GlobalId))
                self.meet(model)
                self.assertAlmostEqual(max(self.ends(model, e)[0][2] for e in model.by_type("IfcFlowSegment") if e.Name == "A"), 2.22, 3)  # A is in two parts
                self.assertAlmostEqual(self.ends(model, n["D"])[1][2], 2 + 0.02 * (4 + 3 + 2 + 3), 3)
                self.assertNotEqual(before, self.ends(model, n["D"]))

    def test_a_riser_takes_it_up(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cls = house(schema), cls_of(schema)
                run(model, pipe([(0, 0, 0.5), (5, 0, 0.5)], name="A", cls=cls), pipe([(0, 0, 0.5), (0, 0, 3)], name="R", cls=cls), pipe([(0, 0, 3), (0, 4, 3)], name="U", cls=cls),
                    fit("bend", "new-1", "new-2", radius=0.15, name="F"), fit("bend", "new-2", "new-3", radius=0.15, name="G"))
                n = self.named(model)
                cs = core.ChangeSet(model)
                out = next(p for p in cs.own_ports(n["A"]) if math.dist(cs.port_place(p), [5, 0, 0.5]) < 0.001) if len(cs.own_ports(n["A"])) > 1 else n["A"]
                was = self.ends(model, n["U"])
                run(model, fall(10, outlet=out.GlobalId))
                self.assertEqual(self.ends(model, n["U"]), was)
                self.assertAlmostEqual(self.heights(model, "A")[0][0], 0.55, 2)
                self.meet(model)
                run(model, fall(10, outlet=out.GlobalId, ids=[n[k].GlobalId for k in "ARU"]))
                self.assertAlmostEqual(self.ends(model, n["U"])[1][2], 3.04, 3)
                self.meet(model)

    def test_refusals(self):
        model, n = self.three("IFC4")
        ids = [n[k].GlobalId for k in "ABC"]
        refused(self, model, "'B' would have to go along, and it is not named", fall(10, ids=[ids[0], ids[2]], outlet=ids[2]))
        refused(self, model, "and it is not named", fall(10, ids=[ids[2]]))
        refused(self, model, "give outlet", fall(10))
        lone = run(model, pipe([(0, 8, 2), (4, 8, 2)])).refs["new-1"].GlobalId
        refused(self, model, "is not connected to the outlet through the segments named", fall(10, ids=ids + [lone], outlet=ids[2]))
        refused(self, model, "outlet must name a port of a segment", fall(10, outlet=n["F"].GlobalId))
        refused(self, model, "per_mille must be", fall(200, ids=ids))
        run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 2", "elevation": 2.1}], "grid": None})
        refused(self, model, "go through the floor of", fall(10, ids=ids))
        model, n = ResizeTest.system(self, "IFC4")
        cs = core.ChangeSet(model)
        start = next(p for p in cs.own_ports(n["A"]) if cs.port_end(cs.world_run(n["A"]), p) == 0)
        refused(self, model, "'Boiler'", fall(10, outlet=start.GlobalId))
        refused(self, model, "the outlet is reached by the branch", fall(10, outlet=n["D"].GlobalId))


class PortTest(Case):
    def test_many_at_once(self):
        """create_port and connect_ports in create_elements (P-1756)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, *[pipe([(k, 0, 2), (k + 1, 0, 2)], cls=cls_of(schema)) for k in range(4)])
                pipes = [cs.refs["new-%d" % k].GlobalId for k in range(1, 5)]
                run(model, {"tool": "create_group", "ifc_class": "IfcSystem", "name": "S1", "ids": pipes[:2]}, {"tool": "create_group", "ifc_class": "IfcSystem", "name": "S2", "ids": pipes[2:]})
                cs = run(model, {"tool": "create_elements", "operation": "create_port", "common": {"at": [0, 0, 0]}, "items": [x for g in pipes for x in (
                    {"element": g, "name": "In", "flow_direction": "SINK"}, {"element": g, "name": "Out", "flow_direction": "SOURCE", "at": [1, 0, 0]})]},
                         {"tool": "create_elements", "operation": "connect_ports", "items": [{"port": "new-%d" % k, "other": "new-%d" % (k + 1)} for k in (2, 4, 6)]})
                self.assertEqual(len(cs.refs), 8)
                self.assertEqual(len(model.by_type("IfcRelConnectsPorts")), 3)
                self.assertEqual(len([n for n in cs.notes if "different systems" in n]), 1)
                if schema != "IFC2X3":
                    self.assertEqual(len([r for r in model.by_type("IfcRelNests")]), 4)
                self.meet(model)

    def test_the_back_of_a_pan(self):
        """A port on a flat side of an extruded body that is no run faces out of that side (found with the mode's M2, 1.89.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cls = "IfcFlowTerminal" if schema == "IFC2X3" else "IfcSanitaryTerminal"
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "at": [2, 2], "shape": {"profile": "polygon", "outline": [[-0.18, 0], [0.18, 0], [0.18, 0.4], [0, 0.65], [-0.18, 0.4]], "depth": 0.42}},
                         {"tool": "create_port", "element": "new-1", "name": "In", "flow_direction": "SINK", "at": [0, 0, 0.21]}, {"tool": "create_port", "element": "new-1", "name": "In 2", "flow_direction": "SINK", "at": [0.1, 0, 0.21]})
                for r in ("new-2", "new-3"):
                    self.assertEqual([round(c, 6) + 0.0 for c in core._cs_placement(cs.refs[r].ObjectPlacement)[2]], [0, 1, 0])


if __name__ == "__main__":
    unittest.main()
