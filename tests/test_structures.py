# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the structure operations of 1.52.0 (catalogue 1.45.0): create_group, create_port, connect_ports, add_to_assembly,
create_slab's part_of and create_element's plates, parts and fasteners, in IFC2X3, IFC4 and IFC 4.3, with their refusals, the
models written and read back, and the schemas' rules checked by IfcOpenShell.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
import importlib.util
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
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.placement as placement  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}


def column(name, at, storey="Plan 1"):
    return {"tool": "create_element", "storey": storey, "ifc_class": "IfcColumn", "name": name, "at": at,
            "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}


def raw(model, cls, name, storey=None, at=(0.0, 0.0, 0.0), **attributes):
    """An element made without the core (a distribution element in IFC2X3 has no class create_element makes), with the file's
    owner history, placed and contained in the storey when one is given."""
    owner = (model.by_type("IfcOwnerHistory") or [None])[0]
    e = model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner, Name=name, **attributes)
    if storey is not None:
        point = model.createIfcCartesianPoint([float(c) for c in at])
        e.ObjectPlacement = model.createIfcLocalPlacement(storey.ObjectPlacement, model.createIfcAxis2Placement3D(point, None, None))
        rel = next(iter(storey.ContainsElements or ()), None)
        if rel is None:
            model.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=owner, RelatingStructure=storey, RelatedElements=[e])
        else:
            rel.RelatedElements = list(rel.RelatedElements) + [e]
    return e


def terminal(model, name, at):
    """A distribution element on Plan 1: an IfcFlowTerminal in IFC2X3, an IfcSanitaryTerminal in IFC4 and later."""
    storey = next(s for s in model.by_type("IfcBuildingStorey") if s.Name == "Plan 1")
    if model.schema == "IFC2X3":
        return raw(model, "IfcFlowTerminal", name, storey, at)
    return raw(model, "IfcSanitaryTerminal", name, storey, at, PredefinedType="SINK")


def structural_member(model, name):
    """A structural curve member with the attributes each schema requires."""
    extra = {} if model.schema == "IFC2X3" else {"Axis": model.createIfcDirection([0.0, 0.0, 1.0])}
    return raw(model, "IfcStructuralCurveMember", name, PredefinedType="RIGID_JOINED_MEMBER", **extra)


