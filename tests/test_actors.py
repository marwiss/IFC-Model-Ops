# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who answers for what (1.58.0, catalogue 1.49.0): assign_actor, party_facts and merge_models' parties."""

import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")


def wall(x):
    return {"tool": "create_wall", "storey": "Plan 1", "start": [x, 0], "end": [x + 6, 0], "thickness": 0.2, "height": 3}


def party(name, role=None, **more):
    return {"tool": "set_responsible_party", "organization": name, "role": role, **more}


STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class ActorTest(unittest.TestCase):
    def start(self, schema, *ops):
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([STOREY, wall(0), wall(10), *ops])
        return model, cs

    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError, msg=op) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))

    def test_assign_and_remove(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                a = {"tool": "assign_actor", "organization": "Vent"}
                model, cs = self.start(schema, party("Arch", "ARCHITECT", designation="A"), {**a, "ids": ["new-1"], "role": "CONTRACTOR"}, {**a, "ids": ["new-1", "new-2"], "role": "CONTRACTOR"},
                                       {**a, "ids": ["new-2"], "role": "USERDEFINED", "user_role": "Balancing"}, {"tool": "assign_actor", "organization": "arch", "ids": ["new-1"]})
                one, two = cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
                got = {(p["organization"], p["role"], p["project"]): p for p in cs.party_facts()}
                self.assertEqual({k: v["ids"] for k, v in got.items()}, {("Arch", "ARCHITECT", True): [], ("Arch", None, False): [one], ("Vent", "CONTRACTOR", False): [one, two], ("Vent", "USERDEFINED", False): [two]})
                self.assertEqual((got["Arch", "ARCHITECT", True]["designation"], got["Vent", "USERDEFINED", False]["user_role"]), ("A", "Balancing"))
                self.assertEqual((len(model.by_type("IfcActor")), len(model.by_type("IfcOrganization"))), (2, 2 + (schema == "IFC2X3")), "one actor an organisation")
                self.assertEqual(rule_errors(model), [])
                self.refused(cs, {**a, "ids": [model.by_type("IfcProject")[0].GlobalId]}, "set_responsible_party names who answers for the whole model")
                self.refused(cs, {**a, "ids": ["new-1"], "role": "PLUMBER"}, "role must be one of")
                self.refused(cs, {**a, "ids": ["new-1"], "role": "USERDEFINED"}, "needs user_role")
                self.refused(cs, {**a, "ids": ["new-1"], "organization": "Nobody", "remove": True}, "no actor of 'Nobody'")
                cs.apply([party("New", "ARCHITECT")])
                self.assertEqual({p["organization"]: (p["project"], p["ids"]) for p in cs.party_facts() if p["organization"] != "Vent"}, {"Arch": (False, [one]), "New": (True, [])}, "the element keeps its own")
                cs.apply([{**a, "ids": ["new-1", "new-2"], "remove": True}])
                self.assertEqual({p["organization"] for p in cs.party_facts()}, {"Arch", "New"})
                self.assertNotIn("Vent", [o.Name for o in model.by_type("IfcOrganization")])
                cs.apply([{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
                self.assertEqual(rule_errors(model), [])

    def test_a_person(self):
        """A person only as the user types one (1.97.0): at the organisation, or alone; the organisation by itself stays another actor."""
        who = {"given_name": "Test", "family_name": "Testsson"}
        for schema in SCHEMAS:
            with self.subTest(schema):
                a = {"tool": "assign_actor", "organization": "Vent", "role": "CONTRACTOR"}
                made = {"tool": "assign_actor", "organization": None, "role": "USERDEFINED", "user_role": "Created by", "person": who}
                model, cs = self.start(schema, {**a, "ids": ["new-1"], "person": who}, {**a, "ids": ["new-2"]}, {**made, "ids": ["new-1"]}, {**made, "ids": ["new-2"]})
                one, two = cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
                got = {(p["organization"], p["contact_person"], p["user_role"]): (p["ids"], p["designation"]) for p in cs.party_facts()}
                self.assertEqual(got, {("Vent", "Test Testsson", None): ([one], "Vent"), ("Vent", None, None): ([two], "Vent"), (None, "Test Testsson", "Created by"): ([one, two], "Created by")})
                self.assertEqual(len([p for p in model.by_type("IfcPerson") if p.FamilyName == "Testsson"]), 1)
                self.refused(cs, {**a, "ids": ["new-1"], "person": {"given_name": 3}}, "person must be {given_name, family_name}")
                self.refused(cs, {**a, "ids": ["new-1"], "person": {"given_name": " "}}, "person needs a given_name or a family_name")
                self.refused(cs, {**made, "ids": ["new-1"], "person": {"given_name": "Other"}, "remove": True}, "no actor of that person")
                self.refused(cs, {**made, "ids": ["new-1"], "person": None}, "organization is required")
                self.assertEqual(rule_errors(model), [])
                cs.apply([{**made, "ids": ["new-1", "new-2"], "remove": True}, {**a, "ids": ["new-1"], "person": who, "remove": True}])
                self.assertEqual([p["contact_person"] for p in cs.party_facts()], [None])
                self.assertEqual([p for p in model.by_type("IfcPerson") if p.FamilyName == "Testsson"], [], "the name goes with its last role")

    def test_an_organisation_beside_a_person_alone(self):
        """A model whose actor is a person without an organisation, and so without a name of a company (1.127.2), takes an organisation as before."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                a = {"tool": "assign_actor", "organization": "Vent", "role": "CONTRACTOR"}
                model, cs = self.start(schema)
                model.create_entity("IfcActor", GlobalId="0Person000000000000001", OwnerHistory=model.by_type("IfcRoot")[0].OwnerHistory, TheActor=model.create_entity("IfcPerson", FamilyName="Testsson"))
                cs.apply([{**a, "ids": ["new-1"]}, {**a, "ids": ["new-2"]}])
                one, two = cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
                self.assertEqual([sorted(p["ids"]) for p in cs.party_facts() if p["organization"] == "Vent"], [sorted([one, two])], "one actor of the company")
                cs.apply([{**a, "ids": ["new-1", "new-2"], "remove": True}])
                self.assertEqual([p["organization"] for p in cs.party_facts() if p["contact_person"] is None], [])

    def test_merged_parties(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                base, _ = self.start(schema, party("Arch", "ARCHITECT"))
                other, cs = self.start(schema, party("Struct", "STRUCTURALENGINEER"))
                same, _ = self.start(schema, party("arch", "ARCHITECT"))
                none, _ = self.start(schema)
                bare = base_model(schema)
                core.ChangeSet(bare).apply([party("Client", "CLIENT")])
                text = same.to_string()
                merged, report = core.merge_models(base, [other, same, none, bare], parties=True)
                self.assertEqual([[(p["organization"], p["elements"], p["base"]) for p in i["parties"]] for i in report["inputs"]], [[("Struct", 2, False)], [("arch", 0, True)], [], [("Client", 0, False)]])
                facts = core.ChangeSet(merged).party_facts()
                self.assertEqual({(p["organization"], p["project"], len(p["ids"])) for p in facts}, {("Arch", True, 0), ("Struct", False, 2), ("Client", True, 0)})
                self.assertEqual(set(next(p["ids"] for p in facts if p["organization"] == "Struct")), {cs.refs[k].GlobalId for k in ("new-1", "new-2")})
                self.assertEqual((report["issues"], same.to_string()), ([], text), "the inputs are not changed")
                plain, report = core.merge_models(base, [other])
                self.assertEqual({(p["organization"], p["project"]) for p in core.ChangeSet(plain).party_facts()}, {("Arch", True), ("Struct", True)})
                self.assertNotIn("parties", report["inputs"][0])


if __name__ == "__main__":
    unittest.main()
