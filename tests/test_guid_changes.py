# SPDX-License-Identifier: AGPL-3.0-or-later
"""ChangeSet.guid_changes (1.59.0): the objects of the base that are gone or have another GlobalId after the whole change set, whatever
steps led there, so that a server can hold each of them to its approval."""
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
import ifcopenshell.guid  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
from test_core import base_model  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
WALL = {"tool": "create_wall", "storey": "Plan 1", "thickness": 0.2, "height": 3, "name": "A", "start": [0, 0], "end": [4, 0]}


def base(schema):
    """Two walls in line on the first of three storeys, and one upon the first of them."""
    model = base_model(schema)
    cs = core.ChangeSet(model)
    cs.apply([{"tool": "create_storeys_and_grid", "grid": None, "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}, {"name": "Plan 3", "elevation": 6}]},
              WALL, {**WALL, "name": "B", "start": [4, 0], "end": [9, 0]}, {**WALL, "name": "C", "storey": "Plan 2"}])
    return model, {e.Name: (e.id(), e.GlobalId, e.is_a()) for c in ("IfcWall", "IfcBuildingStorey") for e in model.by_type(c)}


def run(model, *steps):
    """The change set, after checking its guid_changes against the base read before it."""
    before = {e.id(): (e.GlobalId, e.is_a()) for e in model.by_type("IfcRoot")}
    cs = core.ChangeSet(model)
    for s in steps:  # in several applies too the whole change set is read against the base
        cs.apply([s])
    after = {e.id(): e.GlobalId for e in model.by_type("IfcRoot")}
    want = [{"id": i, "guid_was": g, "ifc_class": c, "guid": after.get(i)} for i, (g, c) in sorted(before.items()) if after.get(i) != g]
    assert cs.guid_changes == want, (cs.guid_changes, want)
    return cs


def objects(cs):
    """{the base's STEP id: (its GlobalId then, its class, its GlobalId now)} of the products of guid_changes."""
    return {r["id"]: (r["guid_was"], r["ifc_class"], r["guid"]) for r in cs.guid_changes if not r["ifc_class"].startswith("IfcRel") and r["ifc_class"] != "IfcElementQuantity"
            and r["ifc_class"] != "IfcPropertySet"}


class GuidChangesTest(unittest.TestCase):
    def each(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                yield base(schema)

    def test_nothing_lost(self):
        for model, a in self.each():
            cs = run(model, {"tool": "edit_element", "id": a["A"][0], "height": 2.8}, {**WALL, "start": [0, 5], "end": [4, 5]})
            self.assertEqual(objects(cs), {})

    def test_renewed_and_then_deleted(self):
        for model, a in self.each():
            i, guid, cls = a["A"]
            cs = run(model, {"tool": "renew_guids", "ids": [i], "confirm": True}, {"tool": "delete_elements", "ids": [i], "confirm": True})
            self.assertNotIn(guid, [r["guid"] for r in cs.deleted])
            self.assertEqual(objects(cs), {i: (guid, cls, None)})

    def test_adopted_and_then_deleted(self):
        for model, a in self.each():
            i, guid, cls = a["A"]
            new = ifcopenshell.guid.new()
            cs = run(model, {"tool": "adopt_guids", "pairs": [{"id": i, "global_id": new}], "confirm": True})
            self.assertEqual(objects(cs), {i: (guid, cls, new)})
            cs.apply([{"tool": "delete_elements", "ids": [i], "confirm": True}])
            self.assertEqual(objects(cs), {i: (guid, cls, None)})

    def test_back_again(self):
        for model, a in self.each():
            i, guid, _ = a["A"]
            cs = run(model, {"tool": "renew_guids", "ids": [i], "confirm": True}, {"tool": "adopt_guids", "pairs": [{"id": i, "global_id": guid}], "confirm": True})
            self.assertEqual(cs.guid_changes, [])

    def test_a_globalid_taken_over(self):
        """B is given A's GlobalId and A is deleted: A is gone, though its GlobalId is in the model."""
        for model, a in self.each():
            (i, was, cls), (j, other, _) = a["A"], a["B"]
            cs = run(model, {"tool": "adopt_guids", "pairs": [{"id": i, "global_id": other}, {"id": j, "global_id": was}], "confirm": True},
                     {"tool": "delete_elements", "ids": [i], "confirm": True})
            self.assertEqual(objects(cs), {i: (was, cls, None), j: (other, cls, was)})
            self.assertEqual(model.by_guid(was).id(), j)

    def test_one_globalid_of_two(self):
        for model, a in self.each():
            (i, guid, cls), (j, _, _) = a["A"], a["B"]
            model.by_id(j).GlobalId = guid
            cs = run(model, {"tool": "renew_guids", "ids": None, "confirm": True}, {"tool": "delete_elements", "ids": [i], "confirm": True})
            self.assertEqual(objects(cs), {i: (guid, cls, None), j: (guid, cls, model.by_id(j).GlobalId)})

    def test_merged(self):
        for model, a in self.each():
            (i, guid, cls), (j, other, _), (k, third, _) = a["A"], a["B"], a["C"]
            low, up = a["Plan 1"], a["Plan 2"]
            cs = run(model, {"tool": "renew_guids", "ids": [j], "confirm": True}, {"tool": "merge_walls", "ids": [i, j]})
            self.assertEqual(objects(cs), {j: (other, cls, None)})
            cs = run(model, {"tool": "renew_guids", "ids": [up[0]], "confirm": True}, {"tool": "merge_storeys", "ids": [up[0]], "into": "Plan 1", "confirm": True})
            self.assertEqual(objects(cs), {up[0]: (up[1], "IfcBuildingStorey", None)})
            self.assertEqual((model.by_guid(low[1]).id(), model.by_guid(third).id()), (low[0], k))

    def test_merged_upon_each_other(self):
        for model, a in self.each():
            (i, guid, cls), (k, third, _) = a["A"], a["C"]
            cs = run(model, {"tool": "renew_guids", "ids": [i, k], "confirm": True}, {"tool": "merge_stacked", "ids": [i, k], "confirm": True})
            self.assertEqual(objects(cs), {i: (guid, cls, model.by_id(i).GlobalId), k: (third, cls, None)})

    def test_another_class_and_then_deleted(self):
        for model, a in self.each():
            i, guid, cls = a["A"]
            cs = run(model, {"tool": "change_class", "ids": [i], "ifc_class": "IfcBuildingElementProxy"})
            self.assertEqual(objects(cs), {})
            cs = run(model, {"tool": "delete_elements", "ids": [i], "confirm": True})
            self.assertEqual(objects(cs), {i: (guid, "IfcBuildingElementProxy", None)})

    def test_the_command_line_reports_them(self):
        model, a = base("IFC4")
        i, guid, cls = a["A"]
        got = cli.run_changeset(model, [{"tool": "renew_guids", "ids": [i], "confirm": True}, {"tool": "delete_elements", "ids": [i], "confirm": True}])
        self.assertTrue(got["ok"], got)
        self.assertIn({"id": i, "guid_was": guid, "ifc_class": cls, "guid": None}, got["guid_changes"])


if __name__ == "__main__":
    unittest.main()