def reopened(model):
    """The model written as a STEP file and read back."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "m.ifc")
        model.write(path)
        return ifcopenshell.open(path)


def world(e):
    return [round(float(v), 6) for v in (getattr(placement, "get_local_placement", None) or placement.get_placement)(e.ObjectPlacement)[:3, 3]]


def members(g):
    return sorted(o.Name for r in (g.IsGroupedBy if isinstance(g.IsGroupedBy, (list, tuple)) else [g.IsGroupedBy]) if r is not None for o in r.RelatedObjects)


class Fixture:
    def setUp(self):
        self.made = {}

    def house(self, schema):
        """Two storeys, a space, two columns, two terminals and a structural member; the change set and the model."""
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([STOREY, {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Kitchen"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Hall"},
                  column("C1", [0, 0]), column("C2", [4, 0])])
        self.t1, self.t2 = terminal(model, "Basin", (1, 1, 0.9)), terminal(model, "Sink", (3, 1, 0.9))
        self.member = structural_member(model, "Beam axis")
        return model, cs

    def refused(self, cs, op, words):
        model = cs.m
        before = model.get_max_id()
        groups = len(model.by_type("IfcGroup"))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcGroup")), groups, "a refused step makes no group")
        return before


@unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "needs IfcOpenShell")
class GroupTest(Fixture, unittest.TestCase):
    """create_group: each class in each schema, members, parents, spatial elements and origin ports as IFC allows them."""
    MADE = {"IFC2X3": {"IfcGroup", "IfcSystem", "IfcZone", "IfcStructuralAnalysisModel"},
            "IFC4": {"IfcGroup", "IfcSystem", "IfcZone", "IfcDistributionSystem", "IfcDistributionCircuit", "IfcBuildingSystem", "IfcStructuralAnalysisModel", "IfcAsset", "IfcInventory"},
            "IFC4X3_ADD2": {"IfcGroup", "IfcSystem", "IfcZone", "IfcDistributionSystem", "IfcDistributionCircuit", "IfcBuiltSystem", "IfcStructuralAnalysisModel", "IfcAsset", "IfcInventory"}}

    def test_every_class_in_every_schema(self):
        for schema in SCHEMAS:
            model, cs = self.house(schema)
            ids = {"IfcZone": ["Kitchen"], "IfcDistributionSystem": [self.t1.GlobalId], "IfcDistributionCircuit": [self.t2.GlobalId],
                   "IfcStructuralAnalysisModel": [self.member.GlobalId], "IfcGroup": [self.t1.GlobalId]}
            kitchen = next(s for s in model.by_type("IfcSpace") if s.Name == "Kitchen")
            ids["IfcZone"] = [kitchen.GlobalId]
            for cls in core.ChangeSet.GROUP_CLASSES:
                with self.subTest(schema=schema, cls=cls):
                    c1 = next(c for c in model.by_type("IfcColumn") if c.Name == "C1")
                    op = {"tool": "create_group", "ifc_class": cls, "name": "The " + cls, "ids": ids.get(cls, [c1.GlobalId])}
                    if cls in self.MADE[schema]:
                        cs.apply([op])
                        g = cs.refs["new-%d" % cs.n_created]
                        self.assertEqual((g.is_a(), g.Name), (cls, "The " + cls))
                        self.assertEqual(len(members(g)), 1)
                        if cls == "IfcStructuralAnalysisModel":
                            self.assertEqual(g.PredefinedType, "NOTDEFINED", "required")
                    else:
                        words = {"IFC2X3": "IFC2X3 requires a value, an owner, a user, a responsible person and a date of every %s" % cls if cls in ("IfcAsset", "IfcInventory") else "IFC2X3 has no %s" % cls, "IFC4": "IFC4 has no IfcBuiltSystem; make an IfcBuildingSystem",
                                 "IFC4X3_ADD2": "deprecates IfcBuildingSystem; make an IfcBuiltSystem"}[schema]
                        self.refused(cs, op, words)
            self.assertEqual(rule_errors(model), [], schema)
            self.assertEqual(cs.findings()[1], 0, schema)

    def test_zones_systems_and_round_trip(self):
        """A zone of spaces with a zone in it (a member, as zones are not hierarchical), a distribution system with a branch (a part,
        IFC4 and later), a group of groups, each serving a storey or a building as the schema relates them, written and read back."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                kitchen, hall = (next(s for s in model.by_type("IfcSpace") if s.Name == n).GlobalId for n in ("Kitchen", "Hall"))
                cs.apply([{"tool": "create_group", "ifc_class": "IfcZone", "name": "Flat 1", "long_name": None, "ids": [kitchen, hall], "spatial": "Plan 1" if schema != "IFC2X3" else None},
                          {"tool": "create_group", "ifc_class": "IfcZone", "name": "Wet rooms", "ids": [kitchen], "parent": "new-5"}])
                if schema == "IFC2X3":
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcSystem", "name": "VS1", "object_type": "HEATING", "ids": [self.t1.GlobalId], "spatial": "Building"}])
                else:
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "VS1", "predefined_type": "HEATING", "long_name": "Radiators", "spatial": "Building"},
                              {"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "VS1 north", "predefined_type": "HEATING", "ids": [self.t1.GlobalId], "parent": "new-7"}])
                cs.apply([{"tool": "create_group", "name": "Everything", "description": "for the review", "ids": ["new-5", "new-7"]}])
                self.assertEqual(rule_errors(model), [], schema)
                m = reopened(model)
                zones = {z.Name: z for z in m.by_type("IfcZone")}
                self.assertEqual(members(zones["Flat 1"]), ["Hall", "Kitchen", "Wet rooms"], "the inner zone is a member")
                self.assertEqual(members(zones["Wet rooms"]), ["Kitchen"])
                building = m.by_type("IfcBuilding")[0]
                vs1 = next(s for s in m.by_type("IfcSystem") if s.Name == "VS1")
                if schema == "IFC4X3_ADD2":
                    self.assertEqual([r.RelatingStructure.Name for r in zones["Flat 1"].ReferencedInStructures], ["Plan 1"])
                    self.assertEqual([r.RelatingStructure for r in vs1.ServicesFacilities], [building])
                    self.assertFalse(m.by_type("IfcRelServicesBuildings"), "deprecated in IFC 4.3")
                else:
                    if schema == "IFC4":
                        self.assertEqual([b.Name for r in zones["Flat 1"].ServicesBuildings for b in r.RelatedBuildings], ["Plan 1"], "a zone is a system in IFC4")
                    self.assertEqual([b for r in vs1.ServicesBuildings for b in r.RelatedBuildings], [building])
                if schema != "IFC2X3":
                    north = next(s for s in m.by_type("IfcDistributionSystem") if s.Name == "VS1 north")
                    self.assertEqual(el.get_aggregate(north), vs1, "a branch is a part of its system")
                    self.assertEqual((vs1.PredefinedType, vs1.LongName), ("HEATING", "Radiators"))
                    self.assertEqual(members(north), ["Basin"])
                everything = next(g for g in m.by_type("IfcGroup") if g.is_a() == "IfcGroup")
                self.assertEqual((members(everything), everything.Description), (["Flat 1", "VS1"], "for the review"))
                self.assertEqual(rule_errors(m), [], schema)

    def test_refusals(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                c1 = next(c for c in model.by_type("IfcColumn") if c.Name == "C1").GlobalId
                kitchen = next(s for s in model.by_type("IfcSpace") if s.Name == "Kitchen").GlobalId
                cs.apply([{"tool": "create_group", "ifc_class": "IfcZone", "name": "Flat 1", "ids": [kitchen]}])
                zone = "new-%d" % cs.n_created
                cs.apply([{"tool": "create_group", "name": "Outer", "ids": [zone]}])
                outer = "new-%d" % cs.n_created
                cases = [({"ifc_class": "IfcZone", "name": "Z", "ids": [c1]}, "cannot be a member of an IfcZone: a zone groups spaces"),
                         ({"ifc_class": "IfcSystem", "name": "S", "ids": [kitchen]}, "a system groups elements"),
                         ({"ifc_class": "IfcStructuralAnalysisModel", "name": "M", "ids": [c1]}, "structural members and connections"),
                         ({"ifc_class": "IfcZone", "name": "Flat 1", "ids": [kitchen]}, "has an IfcZone named 'Flat 1' already"),
                         ({"ifc_class": "IfcZone", "name": "Z", "ids": [kitchen], "predefined_type": "HEATING"}, "IfcZone has no PredefinedType"),
                         ({"ifc_class": "IfcSystem", "name": "S", "ids": [c1], "long_name": "Long"}, "IfcSystem has no LongName"),
                         ({"ifc_class": "IfcSystem", "name": "S", "ids": [c1], "parent": zone}, "IFC does not put an IfcSystem in the IfcZone"),
                         ({"ifc_class": "IfcZone", "name": "Z", "ids": [kitchen], "parent": c1}, "parent must name a group"),
                         ({"ifc_class": "IfcSystem", "name": "S", "ids": [c1], "spatial": "project"}, "not the project"),
                         ({"ifc_class": "IfcSystem", "name": "S", "ids": [c1], "origin_port": c1}, "origin_port is the port a distribution system"),
                         ({"ifc_class": "IfcBeam", "name": "S"}, "ifc_class must be one of"),
                         ({"name": " "}, "a group needs a name"),
                         ({"name": "G", "ids": [model.by_type("IfcProject")[0].GlobalId]}, "not the project"),
                         ({"name": "Inner", "ids": [outer], "parent": outer}, "is a group the new IfcGroup goes into"),
                         ({"name": "Inner", "ids": [zone], "parent": outer}, None)]
                if schema == "IFC2X3":
                    cases += [({"ifc_class": "IfcGroup", "name": "Empty"}, "IFC2X3 requires every group to have members"),
                              ({"ifc_class": "IfcZone", "name": "Z", "ids": [kitchen], "spatial": "Plan 1"}, "IFC2X3 relates only a system to the spatial structure")]
                else:
                    cases += [({"ifc_class": "IfcDistributionSystem", "name": "D", "ids": [c1]}, "groups distribution elements"),
                              ({"ifc_class": "IfcDistributionSystem", "name": "D", "predefined_type": "TEAPOT"}, "TEAPOT is not a PredefinedType of IfcDistributionSystem"),
                              ({"ifc_class": "IfcDistributionSystem", "name": "D", "predefined_type": "USERDEFINED"}, "USERDEFINED needs ObjectType"),
                              ({"ifc_class": "IfcDistributionSystem", "name": "D", "origin_port": c1}, "origin_port must name a port")]
                    built = cs.built_system()
                    cases += [({"ifc_class": built, "name": "B", "ids": [kitchen]}, "groups built elements")]
                if schema == "IFC4":
                    cases += [({"ifc_class": "IfcGroup", "name": "G", "spatial": "Plan 1"}, "IFC4 relates only a system to the spatial structure")]
                for op, words in cases:
                    with self.subTest(words=words):
                        if words is None:  # a group in a group whose member it is: no cycle
                            cs.apply([dict({"tool": "create_group"}, **op)])
                            continue
                        self.refused(cs, dict({"tool": "create_group"}, **op), words)
                if schema != "IFC2X3":  # an element in one distribution system of a type
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "VS1", "predefined_type": "HEATING", "ids": [self.t1.GlobalId]}])
                    self.refused(cs, {"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "VS2", "predefined_type": "HEATING", "ids": [self.t1.GlobalId]},
                                 "is in the IfcDistributionSystem 'VS1' of the type HEATING already")
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "KV1", "predefined_type": "DOMESTICCOLDWATER", "ids": [self.t1.GlobalId]}])
                self.assertEqual(rule_errors(model), [], schema)

    def test_set_group_keeps_the_spatial_element(self):
        """set_group recomputes the buildings a system serves and keeps the storey create_group gave it; in IFC4 it still makes an
        IfcBuildingSystem served by IfcRelServicesBuildings."""
        for schema in ("IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model, cs = self.house(schema)
                c1, c2 = (next(c for c in model.by_type("IfcColumn") if c.Name == n).GlobalId for n in ("C1", "C2"))
                cs.apply([{"tool": "create_group", "ifc_class": "IfcSystem", "name": "Other", "ids": [c1], "spatial": "Plan 2"},
                          {"tool": "set_group", "kind": "system", "name": "Other", "ids": [c2], "predefined_type": None, "long_name": None},
                          {"tool": "set_group", "kind": "system", "name": "Frame", "ids": [c1], "predefined_type": "LOADBEARING", "long_name": None}])
                other = next(s for s in model.by_type("IfcSystem") if s.Name == "Other")
                self.assertEqual(sorted(s.Name for s in cs.served(other)), ["Building", "Plan 2"])
                frame = next(s for s in model.by_type("IfcSystem") if s.Name == "Frame")
                self.assertEqual(frame.is_a(), "IfcBuildingSystem" if schema == "IFC4" else "IfcBuiltSystem")
                self.assertEqual(bool(frame.ServicesBuildings), schema == "IFC4")
                cs.apply([{"tool": "set_group", "kind": "system", "name": "Other", "ids": [c1, c2], "predefined_type": None, "long_name": None, "remove": True}])
                self.assertFalse([s for s in model.by_type("IfcSystem") if s.Name == "Other"])
                self.assertFalse([r for r in model.by_type("IfcRelReferencedInSpatialStructure") if not r.RelatedElements])
                self.assertEqual(rule_errors(model), [], schema)


@unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "needs IfcOpenShell")
class PortTest(Fixture, unittest.TestCase):
    """create_port and connect_ports, and ports in distribution systems, in each schema."""

    def test_ports_connected_and_read_back(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                typed = {} if schema == "IFC2X3" else {"predefined_type": "PIPE", "system_type": "DOMESTICCOLDWATER"}
                cs.apply([dict({"tool": "create_port", "element": self.t1.GlobalId, "name": "In", "flow_direction": "SINK", "at": [0.1, 0, 0.2]}, **typed),
                          dict({"tool": "create_port", "element": self.t1.GlobalId, "name": "Out", "flow_direction": "SOURCE"}, **typed),
                          dict({"tool": "create_port", "element": self.t2.GlobalId, "name": "In", "flow_direction": "SINK"}, **typed),
                          {"tool": "connect_ports", "port": "new-7", "other": "new-6"}])
                port_in, port_out, other_in = cs.refs["new-5"], cs.refs["new-6"], cs.refs["new-7"]
                self.assertEqual(world(port_in), [1.1, 1.0, 1.1], "placed relative to the element")
                self.assertEqual(world(port_out), [1.0, 1.0, 0.9], "at its origin")
                if schema != "IFC2X3":
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "KV", "predefined_type": "DOMESTICCOLDWATER",
                               "ids": [self.t1.GlobalId, "new-7"], "origin_port": "new-6"},
                              {"tool": "set_group", "kind": "system", "name": "KV2", "ids": ["new-5"], "predefined_type": "DOMESTICCOLDWATER", "long_name": None}])
                self.assertEqual(rule_errors(model), [], schema)
                self.assertEqual(cs.findings()[1], 0)
                m = reopened(model)
                t1 = m.by_guid(self.t1.GlobalId)
                if schema == "IFC2X3":
                    self.assertEqual(sorted(r.RelatingPort.Name for r in t1.HasPorts), ["In", "Out"])
                    self.assertFalse(m.by_type("IfcRelNests"))
                else:
                    [nest] = t1.IsNestedBy
                    self.assertEqual([p.Name for p in nest.RelatedObjects], ["In", "Out"], "one relationship of ports, in order")
                    self.assertFalse(m.by_type("IfcRelConnectsPortToElement"))
                    p = m.by_guid(port_in.GlobalId)
                    self.assertEqual((p.PredefinedType, p.SystemType), ("PIPE", "DOMESTICCOLDWATER"))
                    kv = next(s for s in m.by_type("IfcDistributionSystem") if s.Name == "KV")
                    self.assertEqual([r.RelatingProduct.GlobalId for r in kv.HasAssignments if r.is_a("IfcRelAssignsToProduct")], [port_out.GlobalId])
                    self.assertEqual(members(kv), ["Basin", "In"])
                [link] = m.by_type("IfcRelConnectsPorts")
                self.assertEqual((link.RelatingPort.GlobalId, link.RelatedPort.GlobalId), (port_out.GlobalId, other_in.GlobalId), "from the source to the sink")
                self.assertEqual(m.by_guid(port_in.GlobalId).FlowDirection, "SINK")
                self.assertEqual(m.by_type("IfcRelContainedInSpatialStructure")[0].RelatedElements.count(m.by_guid(port_in.GlobalId)), 0, "a port is not contained")
                self.assertEqual(rule_errors(m), [], schema)
                # taken apart, and the element deleted with its ports
                cs.apply([{"tool": "connect_ports", "port": "new-6", "other": "new-7", "remove": True}])
                self.assertFalse(model.by_type("IfcRelConnectsPorts"))
                cs.apply([{"tool": "connect_ports", "port": "new-6", "other": "new-7", "realizing_element": model.by_type("IfcColumn")[0].GlobalId}])
                self.assertEqual(model.by_type("IfcRelConnectsPorts")[0].RealizingElement, model.by_type("IfcColumn")[0])
                cs.apply([{"tool": "delete_elements", "ids": [self.t1.GlobalId], "confirm": True}])
                self.assertEqual([p.Name for p in model.by_type("IfcDistributionPort")], ["In"], "the other terminal's port alone")
                self.assertFalse(model.by_type("IfcRelConnectsPorts"))
                self.assertEqual(rule_errors(model), [], schema)

    def test_refusals(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                c1 = model.by_type("IfcColumn")[0].GlobalId
                both = {} if schema == "IFC2X3" else {"predefined_type": "DUCT"}
                cs.apply([dict({"tool": "create_port", "element": self.t1.GlobalId, "name": "A", "flow_direction": "SOURCE"}, **both),
                          dict({"tool": "create_port", "element": self.t1.GlobalId, "name": "B", "flow_direction": "SINK"}, **both),
                          dict({"tool": "create_port", "element": self.t2.GlobalId, "name": "C", "flow_direction": "SOURCE"}, **both),
                          {"tool": "create_port", "element": self.t2.GlobalId, "name": "D", "flow_direction": "SOURCEANDSINK"},
                          {"tool": "create_port", "element": self.t2.GlobalId, "name": "E", "flow_direction": "SINK"}])
                a, b, c, d, e = ("new-%d" % i for i in range(5, 10))
                cases = [({"tool": "create_port", "element": c1, "name": "X"}, "is not a distribution element"),
                         ({"tool": "create_port", "element": self.t1.GlobalId, "name": ""}, "a port needs a name"),
                         ({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "flow_direction": "UP"}, "flow_direction must be one of"),
                         ({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "at": [0, 0]}, "at must be [x, y, z]"),
                         ({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "at": [0, 0, 500]}, "at most 200 m"),
                         ({"tool": "connect_ports", "port": a, "other": b}, "both ports are on"),
                         ({"tool": "connect_ports", "port": a, "other": c}, "both ports are SOURCE"),
                         ({"tool": "connect_ports", "port": b, "other": d}, "flows both ways"),
                         ({"tool": "connect_ports", "port": a, "other": a}, "cannot be connected to itself"),
                         ({"tool": "connect_ports", "port": a, "other": c1}, "other must name a port"),
                         ({"tool": "connect_ports", "port": a, "other": e, "remove": True}, "are not connected"),
                         ({"tool": "connect_ports", "port": a, "other": e, "realizing_element": a}, "realizing_element must name an element")]
                if schema == "IFC2X3":
                    cases.append(({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "system_type": "HEATING"}, "IFC2X3's IfcDistributionPort has no PredefinedType or SystemType"))
                else:
                    cases += [({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "predefined_type": "HOSE"}, "HOSE is not a PredefinedType of IfcDistributionPort"),
                              ({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "system_type": "TEA"}, "TEA is not a SystemType of IfcDistributionPort"),
                              ({"tool": "create_port", "element": self.t1.GlobalId, "name": "X", "predefined_type": "USERDEFINED"}, "USERDEFINED needs ObjectType")]
                for op, words in cases:
                    with self.subTest(words=words):
                        ports = len(model.by_type("IfcDistributionPort"))
                        with self.assertRaises(core.ModelOpsError) as caught:
                            cs.apply([op])
                        self.assertIn(words, str(caught.exception))
                        self.assertEqual(len(model.by_type("IfcDistributionPort")), ports, "a refused step makes no port")
                cs.apply([{"tool": "connect_ports", "port": e, "other": a}])
                link = model.by_type("IfcRelConnectsPorts")[0]
                self.assertEqual((link.RelatingPort, link.RelatedPort), (cs.refs[a], cs.refs[e]), "the SOURCE relates whichever is given first")
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "connect_ports", "port": b, "other": e}])
                self.assertIn("is connected to port", str(caught.exception))
                if schema != "IFC2X3":
                    cs.apply([{"tool": "create_port", "element": self.t1.GlobalId, "name": "F", "flow_direction": "SINK", "predefined_type": "PIPE"}])
                    with self.assertRaises(core.ModelOpsError) as caught:
                        cs.apply([{"tool": "connect_ports", "port": c, "other": "new-%d" % cs.n_created}])
                    self.assertIn("of the kind DUCT", str(caught.exception))
                    cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "V1", "predefined_type": "VENTILATION", "ids": [b]}])
                    with self.assertRaises(core.ModelOpsError) as caught:
                        cs.apply([{"tool": "create_group", "ifc_class": "IfcDistributionSystem", "name": "V2", "ids": [b]}])
                    self.assertIn("a port is directly in one distribution system at most", str(caught.exception))
                self.assertEqual(rule_errors(model), [], schema)


@unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "needs IfcOpenShell")
class CompositionTest(Fixture, unittest.TestCase):
    """add_to_assembly, create_slab's part_of and create_element's plates, parts and fasteners."""

    def test_wholes_and_parts(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                cs.apply([{"tool": "create_roof", "storey": "Plan 2", "shape": "flat", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "base": 3, "thickness": 0.2},
                          {"tool": "create_slab", "storey": "Plan 2", "outline": [[6, 0], [8, 0], [8, 4], [6, 4]], "thickness": 0.2, "name": "Porch roof"},
                          {"tool": "create_slab", "part_of": "new-5", "outline": [[-2, 0], [0, 0], [0, 4], [-2, 4]], "thickness": 0.2, "name": "Side roof"},
                          {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcStair", "name": "Stair", "at": [1, 1], "z": 0, "rotation": 0,
                           "stair": {"risers": 8, "riser_height": 0.175, "tread_length": 0.27, "width": 1, "thickness": 0.2, "landing": None}},
                          {"tool": "create_slab", "part_of": "new-8", "outline": [[3.2, 1], [4.2, 1], [4.2, 2], [3.2, 2]], "thickness": 0.2, "name": "Landing"},
                          {"tool": "create_assembly", "ids": ["new-3"], "name": "Frame"},
                          {"tool": "add_to_assembly", "whole": "new-10", "ids": ["new-4"]},
                          {"tool": "add_to_assembly", "whole": "new-5", "ids": ["new-6"]},
                          {"tool": "create_element", "part_of": "new-10", "ifc_class": "IfcPlate", "predefined_type": "SHEET", "name": "Gusset", "at": [2, 0], "z": 2.5,
                           "shape": {"profile": "rectangle", "x": 0.3, "y": 0.01, "depth": 0.3}},
                          {"tool": "create_element", "part_of": "new-10", "ifc_class": "IfcMechanicalFastener", "predefined_type": "BOLT", "name": "Bolt", "at": [2, -0.1], "z": 2.6,
                           "rotation": 90, "shape": {"profile": "circle", "radius": 0.008, "depth": 0.2, "along": "x"}},
                          {"tool": "create_element", "part_of": "new-10", "ifc_class": "IfcBuildingElementPart", "predefined_type": "INSULATION", "name": "Pad", "at": [0, 0], "z": -0.05,
                           "shape": {"profile": "rectangle", "x": 0.4, "y": 0.4, "depth": 0.05}}])
                roof, porch, side, stair, landing, frame = (cs.refs["new-%d" % i] for i in (5, 6, 7, 8, 9, 10))
                c1, c2 = (next(c for c in model.by_type("IfcColumn") if c.Name == n) for n in ("C1", "C2"))
                self.assertEqual((el.get_aggregate(side), side.PredefinedType, world(side)[2]), (roof, "ROOF", 3.0), "a roof slab, its top at its storey")
                self.assertEqual((el.get_aggregate(porch), porch.PredefinedType, porch.ContainedInStructure), (roof, "FLOOR", ()), "made a part; its class kept")
                self.assertEqual(world(porch), [0.0, 0.0, 3.0], "where it was")
                self.assertEqual((el.get_aggregate(landing), landing.PredefinedType, landing.ContainedInStructure), (stair, "LANDING", ()))
                self.assertEqual(el.get_aggregate(c2), frame, "a column made a part of the frame")
                self.assertEqual(world(c2), [4.0, 0.0, 0.0], "where it stood")
                parts = {p.Name: p for p in el.get_decomposition(frame)}
                self.assertEqual(sorted(parts), ["Bolt", "C1", "C2", "Gusset", "Pad"])
                self.assertEqual(parts["Gusset"].is_a(), "IfcPlate")
                self.assertEqual(getattr(parts["Bolt"], "PredefinedType", None), None if schema == "IFC2X3" else "BOLT")
                if schema == "IFC2X3":
                    self.assertTrue(any("has no PredefinedType in IFC2X3" in n for n in cs.notes), cs.notes)
                self.assertEqual(rule_errors(model), [], schema)
                m = reopened(model)
                self.assertEqual(sorted(p.Name for p in el.get_decomposition(m.by_guid(roof.GlobalId))), ["Porch roof", "Roof 1", "Side roof"])
                self.assertEqual(sorted(p.Name for p in el.get_decomposition(m.by_guid(frame.GlobalId))), ["Bolt", "C1", "C2", "Gusset", "Pad"])
                self.assertEqual(el.get_container(m.by_guid(frame.GlobalId)).Name, "Plan 1")
                self.assertEqual(rule_errors(m), [], schema)
                for op, words in (({"tool": "add_to_assembly", "whole": frame.GlobalId, "ids": [porch.GlobalId]}, "is a part of the IfcRoof"),
                                  ({"tool": "add_to_assembly", "whole": roof.GlobalId, "ids": [roof.GlobalId]}, "is the assembly or a whole it is a part of"),
                                  ({"tool": "add_to_assembly", "whole": model.by_type("IfcSpace")[0].GlobalId, "ids": [c1.GlobalId]}, "whole must name an element that has parts"),
                                  ({"tool": "create_slab", "part_of": roof.GlobalId, "storey": "Plan 1", "outline": [[0, 0], [1, 0], [1, 1]]}, "a part lies on its whole's storey"),
                                  ({"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcPlate", "name": "P", "at": [0, 0], "type": c1.GlobalId,
                                    "shape": {"profile": "rectangle", "x": 1, "y": 0.01, "depth": 1}}, "type must name an IfcPlateType")):
                    with self.subTest(words=words):
                        with self.assertRaises(core.ModelOpsError) as caught:
                            cs.apply([op])
                        self.assertIn(words, str(caught.exception))
                if schema != "IFC2X3":
                    cs.apply([{"tool": "add_to_assembly", "whole": frame.GlobalId, "ids": [self.t1.GlobalId]}])  # any element of the storey
                    self.assertEqual(el.get_aggregate(self.t1), frame)
                self.assertEqual(rule_errors(model), [], schema)


if __name__ == "__main__":
    unittest.main()
