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
                self.assertEqual({n: [e["name"] for e in r["contents"][chair]["elements"]] for n, r in rooms.items() if r["contents"]}, {"Living 1": ["Chair"], "Bedroom 1": ["Lamp"]})
                plain = core.list_rooms(h.f, limit=2, offset=1)
                self.assertEqual((plain["count"], len(plain["rooms"]), plain["more"], "contents" in plain["rooms"][0]), (11, 2, 8, False))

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
