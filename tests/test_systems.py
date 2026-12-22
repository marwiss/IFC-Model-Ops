# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of building services and groups (catalogue 1.48.0): elements copied with their ports and connections (P-289), groups by
id and groups in groups (P-290), in IFC2X3, IFC4 and IFC 4.3.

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


class GroupsTest(ServicesTest):
    def group(self, model, cls, name, *ids, **fields):
        self.apply(model, {"tool": "create_group", "ifc_class": cls, "name": name, **({"ids": list(ids)} if ids else {}), **fields})
        return self.named(model, name)

    def members(self, g):
        return sorted(o.Name for r in g.IsGroupedBy or () for o in r.RelatedObjects)

    def parts(self, g):
        return sorted(o.Name for r in g.IsDecomposedBy or () for o in r.RelatedObjects)

    def test_a_group_in_a_group(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                a, b, c = (self.named(model, n).id() for n in "ABC")
                one = self.group(model, "IfcGroup", "One", a, b)
                two = self.group(model, "IfcGroup", "Two", c)
                inner = self.group(model, "IfcGroup", "Inner", a, parent=one.id())
                self.assertEqual(self.members(one), ["A", "B", "Inner"])
                step = {"tool": "set_group_parent", "id": inner.id()}
                cs = self.apply(model, {**step, "parent": two.GlobalId})
                self.assertEqual([self.members(one), self.members(two)], [["A", "B"], ["C", "Inner"]])
                self.assertIn("left the IfcGroup 'One'", cs.notes[0])
                self.apply(model, {**step, "parent": one.id(), "keep": True})
                self.assertEqual([self.members(one), self.members(two)], [["A", "B", "Inner"], ["C", "Inner"]])
                for parent, why in ((inner.id(), "which is itself"), (one.id(), "already"), (a, "must name a group")):
                    self.refused(model, {**step, "parent": parent, "keep": True}, why)
                self.refused(model, {"tool": "set_group_parent", "id": one.id(), "parent": inner.id()}, "which is in it")
                self.apply(model, {**step, "parent": None})
                self.assertEqual([self.members(one), self.members(two)], [["A", "B"], ["C"]])
                self.refused(model, {**step, "parent": None}, "is in no group")
                self.assertEqual(rule_errors(model), [])

    def test_a_system_in_a_system(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                built = "IfcBuildingSystem" if schema == "IFC4" else "IfcBuiltSystem"
                for cls, kind in ((built, "OUTERSHELL"), ("IfcDistributionSystem", "VENTILATION")):
                    whole = self.group(model, cls, "Whole " + kind, predefined_type=kind)
                    other = self.group(model, cls, "Other " + kind, predefined_type=kind)
                    part = self.group(model, cls, "Part " + kind, predefined_type=kind, parent=whole.id())
                    self.assertEqual(self.parts(whole), [part.Name])
                    self.apply(model, {"tool": "set_group_parent", "id": part.id(), "parent": other.id(), "keep": True})  # a part is in one whole
                    self.assertEqual([self.parts(whole), self.parts(other)], [[], [part.Name]])
                system = self.named(model, "Whole VENTILATION")
                self.refused(model, {"tool": "set_group_parent", "id": self.named(model, "Whole OUTERSHELL").id(), "parent": system.id()}, "IFC does not put an")
                self.assertEqual(rule_errors(model), [])
        model = self.ducts("IFC2X3")
        zone = lambda n, *ids, **f: {"tool": "create_group", "ifc_class": "IfcSystem", "name": n, "ids": list(ids), **f}  # noqa: E731
        self.apply(model, zone("S1", self.named(model, "A").id()), zone("S2", self.named(model, "B").id()))
        self.refused(model, {"tool": "set_group_parent", "id": self.named(model, "S1").id(), "parent": self.named(model, "S2").id()}, "IFC does not put an")

    def test_members_by_id(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                a, b = (self.named(model, n).id() for n in "AB")
                step = {"tool": "set_group", "kind": None, "name": None, "ids": [a], "predefined_type": None, "long_name": None}
                if schema == "IFC2X3":
                    empty = self.group(model, "IfcGroup", "Empty", b)
                else:
                    empty = self.group(model, "IfcGroup", "Empty")
                    self.apply(model, {**step, "kind": "group", "name": "Empty", "ids": [b]})  # the first member of an empty group
                self.apply(model, {**step, "id": empty.GlobalId, "ids": [a, b]})
                self.assertEqual([self.members(empty), len(empty.IsGroupedBy)], [["A", "B"], 1])
                self.apply(model, {**step, "id": empty.id(), "remove": True})
                self.assertEqual(self.members(empty), ["B"])
                if schema == "IFC2X3":
                    self.refused(model, {**step, "id": empty.id(), "ids": [b], "remove": True}, "requires every group to have members")
                else:
                    self.apply(model, {**step, "id": empty.id(), "ids": [b], "remove": True})
                    self.assertEqual([self.members(empty), len(empty.IsGroupedBy)], [[], 0])
                    system = self.group(model, "IfcDistributionSystem", "FT1", predefined_type="VENTILATION")
                    self.apply(model, {**step, "id": system.id(), "long_name": "Supply air"})
                    self.assertEqual([self.members(system), system.LongName], [["A"], "Supply air"])
                    self.refused(model, {**step, "id": system.id(), "ids": [self.named(model, "Plan 1").id()]}, "cannot be a member")
                self.apply(model, {**step, "kind": "group", "name": "New"})
                self.assertEqual(self.named(model, "New").is_a(), "IfcGroup")
                for fields, why in (({"id": a}, "id must name a group"), ({"id": empty.id(), "name": "X"}, "is named"), ({"id": empty.id(), "kind": "zone"}, "is no zone"),
                                    ({"id": empty.id(), "ids": [empty.id()]}, "cannot be its member"), ({}, "kind must be"), ({"kind": "group"}, "give id")):
                    self.refused(model, {**step, **fields}, why)
                self.assertEqual(rule_errors(model), [])


class AssetTest(ServicesTest):
    def test_asset_and_inventory(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema=schema):
                model = self.ducts(schema)
                a, b = (self.named(model, n).id() for n in "AB")
                make = {"tool": "create_group", "ifc_class": "IfcInventory", "name": "Register", "predefined_type": "ASSETINVENTORY"}
                cs = self.apply(model, make, {"tool": "create_group", "ifc_class": "IfcAsset", "name": "Duct run", "ids": [a], "parent": "new-1"},
                                {"tool": "set_group", "id": "new-2", "kind": None, "name": None, "ids": [b], "predefined_type": None, "long_name": None},
                                {"tool": "set_asset", "id": "new-2", "identification": "A-1", "owner": "Owner AB", "user": "User AB", "date": "2026-05-01", "original_value": 1000, "current_value": 800, "replacement_value": 1200, "depreciated_value": 200, "currency": "SEK"},
                                {"tool": "set_asset", "id": "new-1", "owner": "Owner AB", "date": "2026-06-01", "current_value": 800})
                asset, register = model.by_type("IfcAsset")[0], model.by_type("IfcInventory")[0]
                self.assertEqual([o.Name for r in register.IsGroupedBy for o in r.RelatedObjects], ["Duct run"])
                self.assertEqual(sorted(o.Name for r in asset.IsGroupedBy for o in r.RelatedObjects), ["A", "B"])
                self.assertEqual([asset.Identification, asset.Owner.Name, asset.User.Name, asset.IncorporationDate, asset.ResponsiblePerson], ["A-1", "Owner AB", "User AB", "2026-05-01", None])
                self.assertEqual([getattr(asset, n).AppliedValue.wrappedValue for n in cs.ASSET_VALUES.values()], [1000.0, 800.0, 1200.0, 200.0])
                self.assertEqual([register.Jurisdiction, register.LastUpdateDate, [u.Currency for u in model.by_type("IfcMonetaryUnit")]], [asset.Owner, "2026-06-01", ["SEK"]])
                self.assertEqual(rule_errors(model), [])
                step = {"tool": "set_asset", "id": asset.id()}
                self.apply(model, {**step, "user": "", "current_value": 700})
                self.assertEqual([asset.User, asset.CurrentValue.AppliedValue.wrappedValue, len(model.by_type("IfcCostValue")), any(o.Name == "User AB" for o in model.by_type("IfcOrganization"))], [None, 700.0, 5, False])
                for fields, why in (({}, "give identification"), ({"current_value": 1, "currency": "EUR"}, "has one"), ({"date": "2026-13-01"}, "YYYY-MM-DD"), ({"id": a, "user": "X"}, "must name an asset"),
                                    ({"id": register.id(), "user": "X"}, "an inventory has no user")):
                    self.refused(model, {**step, **fields}, why)
                self.refused(model, {**make, "name": "Spaces", "predefined_type": "SPACEINVENTORY", "ids": [a]}, "lists spaces")
                self.refused(model, {**make, "ifc_class": "IfcAsset", "predefined_type": None, "ids": [self.named(model, "Plan 1").id()]}, "groups the elements")

    def test_ifc2x3(self):
        model = self.ducts("IFC2X3")
        self.refused(model, {"tool": "create_group", "ifc_class": "IfcAsset", "name": "X", "ids": [self.named(model, "A").id()]}, "IFC2X3 requires a value")


if __name__ == "__main__":
    unittest.main()
