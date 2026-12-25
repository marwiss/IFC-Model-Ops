# SPDX-License-Identifier: AGPL-3.0-or-later
"""Types taken from a library, lifted to one and updated from one, with their form, their parts and where they came from (P-2640, 1.139.0)."""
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
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.unit as units  # noqa: E402
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_fill_parts import DOOR, hole, model_of  # noqa: E402
from test_framing import box  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_type_parts import parts, piece, volume  # noqa: E402
from test_variants import SINGLE, vary  # noqa: E402

SCHEMAS = ("IFC4", "IFC4X3")
TERMS = "CC BY 4.0, https://creativecommons.org/licenses/by/4.0/"


def sign(schema="IFC4X3", unit=None):
    """A library with a road sign, a type of a post, a board and a base; (the library, the type)."""
    lib = house(schema)
    cs = run(lib, piece("IfcMember", "Post", [2, 2], 0, 0.08, 0.08, 3, predefined_type="POST"), piece("IfcPlate", "Board", [2, 2.05], 2.3, 0.6, 0.01, 0.6),
             piece("IfcFooting", "Base", [2, 2], -0.6, 0.4, 0.4, 0.6, predefined_type="PAD_FOOTING"),
             {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3"], "name": "Sign", "object_type": "Road sign", "predefined_type": "USERDEFINED"})
    whole = cs.refs["new-4"].GlobalId
    t = run(lib, {"tool": "define_type_from_element", "id": whole, "name": "Sign A"}).refs["new-1"]
    if unit:
        vary(lib, SINGLE[unit])
    return lib, t


def bench(schema="IFC4X3", length=1.5, unit=None):
    """A library with a type of one shape, a bench; (the library, the type)."""
    lib = house(schema)
    e = run(lib, piece("IfcFurniture", "Bench", [1, 1], 0, length, 0.4, 0.45)).refs["new-1"].GlobalId
    t = run(lib, {"tool": "define_type_from_element", "id": e, "name": "Bench"}).refs["new-1"]
    if unit:
        vary(lib, SINGLE[unit])
    return lib, t


def among(lib, **more):
    return {"Lib": dict({"file": lib, "name": "Lib", "uri": "https://example.org/lib.ifc", "version": "2026-12"}, **more)}


def change(model, libraries, *ops):
    cs = core.ChangeSet(model, libraries=libraries)
    cs.apply(list(ops))
    return cs


def placed(t, at, name="S", cls="IfcElementAssembly"):
    return {"tool": "create_element", "storey": "Plan 1", "ifc_class": cls, "name": name, "type": t, "at": at}


def size(e, model):
    low, high = box(e)
    return [round(b - a, 4) for a, b in zip(low, high)]


class LibraryTypesTest(unittest.TestCase):
    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def refused(self, words, model, libraries, *ops):
        before = model.to_string()
        with self.assertRaises(core.ModelOpsError) as caught:
            change(model, libraries, *ops)
        self.assertIn(words, str(caught.exception))
        self.assertEqual(model.to_string(), before, "nothing is changed")

    def notes(self, cs):
        return " | ".join(cs.notes)

    def test_a_type_of_parts_comes_with_them(self):
        for schema in SCHEMAS:
            for here, there in ((None, None), ("mm", None), (None, "mm")):
                with self.subTest(schema=schema, here=here, there=there):
                    lib, lt = sign(schema, there)
                    text, model = lib.to_string(), house(schema)
                    if here:
                        vary(model, SINGLE[here])
                    cs = change(model, among(lib, terms=TERMS), {"tool": "append_type", "library": "Lib", "type": "Sign A"}, placed("new-1", [5, 5]))
                    self.assertEqual(lib.to_string(), text, "the library is as it was")
                    t, e = cs.refs["new-1"], cs.refs["new-2"]
                    self.assertEqual((t.GlobalId, [(p.GlobalId, p.Name, el.get_type(p).GlobalId) for p in parts(t)]),
                                     (lt.GlobalId, [(p.GlobalId, p.Name, el.get_type(p).GlobalId) for p in parts(lt)]))
                    self.assertAlmostEqual(volume(e), 3 * 0.0064 + 0.0036 + 0.096, 5)
                    self.assertEqual([round(x, 3) for x in box(parts(e)[1])[0]], [4.7, 5.045, 2.3], "the board where it is in the library")
                    for x in [t] + [el.get_type(p) for p in parts(t)]:
                        ref = next(r.RelatingLibrary for r in x.HasAssociations if r.is_a("IfcRelAssociatesLibrary"))
                        self.assertEqual((ref.Identification, ref.ReferencedLibrary.Name, ref.ReferencedLibrary.Description), (x.GlobalId, "Lib", TERMS))
                    self.assertEqual(len(model.by_type("IfcLibraryInformation")), 1)
                    self.valid(model)

    def test_a_type_of_a_part_is_used_as_it_is(self):
        lib, lt = sign()
        model = house("IFC4X3")
        change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Post"})
        post = next(t for t in model.by_type("IfcMemberType") if t.Name == "Post")
        cs = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"})
        self.assertNotIn("used as it is", self.notes(cs))
        self.assertEqual(el.get_type(parts(cs.refs["new-1"])[0]), post)
        model = house("IFC4X3")
        change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Post"})
        post = next(t for t in model.by_type("IfcMemberType") if t.Name == "Post")
        next(iter(post.RepresentationMaps)).MappedRepresentation.Items[0].Depth = 4.0
        cs = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"})
        self.assertIn("'Post' is here already and is used as it is; the library's is otherwise in its shape", self.notes(cs))
        self.assertEqual(post.RepresentationMaps[0].MappedRepresentation.Items[0].Depth, 4.0)

    def test_parts_that_cannot_come(self):
        lib, lt = sign()
        h = parts(lt)[0]
        h.Representation = el.get_types(el.get_type(h))[0].Representation
        self.refused("a shape of its own instead of its type's", house("IFC4X3"), among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"})
        lib, lt = sign()
        rel = el.get_type(parts(lt)[0]).Types[0]
        rel.RelatedObjects = [o for o in rel.RelatedObjects if o != parts(lt)[0]]
        self.refused("has no type", house("IFC4X3"), among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"})

    def test_a_lifted_type_keeps_where_it_came_from(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, lt = sign(schema)
                model, mine = house(schema), house(schema)
                change(model, among(lib, terms=TERMS), {"tool": "append_type", "library": "Lib", "type": "Sign A"})
                cs = change(mine, {"House": {"file": model, "name": "House"}}, {"tool": "lift_type", "library": "House", "type": "Sign A"})
                t = cs.refs["new-1"]
                for x in [t] + [el.get_type(p) for p in parts(t)]:
                    self.assertEqual([(r.RelatingLibrary.Identification, r.RelatingLibrary.ReferencedLibrary.Name, r.RelatingLibrary.ReferencedLibrary.Description)
                                      for r in x.HasAssociations if r.is_a("IfcRelAssociatesLibrary")], [(x.GlobalId, "Lib", TERMS)])
                    self.assertEqual([r.RelatingContext.is_a() for r in x.HasContext], ["IfcProjectLibrary"])
                self.assertEqual([p.Name for p in parts(t)], ["Post", "Board", "Base"])
                self.valid(mine)

    def test_terms(self):
        lib, _ = bench("IFC2X3")
        model = house("IFC2X3")
        cs = change(model, among(lib, terms=TERMS), {"tool": "append_type", "library": "Lib", "type": "Bench"})
        self.assertIn("IFC2X3 has no place for the terms", self.notes(cs))
        self.valid(model)
        lib, t = bench()
        self.refused("are 3000 characters", house("IFC4X3"), among(lib, terms="x" * 3000), {"tool": "append_type", "library": "Lib", "type": "Bench"})
        model = house("IFC4X3")
        change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Bench"})
        change(model, among(lib, terms=TERMS), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        change(model, among(lib, terms="Another licence"), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        self.assertEqual([x.Description for x in model.by_type("IfcLibraryInformation")], ["Another licence"])

    def test_the_form_follows(self):
        for schema in ("IFC2X3",) + SCHEMAS:
            for unit in (None, "mm"):
                with self.subTest(schema=schema, unit=unit):
                    lib, t = bench(schema, unit=unit)
                    guid, libraries, model = t.GlobalId, among(lib), house(schema)
                    cls = "IfcFurniture" if schema != "IFC2X3" else "IfcFurnishingElement"
                    cs = change(model, libraries, {"tool": "append_type", "library": "Lib", "type": "Bench"}, placed("new-1", [5, 5], cls=cls))
                    e = cs.refs["new-2"]
                    self.assertEqual(size(e, model), [1.5, 0.4, 0.45])
                    count = len(list(model))
                    cs = change(model, libraries, {"tool": "update_type", "library": "Lib", "id": guid})
                    self.assertNotIn("form", self.notes(cs))
                    self.assertEqual(len(list(model)), count, "the same library leaves nothing behind")
                    newer, u = bench(schema, 2.0, unit)
                    u.GlobalId = guid
                    libraries = among(newer, version="2027-01")
                    facts = core.ChangeSet(model, libraries=libraries).library_update_facts(guid, "Lib")
                    self.assertEqual((facts["compared"], facts["elements"], "shape" in facts["differs"]), (unit is None, 1, unit is None))
                    self.assertEqual(len(list(model)), count, "asking changes nothing")
                    cs = change(model, libraries, {"tool": "update_type", "library": "Lib", "id": guid})
                    self.assertIn("has the library's form now, and the 1 of its elements", self.notes(cs))
                    self.assertEqual(size(e, model), [2.0, 0.4, 0.45])
                    self.assertEqual(len(list(model)), count, "the old form is gone")
                    self.valid(model)

    def test_a_profile_follows(self):
        def beam(x):
            lib = house("IFC4X3")
            return lib, run(lib, {"tool": "define_type", "kind": "beam", "name": "B", "predefined_type": None, "profile": {"profile": "rectangle", "x": x, "y": 0.3}, "material": "Wood", "material_category": "wood"}).refs["new-1"]
        lib, t = beam(0.1)
        model = house("IFC4X3")
        e = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "B"},
                   {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "Beam", "type": "new-1", "at": [0, 0], "z": 2, "shape": {"profile": "type", "depth": 4, "along": "x"}}).refs["new-2"]
        self.assertEqual(sorted(size(e, model)), [0.1, 0.3, 4.0])
        newer, u = beam(0.2)
        u.GlobalId = t.GlobalId
        cs = change(model, among(newer, version="2027"), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        self.assertEqual(sorted(size(e, model)), [0.2, 0.3, 4.0], self.notes(cs))
        self.assertEqual(len(model.by_type("IfcMaterialProfileSet")), 1)
        self.valid(model)

    def signs(self, unit=None):
        """A model with three signs of the library's type, the last with a board of its own place; (library, type, model, the signs)."""
        lib, lt = sign(unit=unit)
        model = house("IFC4X3")
        cs = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"}, *(placed("new-1", [5 * i, 5], "S%d" % i) for i in (1, 2, 3)))
        found = [cs.refs["new-%d" % i] for i in (2, 3, 4)]
        change(model, None, {"tool": "transform_elements", "ids": [parts(found[2])[1].GlobalId], "dx": 0, "dy": 0, "dz": -0.5})
        return lib, lt, model, found

    def test_the_parts_follow(self):
        for unit in (None, "mm"):
            with self.subTest(unit=unit):
                lib, lt, model, (a, b, c) = self.signs(unit)
                guids = [p.GlobalId for x in (a, b, c) for p in parts(x)]
                k = 1.0 / units.calculate_unit_scale(lib)
                # The library's next version: the board higher, no base, and a lamp.
                whole = next(e for e in lib.by_type("IfcElementAssembly") if el.get_type(e) == lt)
                run(lib, {"tool": "transform_elements", "ids": [parts(whole)[1].GlobalId], "dx": 0, "dy": 0, "dz": 0.2},
                    {"tool": "delete_elements", "ids": [parts(whole)[2].GlobalId], "confirm": True})
                run(lib, piece("IfcLightFixture", "Lamp", [2, 2], 3, 0.2, 0.2, 0.1), {"tool": "add_to_assembly", "whole": whole.GlobalId, "ids": ["new-1"]})
                run(lib, {"tool": "update_type_from_element", "id": whole.GlobalId})
                self.assertEqual(round(parts(lt)[1].ObjectPlacement.RelativePlacement.Location.Coordinates[2] / k, 4), 2.5)
                libraries = among(lib, version="2027-01")
                before = model.to_string()
                facts = core.ChangeSet(model, libraries=libraries).library_update_facts(lt.GlobalId, "Lib")
                self.assertEqual(model.to_string(), before, "asking changes nothing")
                self.assertEqual((facts["moved"], facts["added"], facts["removed"], facts["follow"], facts["elements"], facts["types"]["new"]), (["Board"], ["Lamp"], ["Base"], 3, 3, ["Lamp"]))
                self.assertEqual([(x["name"], x["why"]) for x in facts["kept"]], [("Board", "place")])
                cs = change(model, libraries, {"tool": "update_type", "library": "Lib", "id": lt.GlobalId})
                self.assertIn("'Board' of", self.notes(cs))
                self.assertEqual([[p.Name for p in parts(x)] for x in (a, b, c)], [["Post", "Board", "Lamp"]] * 3)
                self.assertEqual([round(box(parts(x)[1])[0][2], 3) for x in (a, b, c)], [2.5, 2.5, 1.8], "the one that stood elsewhere stays")
                self.assertEqual([p.GlobalId for x in (a, b, c) for p in parts(x)[:2]], [guids[i] for i in (0, 1, 3, 4, 6, 7)])
                self.assertEqual([round(x, 3) for x in size(parts(a)[2], model)], [0.2, 0.2, 0.1])
                self.valid(model)

    def test_the_type_of_a_part_follows(self):
        lib, lt, model, (a, b, c) = self.signs()
        post = el.get_type(parts(lt)[0])
        post.RepresentationMaps[0].MappedRepresentation.Items[0].Depth = 3.5
        libraries = among(lib, version="2027-01")
        facts = core.ChangeSet(model, libraries=libraries).library_update_facts(lt.GlobalId, "Lib")
        self.assertEqual([(x["type"]["name"], x["differs"], x["elements"]) for x in facts["types"]["updated"]], [("Post", ["shape"], 3)])
        cs = change(model, libraries, {"tool": "update_type", "library": "Lib", "id": lt.GlobalId})
        self.assertIn("'Post', which a part is of, is made as the library's too, in its shape; 3 elements", self.notes(cs))
        self.assertEqual([size(parts(x)[0], model)[2] for x in (a, b, c)], [3.5] * 3)
        self.valid(model)
        # The post from another library is left as it is, and that is said.
        lib, lt, model, (a, b, c) = self.signs()
        mine = next(t for t in model.by_type("IfcMemberType") if t.Name == "Post")
        for r in [r for r in mine.HasAssociations if r.is_a("IfcRelAssociatesLibrary")]:
            model.remove(r)
        el.get_type(parts(lt)[0]).RepresentationMaps[0].MappedRepresentation.Items[0].Depth = 3.5
        libraries = among(lib, version="2027-01")
        self.assertEqual([(x["name"], x["differs"]) for x in core.ChangeSet(model, libraries=libraries).library_update_facts(lt.GlobalId, "Lib")["types"]["kept"]], [("Post", ["shape"])])
        cs = change(model, libraries, {"tool": "update_type", "library": "Lib", "id": lt.GlobalId})
        self.assertIn("'Post' did not come from this library and stays as it is", self.notes(cs))
        self.assertEqual(size(parts(a)[0], model)[2], 3.0)

    def test_a_type_that_came_without_its_parts_gets_them(self):
        """What append_type did from 1.133.0 to 1.138.0: a type without parts, with elements that have nothing."""
        lib, lt = sign()
        model = house("IFC4X3")
        cs = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "Sign A"}, placed("new-1", [5, 5]))
        t, e = cs.refs["new-1"], cs.refs["new-2"]
        change(model, None, {"tool": "delete_elements", "ids": [p.GlobalId for p in parts(e)], "confirm": True})
        for h in parts(t):
            cs.remove_object(h)
        self.assertEqual((parts(t), parts(e)), ([], []))
        change(model, among(lib), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        self.assertEqual([p.Name for p in parts(e)], ["Post", "Board", "Base"])
        self.valid(model)

    def test_a_form_goes_to_the_elements_and_not_to_a_types_parts(self):
        lib, lt, model, (a, b, c) = self.signs()
        post = next(t for t in model.by_type("IfcMemberType") if t.Name == "Post")
        for p in [parts(x)[0] for x in (a, b, c)]:
            p.Representation = None
        post.RepresentationMaps = None
        cs = change(model, among(lib, version="2027-01"), {"tool": "update_type", "library": "Lib", "id": post.GlobalId})
        self.assertEqual([size(parts(x)[0], model)[2] for x in (a, b, c)], [3.0] * 3)
        t = el.get_type(a)
        self.assertEqual([p.Representation for p in parts(t)], [None] * 3)
        self.assertFalse(set(cs.changed) & {p.id() for p in parts(t)}, "what is no element is not said to be changed")

    def test_another_kind_of_type(self):
        lib, t = bench()
        model = house("IFC4X3")
        lt = change(model, among(sign()[0]), {"tool": "append_type", "library": "Lib", "type": "Sign A"}).refs["new-1"]
        t.GlobalId = lt.GlobalId
        self.refused("append_type takes it as a new type", model, among(lib), {"tool": "update_type", "library": "Lib", "id": lt.GlobalId})

    def test_a_door_keeps_its_size(self):
        def door(width, depth=0.1):
            lib = house("IFC4X3")
            return lib, run(lib, {"tool": "define_type", "kind": "door", "name": "D9", "predefined_type": None, "width": width, "height": 2.1, "operation": "SINGLE_SWING_LEFT", "lining_depth": depth}).refs["new-1"]
        lib, t = door(0.9)
        model = house("IFC4X3")
        cs = change(model, among(lib), {"tool": "append_type", "library": "Lib", "type": "D9"}, wall([0, 0], [5, 0]), {"tool": "create_opening", "wall_id": "new-2", "type": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door"})
        d = next(iter(model.by_type("IfcDoor")))
        face = box(d)
        wider, u = door(1.0)
        u.GlobalId = t.GlobalId
        self.refused("another size would need other openings", model, among(wider), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        deeper, u = door(0.9, 0.15)
        u.GlobalId = t.GlobalId
        change(model, among(deeper), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        now = box(d)
        self.assertAlmostEqual((now[1][1] - now[0][1]) - (face[1][1] - face[0][1]), 0.05, 4, "deeper")
        self.assertTrue(any(abs(now[k][1] - face[k][1]) < 1e-6 for k in (0, 1)), "still flush with its face")
        self.valid(model)

    def test_a_door_divided_into_parts_follows(self):
        """A door type divided by fill_to_parts (1.137.0), whose doors have plan symbols beside their parts: they follow the library's all the same."""
        lib, lt, _ = model_of(DOOR, count=1)
        run(lib, {"tool": "fill_to_parts", "type": lt.GlobalId})
        model = house("IFC4X3")
        cs = change(model, among(lib), wall((0, 0), (8, 0)), {"tool": "append_type", "library": "Lib", "type": "D"}, hole(1, width=0.9, height=2.1), hole(3, side="right"))
        t, doors = model.by_guid(lt.GlobalId), model.by_type("IfcDoor")
        self.assertEqual([[p.Name for p in parts(d)] for d in doors], [["Frame", "Leaf", "Handle", "Threshold"]] * 2, cs.notes)
        handle = next(p for p in parts(lt) if p.Name == "Handle")
        at = handle.ObjectPlacement.RelativePlacement.Location
        at.Coordinates = (at.Coordinates[0], at.Coordinates[1], at.Coordinates[2] + 0.1)
        el.get_type(handle).RepresentationMaps[0].MappedRepresentation.Items[0].Depth *= 2
        was, plans = [box(parts(d)[2]) for d in doors], [d.Representation for d in doors]
        cs = change(model, among(lib), {"tool": "update_type", "library": "Lib", "id": t.GlobalId})
        self.assertIn("2 of its 2 occurrences follow", self.notes(cs))
        self.assertNotIn("shape of their own", self.notes(cs))
        for d, (low, high) in zip(doors, was):
            now = box(parts(d)[2])
            self.assertAlmostEqual(now[0][2] - low[2], 0.1, 5)
            self.assertAlmostEqual(sum(b - a for a, b in zip(*now)) - sum(b - a for a, b in zip(low, high)), el.get_type(handle).RepresentationMaps[0].MappedRepresentation.Items[0].Depth / 2, 5)
        self.assertEqual([d.Representation for d in doors], plans, "their symbols stay")
        self.valid(model)


if __name__ == "__main__":
    unittest.main()
