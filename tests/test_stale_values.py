# SPDX-License-Identifier: AGPL-3.0-or-later
"""Base quantities and room boundaries that do not follow the forms after two versions were put together (stale_values, 1.167.0; Dataspatium's P-3109):
those of what differs are found, what did not hold before is left out, and neither file nor model is changed."""
import importlib.util
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import base_model, examples  # noqa: E402

CORNERS = [(0, 0), (6, 0), (6, 4), (0, 4)]
HOUSE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}] + [
    {"tool": "create_wall", "storey": "Plan 1", "start": list(p), "end": list(q), "thickness": 0.2, "height": 2.5, "name": n} for n, p, q in zip("SENW", CORNERS, CORNERS[1:] + CORNERS[:1])] + [
    {"tool": "create_wall", "storey": "Plan 1", "start": [3, 0], "end": [3, 4], "thickness": 0.1, "height": 2.5, "name": "Between"},
    {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "Floor"},
    {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [1, 2], "name": "West"}, {"at": [5, 2], "name": "East"}], "height": 2.5}]
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def bytes_of(model):
    return model.to_string().encode("utf-8")


def named(model, name):
    return next(e for e in model.by_type("IfcProduct") if e.Name == name)


def quantities(e):
    return {q.Name: q for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcElementQuantity") for q in r.RelatingPropertyDefinition.Quantities}


class StaleTest(unittest.TestCase):
    maxDiff = 4000

    def setUp(self):
        self.houses = {}

    def house(self, schema="IFC4"):
        if schema not in self.houses:
            m = base_model(schema)
            core.ChangeSet(m).apply(HOUSE)
            self.houses[schema] = bytes_of(m)
        return self.houses[schema]

    def after(self, text, *steps):
        """The file after these steps; a name in `ids`, `id` or `wall_id` is the GlobalId of what has it."""
        m = core._version_open(text)
        done = [{k: named(m, v).GlobalId if k in ("id", "wall_id") else [named(m, n).GlobalId for n in v] if k == "ids" and v else v for k, v in s.items()} for s in steps]
        core.ChangeSet(m).apply(done)
        return bytes_of(m)

    def said(self, text, source, *names):
        """The file with the quantities that the elements of these names have in another one."""
        m, other = core._version_open(text), core._version_open(source)
        for name in names:
            has = quantities(named(other, name))
            for key, q in quantities(named(m, name)).items():
                q[3] = has[key][3]
        return bytes_of(m)

    def stale(self, a, b, **asked):
        """What stale_values says; the model given is the one it had before."""
        m = core._version_open(b)
        was = m.to_string()
        got = core.stale_values(a, b, model=m, **asked)
        self.assertEqual(m.to_string().split("DATA;")[1], was.split("DATA;")[1], "the model is not changed")
        return got

    def kinds(self, got):
        return {(x["name"], x["quantity"]) if x["kind"] == "quantity" else (x["name"], None) for x in got["stale"]}

    RAISED = {"tool": "edit_element", "id": "Between", "height": 2.8}

    def test_one_raises_and_the_other_measures(self):
        """One side raises the wall, the other only measures it on the form it had: found whichever of them was sent first."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                measured = self.house(schema)
                raised = self.after(measured, self.RAISED)
                put = self.said(raised, measured, "Between")
                for first in (measured, raised):  # before the change: the old form, or the new one, from which only the quantities differ
                    got = self.stale(first, put)
                    self.assertEqual((got["ok"], got["why"], got["count"]), (False, None, len(got["stale"])))
                    self.assertLessEqual({("Between", k) for k in ("Height", "GrossVolume", "NetVolume")}, self.kinds(got))
                    self.assertEqual({x["name"] for x in got["stale"]}, {"Between"})
                    row = next(x for x in got["stale"] if x["quantity"] == "Height")
                    self.assertEqual({k: v for k, v in row.items() if k not in ("says", "measured", "global_id", "ifc_class")},
                                     {"kind": "quantity", "name": "Between", "set": "Qto_WallBaseQuantities", "quantity": "Height"})
                    self.assertAlmostEqual(row["measured"] / row["says"], 2.8 / 2.5, 6)
                for a, b in ((measured, raised), (raised, measured)):
                    got = self.stale(a, b)
                    self.assertEqual((got["ok"], got["count"], got["untried"], got["why"]), (True, 0, 0, None))
                    self.assertGreater(got["checked"], 0)
                    self.assertGreater(got["elements"], 0)

    def test_lowered_with_a_door(self):
        """One side lowers the wall, the other puts a door in it and measures it as high as it was."""
        base = self.house()
        door = {"tool": "create_opening", "wall_id": "Between", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"}
        with_door = self.after(base, door)
        put = self.said(self.after(with_door, {**self.RAISED, "height": 2.2}), with_door, "Between")
        got = self.stale(with_door, put)
        self.assertLessEqual({("Between", "NetVolume"), ("Between", "NetSideArea")}, self.kinds(got))
        self.assertTrue(self.stale(base, with_door)["ok"])

    def test_a_room(self):
        """A room's quantities by its own form."""
        base = self.house()
        higher = self.after(base, {"tool": "edit_element", "id": "West", "height": 2.4})
        got = self.stale(base, self.said(higher, base, "West"))
        self.assertLessEqual({("West", "Height"), ("West", "NetVolume")}, self.kinds(got))
        self.assertTrue(self.stale(base, higher)["ok"])

    def test_arcs(self):
        """A room with arcs in its outline is measured along them, not along their chords."""
        base = self.house()
        room = {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": None, "index": None, "outline": [[20, 0], [24, 0], [24, 4, 22, 6], [20, 4]], "name": "Bay", "long_name": None}], "height": 2.5}
        with_room = self.after(base, room)
        got = self.stale(base, with_room, kinds=("quantities",))
        self.assertEqual((got["ok"], got["checked"], got["untried"]), (True, 6, 0))
        higher = self.after(with_room, {"tool": "edit_element", "id": "Bay", "height": 2.7})
        self.assertEqual(self.kinds(self.stale(with_room, self.said(higher, with_room, "Bay"))), {("Bay", k) for k in ("Height", "GrossVolume", "NetVolume")})

    def test_millimetres(self):
        """In a file that counts in millimetres the values are the file's own, and what holds in metres holds."""
        import ifcopenshell.api.unit
        like = base_model("IFC4")
        ifcopenshell.api.unit.assign_unit(like, units=[ifcopenshell.api.unit.add_si_unit(like, unit_type="LENGTHUNIT", prefix="MILLI")] + [
            ifcopenshell.api.unit.add_si_unit(like, unit_type=k) for k in ("AREAUNIT", "VOLUMEUNIT", "PLANEANGLEUNIT")])
        base = bytes_of(core.convert_units(core._version_open(self.house()), like)[0])
        raised = self.after(base, self.RAISED)
        self.assertEqual(self.stale(base, raised)["count"], 0)
        got = self.stale(base, self.said(raised, base, "Between"))
        self.assertEqual({(round(x["says"], 6), round(x["measured"], 6)) for x in got["stale"] if x["quantity"] == "Height"}, {(2500, 2800)})

    def test_what_operations_write(self):
        """The catalogue's examples, each beside the file before it: the operations keep the quantities and boundaries of what they change, but for those named here."""
        behind = {"create_dormer", "edit_type", "swap_fill"}  # with ifc5d: the roof under a dormer, openings in a wall of another thickness, a door that got another size
        for schema in SCHEMAS:
            model = base_model(schema)
            cs, before, tried = core.ChangeSet(model), bytes_of(model), 0
            for op in examples():
                try:
                    cs.apply([op])
                except (core.ModelOpsError, ImportError):
                    continue
                after = bytes_of(model)
                if after != before:
                    got = core.stale_values(before, after, model=model)
                    self.assertEqual(bytes_of(model), after, op["tool"])
                    if op["tool"] not in behind:
                        self.assertEqual(got["stale"], [], "%s, %s" % (schema, op["tool"]))
                    tried += got["checked"]
                before = after
            self.assertGreater(tried, 100)

    def test_boundaries(self):
        """The rooms whose boundaries are not the faces round them: one side moved the wall, the other's boundaries came along."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                base = self.house(schema)
                m = core._version_open(base)
                wall, west = named(m, "S"), named(m, "West")
                for b in list(west.BoundedBy):  # what bounds the room to the wall is gone, and a face toward another is a little off
                    if b.RelatedBuildingElement == wall:
                        m.remove(b)
                    elif b.RelatedBuildingElement.Name == "W":
                        b.ConnectionGeometry.SurfaceOnRelatingElement.OuterBoundary.Points[0].Coordinates = (0.05, 0.0)
                put = bytes_of(m)
                got = self.stale(base, put, kinds=("boundaries",))
                want = {("boundary", west.GlobalId, "West", named(m, n).GlobalId) for n in "SW"}
                self.assertEqual({tuple(x[k] for k in ("kind", "global_id", "name", "element")) for x in got["stale"]}, want)
                self.assertEqual((got["ok"], got["count"]), (False, 2))
                self.assertEqual(self.stale(base, put, kinds=("quantities",))["count"], 0)
                self.assertEqual(self.stale(put, self.after(put, {**self.RAISED, "id": "E"}), kinds=("boundaries",))["count"], 0, "West's did not hold before either")

    def test_a_wall_moved_from_its_rooms(self):
        """The rooms on both sides of a wall that was moved, when their boundaries are those before."""
        base = self.house()
        m = core._version_open(base)
        wall = named(m, "Between")
        lower = wall.Representation.Representations
        solid = next(i for r in lower if r.RepresentationIdentifier == "Body" for i in r.Items)
        solid.Depth = solid.Depth * 0.8
        got = self.stale(base, bytes_of(m), kinds=("boundaries",))
        self.assertEqual({(x["name"], x["element"]) for x in got["stale"]}, {("West", wall.GlobalId), ("East", wall.GlobalId)})

    def test_stale_before(self):
        """What did not hold before the change is left out, and what the change made stale is not."""
        base = self.house()
        m = core._version_open(base)
        quantities(named(m, "Between"))["NetVolume"][3] = 99.0
        wrong = bytes_of(m)
        steps = {"tool": "set_properties", "ids": ["Between"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}
        self.assertEqual(self.stale(wrong, self.after(wrong, steps))["count"], 0)
        put = self.said(self.after(wrong, self.RAISED), wrong, "Between")
        got = self.kinds(self.stale(wrong, put))
        self.assertIn(("Between", "Height"), got)
        self.assertNotIn(("Between", "NetVolume"), got)
        self.assertIn(("Between", "NetVolume"), self.kinds(self.stale(base, wrong)))

    def test_untried(self):
        """A set by another method and one that several share are told, not compared."""
        base = self.house()
        raised = self.said(self.after(base, self.RAISED), base, "Between")
        for why, change in (("method", lambda m, r: setattr(r.RelatingPropertyDefinition, "MethodOfMeasurement", "By hand")),
                            ("method", lambda m, r: setattr(r.RelatingPropertyDefinition, "Name", "Measures")),
                            ("shared", lambda m, r: setattr(r, "RelatedObjects", [named(m, "Between"), named(m, "S")]))):
            m = core._version_open(raised)
            change(m, next(r for r in named(m, "Between").IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.is_a("IfcElementQuantity")))
            got = self.stale(base, bytes_of(m), kinds=("quantities",))
            self.assertEqual({x["name"] for x in got["stale"]} & {"Between"}, set(), why)
            self.assertGreaterEqual(got["untried"], 1)
            self.assertIn(why, got["untried_for"])
            self.assertIs(got["ok"], True)

    def test_another_form(self):
        """A form that is not the core's is measured by the kernel with ifc5d, and is untried without."""
        m = core._version_open(self.house())
        wall = named(m, "Between")
        body = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Body")
        solid = body.Items[0]
        base = bytes_of(m)
        points = [(0., -.05, 0.), (4., -.05, 0.), (4., .05, 0.), (0., .05, 0.), (0., -.05, 2.), (4., -.05, 2.), (4., .05, 2.), (0., .05, 2.)]
        faces = [(1, 4, 3, 2), (5, 6, 7, 8), (1, 2, 6, 5), (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8)]
        body.Items = [m.createIfcPolygonalFaceSet(m.createIfcCartesianPointList3D(points), None, [m.createIfcIndexedPolygonalFace(f) for f in faces])]
        body.RepresentationType = "Tessellation"
        m.remove(solid)
        put = bytes_of(m)
        with mock.patch.dict(sys.modules, {"ifc5d": None, "ifc5d.qto": None}):
            got = self.stale(base, put, kinds=("quantities",))
        self.assertEqual((got["ok"], got["count"], got["checked"], got["why"], got["untried_for"]), (None, 0, 0, "unread", {"form": 1}))
        if importlib.util.find_spec("ifc5d"):
            got = self.stale(base, put, kinds=("quantities",))
            row = next(x for x in got["stale"] if x["quantity"] == "GrossVolume")
            self.assertAlmostEqual(row["measured"], 0.8, 3)
            self.assertIs(got["ok"], False)

    def test_bounds_of_the_answer(self):
        """limit cuts the list and not the count; more than max_elements is many; nothing changed is nothing to try."""
        base = self.house()
        put = self.said(self.after(base, self.RAISED), base, "Between")
        whole = self.stale(base, put)
        got = self.stale(base, put, limit=1)
        self.assertEqual((got["count"], len(got["stale"])), (whole["count"], 1))
        got = self.stale(base, put, max_elements=1)
        self.assertEqual((got["ok"], got["why"], got["count"], got["stale"]), (None, "many", 0, []))
        self.assertEqual(self.stale(base, put, max_elements=None), whole)
        self.assertEqual(self.stale(base, put, max_elements=whole["elements"]), whole)
        self.assertEqual(core.stale_values(base, put), whole)
        self.assertEqual({k: v for k, v in self.stale(base, base).items() if v}, {"ok": True})
        with self.assertRaises(core.ModelOpsError):
            core.stale_values(base, put, kinds=("areas",))

    def test_what_concerns_nothing(self):
        """Another name, property or storey neighbour is not measured; a wall more on the storey is, alone with its rooms."""
        base = self.house()
        got = self.stale(base, self.after(base, {"tool": "set_properties", "ids": ["Floor"], "pset": "Pset_SlabCommon", "properties": {"FireRating": "EI 60"}}))
        self.assertEqual((got["ok"], got["elements"]), (True, 0))
        got = self.stale(base, self.after(base, {"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [24, 0], "thickness": 0.2, "height": 2.5, "name": "Apart"}), kinds=("quantities",))
        self.assertEqual((got["ok"], got["elements"]), (True, 1))

    def test_why(self):
        base = self.house()
        self.assertEqual(core.stale_values(base, self.house("IFC2X3"))["why"], "schema")
        self.assertEqual(core.stale_values(base, b"no file")["why"], "form")
        lost = base.replace(b"ENDSEC;\nEND-ISO", b"#999990=IFCLOCALPLACEMENT(#999999,#999998);\nENDSEC;\nEND-ISO")
        self.assertEqual(core.stale_values(base, lost)["why"], "dangling")


if __name__ == "__main__":
    unittest.main()
