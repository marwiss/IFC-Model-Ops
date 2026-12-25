# SPDX-License-Identifier: AGPL-3.0-or-later
"""The elements and places whose class looks wrong (suspect_classes, 1.142.0), on a house where nothing is wrong, with what is known to
look wrong and is right (a shaft, a stairwell through two storeys, a balcony, a plinth, a sloping slab, a roof, a wall's parts), and on
the same house with one thing changed at a time.

    python -I -m unittest discover -s tests
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ifc_model_ops as core  # noqa: E402
from test_reads import wrong  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3")


class House:
    """Two storeys of 10 × 8 m: a hall, two rooms and a shaft on each, with a stairwell through both and a balcony."""

    def __init__(self, schema):
        import ifcopenshell
        import ifcopenshell.guid
        self.guid = ifcopenshell.guid.new
        self.f = f = ifcopenshell.file(schema=schema)
        self.schema, self.history, self.by, self.on = schema, None, {}, {}
        if schema == "IFC2X3":
            org = f.createIfcOrganization(None, "O")
            who = f.createIfcPersonAndOrganization(f.createIfcPerson(None, "P"), org)
            self.history = f.createIfcOwnerHistory(who, f.createIfcApplication(org, "1", "T", "T"), None, "ADDED", None, None, None, 0)
        self.ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, self.axes(0, 0, 0), None)
        unit = f.createIfcUnitAssignment([f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")])
        project = self.root("IfcProject", "P", RepresentationContexts=[self.ctx], UnitsInContext=unit)
        site, self.building = self.root("IfcSite", "S", ObjectPlacement=self.place()), self.root("IfcBuilding", "B", ObjectPlacement=self.place())
        self.storeys = [self.root("IfcBuildingStorey", "Plan %d" % (n + 1), ObjectPlacement=self.place(0, 0, 3 * n), Elevation=3.0 * n) for n in (0, 1)]
        self.join(project, [site])
        self.join(site, [self.building])
        self.join(self.building, self.storeys)
        for n in (0, 1):
            self.floor(n, 3.0 * n)
        roof = self.root("IfcRoof", "Roof", ObjectPlacement=self.place())
        self.inside(1, roof)
        halves = [self.solid("IfcSlab", "Roof half %d" % (k + 1), None, [(-0.5, 6.0), (4 + 0.1, 8.5), (4 + 0.1, 8.7), (-0.5, 6.2)] if k == 0 else [(8.5, 6.0), (3.9, 8.5), (3.9, 8.7), (8.5, 6.2)], -0.5, 11, side=True) for k in (0, 1)]
        self.join(roof, halves)
        self.box("IfcWall", "Plinth", 0, (-0.1, -0.35, -0.4), (10.2, 0.3, 0.35))
        self.solid("IfcSlab", "Ramp deck", 0, [(-4.0, -0.1), (0, 0.6), (0, 0.8), (-4.0, 0.1)], 12, 2, side=True)
        # A wall of boards lying in it: its parts are not judged by themselves.
        whole = self.root("IfcWall", "Built up", ObjectPlacement=self.place())
        self.inside(0, whole)
        self.join(whole, [self.box("IfcBuildingElementPart" if schema != "IFC2X3" else "IfcMember", "Board %d" % k, None, (20, 0.6 * k, 0), (3, 0.5, 0.1)) for k in range(4)] +
                  [self.box("IfcBeam", "Stud %d" % k, None, (20 + k, 0, 0.1), (0.05, 0.1, 2.5)) for k in range(3)])

    def floor(self, n, z):
        for name, at, size in (("South", (0, 0), (10, 0.3)), ("North", (0, 7.7), (10, 0.3)), ("West", (0, 0.3), (0.3, 7.4)), ("East", (9.7, 0.3), (0.3, 7.4))):
            self.box("IfcWall", "%s %d" % (name, n + 1), n, (at[0], at[1], z), (size[0], size[1], 2.8))
        self.box("IfcWall", "Middle %d" % (n + 1), n, (0.3, 4, z), (9.4, 0.1, 2.8))
        self.box("IfcWall", "Cross %d" % (n + 1), n, (5, 0.3, z), (0.1, 3.7, 2.8))
        self.box("IfcWall", "Shaft W %d" % (n + 1), n, (8.2, 4.1, z), (0.1, 1.5, 2.8))
        self.box("IfcWall", "Shaft N %d" % (n + 1), n, (8.3, 5.5, z), (1.4, 0.1, 2.8))
        self.box("IfcWall", "Stair W %d" % (n + 1), n, (6.8, 5.6, z), (0.1, 2.1, 2.8))
        self.box("IfcWall", "Stair S %d" % (n + 1), n, (6.9, 5.6, z), (1.4, 0.1, 2.8))
        holes = [] if n == 0 else [(8.3, 4.1, 1.4, 1.4), (6.9, 5.7, 2.8, 2.0)]
        self.box("IfcSlab", "Floor %d" % (n + 1), n, (0, 0, z - 0.2), (10, 8, 0.2), holes)
        if n:
            self.box("IfcSlab", "Balcony", n, (2, -1.5, z - 0.2), (3, 1.5, 0.2))
        self.fill("IfcDoor", "Entrance %d" % (n + 1), n, "South", (6, 0, z), (1.0, 0.3, 2.1))
        self.fill("IfcDoor", "Inner A %d" % (n + 1), n, "Middle", (3, 4, z), (0.9, 0.1, 2.1))
        self.fill("IfcDoor", "Inner B %d" % (n + 1), n, "Middle", (6, 4, z), (0.9, 0.1, 2.1))
        self.fill("IfcWindow", "Pane A %d" % (n + 1), n, "South", (2, 0, z + 0.9), (1.2, 0.3, 1.2))
        self.fill("IfcWindow", "Pane B %d" % (n + 1), n, "North", (2, 7.7, z + 0.9), (1.2, 0.3, 1.2))
        self.box("IfcColumn", "Post %d" % (n + 1), n, (2, 6, z), (0.2, 0.2, 2.6))
        self.box("IfcBeam", "Carrier %d" % (n + 1), n, (0.3, 6, z + 2.6), (6.5, 0.2, 0.2))
        rooms = [("Living", (0.3, 0.3), (4.7, 3.7)), ("Bedroom", (5.1, 0.3), (4.6, 3.7)), ("Hall", (0.3, 4.1), (6.5, 3.6)), ("Store", (6.8, 4.1), (1.4, 1.5))]
        for name, at, size in rooms:
            self.box("IfcSpace", "%s %d" % (name, n + 1), n, (at[0], at[1], z), (size[0], size[1], 2.5))
        if n:
            self.box("IfcSpace", "Balcony space", n, (2, -1.5, z), (3, 1.5, 2.2), outside=True)
        else:
            self.box("IfcSpace", "Stairwell", 0, (6.9, 5.7, 0), (2.8, 2.0, 5.5))
            self.box("IfcSpace", "Shaft", 0, (8.3, 4.1, 0), (1.4, 1.4, 5.5))

    # -- the pieces
    def axes(self, x, y, z):
        return self.f.createIfcAxis2Placement3D(self.f.createIfcCartesianPoint((float(x), float(y), float(z))), None, None)

    def place(self, x=0, y=0, z=0):
        return self.f.createIfcLocalPlacement(None, self.axes(x, y, z))

    def root(self, cls, name, **more):
        e = self.f.create_entity(cls, GlobalId=self.guid(), OwnerHistory=self.history, Name=name, **more)
        self.by[name] = e
        return e

    def join(self, whole, parts):
        self.f.createIfcRelAggregates(self.guid(), self.history, None, None, whole, parts)

    def inside(self, n, e):
        self.f.createIfcRelContainedInSpatialStructure(self.guid(), self.history, None, None, [e], self.storeys[n])

    def shape(self, items):
        return self.f.createIfcProductDefinitionShape(None, None, [self.f.createIfcShapeRepresentation(self.ctx, "Body", "SweptSolid", items)])

    def outline(self, points):
        line = self.f.createIfcPolyline([self.f.createIfcCartesianPoint((float(x), float(y))) for x, y in points + points[:1]])
        return line

    def box(self, cls, name, n, at, size, holes=(), outside=False):
        f, (w, d, h) = self.f, size
        ring = self.outline([(0, 0), (w, 0), (w, d), (0, d)])
        if holes:
            area = f.createIfcArbitraryProfileDefWithVoids("AREA", None, ring, [self.outline([(x, y), (x + a, y), (x + a, y + b), (x, y + b)]) for x, y, a, b in holes])
        else:
            area = f.createIfcArbitraryClosedProfileDef("AREA", None, ring)
        body = f.createIfcExtrudedAreaSolid(area, self.axes(0, 0, 0), f.createIfcDirection((0.0, 0.0, 1.0)), float(h))
        more = {}
        if cls == "IfcSpace":
            if self.schema == "IFC2X3":
                more = {"InteriorOrExteriorSpace": "EXTERNAL" if outside else "INTERNAL"}
            else:
                more = {"PredefinedType": "EXTERNAL" if outside else "INTERNAL"}
        e = self.root(cls, name, ObjectPlacement=self.place(*at), Representation=self.shape([body]), **more)
        if n is not None:
            (self.join(self.storeys[n], [e]) if cls == "IfcSpace" else self.inside(n, e))
        return e

    def solid(self, cls, name, n, points, x, length, side=False):
        """An outline in the y–z plane drawn along x."""
        f = self.f
        area = f.createIfcArbitraryClosedProfileDef("AREA", None, self.outline(points))
        at = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(x), 0.0, 0.0)), f.createIfcDirection((1.0, 0.0, 0.0)), f.createIfcDirection((0.0, 1.0, 0.0)))
        body = f.createIfcExtrudedAreaSolid(area, at, f.createIfcDirection((0.0, 0.0, 1.0)), float(length))
        e = self.root(cls, name, ObjectPlacement=self.place(), Representation=self.shape([body]))
        if n is not None:
            self.inside(n, e)
        return e

    def fill(self, cls, name, n, wall, at, size):
        """A door or a window as a leaf in an opening through a wall."""
        (x, y, z), (w, d, h) = at, size
        opening = self.box("IfcOpeningElement", "Hole " + name, None, (x, y - 0.1, z), (w, d + 0.2, h))
        self.f.createIfcRelVoidsElement(self.guid(), self.history, None, None, self.by["%s %d" % (wall, n + 1)], opening)
        leaf = self.box(cls, name, n, (x, y + d / 2 - 0.03, z), (w, 0.06, h))
        self.f.createIfcRelFillsElement(self.guid(), self.history, None, None, opening, leaf)
        return leaf

    # -- the changes
    def become(self, name, cls):
        import ifcopenshell.util.schema
        self.by[name] = ifcopenshell.util.schema.reassign_class(self.f, self.by[name], cls)
        return self.by[name]

    def move(self, name, by):
        p = self.by[name].ObjectPlacement.RelativePlacement.Location
        p.Coordinates = tuple(a + b for a, b in zip(p.Coordinates, by))

    def drop(self, name):
        e = self.by.pop(name)
        for r in self.f.get_inverse(e):
            if r.is_a("IfcRelationship"):
                self.f.remove(r)
        self.f.remove(e)

    def loosen(self, name):
        """Take a door or a window out of its opening, which stays."""
        for r in self.f.by_type("IfcRelFillsElement"):
            if r.RelatedBuildingElement == self.by[name]:
                self.f.remove(r)


def solid_of(house, name):
    """The body of a space given to a proxy, in the space's place."""
    e = house.by[name]
    proxy = house.root("IfcBuildingElementProxy", "Block", ObjectPlacement=e.ObjectPlacement, Representation=e.Representation)
    house.inside(0, proxy)
    house.drop(name)
    return proxy


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SuspectTest(unittest.TestCase):
    maxDiff = None

    def found(self, house, **more):
        got = core.suspect_classes(house.f, **more)
        self.assertEqual(wrong("suspect_classes", got), [])
        json.dumps(got)
        self.assertEqual(got["unread"], [])
        return [(f["rule"], f["name"] or f["storey"], f["proposed_class"]) for f in got["findings"]], got

    def test_nothing_is_wrong(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                self.assertEqual(self.found(House(schema))[0], [])

    def test_one_thing_at_a_time(self):
        """Each change gives its finding and no other."""
        proxy = "IfcBuildingElementProxy"
        cases = {
            "a door as a proxy": (lambda h: h.become("Entrance 1", proxy), [("fills_opening", "Entrance 1", "IfcDoor")]),
            "a window as a plate": (lambda h: h.become("Pane A 2", "IfcPlate"), [("fills_opening", "Pane A 2", "IfcWindow")]),
            "a loose door as a member": (lambda h: (h.loosen("Inner A 1"), h.become("Inner A 1", "IfcMember")), [("leaf_in_wall", "Inner A 1", "IfcDoor")]),
            "a loose window as a proxy": (lambda h: (h.loosen("Pane B 1"), h.become("Pane B 1", proxy)), [("leaf_in_wall", "Pane B 1", "IfcWindow")]),
            "a window as a door": (lambda h: h.become("Pane A 1", "IfcDoor"), [("door_or_window", "Pane A 1", "IfcWindow")]),
            "a door as a window": (lambda h: h.become("Inner B 2", "IfcWindow"), [("door_or_window", "Inner B 2", "IfcDoor")]),
            "a wall as a slab": (lambda h: h.become("East 1", "IfcSlab"), [("slab_stands", "East 1", "IfcWall")]),
            "a slab as a wall": (lambda h: h.become("Balcony", "IfcWall"), [("wall_lies", "Balcony", "IfcSlab")]),
            "a column as a beam": (lambda h: h.become("Post 1", "IfcBeam"), [("beam_or_column", "Post 1", "IfcColumn")]),
            "a beam as a column": (lambda h: h.become("Carrier 2", "IfcColumn"), [("beam_or_column", "Carrier 2", "IfcBeam")]),
            "a room as a proxy": (lambda h: solid_of(h, "Bedroom 1"), [("solid_room", "Block", None)]),
            "a room left out": (lambda h: h.drop("Hall 2"), [("room_missing", "Plan 2", None)]),
            "a room beside the house": (lambda h: h.move("Living 1", (30, 0, 0)), [("room_missing", "Plan 1", None), ("space_misplaced", "Living 1", None)]),
            "a room over another": (lambda h: h.move("Living 1", (1.5, 0, 0)), [("room_missing", "Plan 1", None), ("space_misplaced", "Living 1", None)]),
        }
        for schema in SCHEMAS:
            for what, (change, expected) in cases.items():
                with self.subTest(schema=schema, change=what):
                    h = House(schema)
                    change(h)
                    self.assertEqual(self.found(h)[0], expected)

    def test_large_doors_and_windows(self):
        """A double door as high as the storey allows written as a window, and a tall window over a low parapet written as a door."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                h = House(schema)
                h.drop("Inner B 2")
                h.fill("IfcDoor", "Double", 1, "Middle", (5.4, 4, 3.0), (1.9, 0.1, 2.7))
                h.fill("IfcWindow", "Tall", 1, "South", (8, 0, 3.7), (1.0, 0.3, 1.8))
                self.assertEqual(self.found(h)[0], [])
                h.become("Double", "IfcWindow")
                h.become("Tall", "IfcDoor")
                self.assertEqual(sorted(self.found(h)[0]), [("door_or_window", "Double", "IfcDoor"), ("door_or_window", "Tall", "IfcWindow")])

    def test_floors_in_another_file(self):
        """An architect's model without its floors, which are in the structural one: a missing room is still seen, and is less certain."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                h = House(schema)
                for n in (0, 1):
                    h.drop("Floor %d" % (n + 1))
                    h.box("IfcCovering", "Tiles %d" % (n + 1), n, (0.3, 0.3, 3.0 * n + 2.2), (9.4, 7.4, 0.02))
                self.assertEqual(self.found(h)[0], [])
                h.drop("Hall 2")
                found, got = self.found(h)
                self.assertEqual((found, got["findings"][0]["certainty"]), ([("room_missing", "Plan 2", None)], "uncertain"))

    def test_names(self):
        """A name in Swedish, English or German says a class; what such a name is right on, and what names two things, is left."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                h = House(schema)
                names = {"Post 1": "Ytterdörr 900", "Balcony": "Wohnungstür", "Carrier 1": "Handrail", "Post 2": "Dörr i vägg", "Plinth": "Grundsula", "Floor 1": "Bodenplatte", "Carrier 2": "Unterzug-3", "North 1": "Wand-Ext-1"}
                for was, name in names.items():
                    h.by[was].Name = name
                got = {f[1]: f[2] for f in self.found(h)[0]}
                self.assertEqual(got, {"Ytterdörr 900": "IfcDoor", "Wohnungstür": "IfcDoor", "Handrail": "IfcRailing", "Dörr i vägg": "IfcWall"})

    def test_the_steps_make_the_change(self):
        """The steps given mend what was found; a type shared with others is left to them, and one that is alone follows."""
        import ifcopenshell.util.element as ue
        for schema in SCHEMAS:
            with self.subTest(schema):
                h = House(schema)
                for name in ("East 1", "West 1"):
                    h.become(name, "IfcSlab")
                kinds = [h.f.create_entity("IfcSlabType", GlobalId=h.guid(), OwnerHistory=h.history, Name=n, PredefinedType="FLOOR") for n in ("Mine", "Shared")]
                for kind, of in zip(kinds, (["East 1"], ["West 1", "Balcony"])):
                    h.f.createIfcRelDefinesByType(h.guid(), h.history, None, None, [h.by[n] for n in of], kind)
                h.become("Balcony", "IfcSlab")
                got = core.suspect_classes(h.f)
                self.assertEqual([(s["ifc_class"], len(s["ids"]), s.get("detach", False)) for s in got["steps"]], [("IfcWall", 1, True), ("IfcWall", 1, False)] if got["steps"][0].get("detach") else [("IfcWall", 1, False), ("IfcWall", 1, True)])
                core.ChangeSet(h.f).apply(got["steps"])
                self.assertEqual(self.found(h)[0], [])
                self.assertEqual({h.f.by_id(i).is_a() for s in got["steps"] for i in s["ids"]}, {"IfcWall"})
                self.assertEqual(ue.get_type(h.by["Balcony"]).is_a(), "IfcSlabType")

    def test_the_rooms_are_made(self):
        """room_steps make the spaces that are missing, there and nowhere else."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                h = House(schema)
                h.drop("Hall 2")
                h.drop("Bedroom 1")
                for n, s in enumerate(h.storeys):  # the storeys turned and moved, and what stands in them with no regard to it
                    s.ObjectPlacement = h.f.createIfcLocalPlacement(None, h.f.createIfcAxis2Placement3D(h.f.createIfcCartesianPoint((5.0, 1.0, 3.0 * n)), None, h.f.createIfcDirection((0.0, 1.0, 0.0))))
                got = core.suspect_classes(h.f)
                self.assertEqual([(s["storey"], len(s["rooms"])) for s in got["room_steps"]], [("Plan 1", 1), ("Plan 2", 1)])
                core.ChangeSet(h.f).apply(got["room_steps"])
                self.assertEqual(self.found(h)[0], [])

    def test_rules_limit_and_no_walls(self):
        h = House("IFC4")
        h.become("East 1", "IfcSlab")
        h.become("Balcony", "IfcWall")
        found, got = self.found(h, rules=["wall_lies"])
        self.assertEqual((found, list(got["rules"])), ([("wall_lies", "Balcony", "IfcSlab")], ["wall_lies"]))
        self.assertEqual([s["ifc_class"] for s in got["steps"]], ["IfcSlab"])
        got = core.suspect_classes(h.f, limit=1)
        self.assertEqual((len(got["findings"]), got["more"], sum(r["count"] for r in got["rules"].values())), (1, 1, 2))
        with self.assertRaises(core.ModelOpsError):
            core.suspect_classes(h.f, rules=["magic"])
        empty = core.suspect_classes(core.new_model())
        self.assertEqual((empty["findings"], empty["rules"]["room_missing"]["tried"], empty["rules"]["slab_stands"]["tried"]), ([], "no walls", True))

    def test_command_line_and_server(self):
        h = House("IFC4")
        h.become("Entrance 1", "IfcBuildingElementProxy")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "house.ifc")
            h.f.write(path)
            p = subprocess.run([sys.executable, "-m", "ifc_model_ops_cli", "suspects", path, "--rule", "fills_opening"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
            said = json.loads(p.stdout)
            self.assertEqual((p.returncode, said["ok"], [f["proposed_class"] for f in said["findings"]]), (0, True, ["IfcDoor"]))
            import ifc_model_ops_mcp as mcp
            server = mcp.Server()
            session = server.tool_open_model({"path": path})["session"]
            answer = server.call_tool({"name": "suspect_classes", "arguments": {"session": session, "limit": 5}})
            self.assertFalse(answer["isError"])
            self.assertEqual([f["name"] for f in answer["structuredContent"]["findings"]], ["Entrance 1"])
            preview = server.call_tool({"name": "preview_changeset", "arguments": {"session": session, "steps": answer["structuredContent"]["steps"]}})
            self.assertEqual(preview["structuredContent"]["summary"]["changed"], {"IfcDoor": 1})
            self.assertTrue(server.call_tool({"name": "suspect_classes", "arguments": {"session": session, "rules": ["magic"]}})["isError"])


if __name__ == "__main__":
    unittest.main()
