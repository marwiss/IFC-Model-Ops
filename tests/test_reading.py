# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading a model for a person or an agent (find_elements, read_element, list_rooms, 1.143.0), in Python, on the command line and
through the MCP server, on the house of test_suspect_classes.

    python -I -m unittest discover -s tests
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]
import ifc_model_ops as core  # noqa: E402
from test_reads import wrong  # noqa: E402
from test_suspect_classes import HAS_IFCOPENSHELL, SCHEMAS, House  # noqa: E402


def house(schema):
    """The house with a door type, a property set, a quantity set, a chair in the living room and a lamp on its storey."""
    h = House(schema)
    f = h.f
    kind = f.create_entity("IfcDoorStyle" if schema == "IFC2X3" else "IfcDoorType", GlobalId=h.guid(), OwnerHistory=h.history, Name="Oak 9x21", **(
        {"OperationType": "NOTDEFINED", "ConstructionType": "NOTDEFINED", "ParameterTakesPrecedence": False, "Sizeable": False} if schema == "IFC2X3" else {"PredefinedType": "DOOR", "OperationType": "NOTDEFINED"}))
    f.createIfcRelDefinesByType(h.guid(), h.history, None, None, [h.by["Inner A 1"], h.by["Inner B 1"]], kind)
    text = f.createIfcPropertySingleValue("FireRating", None, f.createIfcLabel("EI30" + "x" * 500), None)
    f.createIfcRelDefinesByProperties(h.guid(), h.history, None, None, [h.by["Inner A 1"]], f.createIfcPropertySet(h.guid(), h.history, "Pset_DoorCommon", None, [text]))
    area = f.create_entity("IfcQuantityArea", Name="NetFloorArea", AreaValue=17.0)
    f.createIfcRelDefinesByProperties(h.guid(), h.history, None, None, [h.by["Living 1"]], f.createIfcElementQuantity(h.guid(), h.history, "Qto_SpaceBaseQuantities", None, None, [area]))
    chair = "IfcFurnishingElement" if schema == "IFC2X3" else "IfcFurniture"
    f.createIfcRelContainedInSpatialStructure(h.guid(), h.history, None, None, [h.box(chair, "Chair", None, (1, 1, 0), (0.5, 0.5, 0.9))], h.by["Living 1"])
    h.box(chair, "Lamp", 0, (6, 1, 1.5), (0.3, 0.3, 0.3))
    return h, chair


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ReadingTest(unittest.TestCase):
    maxDiff = None

    def test_find(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, _ = house(schema)
                doors = core.find_elements(h.f, "ifcdoor" if schema == "IFC4" else "IfcDoor")
                self.assertEqual((doors["count"], doors["classes"], doors["more"]), (6, {"IfcDoor": 6}, 0))
                self.assertEqual([e["name"] for e in core.find_elements(h.f, "IfcDoor", name="inner", storey="plan 1", type_name="OAK")["elements"]], ["Inner A 1", "Inner B 1"])
                every = core.find_elements(h.f, limit=5)
                self.assertNotIn("IfcOpeningElement", every["classes"])
                self.assertEqual((len(every["elements"]), every["more"]), (5, every["count"] - 5))
                self.assertEqual(core.find_elements(h.f, limit=5, offset=5)["elements"], core.find_elements(h.f, limit=10)["elements"][5:])
                self.assertEqual(core.find_elements(h.f, "IfcTypeObject")["elements"][0]["name"], "Oak 9x21")
                for bad in ({"ifc_class": "IfcDragon"}, {"ifc_class": "Wall"}, {"ifc_class": "IfcCartesianPoint"}, {"storey": "Plan 9"}, {"limit": -1}):
                    with self.assertRaises(core.ModelOpsError):
                        core.find_elements(h.f, **bad)

    def test_read(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, _ = house(schema)
                door = core.read_element(h.f, h.by["Inner A 1"].GlobalId)
                self.assertEqual(wrong("read_element", door), [])
                for e in h.f.by_type("IfcObjectDefinition"):
                    self.assertEqual(wrong("read_element", core.read_element(h.f, e.id())), [])
                self.assertEqual((door["name"], door["storey"], door["type"], door["relations"]["fills"]["count"], door["relations"]["type"]["name"]), ("Inner A 1", "Plan 1", "Oak 9x21", 1, "Oak 9x21"))
                self.assertTrue(door["properties"]["Pset_DoorCommon"]["FireRating"].startswith("EI30") and len(door["properties"]["Pset_DoorCommon"]["FireRating"]) == core.READ_TEXT + 1)
                self.assertEqual(core.read_element(h.f, h.by["Living 1"].id())["quantities"], {"Qto_SpaceBaseQuantities": {"NetFloorArea": 17.0}})
                self.assertEqual({k: v["count"] for k, v in core.read_element(h.f, h.by["Middle 1"].id())["relations"].items() if "count" in v}, {"openings": 2})
                storey = core.read_element(h.f, h.storeys[0].id())["relations"]
                self.assertEqual(len(storey["contents"]["elements"]), core.READ_REFS)
                self.assertGreater(storey["contents"]["count"], core.READ_REFS)
                for bad in (999999, "x" * 22, h.ctx.id(), h.f.by_type("IfcRelAggregates")[0].id()):
                    with self.assertRaises(core.ModelOpsError):
                        core.read_element(h.f, bad)

    def test_read_documents_and_tasks(self):
        """The documents tied to an object, the tasks about it and what a task says (1.160.0)."""
        plain = {"name": None, "identification": None, "location": None, "description": None, "revision": None, "valid_until": None}
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, _ = house(schema)
                door, old = h.by["Inner A 1"], schema == "IFC2X3"
                empty = core.read_element(h.f, door.id())
                self.assertEqual((empty["documents"], empty["tasks"], "task" in empty), ({"count": 0, "documents": []}, {"count": 0, "tasks": []}, False))
                cs = core.ChangeSet(h.f)
                cs.apply([{"tool": "set_document", "ids": [door.id()], "name": "Certificate", "identification": "C-1", "location": "https://example.org/c1.pdf"},
                          {"tool": "set_document", "ids": [door.id()], "name": "Manual", "identification": "M-1", "description": "How to care", "revision": "B", "valid_until": "2030-01-31"},
                          {"tool": "create_work_schedule", "name": "Logbook", "identification": "LOGBOOK", "predefined_type": "ACTUAL"},
                          {"tool": "create_task", "schedule": "Logbook", "name": "Care", "identification": "1", "start": "2027-04-01", "finish": "2027-04-30"},
                          {"tool": "create_task", "parent": "Care", "name": "Oiled", "identification": "1.1", "start": "2027-04-02", "finish": "2027-04-03", **({} if old else {"predefined_type": "MAINTENANCE"})},
                          {"tool": "create_task", "parent": "Care", "name": "Painted", "identification": "1.2", "start": "2027-04-04", "finish": "2027-04-05"},
                          {"tool": "set_task_time", "task": "Oiled", "actual_start": "2027-04-10", "actual_finish": "2027-04-11", "completion": 1}])
                task = {t.Name: t for t in h.f.by_type("IfcTask")}
                task["Painted"].ObjectType = "Surface"
                for n in ("Oiled", "Painted"):
                    h.f.create_entity("IfcRelAssignsToProcess", GlobalId=h.guid(), OwnerHistory=h.history, RelatedObjects=[door], RelatingProcess=task[n])
                got = core.read_element(h.f, door.id())
                self.assertEqual(wrong("read_element", got), [])
                self.assertEqual(got["documents"]["count"], 2)
                self.assertEqual(got["documents"]["documents"][0], {**plain, "name": "Certificate", "identification": "C-1", "location": "https://example.org/c1.pdf"})
                manual = got["documents"]["documents"][1]
                self.assertEqual((manual["name"], manual["identification"], manual["description"], manual["revision"], manual["valid_until"][:10]), ("Manual", "M-1", "How to care", "B", "2030-01-31"))
                self.assertEqual((got["tasks"]["count"], [t["name"] for t in got["tasks"]["tasks"]]), (2, ["Oiled", "Painted"]), "the latest first")
                oiled, painted = got["tasks"]["tasks"]
                self.assertEqual((oiled["kind"], oiled["schedule"], oiled["completion"], oiled["start"][:10], oiled["actual_finish"][:10]), (None if old else "MAINTENANCE", "Logbook", 1.0, "2027-04-02", "2027-04-11"))
                self.assertEqual((painted["kind"], painted["actual_start"], painted["completion"], "elements" in painted), ("Surface", None, None, False))
                said = core.read_element(h.f, task["Oiled"].id())
                self.assertEqual(wrong("read_element", said), [])
                self.assertEqual(said["task"], {**oiled, "elements": {"count": 1, "elements": [{"id": door.id(), "global_id": door.GlobalId, "ifc_class": "IfcDoor", "name": "Inner A 1"}]}})
                h.f.create_entity("IfcRelAssignsToProduct", GlobalId=h.guid(), OwnerHistory=h.history, RelatedObjects=[task["Care"]], RelatingProduct=h.by["Living 1"])
                self.assertEqual([t["name"] for t in core.read_element(h.f, h.by["Living 1"].id())["tasks"]["tasks"]], ["Care"])
                self.assertEqual([e["name"] for e in core.read_element(h.f, task["Care"].id())["task"]["elements"]["elements"]], ["Living 1"])
                for i in range(25):
                    core.ChangeSet(h.f).apply([{"tool": "set_document", "ids": [door.id()], "name": "Paper %d" % i, "identification": "P-%d" % i}])
                many = core.read_element(h.f, door.id())["documents"]
                self.assertEqual((many["count"], len(many["documents"])), (27, core.READ_REFS))
                guard = h.f.create_entity("IfcDocumentReference", Name=core.STEP_ID_GUARD)
                h.f.create_entity("IfcRelAssociatesDocument", GlobalId=h.guid(), OwnerHistory=h.history, RelatedObjects=[door], RelatingDocument=guard)
                self.assertEqual(core.read_element(h.f, door.id())["documents"]["count"], 27, "the STEP id guard is no document")

    def test_rooms(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, chair = house(schema)
                got = core.list_rooms(h.f, storey="Plan 1", contents=True)
                self.assertEqual(wrong("list_rooms", got), [])
                rooms = {r["name"]: r for r in got["rooms"]}
                self.assertEqual((got["count"], got["more"], got["unread"], list(rooms)), (6, 0, 0, ["Bedroom 1", "Hall 1", "Living 1", "Shaft", "Stairwell", "Store 1"]))
                self.assertEqual((rooms["Living 1"]["area"], rooms["Living 1"]["height"]), (17.0, 2.5))  # the quantity goes before the shape's 17.39
                self.assertAlmostEqual(rooms["Bedroom 1"]["area"], 17.02, delta=0.2)
                self.assertEqual({n: [e["name"] for e in r["contents"][chair]["elements"]] for n, r in rooms.items() if chair in r["contents"]}, {"Living 1": ["Chair"], "Bedroom 1": ["Lamp"]})
                plain = core.list_rooms(h.f, limit=2, offset=1)
                self.assertEqual((plain["count"], len(plain["rooms"]), plain["more"], "contents" in plain["rooms"][0]), (11, 2, 8, False))

    def test_where_rooms_stand(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, chair = house(schema)
                rooms = {r["name"]: r for r in core.list_rooms(h.f)["rooms"]}
                self.assertEqual((sorted(rooms["Living 2"]["outline"]), rooms["Living 2"]["floor"]), ([[0.3, 0.3], [0.3, 4.0], [5.0, 0.3], [5.0, 4.0]], 0.0), "from the storey, which lies 3 m up")
                h.storeys[1].ObjectPlacement.RelativePlacement.Location.Coordinates = (1.0, 0.0, 2.5)
                moved = {r["name"]: r for r in core.list_rooms(h.f, storey="Plan 2")["rooms"]}["Living 2"]
                self.assertEqual((sorted(moved["outline"])[0], moved["floor"]), ([-0.7, 0.3], 0.5))
                h.f.create_entity("IfcSpace", GlobalId=h.guid(), OwnerHistory=h.history, Name="Bare", CompositionType="ELEMENT", **({"InteriorOrExteriorSpace": "INTERNAL"} if schema == "IFC2X3" else {}))
                got = core.list_rooms(h.f, contents=True)
                self.assertEqual(wrong("list_rooms", got), [])
                self.assertEqual([(r["outline"], r["floor"]) for r in got["rooms"] if r["name"] == "Bare"], [(None, None)], "a room without a shape")

    def test_doors_and_windows_of_rooms(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, _ = house(schema)

                def fills(**given):
                    return {r["name"]: [e["name"] for c in ("IfcDoor", "IfcWindow") for e in r["contents"].get(c, {"elements": []})["elements"]] for r in core.list_rooms(h.f, contents=True, **given)["rooms"]}
                own = {"Living 1": ["Inner A 1", "Pane A 1"], "Bedroom 1": ["Entrance 1", "Inner B 1"], "Hall 1": ["Inner A 1", "Inner B 1", "Pane B 1"], "Store 1": [], "Shaft": [], "Stairwell": []}
                self.assertEqual(fills(storey="Plan 1"), own, "no room has boundaries: by where they are")
                h.f.create_entity("IfcRelSpaceBoundary", GlobalId=h.guid(), OwnerHistory=h.history, RelatingSpace=h.by["Store 1"], RelatedBuildingElement=h.by["Inner B 1"], PhysicalOrVirtualBoundary="PHYSICAL", InternalOrExternalBoundary="INTERNAL")
                own.update({"Bedroom 1": ["Entrance 1"], "Hall 1": ["Inner A 1", "Pane B 1"], "Store 1": ["Inner B 1"]})
                self.assertEqual(fills(storey="Plan 1"), own, "what the boundaries name goes before")
                self.assertEqual({n: x for k in range(6) for n, x in fills(storey="Plan 1", limit=1, offset=k).items()}, own, "the same a room at a time")
                h.f.createIfcRelContainedInSpatialStructure(h.guid(), h.history, None, None, [h.by["Pane A 1"]], h.by["Living 1"])
                self.assertEqual(fills(storey="Plan 1")["Living 1"], ["Inner A 1", "Pane A 1"], "each once")

    def test_a_window_drawn_in_the_models_coordinates(self):
        h, _ = house("IFC4")
        pane = h.by["Pane A 2"]
        solid = pane.Representation.Representations[0].Items[0]
        at = pane.ObjectPlacement.RelativePlacement.Location.Coordinates
        solid.Position = h.axes(*at)
        pane.ObjectPlacement = h.place()
        self.assertIn("Pane A 2", [e["name"] for r in core.list_rooms(h.f, storey="Plan 2", contents=True)["rooms"] if r["name"] == "Living 2" for e in r["contents"]["IfcWindow"]["elements"]])

    def test_place(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                h, _ = house(schema)
                self.assertEqual(core.read_element(h.f, h.by["Inner A 2"].id())["place"], {"storey": "Plan 2", "at": [3.0, 4.02], "z": 0.0, "rotation": 0.0, "box": {"min": [3.0, 4.02, 0.0], "max": [3.9, 4.08, 2.1]}})
                self.assertEqual(core.read_element(h.f, h.by["Pane A 1"].id())["place"]["z"], 0.9)
                self.assertEqual(core.read_element(h.f, h.by["Built up"].id())["place"]["box"], {"min": [20.0, 0.0, 0.0], "max": [23.0, 2.3, 2.6]}, "its parts'")
                self.assertIsNone(core.read_element(h.f, h.building.id())["place"]["box"])
                h.by["Living 2"].ObjectPlacement.RelativePlacement.RefDirection = h.f.createIfcDirection((0.0, -1.0, 0.0))
                h.by["Living 2"].ObjectPlacement.RelativePlacement.Axis = h.f.createIfcDirection((0.0, 0.0, 1.0))
                self.assertEqual(core.read_element(h.f, h.by["Living 2"].id())["place"]["rotation"], 270.0)
                h.by["Post 1"].ObjectPlacement.RelativePlacement.Axis = h.f.createIfcDirection((1.0, 0.0, 0.0))
                h.by["Post 1"].ObjectPlacement.RelativePlacement.RefDirection = h.f.createIfcDirection((0.0, 0.0, 1.0))
                self.assertIsNone(core.read_element(h.f, h.by["Post 1"].id())["place"]["rotation"], "its x axis stands")
                for nowhere in (h.storeys[0], h.f.by_type("IfcTypeObject")[0], h.f.by_type("IfcProject")[0]):
                    self.assertNotIn("place", core.read_element(h.f, nowhere.id()))
                for name in ("Inner A 2", "Built up", "Living 2", "Post 1"):
                    self.assertEqual(wrong("read_element", core.read_element(h.f, h.by[name].id())), [])

    def test_where_the_steps_put_things(self):
        """What is read of a place goes back into the steps (create_element), also in a model in millimetres."""
        model = core.new_model("IFC4")
        core.ChangeSet(model).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}])
        basin = {"tool": "create_element", "storey": "Plan 2", "ifc_class": "IfcSanitaryTerminal", "predefined_type": "WASHHANDBASIN", "name": "Basin", "at": [2, 1], "z": 0.7, "rotation": 90, "shape": {"profile": "rectangle", "x": 0.6, "y": 0.4, "depth": 0.15, "along": "z"}}
        beam = {"tool": "create_element", "storey": "Plan 2", "ifc_class": "IfcBeam", "predefined_type": "BEAM", "name": "Beam", "at": [0, 0], "z": 2.5, "rotation": 0, "shape": {"profile": "rectangle", "x": 0.1, "y": 0.3, "depth": 4, "along": "x"}}
        core.ChangeSet(model).apply([basin, beam])
        got = {e.Name: core.read_element(model, e.id())["place"] for c in ("IfcSanitaryTerminal", "IfcBeam") for e in model.by_type(c)}
        self.assertEqual((got["Basin"]["at"], got["Basin"]["z"], got["Basin"]["rotation"], got["Basin"]["box"]), ([2.0, 1.0], 0.7, 90.0, {"min": [1.8, 0.7, 0.7], "max": [2.2, 1.3, 0.85]}), "z is the underside of what stands")
        self.assertEqual([got["Beam"]["box"][k][2] for k in ("min", "max")], [2.35, 2.65], "and the middle of what lies")

    def test_command_line_and_server(self):
        h, _ = house("IFC4")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "house.ifc")
            h.f.write(path)

            def run(*args):
                p = subprocess.run([sys.executable, "-m", "ifc_model_ops_cli", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
                return p.returncode, json.loads(p.stdout)
            self.assertEqual(run("find", path, "--class", "IfcWindow", "--storey", "Plan 2")[1]["count"], 2)
            self.assertEqual(run("read", path, str(h.by["Living 1"].id()))[1]["name"], "Living 1")
            self.assertEqual(run("rooms", path, "--limit", "1")[1]["more"], 10)
            code, said = run("find", path, "--class", "IfcDragon")
            self.assertEqual((code, said["ok"]), (2, False))
            import ifc_model_ops_mcp as mcp
            server = mcp.Server()
            session = server.tool_open_model({"path": path})["session"]

            def call(name, **args):
                got = server.call_tool({"name": name, "arguments": {"session": session, **args}})
                return got["isError"], got["structuredContent"]
            self.assertEqual(call("find_elements", ifc_class="IfcDoor", limit=1, storey=None)[1]["more"], 5)
            self.assertEqual(call("read_element", id=h.by["Living 1"].GlobalId)[1]["quantities"]["Qto_SpaceBaseQuantities"]["NetFloorArea"], 17.0)
            self.assertEqual(call("list_rooms", contents=True, storey="Plan 1")[1]["count"], 6)
            self.assertEqual((call("find_elements", ifc_class="IfcDragon")[0], call("read_element", id=0)[1]["error"]["code"], call("list_rooms", limit=999)[0]), (True, "model_error", True))


if __name__ == "__main__":
    unittest.main()
