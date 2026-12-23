# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of what 1.85.0 changes and relates (catalogue 1.74.0): edit_port, change_group_class, relate_interference, set_library,
set_approval's parties and set_document's fields left out, in IFC2X3, IFC4 and IFC 4.3, with the schemas' rules checked.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest discover -s tests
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
import ifcopenshell.util.placement as placement  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402
from test_pipes import pipe  # noqa: E402
from test_structures import SCHEMAS, Fixture, members, reopened, world  # noqa: E402

LATER = SCHEMAS[1:]


def op(tool, **fields):
    return dict({"tool": tool}, **fields)


def axis(port):
    """The way a port points in the project's coordinates."""
    return [round(float(v), 6) + 0.0 for v in placement.get_local_placement(port.ObjectPlacement)[:3, 2]]


class Relations(Fixture, unittest.TestCase):
    def fails(self, cs, step, words):
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([step])
        self.assertIn(words, str(caught.exception))

    # -- ports
    def pair(self, schema):
        model, cs = self.house(schema)
        typed = {} if schema == "IFC2X3" else {"predefined_type": "PIPE", "system_type": "HEATING"}
        cs.apply([op("create_port", element=self.t1.GlobalId, name="Out", flow_direction="SOURCE", at=[0, 0, 0.1], **typed),
                  op("create_port", element=self.t2.GlobalId, name="In", flow_direction="SINK", at=[0, 0, 0.1], **typed),
                  op("connect_ports", port="new-5", other="new-6")])
        return model, cs, cs.refs["new-5"], cs.refs["new-6"]

    def test_a_port_is_changed_in_place(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs, a, b = self.pair(schema)
                ids, [link] = (a.GlobalId, b.GlobalId), model.by_type("IfcRelConnectsPorts")
                was = link.GlobalId
                cs.apply([op("edit_port", port=a.GlobalId, name="Return", flow_direction="SINK", connected=True)])
                self.assertEqual((a.Name, a.FlowDirection, b.Name, b.FlowDirection), ("Return", "SINK", "In", "SOURCE"))
                self.assertEqual((link.GlobalId, link.RelatingPort, link.RelatedPort), (was, b, a), "the flow runs from the relating port")
                if schema != "IFC2X3":
                    self.assertEqual((a.PredefinedType, a.SystemType), ("PIPE", "HEATING"), "null keeps")
                    cs.apply([op("edit_port", port=a.GlobalId, system_type="CHILLEDWATER", connected=True)])
                    self.assertEqual((a.SystemType, b.SystemType, b.FlowDirection), ("CHILLEDWATER", "CHILLEDWATER", "SOURCE"))
                    self.fails(cs, op("edit_port", port=a.GlobalId, system_type="HEATING"), "the ports of a connection are of one system type")
                    self.fails(cs, op("edit_port", port=a.GlobalId, predefined_type="USERDEFINED"), "USERDEFINED needs ObjectType")
                    self.fails(cs, op("edit_port", port=a.GlobalId, system_type="BEER"), "is not a SystemType of")
                    self.assertEqual((a.SystemType, a.PredefinedType, a.ObjectType), ("CHILLEDWATER", "PIPE", None), "a refused step changes nothing")
                else:
                    self.fails(cs, op("edit_port", port=a.GlobalId, system_type="HEATING"), "has no PredefinedType or SystemType")
                cs.apply([op("edit_port", port=a.GlobalId, at=[0.2, 0, 0.3])])
                self.assertEqual(world(a), [1.2, 1.0, 1.2])
                self.assertEqual(world(b), [3.0, 1.0, 1.0])
                self.assertTrue([n for n in cs.notes if "which it is connected to" in n], cs.notes)
                self.fails(cs, op("edit_port", port=a.GlobalId, flow_direction="SOURCE"), "both ports are SOURCE")
                self.fails(cs, op("edit_port", port=a.GlobalId), "nothing would change")
                self.fails(cs, op("edit_port", port=self.t1.GlobalId, name="X"), "must name a port")
                cs.apply([op("connect_ports", port=a.GlobalId, other=b.GlobalId, remove=True), op("edit_port", port=a.GlobalId, flow_direction="NOTDEFINED")])
                self.fails(cs, op("edit_port", port=a.GlobalId, flow_direction="SINK", connected=True), "is connected to no port")
                self.assertEqual((a.GlobalId, b.GlobalId, a.FlowDirection, b.FlowDirection), ids + ("NOTDEFINED", "SOURCE"))
                self.assertEqual(rule_errors(reopened(model)), [], schema)

    def test_a_pipes_port_turns_with_its_flow(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                cs.apply([pipe([(0, 10), (3, 10)], name="P1", ports={"flow": "along"}, cls="IfcFlowSegment" if schema == "IFC2X3" else "IfcPipeSegment")])
                ports = {tuple(world(p)[:1]): p for p in model.by_type("IfcDistributionPort")}
                first, last = ports[(0.0,)], ports[(3.0,)]
                self.assertEqual((first.FlowDirection, axis(first), last.FlowDirection, axis(last)), ("SINK", [1, 0, 0], "SOURCE", [1, 0, 0]))
                cs.apply([op("edit_port", port=first.GlobalId, flow_direction="SOURCE"), op("edit_port", port=last.GlobalId, flow_direction="SINK")])
                self.assertEqual((axis(first), axis(last)), ([-1, 0, 0], [-1, 0, 0]), "the way the flow goes")
                self.assertEqual((world(first)[0], world(last)[0]), (0.0, 3.0), "in their places")

    # -- a system's class
    def test_a_system_becomes_a_distribution_system(self):
        for schema in LATER:
            with self.subTest(schema):
                model, cs = self.house(schema)
                cs.apply([op("create_group", ifc_class="IfcSystem", name="FTX", ids=[self.t1.GlobalId, self.t2.GlobalId]),
                          op("create_group", ifc_class="IfcSystem", name="Mixed", ids=[self.t1.GlobalId, "new-3"]),
                          op("set_group", kind="system", name="FTX", ids=[self.t1.GlobalId], predefined_type=None, long_name=None)])
                g, mixed = cs.refs["new-5"], cs.refs["new-6"]
                was, served = (g.id(), g.GlobalId, members(g)), [s.Name for s in cs.served(g)]
                rels = sorted(r.GlobalId for r in model.by_type("IfcRelAssignsToGroup"))
                cs.apply([op("change_group_class", ids=["new-5"], ifc_class="IfcDistributionSystem", predefined_type="VENTILATION")])
                g = cs.refs["new-5"]
                self.assertEqual((g.is_a(), g.PredefinedType, (g.id(), g.GlobalId, members(g))), ("IfcDistributionSystem", "VENTILATION", was))
                self.assertEqual([s.Name for s in cs.served(g)], served)
                self.assertEqual(sorted(r.GlobalId for r in model.by_type("IfcRelAssignsToGroup")), rels)
                self.fails(cs, op("change_group_class", ids=["new-6"], ifc_class="IfcDistributionSystem"), "one member out of it first")
                self.assertEqual(mixed.is_a(), "IfcSystem")
                cs.apply([op("set_group", id="new-6", kind=None, name=None, ids=["new-3"], predefined_type=None, long_name=None, remove=True)])
                self.fails(cs, op("change_group_class", ids=["new-6"], ifc_class="IfcDistributionSystem", predefined_type="VENTILATION"), "of the type VENTILATION already")
                self.fails(cs, op("change_group_class", ids=["new-6"], ifc_class="IfcDistributionSystem", predefined_type="WARM"), "is not a PredefinedType of")
                self.fails(cs, op("change_group_class", ids=["new-6"], ifc_class="IfcZone"), "ifc_class must be one of")
                self.fails(cs, op("change_group_class", ids=["new-1"], ifc_class="IfcSystem"), "is no system or group whose class changes")
                # a system and its part together, and back, which loses the type
                cs.apply([op("create_group", ifc_class="IfcDistributionSystem", name="Part", predefined_type="VENTILATION", parent="new-5")])
                self.fails(cs, op("change_group_class", ids=["new-7"], ifc_class="IfcSystem"), "IFC does not put an IfcSystem in an IfcDistributionSystem")
                cs.apply([op("change_group_class", ids=["new-5", "new-7"], ifc_class="IfcDistributionCircuit")])
                self.assertEqual([cs.refs[k].is_a() for k in ("new-5", "new-7")], ["IfcDistributionCircuit"] * 2)
                cs.apply([op("change_group_class", ids=["new-6"], ifc_class="IfcDistributionSystem", predefined_type="HEATING"),
                          op("change_group_class", ids=["new-6"], ifc_class="IfcSystem")])
                self.assertTrue([n for n in cs.notes if "PredefinedType HEATING" in n], cs.notes)
                self.assertEqual(rule_errors(reopened(model)), [], schema)

    def test_a_system_in_ifc2x3(self):
        model, cs = self.house("IFC2X3")
        cs.apply([op("create_group", ifc_class="IfcGroup", name="VS1", ids=[self.t1.GlobalId])])
        self.fails(cs, op("change_group_class", ids=["new-5"], ifc_class="IfcDistributionSystem"), "IFC2X3 has no IfcDistributionSystem")
        was = cs.refs["new-5"].GlobalId
        cs.apply([op("change_group_class", ids=["new-5"], ifc_class="IfcSystem")])
        self.assertEqual((cs.refs["new-5"].is_a(), cs.refs["new-5"].GlobalId, members(cs.refs["new-5"])), ("IfcSystem", was, ["Basin"]))
        self.assertEqual(rule_errors(reopened(model)), [])

    # -- interference
    def test_two_elements_interfere(self):
        for schema in LATER:
            with self.subTest(schema):
                model, cs = self.house(schema)
                cs.apply([op("relate_interference", element="new-3", other="new-4", interference_type="ProvisionForVoid", implied_order=True, name="Hole 1")])
                [r] = model.by_type("IfcRelInterferesElements")
                c1, c2 = cs.refs["new-3"], cs.refs["new-4"]
                self.assertEqual((r.RelatingElement, r.RelatedElement, r.InterferenceType, r.ImpliedOrder, r.Name), (c1, c2, "ProvisionForVoid", True, "Hole 1"))
                cs.apply([op("relate_interference", element="new-4", other="new-3", description="Seen")])
                self.assertEqual((r.RelatingElement, r.ImpliedOrder, r.Description, r.Name), (c1, True, "Seen", "Hole 1"), "the same one, as it was")
                cs.apply([op("relate_interference", element="new-4", other="new-3", interference_type="Clash")])
                self.assertEqual(sorted((x.InterferenceType, str(x.ImpliedOrder)) for x in model.by_type("IfcRelInterferesElements")), [("Clash", "UNKNOWN"), ("ProvisionForVoid", "True")])
                self.fails(cs, op("relate_interference", element="new-4", other="new-3"), "in 2 ways (Clash, ProvisionForVoid)")
                self.fails(cs, op("relate_interference", element="new-4", other="new-4"), "cannot interfere with itself")
                self.fails(cs, op("relate_interference", element="Plan 1", other="new-4") if schema == "IFC4" else op("relate_interference", element=model.by_type("IfcProject")[0].id(), other="new-4"), "")
                cs.apply([op("relate_interference", element="new-3", other="new-4", interference_type="Clash", remove=True)])
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                # copied alone it has none; copied together their copies have one of their own
                cs.apply([op("copy_elements", ids=["new-3"], dx=0, dy=5, dz=0)])
                self.assertEqual(len(model.by_type("IfcRelInterferesElements")), 1)
                cs.apply([op("copy_elements", ids=["new-3", "new-4"], dx=0, dy=9, dz=0)])
                pairs = [(x.RelatingElement.id(), x.RelatedElement.id()) for x in model.by_type("IfcRelInterferesElements")]
                self.assertEqual((len(pairs), len({x.GlobalId for x in model.by_type("IfcRelInterferesElements")})), (2, 2))
                self.assertEqual(len({i for p in pairs for i in p}), 4, "each pair its own")
                # either element deleted takes it along
                cs.apply([op("delete_elements", ids=["new-4"], confirm=True)])
                self.assertEqual(len(model.by_type("IfcRelInterferesElements")), 1)
                cs.apply([op("delete_elements", ids=[model.by_type("IfcRelInterferesElements")[0].RelatingElement.GlobalId], confirm=True)])
                self.assertFalse(model.by_type("IfcRelInterferesElements"))
                self.fails(cs, op("relate_interference", element="new-3", other=self.t1.GlobalId, remove=True), "are not related as interfering")
                self.assertEqual(rule_errors(reopened(model)), [], schema)

    def test_no_interference_in_ifc2x3(self):
        model, cs = self.house("IFC2X3")
        self.fails(cs, op("relate_interference", element="new-3", other="new-4"), "IFC2X3 has no IfcRelInterferesElements")

    # -- approvals
    def test_who_asks_and_who_approves(self):
        base = {"identifier": "A1", "status": None, "level": None, "description": None, "ids": ["new-3"]}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                orgs = len(model.by_type("IfcOrganization"))
                cs.apply([op("set_approval", name="Holes", date="2027-01-04", requested_by="Pipes Ltd", given_by="Frames Ltd", **base)])
                a = model.by_type("IfcApproval")[0]

                def parties():
                    if schema != "IFC2X3":
                        return tuple(getattr(getattr(a, k), "Name", None) for k in ("RequestingApproval", "GivingApproval"))
                    found = {r.Role.UserDefinedRole: r.Actor.Name for r in model.by_type("IfcApprovalActorRelationship") if r.Approval == a}
                    return found.get("Requesting approval"), found.get("Giving approval")
                self.assertEqual(parties(), ("Pipes Ltd", "Frames Ltd"))
                cs.apply([op("set_approval", name="Holes", date=None, **dict(base, status="Approved"))])
                self.assertEqual(parties(), ("Pipes Ltd", "Frames Ltd"), "null keeps them")
                cs.apply([op("set_approval", name="Holes", date=None, given_by="Beams Ltd", requested_by="", **base)])
                self.assertEqual(parties(), (None, "Beams Ltd"))
                self.assertEqual(len(model.by_type("IfcOrganization")), orgs + 1, "an organisation nothing names goes")
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                cs.apply([op("set_approval", name="Holes", date=None, remove=True, **base)])
                self.assertEqual((len(model.by_type("IfcApproval")), len(model.by_type("IfcOrganization"))), (0, orgs))
                self.assertFalse(model.by_type("IfcApprovalActorRelationship") if schema == "IFC2X3" else [])

    def test_a_person_at_the_organisation(self):
        base = {"name": "Holes", "identifier": "A1", "status": None, "level": None, "description": None, "ids": ["new-3"]}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                had = [len(model.by_type(c)) for c in ("IfcPerson", "IfcPersonAndOrganization", "IfcOrganization")]
                self.fails(cs, op("set_approval", date="2027-01-04", given_by_person={"given_name": " "}, **base), "needs a given_name")
                self.fails(cs, op("set_approval", date="2027-01-04", given_by_person="Ada Ek", **base), "must be {given_name")
                self.assertFalse(model.by_type("IfcApproval"))
                cs.apply([op("set_approval", date="2027-01-04", requested_by="Pipes Ltd", given_by="Frames Ltd", given_by_person={"given_name": "Ada", "family_name": "Ek"}, **base)])

                def party(key="given_by"):
                    who = cs.approver(model.by_type("IfcApproval")[0], key)[0]
                    return None if who is None else (who.Name, None) if who.is_a("IfcOrganization") else (None, who.GivenName, who.FamilyName) if who.is_a("IfcPerson") else (who.TheOrganization.Name, who.ThePerson.GivenName, who.ThePerson.FamilyName)
                self.assertEqual((party(), party("requested_by")), (("Frames Ltd", "Ada", "Ek"), ("Pipes Ltd", None)))
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                cs.apply([op("set_approval", date=None, **dict(base, status="Approved"))])
                cs.apply([op("set_approval", date=None, given_by="Frames Ltd", **base)])
                self.assertEqual(party(), ("Frames Ltd", "Ada", "Ek"), "null keeps the person at the same organisation")
                cs.apply([op("set_approval", date=None, given_by_person={"given_name": "Bo", "family_name": "Ask"}, **base)])
                self.assertEqual(party(), ("Frames Ltd", "Bo", "Ask"))
                cs.apply([op("set_approval", date=None, requested_by_person={"given_name": "Bo", "family_name": "Ask"}, requested_by="Frames Ltd", **base)])
                self.assertEqual((party("requested_by"), len(model.by_type("IfcPerson"))), (("Frames Ltd", "Bo", "Ask"), had[0] + 1), "one person, once")
                cs.apply([op("set_approval", date=None, requested_by_person={}, **base)])
                self.assertEqual((party("requested_by"), party()), (("Frames Ltd", None), ("Frames Ltd", "Bo", "Ask")))
                cs.apply([op("set_approval", date=None, given_by="Beams Ltd", **base)])
                self.assertEqual(party(), ("Beams Ltd", None), "another organisation, without the person of the first")
                cs.apply([op("set_approval", date=None, given_by="", given_by_person={"family_name": "Ek"}, **base)])
                self.assertEqual(party(), (None, None, "Ek"), "a person alone")
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                cs.apply([op("set_approval", date=None, given_by="Beams Ltd", **base)])
                self.assertEqual(party(), ("Beams Ltd", None, "Ek"), "the organisation of a person who had none")
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                cs.apply([op("set_approval", date=None, given_by_person={"given_name": "Ada", "family_name": "Ek"}, **base), op("set_approval", date=None, remove=True, **base)])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcPerson", "IfcPersonAndOrganization", "IfcOrganization")], had, "nothing of them is left")

    # -- libraries and documents
    @staticmethod
    def entry(r):
        return (r[1] if r.is_a("IfcExternalReference") else None, r.Name, r.Location)

    def test_an_entry_of_a_library(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                t = {"library": "Products", "identification": "7311", "name": "Valve", "location": "https://example.org/7311"}
                cs.apply([op("define_type", kind="wall", name="YV", layers=[{"material": "Brick", "thickness": 0.1, "category": None, "role": None}], predefined_type=None),
                          op("set_library", ids=[self.t1.GlobalId, "new-5"], **t)])
                [ref], [info], [rel] = (model.by_type(c) for c in ("IfcLibraryReference", "IfcLibraryInformation", "IfcRelAssociatesLibrary"))
                self.assertEqual((self.entry(ref), info.Name), (("7311", "Valve", "https://example.org/7311"), "Products"))
                self.assertEqual({o.Name for o in rel.RelatedObjects}, {"Basin", "YV"})
                self.assertEqual(list(info.LibraryReference) if schema == "IFC2X3" else [ref.ReferencedLibrary], [ref] if schema == "IFC2X3" else [info])
                cs.apply([op("set_library", ids=[self.t2.GlobalId], library="Products", identification="7311"),
                          op("set_library", ids=[self.t2.GlobalId], library="Products", identification="7311", name=None, location=None)])
                self.assertEqual(self.entry(ref), ("7311", "Valve", "https://example.org/7311"), "what is left out is kept")
                self.assertEqual((len(model.by_type("IfcRelAssociatesLibrary")), len(rel.RelatedObjects)), (1, 3))
                cs.apply([op("set_library", ids=[self.t2.GlobalId], library="Products", identification="7311", location="")])
                self.assertEqual(self.entry(ref), ("7311", "Valve", None), "an empty text takes it off")
                cs.apply([op("set_library", ids=[self.t2.GlobalId], library="Products", identification="9000", name="Pump"),
                          op("set_library", ids=[self.t2.GlobalId], library="Other", identification="7311", name="Else")])
                self.assertEqual([len(model.by_type(c)) for c in ("IfcLibraryReference", "IfcLibraryInformation")], [3, 2])
                self.assertEqual(rule_errors(reopened(model)), [], schema)
                self.fails(cs, op("set_library", ids=["new-3"], library="Products"), "say which entry of the library")
                self.fails(cs, op("set_library", ids=["new-3"], library=" ", name="A"), "library is required")
                self.fails(cs, op("set_library", ids=["new-3"], library="Products", location="here"), "location must be an address")
                self.fails(cs, op("set_library", ids=["new-3"], library="Products", remove=True), "none of the objects has a reference")
                cs.apply([op("set_library", ids=[self.t2.GlobalId], library="Products", remove=True)])
                self.assertEqual(sorted(r.Name for r in model.by_type("IfcLibraryReference")), ["Else", "Valve"], "every one of the library, and one on nothing goes")
                cs.apply([op("set_library", ids=[self.t1.GlobalId, "new-5"], library="Products", identification="7311", remove=True)])
                self.assertEqual([i.Name for i in model.by_type("IfcLibraryInformation")], ["Other"], "the library goes with its last entry")
                self.assertEqual(rule_errors(reopened(model)), [], schema)

    def test_a_document_keeps_what_is_left_out(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.house(schema)
                cs.apply([op("set_document", ids=["new-3"], name="Detail", identification="A-50", location="https://example.org/a50", description="A detail"),
                          op("set_document", ids=["new-4"], identification="A-50"),
                          op("set_document", ids=["new-4"], identification="A-50", name=None, location=None, description=None)])
                [ref] = model.by_type("IfcDocumentReference")
                self.assertEqual(self.entry(ref), ("A-50", "Detail", "https://example.org/a50"))
                if schema != "IFC2X3":
                    self.assertEqual(ref.Description, "A detail")
                cs.apply([op("set_document", ids=["new-4"], identification="A-50", location="", description="")])
                self.assertEqual((self.entry(ref), getattr(ref, "Description", None)), (("A-50", "Detail", None), None))
                self.assertEqual(rule_errors(reopened(model)), [], schema)


if __name__ == "__main__":
    unittest.main()
