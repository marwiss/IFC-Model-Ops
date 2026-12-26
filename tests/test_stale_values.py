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
        """The catalogue's examples, each beside the file before it: the operations keep the quantities and boundaries of what they change."""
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


LAYERS = [{"material": "Mineral wool", "thickness": 0.17}, {"material": "Concrete", "thickness": 0.2}]
BUILT = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
         {"tool": "define_type", "kind": "wall", "name": "EW1", "layers": LAYERS},
         {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [8, 0], "height": 2.5, "name": "Wall", "type": "new-1"},
         {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1.0, "height": 2.1, "sill": 0, "fill": "door", "name": "Door"},
         {"tool": "create_opening", "wall_id": "new-2", "offset": 4, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": None, "name": "Hole"},
         {"tool": "create_roof", "storey": "Plan 2", "shape": "gable", "outline": [[0, 0], [12, 0], [12, 10], [0, 10]], "pitch": 30, "overhang": 0.4, "thickness": 0.25, "ridge": "x", "name": "Roof"}]
OPENING, SLAB, WALL, ROOF = ("Qto_%sBaseQuantities" % n for n in ("OpeningElement", "Slab", "Wall", "Roof"))


class LeftBehindTest(unittest.TestCase):
    """What create_dormer, edit_type, swap_fill, move_opening and edit_element on an opening leave of the old form (1.168.0): a quantity that is there is counted anew or taken away, and none is written that was not."""

    def each(self):
        """(schema, whether ifc5d is there, a model whose openings are measured)."""
        for schema in SCHEMAS:
            for bare in (True, False):
                if not bare and importlib.util.find_spec("ifc5d") is None:
                    continue
                m = base_model(schema)
                core.ChangeSet(m).apply(BUILT)
                print(schema, "without ifc5d" if bare else "with ifc5d")  # shown when a test fails
                with mock.patch.dict(sys.modules, {"ifc5d": None, "ifc5d.qto": None} if bare else {}):
                    yield schema, bare, m

    def opening(self, m, name="Door"):
        return next(e for e in m.by_type("IfcOpeningElement") if e.Name == name)

    def write(self, m, e, name, values, method="BaseQuantities"):
        import ifcopenshell.api.pset
        qto = ifcopenshell.api.pset.add_qto(m, product=e, name=name)
        qto.MethodOfMeasurement = method
        ifcopenshell.api.pset.edit_qto(m, qto=qto, properties=core.ChangeSet(m).qto_props(name, values))
        return qto

    def said(self, m, e, name):
        """{quantity: metres, m2 or m3} of the element's set of the name; None without one."""
        cs = core.ChangeSet(m)
        rels = cs.qto_rels(e, name)
        per = {"IfcQuantityLength": cs.scale, "IfcQuantityArea": cs.unit_scale("AREAUNIT"), "IfcQuantityVolume": cs.unit_scale("VOLUMEUNIT")}
        return {q.Name: round(q[3] * per[q.is_a()], 5) for q in rels[0].RelatingPropertyDefinition.Quantities} if rels else None

    def sizes(self, w, h, d):
        return {"Width": ("length", w), "Height": ("length", h), "Depth": ("length", d), "Area": ("area", w * h), "Volume": ("volume", w * h * d)}

    def plain(self, w, h, d):
        return {k: round(v, 5) for k, (_, v) in self.sizes(w, h, d).items()}

    def test_the_openings_of_a_type(self):
        for _schema, _bare, m in self.each():
            door, hole = self.opening(m), self.opening(m, "Hole")
            d = (core.ChangeSet(m).hole(door)["y"][1] - core.ChangeSet(m).hole(door)["y"][0]) * core.ChangeSet(m).scale
            self.write(m, door, OPENING, self.sizes(1.0, 2.1, d))
            before = self.said(m, named(m, "Wall"), WALL)
            t = next(x for x in m.by_type("IfcWallType"))
            core.ChangeSet(m).apply([{"tool": "edit_type", "id": t.GlobalId, "layers": [dict(LAYERS[0], thickness=0.12), LAYERS[1]]}])
            self.assertEqual(self.said(m, door, OPENING), self.plain(1.0, 2.1, d - 0.05))
            self.assertIsNone(self.said(m, hole, OPENING), "none is written that was not there")
            after = self.said(m, named(m, "Wall"), WALL)
            self.assertEqual(set(before), set(after))
            self.assertAlmostEqual(after["NetVolume"], before["NetVolume"] / 0.37 * 0.32, 4)

    def test_only_what_is_there(self):
        for _schema, _bare, m in self.each():
            door, hole = self.opening(m), self.opening(m, "Hole")
            self.write(m, door, OPENING, {"Depth": ("length", 9.0)})
            self.write(m, hole, OPENING, {"Depth": ("length", 9.0), "Volume": ("volume", 9.0)}, "By hand")
            core.ChangeSet(m).apply([{"tool": "edit_type", "id": m.by_type("IfcWallType")[0].GlobalId, "layers": [dict(LAYERS[0], thickness=0.12), LAYERS[1]]}])
            self.assertEqual(set(self.said(m, door, OPENING)), {"Depth"})
            self.assertLess(self.said(m, door, OPENING)["Depth"], 1.0)
            self.assertEqual(self.said(m, hole, OPENING), {"Depth": 9.0, "Volume": 9.0}, "measured by another method")

    def test_a_door_made_a_window(self):
        for _schema, _bare, m in self.each():
            door = self.opening(m)
            cs = core.ChangeSet(m)
            d = (cs.hole(door)["y"][1] - cs.hole(door)["y"][0]) * cs.scale
            self.write(m, door, OPENING, self.sizes(1.0, 2.1, d))
            cs.apply([{"tool": "swap_fill", "id": door.GlobalId, "fill": "window", "sill": 0.9, "name": "Window"}])
            self.assertEqual(self.said(m, door, OPENING), self.plain(1.0, 1.2, d))
            window = named(m, "Window")
            self.assertEqual(self.said(m, window, "Qto_WindowBaseQuantities")["Height"], 1.2)

    def through(self, m, o):
        cs = core.ChangeSet(m)
        return (cs.hole(o)["y"][1] - cs.hole(o)["y"][0]) * cs.scale

    def test_an_opening_of_another_size(self):
        """edit_element on an opening, or on the door in it: another width and height, a recess another depth, an opening in a slab another outline."""
        for _schema, _bare, m in self.each():
            door, hole = self.opening(m), self.opening(m, "Hole")
            d = self.through(m, door)
            for o, w, h in ((door, 1.0, 2.1), (hole, 1.2, 1.2)):
                self.write(m, o, OPENING, self.sizes(w, h, d))
            core.ChangeSet(m).apply([{"tool": "edit_element", "id": hole.GlobalId, "width": 1.5, "height": 1.0}, {"tool": "edit_element", "id": named(m, "Door").GlobalId, "width": 0.9}])
            self.assertEqual(self.said(m, hole, OPENING), self.plain(1.5, 1.0, d))
            self.assertEqual(self.said(m, door, OPENING), self.plain(0.9, 2.1, d))
            cs = core.ChangeSet(m)
            cs.apply([{"tool": "create_opening", "wall_id": named(m, "Wall").GlobalId, "offset": 6, "width": 1.0, "height": 1.0, "sill": 0.5, "fill": None, "side": "left", "depth": 0.1, "name": "Recess"},
                      {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "Floor"},
                      {"tool": "create_slab_opening", "slab_id": "new-2", "outline": [[1, 1], [3, 1], [3, 2], [1, 2]], "name": "Shaft"}])
            recess, shaft = self.opening(m, "Recess"), self.opening(m, "Shaft")
            deep = self.through(m, recess)
            self.write(m, recess, OPENING, self.sizes(1.0, 1.0, deep))
            self.write(m, shaft, OPENING, {"Area": ("area", 2.0), "Volume": ("volume", 9.0)})
            core.ChangeSet(m).apply([{"tool": "edit_element", "id": recess.GlobalId, "depth": 0.15}, {"tool": "edit_element", "id": shaft.GlobalId, "outline": [[1, 1], [4, 1], [4, 2], [1, 2]]}])
            self.assertEqual(self.said(m, recess, OPENING), self.plain(1.0, 1.0, deep + 0.05))
            got = self.said(m, shaft, OPENING)
            self.assertEqual((set(got), got["Area"]), ({"Area", "Volume"}, 3.0))
            self.assertAlmostEqual(got["Volume"], core.ChangeSet.solid_volume(shaft), 4)

    def test_an_opening_whose_host_changes(self):
        """Its wall gets another thickness, another type and an arc, its slab another thickness: the opening is drawn anew, and says so."""
        for _schema, _bare, m in self.each():
            wall, door = named(m, "Wall"), self.opening(m)
            core.ChangeSet(m).apply([{"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "Floor"},
                                     {"tool": "create_slab_opening", "slab_id": "new-1", "outline": [[1, 1], [3, 1], [3, 2], [1, 2]], "name": "Shaft"},
                                     {"tool": "define_type", "kind": "wall", "name": "EW2", "layers": [LAYERS[1]]},
                                     {"tool": "create_wall", "storey": "Plan 1", "start": [0, 9], "end": [6, 9], "thickness": 0.2, "height": 2.5, "name": "Plain"},
                                     {"tool": "create_opening", "wall_id": "new-4", "offset": 2, "width": 1.0, "height": 1.0, "sill": 0.5, "fill": None, "name": "Gap"}])
            thin = next(t for t in m.by_type("IfcWallType") if t.Name == "EW2")
            for o in (door, self.opening(m, "Shaft"), self.opening(m, "Gap")):
                self.write(m, o, OPENING, core.ChangeSet(m).opening_values(o))
            for o, step in ((self.opening(m, "Gap"), {"tool": "edit_element", "id": named(m, "Plain").GlobalId, "thickness": 0.3}),
                            (self.opening(m, "Gap"), {"tool": "edit_element", "id": named(m, "Plain").GlobalId, "through": [3, 9.8]}),
                            (door, {"tool": "change_type", "ids": [wall.GlobalId], "type": thin.GlobalId}),
                            (self.opening(m, "Shaft"), {"tool": "edit_element", "id": named(m, "Floor").GlobalId, "thickness": 0.4})):
                was = self.said(m, o, OPENING)
                core.ChangeSet(m).apply([step])
                cs = core.ChangeSet(m)
                now = self.said(m, o, OPENING)
                self.assertNotEqual(now, was, step)
                self.assertAlmostEqual(now["Volume"], core.ChangeSet.solid_volume(o), 4)
                self.assertEqual(now, {k: round(v, 5) for k, (_, v) in cs.opening_values(o).items()}, step)

    def test_an_opening_in_another_wall(self):
        for _schema, _bare, m in self.each():
            hole = self.opening(m, "Hole")
            d = self.through(m, hole)
            self.write(m, hole, OPENING, self.sizes(1.2, 1.2, d))
            core.ChangeSet(m).apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 5], "end": [8, 5], "thickness": 0.1, "height": 2.5, "name": "Thin"},
                                     {"tool": "move_opening", "id": hole.GlobalId, "wall_id": "new-1", "offset": 2}])
            self.assertEqual(self.said(m, hole, OPENING), self.plain(1.2, 1.2, d - 0.27))

    def test_what_cannot_be_counted(self):
        """An opening of another form: its volume is the kernel's, and what only ifc5d measures is taken away without it, the set too when nothing is left."""
        for _schema, bare, m in self.each():
            door = self.opening(m)
            cs = core.ChangeSet(m)
            self.write(m, door, OPENING, self.sizes(1.0, 2.1, 0.5))
            solid = door.Representation.Representations[0].Items[0]
            door.Representation.Representations[0].Items = [m.createIfcBooleanResult("UNION", solid, solid)]
            cs.leave_behind(door, *cs.OPENING_KEYS)
            cs.count_left()
            got = self.said(m, door, OPENING)
            self.assertEqual(set(got), {"Volume"} if bare else {"Width", "Height", "Depth", "Area", "Volume"})
            self.assertEqual(any("taken away" in n for n in cs.notes), bare)
            self.write(m, self.opening(m, "Hole"), OPENING, {"Area": ("area", 5.0)})
            self.opening(m, "Hole").Representation = None
            cs.leave_behind(self.opening(m, "Hole"), "Area")
            cs.count_left()
            self.assertIsNone(self.said(m, self.opening(m, "Hole"), OPENING))

    def test_a_dormer(self):
        """The net area and volume of the roof's slab and the net area of the roof: less what the dormer's opening takes, as the kernel measures its volume; a set without them gets none."""
        for _schema, _bare, m in self.each():
            roof = next(e for e in m.by_type("IfcRoof"))
            slabs = [o for r in roof.IsDecomposedBy for o in r.RelatedObjects]
            old, whole = {s.id(): self.said(m, s, SLAB) for s in slabs}, self.said(m, roof, ROOF)
            self.assertEqual(whole["NetArea"], whole["GrossArea"])
            core.ChangeSet(m).apply([{"tool": "create_dormer", "roof_id": roof.GlobalId, "side": "-y", "center": 4, "width": 2, "height": 1.4, "setback": 0.6, "name": "Dormer"}])
            cut = next(s for s in slabs if s.HasOpenings)
            new = self.said(m, cut, SLAB)
            self.assertEqual({k: v for k, v in new.items() if k[:3] != "Net"}, {k: v for k, v in old[cut.id()].items() if k[:3] != "Net"})
            self.assertAlmostEqual(new["NetVolume"], core.ChangeSet.solid_volume(cut), 4)
            self.assertAlmostEqual(new["NetArea"], new["NetVolume"] / new["Width"], 3)
            self.assertLess(new["NetArea"], new["GrossArea"] - 3)
            self.assertAlmostEqual(self.said(m, roof, ROOF)["NetArea"], whole["NetArea"] - new["GrossArea"] + new["NetArea"], 3)
            other = next(s for s in slabs if not s.HasOpenings)
            cs = core.ChangeSet(m)
            for e, name in ((other, SLAB), (roof, ROOF)):
                cs.edit_qto(cs.qto_rels(e, name)[0].RelatingPropertyDefinition, {"NetArea": None})
            cs.apply([{"tool": "create_dormer", "roof_id": roof.GlobalId, "side": "+y", "center": 4, "width": 2, "height": 1.4, "setback": 0.6, "name": "Other"}])
            self.assertNotIn("NetArea", self.said(m, other, SLAB))
            self.assertNotIn("NetArea", self.said(m, roof, ROOF))
            self.assertAlmostEqual(self.said(m, other, SLAB)["NetVolume"], core.ChangeSet.solid_volume(other), 4)

    def test_a_roof_window(self):
        """The net area of the whole roof when an opening is made in one of its slabs, and when it gets another outline (1.169.0): the sum of its slabs', and none where there was none."""
        for _schema, _bare, m in self.each():
            roof = m.by_type("IfcRoof")[0]
            slabs = [o for r in roof.IsDecomposedBy for o in r.RelatedObjects]
            nets = lambda: round(sum(self.said(m, s, SLAB)["NetArea"] for s in slabs), 3)  # noqa: E731
            whole = self.said(m, roof, ROOF)
            low = min(slabs, key=lambda s: core.ChangeSet(m).slab_plane(s)["world"][3][1])
            made = {"tool": "create_slab_opening", "slab_id": low.GlobalId, "outline": [[2, 1], [3, 1], [3, 2], [2, 2]], "name": "Roof window"}
            core.ChangeSet(m).apply([made])
            first = self.said(m, roof, ROOF)
            self.assertLess(nets(), whole["NetArea"] - 1)
            self.assertAlmostEqual(first["NetArea"], nets(), 3)
            self.assertEqual({k: v for k, v in first.items() if k != "NetArea"}, {k: v for k, v in whole.items() if k != "NetArea"})
            window = self.opening(m, "Roof window")
            core.ChangeSet(m).apply([{"tool": "edit_element", "id": window.GlobalId, "outline": [[2, 1], [5, 1], [5, 2], [2, 2]]}])
            self.assertLess(nets(), first["NetArea"] - 2)
            self.assertAlmostEqual(self.said(m, roof, ROOF)["NetArea"], nets(), 3)
            core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [window.GlobalId], "confirm": True}])
            self.assertAlmostEqual(self.said(m, roof, ROOF)["NetArea"], whole["NetArea"], 3)
            core.ChangeSet(m).apply([made])
            window = self.opening(m, "Roof window")
            cs = core.ChangeSet(m)
            cs.edit_qto(cs.qto_rels(roof, ROOF)[0].RelatingPropertyDefinition, {"NetArea": None})
            cs.apply([dict(made, outline=[[7, 1], [8, 1], [8, 2], [7, 2]]), {"tool": "edit_element", "id": window.GlobalId, "outline": [[2, 1], [3, 1], [3, 2], [2, 2]]}])
            self.assertNotIn("NetArea", self.said(m, roof, ROOF))


if __name__ == "__main__":
    unittest.main()
