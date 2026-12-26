# SPDX-License-Identifier: AGPL-3.0-or-later
"""A whole run of pipe, duct or cable in one step (create_run), and many drawings in one, 1.148.0, catalogue 1.123.0."""
import importlib.util
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import check_catalogue  # noqa: E402
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_drawing_axes import PLAN  # noqa: E402
from test_pipes import DUCT, RING, TUBE, cls_of, ports, volume  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402


def laid(path, shape=TUBE, cls="IfcPipeSegment", **more):
    return dict({"tool": "create_run", "storey": "Plan 1", "ifc_class": cls, "path": [list(p) for p in path], "shape": shape}, **more)


class RunTest(unittest.TestCase):
    def all_linked(self, cs, parts):
        """Every port of the parts but the run's two ends is connected to one in the same place, turned as it is."""
        free = []
        for e in parts:
            for p in cs.own_ports(e):
                links = cs.port_links(p)
                if not links:
                    free.append(p)
                    continue
                r, = links
                a, b = (core._cs_placement(x.ObjectPlacement) for x in (r.RelatingPort, r.RelatedPort))
                self.assertLess(math.dist(a[3], b[3]) * cs.scale, 1e-6)
                way = 1 if r.RelatingPort.FlowDirection == "SOURCE" else -1  # without a flow each points out of its own element
                self.assertLess(math.dist(a[2], [way * c for c in b[2]]), 1e-6)
                self.assertLess(math.dist(a[0], b[0]), 1e-6)
        self.assertEqual(len(free), 2)

    def test_the_least_turn_that_gets_a_bend(self):
        """min_bend_angle is in the catalogue's limits, since the app and the server count a run's refs from its path before the model is made (P-2889).
        Another value changes which refs a saved change set names, so it is not changed without them: 0.5 stands here on purpose."""
        with open(os.path.join(os.path.dirname(HERE), "model-ops.json"), encoding="utf-8") as f:
            catalogue = json.load(f)
        limit = catalogue["limits"]["min_bend_angle"]
        self.assertEqual((limit["value"], limit["unit"], core.ChangeSet.RUN_TURN), (0.5, "deg", 0.5))
        self.assertIn("min_bend_angle", next(o for o in catalogue["operations"] if o["name"] == "create_run")["limits"])
        for angle, bends in ((0.49, 0), (0.51, 1)):
            a = math.radians(angle)
            op = laid([(0, 0, 2), (4, 0, 2), (4 + 4 * math.cos(a), 4 * math.sin(a), 2)])
            cs = run(house("IFC4"), op)
            self.assertEqual((len(cs.refs), len(cs.m.by_type("IfcPipeFitting"))), (4 + bends, bends), angle)
            self.assertEqual(check_catalogue.refs_made(op, "per_item"), len(cs.refs), angle)

    def test_a_pipe(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                more = {} if schema == "IFC2X3" else {"system_type": "HEATING"}
                cs = run(model, laid([(0, 0, 2), (4, 0, 2), (4, 3, 2), (4, 3, 0.5)], cls=cls_of(schema), bend=0.2, flow="along", name="V1", **more))
                parts = [cs.refs["new-%d" % i] for i in range(1, 6)]
                self.assertEqual(len(cs.refs), 7)
                self.assertEqual([e.is_a() for e in parts], [cls_of(schema)] * 3 + ["IfcFlowFitting" if schema == "IFC2X3" else "IfcPipeFitting"] * 2)
                self.assertEqual({e.Name for e in parts}, {"V1"})
                self.assertEqual([[[round(c, 6) for c in p] for p in cs.world_run(e)["pts"]] for e in parts[:3]],
                                 [[[0, 0, 2], [3.8, 0, 2]], [[4, 0.2, 2], [4, 2.8, 2]], [[4, 3, 1.8], [4, 3, 0.5]]])
                length = 8.5 - 4 * 0.2 + 2 * 0.2 * math.pi / 2
                self.assertAlmostEqual(sum(volume(e) for e in parts), RING * length, delta=RING * length * 0.012)
                self.all_linked(cs, parts)
                self.assertEqual({k: v[0] for k, v in ports(cs, parts[0]).items()}, {"Start": "SINK", "End": "SOURCE"})
                if schema != "IFC2X3":
                    self.assertEqual([e.PredefinedType for e in parts[3:]], ["BEND", "BEND"])
                    self.assertEqual({p.SystemType for e in parts for p in cs.own_ports(e)}, {"HEATING"})
                self.assertEqual(rule_errors(model), [])

    def test_a_duct_up_and_aside(self):
        """The section goes on round each bend as it came, also where the run starts plumb, and is said to lie on its side."""
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, laid([(0, 0, 0), (0, 0, 3), (4, 0, 3), (4, 5, 3)], DUCT, "IfcDuctSegment"), laid([(9, 0, 0), (13, 0, 0), (13, 0, 3), (13, 5, 3)], DUCT, "IfcDuctSegment"))
                first, second = ([cs.refs["new-%d" % i] for i in range(n, n + 5)] for n in (1, 8))
                for parts in (first, second):
                    self.all_linked(cs, parts)
                x = lambda e: [round(abs(c), 6) for c in cs.world_run(e)["x"]]  # noqa: E731
                self.assertEqual([x(e) for e in first[:3]], [[0, 1, 0], [0, 1, 0], [1, 0, 0]])
                self.assertEqual([x(e) for e in second[:3]], [[0, 1, 0], [0, 1, 0], [0, 0, 1]])
                self.assertEqual([n for n in cs.notes if "on its side" in n], ["the run turns both in height and sideways, so its section lies on its side on stretch 3: its x stands up there"])
                self.assertEqual(rule_errors(model), [])

    def test_a_point_in_a_line_and_a_turned_storey(self):
        model = house("IFC4")
        storey, = [s for s in model.by_type("IfcBuildingStorey") if s.Name == "Plan 1"]
        storey.ObjectPlacement.RelativePlacement.RefDirection = model.createIfcDirection((0.0, 1.0, 0.0))
        if storey.ObjectPlacement.RelativePlacement.Axis is None:
            storey.ObjectPlacement.RelativePlacement.Axis = model.createIfcDirection((0.0, 0.0, 1.0))
        cs = run(model, laid([(0, 0, 1), (2, 0, 1), (4, 0, 1), (4, 0, 3), (4, 2, 3)], DUCT, "IfcDuctSegment"))
        self.assertEqual(len(cs.refs), 8)
        self.all_linked(cs, [cs.refs["new-%d" % i] for i in range(1, 7)])
        self.assertEqual(rule_errors(model), [])

    def test_types(self):
        model = house("IFC4")
        cs = run(model, {"tool": "define_type", "kind": "pipe_segment", "name": "CU 54", "predefined_type": "RIGIDSEGMENT", "material": "Copper", "profile": dict(TUBE, section="54x1,5")},
                 {"tool": "create_type", "name": "CU bend", "ifc_class": "IfcPipeFittingType", "predefined_type": "BEND"},
                 laid([(0, 0), (3, 0), (3, 2)], {"profile": "type"}, type="new-1", bend_type="new-2"))
        import ifcopenshell.util.element as el
        self.assertEqual([el.get_type(cs.refs["new-%d" % i]).Name for i in (3, 4, 5)], ["CU 54", "CU 54", "CU bend"])
        self.assertAlmostEqual(cs.world_run(cs.refs["new-3"])["length"], 3 - 0.15, 6)  # 1.5 times the 0.1 m across
        self.assertEqual(rule_errors(model), [])

    def test_between_two_ports(self):
        """The run takes its flow and system from the port it begins at, and is connected at both ends in the same change set."""
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                box = lambda x, y: {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBoiler", "at": [x, y], "shape": {"profile": "rectangle", "x": 1, "y": 1, "depth": 1}}  # noqa: E731
                cs = run(model, box(0, 0), box(6, 4), {"tool": "create_port", "element": "new-1", "name": "Out", "flow_direction": "SOURCE", "predefined_type": "PIPE", "system_type": "HEATING", "at": [0.5, 0, 0.6]},
                         {"tool": "create_port", "element": "new-2", "name": "In", "flow_direction": "SINK", "predefined_type": "PIPE", "at": [-0.5, 0, 0.6]},
                         laid([(0.5, 0, 0.6), (3, 0, 0.6), (3, 4, 0.6), (5.5, 4, 0.6)], from_port="new-3", to_port="new-4"))
                parts = [cs.refs["new-%d" % i] for i in range(5, 10)]
                self.assertEqual([p.FlowDirection for p in cs.own_ports(parts[0])], ["SINK", "SOURCE"])
                self.assertEqual({p.SystemType for e in parts for p in cs.own_ports(e)}, {"HEATING"})
                self.assertTrue(all(cs.port_links(p) for e in parts for p in cs.own_ports(e)))
                self.assertEqual([len(cs.port_links(cs.refs[r])) for r in ("new-3", "new-4")], [1, 1])
                self.assertEqual(rule_errors(model), [])
                refused(self, model, "the path begins 0.1 m from port", laid([(0.6, 0, 0.6), (3, 0, 0.6)], from_port=cs.refs["new-3"].GlobalId))
                refused(self, model, "is connected to", laid([(0.5, 0, 0.6), (3, 0, 0.6)], from_port=cs.refs["new-3"].GlobalId))
                refused(self, model, "to_port must name a port", laid([(0.6, 0, 0.6), (3, 0, 0.6)], to_port=cs.refs["new-1"].GlobalId))

    def test_joined_in_the_same_change_set(self):
        """A branch off a segment and something at an end, both named by the run's refs in the steps after it."""
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, laid([(0, 0, 2), (4, 0, 2), (4, 3, 2)], bend=0.2, flow="along", system_type="HEATING"),
                         laid([(2, -2, 2), (2, -0.5, 2)], {"profile": "circle_hollow", "radius": 0.03, "wall": 0.003}, flow="against", system_type="HEATING"),
                         {"tool": "create_fitting", "kind": "tee", "segments": ["new-1", "new-6"]},
                         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcSpaceHeater", "at": [4, 3.5], "z": 1.5, "shape": {"profile": "rectangle", "x": 1, "y": 1, "depth": 1}},
                         {"tool": "create_port", "element": "new-10", "name": "In", "flow_direction": "SINK", "predefined_type": "PIPE", "system_type": "HEATING", "at": [0, -0.5, 0.5]},
                         {"tool": "connect_ports", "port": "new-5", "other": "new-11"})
                self.assertEqual([cs.refs["new-%d" % i].is_a() for i in range(1, 12)], ["IfcPipeSegment"] * 2 + ["IfcPipeFitting"] + ["IfcDistributionPort"] * 2 + ["IfcPipeSegment"]
                                 + ["IfcDistributionPort"] * 2 + ["IfcPipeFitting", "IfcSpaceHeater", "IfcDistributionPort"])
                self.assertEqual([p.FlowDirection for p in (cs.refs["new-4"], cs.refs["new-5"])], ["SINK", "SOURCE"])
                self.assertEqual(len(cs.port_links(cs.refs["new-5"])), 1)
                self.assertTrue({"new-4", "new-5"} <= {r.get("ref") for r in cs.created})
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        n = len(list(model))
        refused(self, model, "the bends do not fit between points 2 and 3 of path: they are 0.3 m apart, and the bends take 0.4 m and need 0.01 m straight between them; move the points apart, or give bend, the radius, at most 0.145 m",
                laid([(0, 0), (3, 0), (3, 0.3), (6, 0.3)], bend=0.2))
        refused(self, model, "between them; move the points apart", laid([(0, 0), (3, 0), (3, 0.05), (6, 0.05)]))
        refused(self, model, "bend 0.04 m is no radius for the bend at point 2 of path", laid([(0, 0), (3, 0), (3, 3)], bend=0.04))
        refused(self, model, "a bend is at most 150 degrees", laid([(0, 0), (3, 0), (0, 0.1)]))
        refused(self, model, "the path ends where it begins", laid([(0, 0), (3, 0), (3, 3), (0, 0)]))
        refused(self, model, "points 1 and 2 of path are less than", laid([(0, 0), (0, 0), (3, 3)]))
        refused(self, model, "ifc_class must be a segment", laid([(0, 0), (3, 0)], cls="IfcBeam"))
        refused(self, model, "shape must be an object with profile", laid([(0, 0), (3, 0)], {"profile": "i"}))
        refused(self, model, "the run's type has none", laid([(0, 0), (3, 0)], {"profile": "type"}))
        self.assertEqual(len(list(model)), n)


class DrawingsTest(unittest.TestCase):
    def test_many_drawings(self):
        given = {k: v for k, v in PLAN.items() if k not in ("tool", "name")}
        for schema in ("IFC4", "IFC4X3"):
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_elements", "operation": "create_drawing", "common": given, "items": [{"name": "Plan A"}, {"name": "Plan B", "target_scale": 100}]})
                self.assertEqual([(cs.refs[r].Name, cs.refs[r].ObjectType) for r in ("new-1", "new-2")], [("Plan A", "DRAWING"), ("Plan B", "DRAWING")])
                self.assertEqual(rule_errors(model), [])
        refused(self, house("IFC4"), "items[1]: ", {"tool": "create_elements", "operation": "create_drawing", "common": given, "items": [{"name": "A"}, {"name": "B", "target_scale": 0}]})


if __name__ == "__main__":
    unittest.main()
