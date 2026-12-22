# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of building services and groups (catalogue 1.48.0): elements copied with their ports and connections (P-289), in IFC2X3,
IFC4 and IFC 4.3.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}


def duct(name, x):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcMember", "name": name, "at": [x, 1], "shape": {"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 2}}


class ServicesTest(unittest.TestCase):
    def apply(self, model, *steps):
        cs = core.ChangeSet(model)
        cs.apply([dict(s) for s in steps])
        return cs

    def refused(self, model, step, why):
        with self.assertRaisesRegex(core.ModelOpsError, why):
            self.apply(model, step)

    def named(self, model, name, cls="IfcObject"):
        return next(e for e in model.by_type(cls) if e.Name == name)

    def ducts(self, schema):
        """Three ducts in a row, A connected to B through a fitting and B to C."""
        model = base_model(schema)
        self.apply(model, STOREYS, duct("A", 1), duct("B", 3), duct("C", 5), duct("Joint", 2),
                   {"tool": "change_class", "ids": ["new-1", "new-2", "new-3"], "ifc_class": "IfcFlowSegment" if schema == "IFC2X3" else "IfcDuctSegment"},
                   {"tool": "change_class", "ids": ["new-4"], "ifc_class": "IfcFlowFitting" if schema == "IFC2X3" else "IfcDuctFitting"},
                   *[{"tool": "create_port", "element": "new-%d" % n, "name": name, "flow_direction": flow, "at": [0, 0, z]}
                     for n, name, flow, z in ((1, "A out", "SOURCE", 2), (2, "B in", "SINK", 0), (2, "B out", "SOURCE", 2), (3, "C in", "SINK", 0))],
                   {"tool": "connect_ports", "port": "new-5", "other": "new-6", "realizing_element": "new-4"},
                   {"tool": "connect_ports", "port": "new-7", "other": "new-8"})
        return model


class CopyPortsTest(ServicesTest):
    def test_ports_and_connections(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                out = self.named(model, "B out")  # a port another program placed in the storey
                out.ObjectPlacement.RelativePlacement.Location.Coordinates = [3.0, 1.0, 2.0]
                out.ObjectPlacement.PlacementRelTo = self.named(model, "Plan 1").ObjectPlacement
                top = model.get_max_id()
                cs = self.apply(model, {"tool": "copy_elements", "ids": [self.named(model, n).id() for n in ("A", "B", "Joint")], "dx": 0, "dy": 5, "dz": 0})
                ports = {p.Name: p for p in model.by_type("IfcPort") if p.id() > top}
                self.assertEqual(sorted(ports), ["A out", "B in", "B out"])
                old = {p.Name: p for p in model.by_type("IfcPort") if p.id() <= top}
                for name, p in ports.items():
                    a, b = (core._cs_placement(x.ObjectPlacement)[3] for x in (old[name], p))
                    self.assertEqual([round(v - u, 6) for u, v in zip(a, b)], [0, 5, 0])
                    owner = core.ChangeSet.port_owner(p)
                    self.assertEqual([owner.Name, owner.id() > top, p.ObjectPlacement.PlacementRelTo], [name[0], True, owner.ObjectPlacement])
                self.assertEqual(len({p.GlobalId for p in model.by_type("IfcPort")}), 7)
                rels = [r for r in model.by_type("IfcRelConnectsPorts") if r.id() > top]
                self.assertEqual([(r.RelatingPort, r.RelatedPort, r.RealizingElement.Name, r.RealizingElement.id() > top) for r in rels], [(ports["A out"], ports["B in"], "Joint", True)])
                self.assertTrue(any("1 port of the copies stands open" in n for n in cs.notes), cs.notes)
                self.assertEqual(len(model.by_type("IfcRelConnectsPorts")), 3)
                self.assertEqual(rule_errors(model), [])

    def test_rows_of_copies(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                self.apply(model, {"tool": "array_elements", "ids": [self.named(model, "C").id()], "count": 3, "dx": 0, "dy": 2, "dz": 0})
                self.assertTrue(all(core.ChangeSet.port_owner(p) is not None for p in model.by_type("IfcPort")))
                self.assertEqual(sum(p.Name == "C in" for p in model.by_type("IfcPort")), 3)
                self.assertEqual(rule_errors(model), [])


if __name__ == "__main__":
    unittest.main()
