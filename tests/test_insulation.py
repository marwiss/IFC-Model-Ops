# SPDX-License-Identifier: AGPL-3.0-or-later
"""Insulation round pipes, ducts and their fittings, and the free space an element needs, 1.92.0, catalogue 1.80.0."""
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
from test_networks import BIG, Case, box, fall, fit, resize  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_pipes import DUCT, TUBE, cls_of, pipe, volume  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

T = 0.03


def ring(r, t=T):
    return math.pi * ((r + t) ** 2 - r ** 2)


def insulate(*ids, **more):
    return dict({"tool": "create_coverings", "ids": list(ids), "predefined_type": "INSULATION", "thickness": T}, **more)


class InsulationTest(Case):
    def cover(self, model, e):
        cs = core.ChangeSet(model)
        got = cs.insulations(e)
        self.assertEqual(len(got), 1, cs.full_label(e))
        return got[0]

    def around(self, model, e, r=0.05, t=T):
        """The insulation of a segment lies round the whole of it, t thick."""
        cs, c = core.ChangeSet(model), self.cover(model, e)
        a, b = cs.world_run(c), cs.world_run(e)
        self.assertLess(max(math.dist(p, q) for p, q in zip(a["pts"], b["pts"])), 1e-6)
        self.assertAlmostEqual(volume(c), ring(r, t) * b["length"], delta=0.02 * ring(r, t) * b["length"])
        self.assertAlmostEqual(cs.width_of(c), t, places=6)
        self.assertAlmostEqual(cs.parameters(c)["thickness"], t, places=6)
        return c

    def test_a_run_with_bends(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                cs = run(model, insulate(*(n[k].GlobalId for k in "AFBGC")))
                self.assertEqual([cs.insulated(cs.refs["new-%d" % (i + 1)]).Name for i in range(5)], list("AFBGC"))
                for k in "ABC":
                    self.around(model, n[k])
                self.assertAlmostEqual(volume(self.cover(model, n["F"])), ring(0.05) * 0.15 * math.pi / 2, delta=1e-4)
                self.assertEqual(rule_errors(model), [])
                refused(self, model, "has insulation already", insulate(n["B"].GlobalId))
                was = {k: self.cover(model, n[k]).GlobalId for k in "AFBGC"}
                run(model, {"tool": "update_coverings", "ids": [was["A"], n["F"].GlobalId], "thickness": 0.05})
                self.around(model, n["A"], t=0.05)
                self.assertAlmostEqual(volume(self.cover(model, n["F"])), ring(0.05, 0.05) * 0.15 * math.pi / 2, delta=2e-4)
                self.assertTrue(any("already" in x for x in run(model, {"tool": "update_coverings", "ids": [was["B"]], "thickness": T}).notes))
                run(model, resize(BIG, *(n[k].GlobalId for k in "ABC")))  # segments and bends alike
                self.around(model, n["B"], 0.08)
                self.assertAlmostEqual(volume(self.cover(model, n["G"])), ring(0.08) * 0.15 * math.pi / 2, delta=2e-4)
                self.assertEqual({k: self.cover(model, n[k]).GlobalId for k in "AFBGC"}, was)
                run(model, {"tool": "transform_elements", "ids": [n[k].GlobalId for k in "AFBGC"], "dx": 1.0, "dy": 0, "dz": 0.2})
                self.around(model, n["B"], 0.08)
                self.assertEqual(rule_errors(model), [])

    def test_a_tee_a_transition_and_a_cap(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cls = house(schema), cls_of(schema)
                run(model, pipe([(0, 0, 2), (6, 0, 2)], TUBE, cls, name="R"), pipe([(3, 0.4, 2), (3, 2, 2)], TUBE, cls, name="P"), pipe([(6.4, 0, 2), (9, 0, 2)], BIG, cls, name="Q"))
                n = self.named(model)
                run(model, fit("tee", n["R"].GlobalId, n["P"].GlobalId, name="T"), fit("cap", n["P"].GlobalId, end="end", length=0.01, name="K"))
                last = next(e for e in model.by_type("IfcFlowSegment") if e.Name == "R" and e.id() != n["R"].id())
                run(model, fit("transition", last.GlobalId, n["Q"].GlobalId, name="X"))
                n = dict(self.named(model), R=n["R"])
                cs = run(model, insulate(*(n[k].GlobalId for k in "TXK")))
                self.assertEqual(rule_errors(model), [])
                self.assertEqual([c.Name for c in (cs.refs["new-1"], cs.refs["new-2"])], ["Insulation"] * 2)
                cap, x, tee = (volume(self.cover(model, n[k])) for k in "KXT")
                self.assertAlmostEqual(cap, ring(0.05) * 0.01 + math.pi * 0.08 ** 2 * T, delta=2e-5)
                self.assertAlmostEqual(x, 0.4 * (ring(0.05) + ring(0.08)) / 2, delta=3e-4)
                long = math.dist(*(cs.port_place(p[0]) for p in cs.straight_links(cs.flow_links(n["T"]))[:2]))
                self.assertGreater(tee, ring(0.05) * long * 0.8)
                self.assertLess(tee, ring(0.05) * long * 2.0)
                run(model, resize(BIG, n["R"].GlobalId, last.GlobalId, n["P"].GlobalId, extent="run"))  # the tee is anew, the transition is gone
                self.assertGreater(volume(self.cover(model, n["T"])), 1.2 * tee)
                self.assertGreater(volume(self.cover(model, n["K"])), 1.2 * cap)
                self.assertEqual(rule_errors(model), [])

    def test_a_cross_and_ducts(self):
        model = house("IFC4")
        cls = "IfcDuctSegment"
        run(model, pipe([(0, 0, 2), (6, 0, 2)], DUCT, cls, name="R"), pipe([(3, 0.5, 2), (3, 2, 2)], dict(DUCT, x=0.1, y=0.1), cls, name="P"), pipe([(3, -2, 2), (3, -0.5, 2)], dict(DUCT, x=0.1, y=0.1), cls, name="Q"))
        n = self.named(model)
        run(model, fit("cross", n["R"].GlobalId, n["P"].GlobalId, n["Q"].GlobalId, name="X"))
        x = self.named(model)["X"]
        run(model, insulate(x.GlobalId, n["P"].GlobalId))
        self.assertGreater(volume(self.cover(model, x)), 0.001)
        s = core.ChangeSet(model).section(core.ChangeSet(model).world_run(n["P"])["profile"], "")
        long = core.ChangeSet(model).world_run(n["P"])["length"]
        self.assertAlmostEqual(volume(self.cover(model, n["P"])), 4 * long * ((s["x"] + T) * (s["y"] + T) - s["x"] * s["y"]), places=5)
        self.assertEqual(rule_errors(model), [])

    def test_a_resized_part_gets_an_insulated_transition(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                run(model, insulate(*(n[k].GlobalId for k in "AFBGC")))
                had = {e.id() for e in model.by_type("IfcFlowFitting")}
                run(model, resize(BIG, n["B"].GlobalId))
                new = [e for e in model.by_type("IfcFlowFitting") if e.id() not in had]
                self.assertTrue(new)
                for e in new:
                    self.cover(model, e)
                self.around(model, n["B"], 0.08)
                self.assertEqual(rule_errors(model), [])

    def test_a_fall(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, n = self.three(schema)
                run(model, insulate(*(n[k].GlobalId for k in "AFBGC")))
                cs = run(model, fall(10, outlet=n["C"].GlobalId))
                self.assertFalse([x for x in cs.notes if "keeps its form" in x])
                for k in "ABC":
                    self.around(model, n[k])
                f = core.ChangeSet(model)
                self.assertLess(math.dist(f.world_run(self.cover(model, n["F"]))["pts"][1], f.world_run(n["F"])["pts"][1]), 1e-5)
                self.assertEqual(rule_errors(model), [])

    def test_a_type(self):
        for schema in ("IFC2X3", "IFC4"):
            with self.subTest(schema):
                model, n = self.three(schema)
                cs = run(model, {"tool": "define_type", "kind": "covering", "name": "Wool 40", "predefined_type": "INSULATION", "layers": [{"material": "Mineral wool", "thickness": 0.04}]},
                         insulate(n["A"].GlobalId, type="new-1", thickness=None))
                self.assertEqual(cs.refs["new-2"].Name, "Wool 40")
                self.around(model, n["A"], t=0.04)
                refused(self, model, "from the layers of its type", {"tool": "update_coverings", "ids": [n["A"].GlobalId], "thickness": 0.05})
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model, n = self.three("IFC4")
        slab = model.by_type("IfcSlab")[0].GlobalId if model.by_type("IfcSlab") else run(model, {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [4, 0], [4, 4], [0, 4]], "thickness": 0.2}).refs["new-1"].GlobalId
        refused(self, model, "leave side null", insulate(n["A"].GlobalId, side="top"))
        refused(self, model, "has no insulation to update", {"tool": "update_coverings", "ids": [n["A"].GlobalId], "thickness": 0.05})
        cs = run(model, insulate(slab, n["A"].GlobalId))  # a slab and a pipe in one step
        self.assertEqual(len([r for r in cs.refs if r.startswith("new-")]), 2)
        refused(self, model, "thickness is for insulation round pipes", {"tool": "update_coverings", "ids": [cs.refs["new-1"].GlobalId], "thickness": 0.05})
        v = run(model, box("IFC4", "IfcValve", "V")).refs["new-1"].GlobalId
        refused(self, model, "is not a slab", insulate(v))
        refused(self, model, "cannot get insulation 300 mm thick", insulate(n["F"].GlobalId, thickness=0.3))


class ClearanceTest(unittest.TestCase):
    BOX = {"x": 0.8, "y": 1.0, "depth": 2.0, "at": [0.05, -0.75, 0.1]}

    def test_a_space(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                b = run(model, box(schema, "IfcBoiler", "VP1", (2, 2), 0.0, 0.6)).refs["new-1"].GlobalId
                step = {"tool": "set_clearance", "id": b, "box": self.BOX, "name": "Service"}
                if schema == "IFC2X3":
                    refused(self, model, "IFC2X3 has no Clearance", step)
                    continue
                was = volume(model.by_guid(b))
                cs = run(model, step)
                self.assertEqual(cs.clearance_of(model.by_guid(b)), {"box": self.BOX, "name": "Service"})
                self.assertEqual(cs.parameters(model.by_guid(b))["clearance"]["box"], self.BOX)
                rep = next(r for r in model.by_guid(b).Representation.Representations if r.RepresentationIdentifier == "Clearance")
                self.assertEqual((rep.ContextOfItems.ContextIdentifier, rep.RepresentationType, len(model.by_type("IfcShapeAspect"))), ("Clearance", "SweptSolid", 1))
                self.assertAlmostEqual(volume(model.by_guid(b)), was, places=9)
                self.assertEqual(rule_errors(model), [])
                run(model, dict(step, box=dict(self.BOX, x=1.2), name=None))  # another in its place, of the same name
                self.assertEqual(core.ChangeSet(model).clearance_of(model.by_guid(b)), {"box": dict(self.BOX, x=1.2), "name": "Service"})
                self.assertEqual((len(model.by_type("IfcShapeAspect")), len([c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Clearance"])), (1, 1))
                copy = run(model, {"tool": "copy_elements", "ids": [b], "dx": 3, "dy": 0}).refs["new-1"]
                self.assertEqual(core.ChangeSet(model).clearance_of(copy)["box"]["x"], 1.2)
                run(model, dict(step, box=None, name=None))
                self.assertIsNone(core.ChangeSet(model).clearance_of(model.by_guid(b)))
                self.assertEqual(core.ChangeSet(model).clearance_of(copy)["box"]["x"], 1.2)
                self.assertEqual(rule_errors(model), [])
                refused(self, model, "has no such space", dict(step, box=None, name=None))
                refused(self, model, "box.at must be", dict(step, box=dict(self.BOX, at=[0, 0])))
                refused(self, model, "must", dict(step, box=dict(self.BOX, x=0)))


if __name__ == "__main__":
    unittest.main()
