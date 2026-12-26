# SPDX-License-Identifier: AGPL-3.0-or-later
"""Elements of another file, drawn spaces, wall framing and reinforcing bars, 1.62.0, catalogue 1.53.0."""
import collections
import importlib.util
import math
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
import ifcopenshell.util.placement  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_parts import wall  # noqa: E402
from test_pipes import pipe, ports  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402


def measure(e):
    """(volume, corners) of an element's body in the project, as test_geometry's measure gives them, for bodies of many triangles."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, e).geometry
    v, f = list(shape.verts), list(shape.faces)
    v, volume = [v[i:i + 3] for i in range(0, len(v), 3)], 0.0
    for i in range(0, len(f), 3):
        a, b, c = (v[k] for k in f[i:i + 3])
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return abs(volume), v


def box(e):
    """(least corner, greatest corner) of an element's body in the project."""
    corners = measure(e)[1]
    return tuple(tuple(round(f(p[k] for p in corners), 3) + 0.0 for k in range(3)) for f in (min, max))


def from_library(model, lib, *ops):
    cs = core.ChangeSet(model, libraries={"Lib": {"file": lib, "name": "Lib", "uri": "https://example.com/lib.ifc"}})
    cs.apply(list(ops))
    cs.finish()
    return cs


class AppendTest(unittest.TestCase):
    def test_an_element_with_its_opening_type_and_ports(self):
        for schema in SCHEMAS:
            for unit in ("METRE", "MILLIMETRE"):
                with self.subTest(schema, unit=unit):
                    lib = house(schema)
                    cs = run(lib, wall((1, 1), (4, 1), name="W"), {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.5, "height": 1, "sill": 1},
                             {"tool": "define_type", "kind": "beam", "name": "B 100", "material": "Steel"},
                             {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "B", "type": "new-3", "at": [5, 5], "z": 2, "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "depth": 3, "along": "x"}},
                             {"tool": "set_properties", "ids": ["new-4"], "pset": "Pset_BeamCommon", "properties": {"Reference": "B1"}})
                    beam = cs.refs["new-4"].GlobalId
                    if unit == "MILLIMETRE":
                        lib = ifcopenshell.util.unit.convert_file_length_units(lib, "MILLIMETRE")
                    model = house(schema)
                    cs = from_library(model, lib, {"tool": "append_element", "library": "Lib", "element": "B", "at": [0, 0], "rotation": 90},
                                      {"tool": "append_element", "library": "Lib", "element": beam, "name": "B again"},
                                      {"tool": "append_element", "library": "Lib", "element": "W", "at": [10, 0]})
                    a, b, w = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                    self.assertEqual(box(a), ((-0.05, 0, 1.9), (0.05, 3, 2.1)))
                    self.assertEqual(box(b), ((5, 4.95, 1.9), (8, 5.05, 2.1)))
                    self.assertEqual(b.Name, "B again")
                    self.assertEqual(len({a.GlobalId, b.GlobalId, beam}), 3)
                    self.assertEqual(el.get_type(a), el.get_type(b))
                    self.assertEqual(len(model.by_type("IfcRelDefinesByType")), 1)
                    self.assertEqual(el.get_psets(a)["Pset_BeamCommon"]["Reference"], "B1")
                    self.assertNotEqual(el.get_psets(a)["Pset_BeamCommon"]["id"], el.get_psets(b)["Pset_BeamCommon"]["id"])
                    self.assertEqual(len(w.HasOpenings), 1)
                    self.assertAlmostEqual(measure(w)[0], measure(cs_wall(lib))[0], 5)
                    self.assertEqual(box(w)[0][0], 10)
                    self.assertEqual(len(model.by_type("IfcProject")), 1)
                    self.assertEqual(rule_errors(model), [])

    def test_a_wall_with_its_doors(self):
        """The doors and windows in a wall's openings come along where they stand in it (1.64.0), each time with new GlobalIds."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib = house(schema)
                run(lib, wall((1, 1), (6, 1), name="W"), {"tool": "define_type", "kind": "door", "name": "D9"},
                    {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D", "type": "new-2"},
                    {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 0.5, "height": 1, "sill": 1},
                    {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "width": 0.6, "height": 1.2, "sill": 0.9, "fill": "window", "name": "F"})
                was = {x.Name: box(x) for x in lib.by_type("IfcDoor") + lib.by_type("IfcWindow")}
                model = house(schema)
                cs = from_library(model, ifcopenshell.util.unit.convert_file_length_units(lib, "MILLIMETRE"), {"tool": "append_element", "library": "Lib", "element": "W", "at": None},
                                  {"tool": "append_element", "library": "Lib", "element": "W", "at": [0, 5], "rotation": 90})
                a, b = cs.refs["new-1"], cs.refs["new-2"]
                self.assertEqual(len(cs.refs), 2, "one ref a step")
                self.assertEqual([len(w.HasOpenings) for w in (a, b)], [3, 3])
                fills = [{r.RelatedBuildingElement.Name: r.RelatedBuildingElement for v in w.HasOpenings for r in v.RelatedOpeningElement.HasFillings} for w in (a, b)]
                near = lambda p, q: [[round(c, 3) + 0.0 for c in x] for x in p] == [[round(c, 3) + 0.0 for c in x] for x in q]  # noqa: E731
                self.assertTrue(all(near(box(x), was[k]) for k, x in fills[0].items()) and set(fills[0]) == set(was), {k: box(x) for k, x in fills[0].items()})
                (x0, y0, z0), (x1, y1, z1) = was["D"]
                self.assertTrue(near(box(fills[1]["D"]), ((1 - y1, 5 + x0 - 1, z0), (1 - y0, 5 + x1 - 1, z1))), box(fills[1]["D"]))
                storey = el.get_container(a)
                self.assertTrue(all(el.get_container(x) == storey for f in fills for x in f.values()))
                self.assertEqual({el.get_type(f["D"]).Name for f in fills}, {"D9"})
                self.assertEqual(len({x.GlobalId for x in model.by_type("IfcRoot")}), len(model.by_type("IfcRoot")))
                self.assertEqual(rule_errors(model), [])

    def test_an_assembly_and_a_pipe(self):
        lib = house("IFC4")
        cs = run(lib, wall((0, 0), (3, 0), name="W"), {"tool": "create_wall_framing", "id": "new-1", "name": "F"}, pipe([(0, 5), (2, 5)], name="P", ports={"flow": "along"}))
        count = len(cs.refs["new-2"].IsDecomposedBy[0].RelatedObjects)
        was = sorted([round(c, 6) for c in box(x)[0]] for x in cs.refs["new-2"].IsDecomposedBy[0].RelatedObjects)  # a SET, in no order
        model = house("IFC4")
        cs = from_library(model, lib, {"tool": "append_element", "library": "Lib", "element": "F", "at": [0, 2]}, {"tool": "append_element", "library": "Lib", "element": "P", "at": [0, 0]})
        f, p = cs.refs["new-1"], cs.refs["new-2"]
        parts = f.IsDecomposedBy[0].RelatedObjects
        self.assertEqual(len(parts), count)
        now = sorted([round(c, 6) for c in box(x)[0]] for x in parts)
        self.assertEqual([[round(b[k] - a[k], 3) for k in range(3)] for a, b in zip(was, now)], [[0, 2, 0]] * count)
        self.assertEqual({p.ProfileName for f in (lib, model) for p in f.by_type("IfcRectangleProfileDef") if p.ProfileName}, {"45x200"}, "the plates' and the studs', each with its own sides")
        self.assertEqual({k: v[:2] for k, v in ports(cs, p).items()}, {"Start": ("SINK", [0, 0, 0]), "End": ("SOURCE", [2, 0, 0])})
        self.assertEqual(rule_errors(model), [])
        for ops, why in (({"element": "X"}, "has no element 'X'"), ({"element": lib.by_type("IfcMemberType")[0].GlobalId if lib.by_type("IfcMemberType") else "Y"}, "no "), ({"element": "Stud"}, "elements named")):
            with self.assertRaises(core.ModelOpsError) as got:
                from_library(model, lib, dict({"tool": "append_element", "library": "Lib"}, **ops))
            self.assertIn(why, str(got.exception))


def cs_wall(model):
    return model.by_type("IfcWall")[0]


class SameNameTest(unittest.TestCase):
    def test_a_profile_the_model_has_of_the_name(self):
        """A type and an element keep their own profile when the model has another one of its name."""
        def beam(width):
            return {"tool": "define_type", "kind": "beam", "name": "B%g" % width, "layers": None, "profile": {"profile": "rectangle", "x": width, "y": 0.4, "radius": None}, "material": None}
        lib, model = house("IFC4"), house("IFC4")
        run(lib, beam(0.2))
        run(model, beam(0.3))
        for f in (lib, model):
            for p in f.by_type("IfcRectangleProfileDef"):
                p.ProfileName = "P1"
        t = from_library(model, lib, {"tool": "append_type", "library": "Lib", "type": "B0.2"}).refs["new-1"]
        profile = t.HasAssociations[0].RelatingMaterial.MaterialProfiles[0].Profile
        self.assertEqual((profile.ProfileName, profile.XDim), ("P1", 0.2))
        self.assertEqual({p.ProfileName for f in (lib, model) for p in f.by_type("IfcRectangleProfileDef")}, {"P1"})


class SpaceTest(unittest.TestCase):
    def test_outline(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                room = {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": model.by_type("IfcBuildingStorey")[0].GlobalId, "name": "101", "at": [2, 2], "outline": [[2, 2], [2, 5], [6, 5], [6, 2]], "height": 2.5}
                e = run(model, room).refs["new-1"]
                self.assertEqual(box(e), ((2, 2, 0), (6, 5, 2.5)))
                self.assertAlmostEqual(quantity(e, "NetFloorArea"), 12, 6)
                refused(self, model, "overlaps the space", dict(room, name="102", outline=[[5, 2], [8, 2], [8, 5]]))
                refused(self, model, "crosses itself", dict(room, name="102", outline=[[8, 2], [10, 5], [10, 2], [8, 5]]))
                refused(self, model, "outline must be", dict(room, name="102", outline=None))
                zone = {"tool": "create_spatial", "ifc_class": "IfcBuilding", "name": "B", "outline": [[0, 0], [1, 0], [1, 1]]}
                refused(self, model, "outline and height are for", zone)
                self.assertEqual(rule_errors(model), [])


class FramingTest(unittest.TestCase):
    def test_a_wall_with_a_door_and_a_window(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.12, height=2.5), {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 1.2, "height": 1.2, "sill": 0.9},
                         {"tool": "create_wall_framing", "id": "new-1", "material": "C24", "material_category": "wood"})
                f = cs.refs["new-4"]
                parts = f.IsDecomposedBy[0].RelatedObjects
                self.assertEqual(collections.Counter(p.Name for p in parts), {"Stud": 6, "King stud": 4, "Trimmer": 4, "Header": 2, "Sill": 1, "Bottom plate": 2, "Top plate": 1, "Cripple stud": 4})
                self.assertEqual(box(next(p for p in parts if p.Name == "Top plate")), ((0, -0.06, 2.455), (6, 0.06, 2.5)))
                self.assertEqual(box(next(p for p in parts if p.Name == "Sill"))[0][2], 0.855)
                headers = sorted(box(p) for p in parts if p.Name == "Header")
                self.assertEqual(headers[0], ((0.955, -0.06, 2.1), (1.945, 0.06, 2.295)))
                role = "ObjectType" if schema == "IFC2X3" else "PredefinedType"
                self.assertEqual({(p.is_a(), getattr(p, role)) for p in parts}, {("IfcMember", "STUD"), ("IfcMember", "PLATE"), ("IfcBeam", "LINTEL")})
                self.assertEqual({el.get_material(p).Name for p in parts}, {"C24"})
                solid = sum(measure(p)[0] for p in parts)
                clear = 0.12 * (6 * 2.5 - 0.9 * 2.1 - 1.2 * 1.2)
                self.assertLess(solid, clear)
                self.assertFalse(overlaps([box(p) for p in parts]))
                self.assertEqual(rule_errors(model), [])

    def test_the_wall_is_counted_without_its_frame(self):
        """An IfcRelInterferesElements says that the frame lies within the wall, whose net volume is counted without it (P-2646, 1.132.0)."""
        frame = {"tool": "create_wall_framing", "id": "new-1"}
        forms = {"straight": {}, "leaning": {"slant": 10}, "curved": {"through": [3, 1]}}
        for schema in SCHEMAS:
            for name, more in forms.items():
                with self.subTest(schema, form=name):
                    model = house(schema)
                    w = dict(wall((0, 0), (6, 0)), thickness=0.2, height=2.5, **more)
                    cs = run(model, w, {"tool": "create_opening", "wall_id": "new-1", "offset": 2.4, "width": 1.2, "height": 1.2, "sill": 0.9}, frame)
                    w, f = cs.refs["new-1"], cs.refs["new-3"]
                    solid, parts = measure(w)[0], sum(measure(p)[0] for p in f.IsDecomposedBy[0].RelatedObjects)
                    self.assertGreater(parts, 0.1)
                    gross = quantity(w, "GrossVolume")
                    if schema == "IFC2X3":
                        self.assertAlmostEqual(quantity(w, "NetVolume"), solid, 2)
                        self.assertTrue(any("counts the frame too" in n for n in cs.notes), cs.notes)
                        continue
                    rel, = w.InterferesElements
                    self.assertEqual((rel.RelatedElement, rel.ImpliedOrder), (f, True))
                    self.assertAlmostEqual(quantity(w, "NetVolume"), solid - parts, 2)
                    self.assertEqual(rule_errors(model), [])
                    if importlib.util.find_spec("ifc5d"):  # what measures needs it, the rest does not
                        run(model, {"tool": "compute_quantities", "ids": None})  # measured on the bodies, the frame is still the wall's to leave out
                    self.assertAlmostEqual(quantity(w, "NetVolume"), solid - parts, 2)
                    stud = next(p for p in f.IsDecomposedBy[0].RelatedObjects if p.Name == "Stud")
                    less = measure(stud)[0]
                    run(model, {"tool": "delete_elements", "ids": [stud.GlobalId], "confirm": True})
                    self.assertAlmostEqual(quantity(w, "NetVolume"), solid - parts + less, 2)
                    run(model, {"tool": "delete_elements", "ids": [f.GlobalId], "confirm": True})
                    self.assertAlmostEqual(quantity(w, "NetVolume"), solid, 2)
                    self.assertAlmostEqual(quantity(w, "GrossVolume"), gross, 6)
                    self.assertFalse(model.by_type("IfcRelInterferesElements"))
                    self.assertEqual(rule_errors(model), [])

    def test_a_frame_of_an_earlier_version(self):
        """A frame that no relationship ties to its wall is tied by relate_interference; one that is not all within the wall takes nothing from it."""
        model = house("IFC4X3")
        cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.2, height=2.5), {"tool": "create_wall_framing", "id": "new-1"})
        w, f = cs.refs["new-1"], cs.refs["new-2"]
        tie = {"tool": "relate_interference", "element": w.GlobalId, "other": f.GlobalId}
        parts = sum(measure(p)[0] for p in f.IsDecomposedBy[0].RelatedObjects)
        run(model, dict(tie, remove=True))
        self.assertAlmostEqual(quantity(w, "NetVolume"), 3.0, 6)
        run(model, dict(tie, implied_order=True))
        self.assertAlmostEqual(quantity(w, "NetVolume"), 3.0 - parts, 4)
        run(model, {"tool": "transform_elements", "ids": [f.GlobalId], "dx": 0, "dy": 3, "dz": 0})
        self.assertAlmostEqual(quantity(w, "NetVolume"), 3.0, 6)

    def test_layers_and_refusals(self):
        model = house("IFC4")
        layers = [{"material": "Board", "thickness": 0.02}, {"material": "Studs", "thickness": 0.145, "role": "load_bearing"}, {"material": "Gypsum", "thickness": 0.013}]
        cs = run(model, {"tool": "define_type", "kind": "wall", "name": "Y", "layers": layers}, dict(wall((0, 0), (3, 0)), thickness=0.178, type="new-1"),
                 {"tool": "create_wall_framing", "id": "new-2", "top_plates": 2}, dict(wall((0, 9), (3, 9)), thickness=0.1), {"tool": "create_opening", "wall_id": "new-4", "offset": 0.05, "width": 0.9, "height": 2, "sill": 0})
        low, high = box(cs.refs["new-3"].IsDecomposedBy[0].RelatedObjects[0])
        self.assertEqual((low[1], high[1]), (-0.069, 0.076))
        refused(self, model, "layer must be", {"tool": "create_wall_framing", "id": cs.refs["new-2"].GlobalId, "layer": 4})
        refused(self, model, "too thin for a frame", {"tool": "create_wall_framing", "id": cs.refs["new-2"].GlobalId, "layer": 3})
        refused(self, model, "no room for the studs beside it", {"tool": "create_wall_framing", "id": cs.refs["new-4"].GlobalId})
        self.assertEqual(rule_errors(model), [])


    def test_at_joined_corners(self):
        """The frames of upright walls that meet follow the walls' joined bodies, whichever join, and do not lie in each other (1.80.0)."""
        for schema in SCHEMAS:
            for join in (None, "mitre", "butt"):
                with self.subTest(schema, join=join):
                    model = house(schema)
                    ops = [dict(wall((0, 0), (6, 0)), thickness=0.2, height=2.5), dict(wall((6, 0), (6, 5)), thickness=0.2, height=2.5)]
                    ops += [{"tool": "join_walls", "ids": ["new-1", "new-2"], "join": join}] if join else []
                    cs = run(model, *ops, {"tool": "create_wall_framing", "id": "new-1"}, {"tool": "create_wall_framing", "id": "new-2"})
                    frames = [[box(p) for p in cs.refs[r].IsDecomposedBy[0].RelatedObjects] for r in ("new-3", "new-4")]
                    self.assertFalse(overlaps(frames[0] + frames[1]))
                    for w, parts in zip(("new-1", "new-2"), frames):
                        a, b = box(cs.refs[w])
                        self.assertTrue(all(lo[k] > a[k] - 0.002 and hi[k] < b[k] + 0.002 for lo, hi in parts for k in range(3)))
                    self.assertEqual(sum("as it is joined" in n for n in cs.notes), 2, cs.notes)
                    self.assertEqual(rule_errors(model), [])
        model = house("IFC4")
        self.assertFalse(any("as it is joined" in n for n in run(model, dict(wall((0, 0), (6, 0)), thickness=0.2), {"tool": "create_wall_framing", "id": "new-1"}).notes), "nothing said of a wall that stands alone")

    def test_mitred_corners(self):
        """The first wall framed takes a mitred corner at a right angle and the other's frame stops against it (P-1452, 1.93.0)."""
        frame = lambda ref, **more: dict({"tool": "create_wall_framing", "id": ref}, **more)  # noqa: E731
        mitre = {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"}
        ways = {"end to start": ((0, 0), (6, 0), (6, 0), (6, 5)), "end to end": ((0, 0), (6, 0), (6, 5), (6, 0)), "start to start": ((6, 0), (0, 0), (6, 0), (6, 5))}
        for schema in SCHEMAS:
            for name, (a, b, c, d) in ways.items():
                for order in (("new-1", "new-2"), ("new-2", "new-1")):
                    for thick in (0.2, 0.3) if name == "end to start" else (0.2,):
                        with self.subTest(schema, way=name, order=order, thick=thick):
                            model = house(schema)
                            cs = run(model, dict(wall(a, b), thickness=0.2, height=2.5), dict(wall(c, d), thickness=thick, height=2.5), mitre, *(frame(o) for o in order))
                            first, second = ([(p.Name, *box(p)) for p in cs.refs[r].IsDecomposedBy[0].RelatedObjects] for r in ("new-3", "new-4"))
                            self.assertFalse(overlaps([p[1:] for p in first + second]))
                            corner = (6 + thick / 2, -0.1)  # the outside of the corner
                            self.assertTrue(any(n == "Stud" and abs(hi[0] - corner[0]) < 0.002 and abs(lo[1] - corner[1]) < 0.002 for n, lo, hi in first))
                            self.assertEqual([sum(n == "Corner stud" for n, _, _ in x) for x in (first, second)], [1, 0])
                            self.assertTrue(any("takes the corner with" in n for n in cs.notes) and any("leaves the corner to" in n for n in cs.notes), cs.notes)
                            self.assertEqual(rule_errors(model), [])
        model = house("IFC4")  # a lower wall's corner is not the higher one's to take
        cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.2, height=3), dict(wall((6, 0), (6, 5)), thickness=0.2, height=2.5), mitre, frame("new-1"), frame("new-2"))
        first, second = ([box(p) for p in cs.refs[r].IsDecomposedBy[0].RelatedObjects] for r in ("new-3", "new-4"))
        self.assertFalse(overlaps(first + second))
        self.assertAlmostEqual(max(hi[0] for _, hi in first), 5.9, 3)
        self.assertAlmostEqual(min(lo[1] for lo, _ in second), -0.1, 3)
        model = house("IFC4")  # another angle
        cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.2, height=2.5), dict(wall((6, 0), (9, 4)), thickness=0.2, height=2.5), mitre, frame("new-1"))
        self.assertTrue(any("without a stud" in n for n in cs.notes), cs.notes)

    def test_curved_under_a_roof(self):
        """A curved wall's frame lies level below the roof's lowest point over it (P-1452, 1.93.0)."""
        c = math.cos(math.radians(45)) * 4
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                w = run(model, dict(wall((4, 0), (0, 4)), thickness=0.12, height=2.5, through=[c, c])).refs["new-1"]
                cut = core.ChangeSet(model)  # a plane of its own
                n = [math.sin(math.radians(10)) * k for k in (math.cos(1), math.sin(1))] + [math.cos(math.radians(10))]
                cut.set_wall_planes(cut.wall_form(w), roofs=[([0.0, 0.0, cut.u(2.9)], n)])
                least = min(v[2] for v in measure(w)[1] if v[2] > 1)
                self.assertLess(least, 2.4)
                cs = run(model, {"tool": "create_wall_framing", "id": w.GlobalId})
                parts = cs.refs["new-1"].IsDecomposedBy[0].RelatedObjects
                self.assertAlmostEqual(max(box(p)[1][2] for p in parts), least, 2)
                self.assertTrue(any("lowest point of the roof" in n for n in cs.notes), cs.notes)
                self.assertEqual(rule_errors(model), [])

    def test_under_a_roof(self):
        """A gable wall's plates follow both slopes and meet under the ridge, and its studs are cut to them; under one slope across it the
        frame stays flat below it (1.78.0)."""
        roof = {"tool": "create_roof", "storey": "Plan 1", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "shape": "gable", "pitch": 30, "thickness": 0.2, "ridge": "x", "overhang": 0.3, "base": 2.5}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, dict(wall((0, 0), (0, 6)), thickness=0.12, height=2.5), dict(wall((0, 0), (8, 0)), thickness=0.12, height=2.5), roof,
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 0.9, "height": 1.2, "sill": 0.9},
                         {"tool": "extend_walls", "ids": ["new-1", "new-2"], "to": "new-3"},
                         {"tool": "create_wall_framing", "id": "new-1", "top_plates": 2}, {"tool": "create_wall_framing", "id": "new-2"})
                w, f = cs.refs["new-1"], cs.refs["new-5"]
                parts = f.IsDecomposedBy[0].RelatedObjects
                plates = [p for p in parts if p.Name == "Top plate"]
                self.assertEqual(len(plates), 4)
                self.assertGreater(box(w)[1][2], 3.5)
                for k in range(3):  # within the wall
                    self.assertGreaterEqual(min(box(p)[0][k] for p in parts), box(w)[0][k] - 0.002)
                    self.assertLessEqual(max(box(p)[1][k] for p in parts), box(w)[1][k] + 0.002)
                self.assertAlmostEqual(max(box(p)[1][2] for p in plates), box(w)[1][2], 1)
                for p in plates:
                    lo, hi = box(p)
                    self.assertAlmostEqual(measure(p)[0], 0.045 * 0.12 * (hi[1] - lo[1]) / math.cos(math.radians(30)), 5)
                heights = {round(box(p)[1][2], 2) for p in parts if p.Name in ("Stud", "King stud")}
                self.assertGreater(len(heights), 3)
                self.assertEqual({r.RepresentationType for p in parts if p.Name in ("Top plate", "King stud") for r in p.Representation.Representations}, {"Clipping"})
                self.clear(parts)
                flat = cs.refs["new-6"].IsDecomposedBy[0].RelatedObjects
                self.assertLessEqual(max(box(p)[1][2] for p in flat), box(cs.refs["new-2"])[1][2] + 0.002)
                self.assertEqual({r.RepresentationType for p in flat for r in p.Representation.Representations}, {"SweptSolid"})
                self.assertEqual(rule_errors(model), [])

    def clear(self, parts):
        """No two of the parts lie in each other: the volume of all is that of their union."""
        import ifcopenshell.geom
        import numpy as np
        import shapely
        from shapely.geometry import MultiPoint
        flat = []
        for p in parts:  # each a prism across the wall: its outline in the wall's plane
            m = (getattr(ifcopenshell.util.placement, "get_local_placement", None) or ifcopenshell.util.placement.get_placement)(p.ObjectPlacement)
            whole = (getattr(ifcopenshell.util.placement, "get_local_placement", None) or ifcopenshell.util.placement.get_placement)(p.Decomposes[0].RelatingObject.ObjectPlacement)
            s = ifcopenshell.geom.settings()
            v = ifcopenshell.geom.create_shape(s, p).geometry.verts
            pts = np.linalg.inv(whole) @ m @ np.vstack([np.array(v).reshape(-1, 3).T, np.ones(len(v) // 3)])
            flat.append(MultiPoint([(x, z) for x, z in zip(pts[0], pts[2])]).convex_hull)
        self.assertAlmostEqual(sum(p.area for p in flat), shapely.union_all(flat).area, 3)

    def test_leaning(self):
        """A leaning wall's frame leans with it and stays within it (1.78.0)."""
        for schema in SCHEMAS:
            for slant in (12, -12):
                with self.subTest(schema, slant=slant):
                    model = house(schema)
                    cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.12, height=2.5, slant=slant),
                             {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 1.2, "height": 1.2, "sill": 0.9}, {"tool": "create_wall_framing", "id": "new-1"})
                    w, f = cs.refs["new-1"], cs.refs["new-3"]
                    parts = f.IsDecomposedBy[0].RelatedObjects
                    low, high = zip(*(box(p) for p in parts))
                    a, b = box(w)
                    for k in range(3):
                        self.assertGreaterEqual(min(v[k] for v in low), a[k] - 0.002)
                        self.assertLessEqual(max(v[k] for v in high), b[k] + 0.002)
                    self.assertAlmostEqual(min(v[1] for v in low), a[1], 1)
                    self.assertAlmostEqual(max(v[1] for v in high), b[1], 1)
                    sill, head = (next(p for p in parts if p.Name == n) for n in ("Sill", "Header"))
                    self.assertAlmostEqual(math.dist(centre(sill), centre(head)), 1.2 + 0.045 / 2 + 0.195 / 2, 2)
                    self.clear(parts)
                    self.assertEqual(rule_errors(model), [])
        model = house("IFC4")
        cs = run(model, dict(wall((0, 0), (6, 0)), thickness=0.2, height=2.5, slant=-10), dict(wall((6, 0), (6, 5)), thickness=0.2, height=2.5, slant=-10), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"},
                 {"tool": "create_wall_framing", "id": "new-1"}, {"tool": "create_wall_framing", "id": "new-2"})
        for w, f in (("new-1", "new-3"), ("new-2", "new-4")):
            (a, b), inside = box(cs.refs[w]), [box(p) for p in cs.refs[f].IsDecomposedBy[0].RelatedObjects]
            self.assertTrue(all(lo[k] > a[k] - 0.002 and hi[k] < b[k] + 0.002 for lo, hi in inside for k in range(3)))
        self.assertTrue(any("square" in n for n in cs.notes), cs.notes)

    def test_slanting_ends_and_curves(self):
        """A leaning wall's frame ends in a stud along its slanting end, and a curved wall's stands along the arc (1.80.0)."""
        for schema in SCHEMAS:
            for slant in (-25, 25):
                with self.subTest(schema, slant=slant):
                    model = house(schema)
                    lean = {"thickness": 0.12, "height": 2.5, "slant": slant}
                    cs = run(model, dict(wall((0, 0), (6, 0)), **lean), dict(wall((6, 0), (6, 5)), **lean), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"},
                             {"tool": "create_wall_framing", "id": "new-1", "top_plates": 2}, {"tool": "create_wall_framing", "id": "new-2"})
                    for w, r in (("new-1", "new-3"), ("new-2", "new-4")):
                        parts = cs.refs[r].IsDecomposedBy[0].RelatedObjects
                        self.assertEqual(sum(p.Name == "End stud" for p in parts), 1)
                        self.clear(parts)
                        (a, b), all_ = box(cs.refs[w]), [v for p in parts for v in measure(p)[1]]
                        for k in range(3):
                            self.assertGreaterEqual(min(v[k] for v in all_), a[k] - 0.002)
                            self.assertLessEqual(max(v[k] for v in all_), b[k] + 0.002)
                        k = 0 if w == "new-1" else 1  # the farthest the frame goes at the corner is near the farthest of the wall's inner side
                        far = (max(v[0] for v in all_), b[0]) if k == 0 else (a[1], min(v[1] for v in all_))
                        self.assertLess(far[1] - far[0], 0.2)
                    self.assertEqual(rule_errors(model), [])
            with self.subTest(schema, form="curved"):
                import shapely
                model = house(schema)
                c = math.cos(math.radians(45)) * 4
                for start, end in (((4, 0), (0, 4)), ((0, 4), (4, 0))):
                    cs = run(model, dict(wall(start, end), thickness=0.12, height=2.5, through=[c, c]),
                             {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0},
                             {"tool": "create_opening", "wall_id": "new-1", "offset": 3.5, "width": 1.2, "height": 1.2, "sill": 0.9},
                             {"tool": "create_wall_framing", "id": "new-1"})
                    parts = cs.refs["new-4"].IsDecomposedBy[0].RelatedObjects
                    count = collections.Counter(p.Name for p in parts)
                    self.assertEqual({k: count[k] for k in ("King stud", "Trimmer", "Header", "Sill", "Bottom plate", "Top plate")},
                                     {"King stud": 4, "Trimmer": 4, "Header": 2, "Sill": 1, "Bottom plate": 2, "Top plate": 1})
                    for p in parts:
                        for v in measure(p)[1]:
                            self.assertTrue(3.939 < math.hypot(v[0], v[1]) < 4.061 and -0.001 < v[2] < 2.501, (p.Name, v))
                    studs = [shapely.MultiPoint([v[:2] for v in measure(p)[1]]).convex_hull for p in parts if p.Name in ("Stud", "King stud", "Trimmer")]
                    self.assertGreater(len(studs), 12)
                    self.assertAlmostEqual(sum(p.area for p in studs), shapely.union_all(studs).area, 5)
                    plate = next(p for p in parts if p.Name == "Top plate")
                    self.assertAlmostEqual(measure(plate)[0], 0.12 * 0.045 * 4 * math.pi / 2, 3)
                    self.assertEqual(rule_errors(model), [])


def centre(e):
    lo, hi = box(e)
    return [(p + q) / 2 for p, q in zip(lo, hi)]


def overlaps(boxes):
    return [(a, b) for i, a in enumerate(boxes) for b in boxes[:i] if all(min(a[1][k], b[1][k]) - max(a[0][k], b[0][k]) > 0.0015 for k in range(3))]


BAR = {"tool": "create_reinforcing_bar", "path": [[0, 0, 0.3], [0, 0, 0], [3, 0, 0], [3, 0, 0.3]], "diameter": 0.016}


class RebarTest(unittest.TestCase):
    def test_a_bent_bar_and_a_layer_of_them(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                coded = {} if schema == "IFC2X3" else {"shape_code": "21", "parameters": [0.3, 3.0, 0.3]}
                cs = run(model, dict(BAR, mark="A1", material="B500B", surface="textured", **coded), dict(BAR, mark="A1", path=[[x + 5, y, z] for x, y, z in BAR["path"]], count=4, spacing=0.15, direction=[0, 2, 0], **coded))
                a, b = cs.refs["new-1"], cs.refs["new-2"]
                length = 3.6 - 4 * 0.04 + 2 * 0.04 * math.pi / 2
                full = math.pi * 0.008 ** 2 * length
                self.assertAlmostEqual(measure(a)[0], full, delta=full * 0.06)
                self.assertAlmostEqual(measure(b)[0], 4 * measure(a)[0], 6)
                self.assertEqual(box(b), ((4.992, -0.008, -0.008), (8.008, 0.458, 0.3)))
                self.assertEqual((a.Tag, round(a.BarLength * cs.scale, 4), a.BarSurface), ("A1", round(length, 4), "TEXTURED"))
                if schema != "IFC2X3":
                    t = el.get_type(a)
                    self.assertEqual((t.BendingShapeCode, [v.wrappedValue for v in t.BendingParameters]), ("21", [0.3, 3.0, 0.3]))
                    self.assertEqual(el.get_type(b), t)
                    self.assertEqual(quantity(b, "Count"), 4)
                    refused(self, model, "a mark is one bar", dict(BAR, mark="A1", diameter=0.02))
                else:
                    refused(self, model, "IFC2X3 has no IfcReinforcingBarType", dict(BAR, mark="A1", shape_code="21"))
                refused(self, model, "bends of the radius", dict(BAR, mandrel=1))
                self.assertEqual(rule_errors(model), [])

    def test_stirrups(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "at": [1, 1], "z": 3, "rotation": 90, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.5, "depth": 4, "along": "x"}},
                         {"tool": "create_stirrups", "id": "new-1", "spacing": 0.2, "diameter": 0.008, "mark": "B1", "part_of": "new-1"},
                         {"tool": "create_stirrups", "id": "new-1", "spacing": 0.2, "diameter": 0.008, "start": 1, "end": 1.1})
                beam, s, one = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                low, high = box(s)
                self.assertEqual([round(v, 2) for v in low + high], [0.88, 1.03, 2.78, 1.12, 4.85, 3.22])
                self.assertEqual(cs.whole_of(s), beam)
                self.assertEqual(len(s.Representation.Representations[0].Items), 20)
                self.assertAlmostEqual(box(one)[0][1], 1.992, 2)
                self.assertEqual(s.BarRole if schema == "IFC2X3" else el.get_type(s).PredefinedType, "LIGATURE")
                self.assertEqual(rule_errors(model), [])
                # The same beam with its body its type's, a map moved half a metre along it: the same stirrups, moved with it (1.78.0).
                body = beam.Representation.Representations[0]
                source = model.createIfcRepresentationMap(model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0))),
                                                          model.createIfcShapeRepresentation(body.ContextOfItems, "Body", body.RepresentationType, body.Items))
                step = 0.5 / core.ChangeSet(model).scale
                target = model.createIfcCartesianTransformationOperator3D(None, None, model.createIfcCartesianPoint((step, 0.0, 0.0)), 1.0, None)
                body.Items, body.RepresentationType = [model.createIfcMappedItem(source, target)], "MappedRepresentation"
                cs = run(model, {"tool": "create_stirrups", "id": beam.GlobalId, "spacing": 0.2, "diameter": 0.008, "mark": "B2"})
                moved = box(cs.refs["new-1"])
                self.assertEqual([round(b - a, 3) + 0.0 for a, b in zip(low + high, moved[0] + moved[1])], [0, 0.5, 0, 0, 0.5, 0])
                self.assertEqual(rule_errors(model), [])
        refused(self, model, "do not fit in the section", {"tool": "create_stirrups", "id": beam.GlobalId, "spacing": 0.2, "diameter": 0.02, "cover": 0.1})


if __name__ == "__main__":
    unittest.main()
