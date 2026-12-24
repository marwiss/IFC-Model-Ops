# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the geometry operations of 1.57.0 (catalogue 1.48.0): walls joined with a mitre, a butt or a tee, mitred ends that stay,
leaning and curved walls, in IFC2X3, IFC4 and IFC 4.3. Bodies are measured with IfcOpenShell's kernel, against exact volumes and corners and against the base
quantities the core writes, and the models checked with the schemas' rules.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}


def wall(start, end, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": start, "end": end, "thickness": 0.2, "height": 3, "name": None}, **more)


def opening(wall_id, **more):
    return dict({"tool": "create_opening", "wall_id": wall_id, "offset": 1, "width": 1, "height": 2, "sill": 0.5, "fill": None}, **more)


def made(steps, schema="IFC4X3_ADD2"):
    """A new model with the storeys and the steps applied, and its change set."""
    model = base_model(schema)
    cs = core.ChangeSet(model)
    cs.apply([STOREY] + steps)
    return model, cs


def measure(e, places=4):
    """(volume in m³, the set of an element's corners in the world, rounded) of its body as IfcOpenShell's kernel makes it, less its
    openings."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, e).geometry
    v = [shape.verts[i:i + 3] for i in range(0, len(shape.verts), 3)]
    volume = 0.0
    for i in range(0, len(shape.faces), 3):
        a, b, c = (v[k] for k in shape.faces[i:i + 3])
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return abs(volume), {tuple(round(x, places) + 0.0 for x in p) for p in v}


def quantities(e):
    return next((q for name, q in el.get_psets(e, qtos_only=True).items() if name.startswith("Qto_") and name.endswith("Quantities")), {})


def common(a, b):
    """The volume two elements' bodies share, by the solids' difference in volume when b is cut out of a, measured by shapely over the
    plan for upright bodies."""
    from shapely.geometry import MultiPoint
    (_, pa), (_, pb) = measure(a), measure(b)
    return MultiPoint([p[:2] for p in pa]).convex_hull.intersection(MultiPoint([p[:2] for p in pb]).convex_hull).area


class GeometryTest(unittest.TestCase):
    def sound(self, model, *elements):
        """The model follows the schema's rules, and each element's volumes are those the core wrote as base quantities."""
        self.assertEqual(rule_errors(model), [])
        for e in elements:
            q = quantities(e)
            self.assertAlmostEqual(measure(e)[0], q["NetVolume"], 4, "%s %s" % (e.is_a(), e.Name))

    def refused(self, steps, text, schema="IFC4X3_ADD2"):
        with self.assertRaises(core.ModelOpsError) as caught:
            made(steps, schema)
        self.assertIn(text, str(caught.exception))

    @staticmethod
    def plan(e):
        """The corners of an upright body's foot, rounded."""
        return {p[:2] for p in measure(e)[1] if p[2] == 0.0}

    @staticmethod
    def joints(model):
        return sorted((r.RelatingElement.Name, r.RelatingConnectionType, r.RelatedElement.Name, r.RelatedConnectionType, r.Description) for r in model.by_type("IfcRelConnectsPathElements"))


class JoinWallsTest(GeometryTest):
    """join_walls (P-298)."""

    def two(self, join, b=((5, 1), (5, 4)), schema="IFC4X3_ADD2", **more):
        model, cs = made([wall([0, 0], [4, 0], name="A"), wall(list(b[0]), list(b[1]), name="B"), dict({"tool": "join_walls", "ids": ["new-1", "new-2"], "join": join}, **more)], schema)
        return model, cs, cs.refs["new-1"], cs.refs["new-2"]

    def test_mitre(self):
        """Two walls that do not reach the corner are extended to it and cut along its diagonal, with neither a gap nor an overlap."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, _cs, a, b = self.two("mitre", schema=schema)
                self.assertEqual(self.plan(a), {(0.0, -0.1), (5.1, -0.1), (4.9, 0.1), (0.0, 0.1)})
                self.assertEqual(self.plan(b), {(5.1, -0.1), (5.1, 4.0), (4.9, 4.0), (4.9, 0.1)})
                self.assertAlmostEqual(measure(a)[0] + measure(b)[0], 0.2 * 3 * 9, 6)
                self.assertEqual(self.joints(model), [("A", "ATEND", "B", "ATSTART", "MITRE")])
                self.assertEqual(quantities(a)["Length"], 5.0)
                self.sound(model, a, b)

    def test_butt_either_way(self):
        """The first wall runs through, whichever is longer; the other stops at its inner face."""
        model, _cs, a, b = self.two("butt")
        self.assertEqual((self.plan(a), self.plan(b)), ({(0.0, -0.1), (5.1, -0.1), (5.1, 0.1), (0.0, 0.1)}, {(5.1, 0.1), (5.1, 4.0), (4.9, 4.0), (4.9, 0.1)}))
        self.sound(model, a, b)
        model, cs = made([wall([0, 0], [4, 0], name="A"), wall([5, 1], [5, 4], name="B"), {"tool": "join_walls", "ids": ["new-2", "new-1"], "join": "butt"}])
        self.assertEqual(self.plan(cs.refs["new-1"]), {(0.0, -0.1), (4.9, -0.1), (4.9, 0.1), (0.0, 0.1)})
        self.assertEqual(self.joints(model), [("B", "ATSTART", "A", "ATEND", "BUTT")])

    def test_tee_at_an_angle(self):
        """The first wall is trimmed or extended to the second's face, cut along it."""
        model, _cs, a, b = self.two("tee", b=((4, -3), (8, 5)))  # the line 2 x - y = 11, 26.57 degrees from the y axis
        self.assertEqual(self.joints(model), [("A", "ATEND", "B", "ATPATH", "BUTT")])
        near = [p for p in self.plan(a) if p[0] > 1]
        for x, y in near:
            self.assertAlmostEqual(abs(2 * x - y - 11) / math.sqrt(5), 0.1, 3)
        self.assertEqual(len(near), 2)
        self.assertAlmostEqual(quantities(b)["NetVolume"], 0.6 * math.sqrt(80), 6)
        self.sound(model, a, b)

    def test_named_ends(self):
        """ends moves the end the person names, where the nearest would be the other."""
        model, _cs, a, _b = self.two("tee", b=((1, -2), (1, 2)))
        self.assertEqual(self.plan(a), {(1.1, -0.1), (4.0, -0.1), (4.0, 0.1), (1.1, 0.1)}, "the start is nearest: the long part stays")
        model, _cs, a, _b = self.two("tee", b=((1, -2), (1, 2)), ends=["end", None])
        self.assertEqual(self.plan(a), {(0.0, -0.1), (0.9, -0.1), (0.9, 0.1), (0.0, 0.1)})

    def test_every_corner_and_apart(self):
        """More walls are joined at each corner where two of them meet; none takes the joints apart and leaves the ends square."""
        ring = [[0, 0], [6, 0], [8, 4], [0, 4]]
        steps = [wall(p, q, name="W%d" % i) for i, (p, q) in enumerate(zip(ring, ring[1:] + ring[:1]))]
        ids = ["new-%d" % n for n in range(1, 5)]
        model, cs = made(steps + [{"tool": "join_walls", "ids": ids, "join": "mitre"}])
        self.assertEqual([j[4] for j in self.joints(model)], ["MITRE"] * 4)
        length = 6 + math.sqrt(20) + 8 + 4
        self.assertAlmostEqual(sum(measure(cs.refs[i])[0] for i in ids), 0.6 * length, 5)
        self.assertEqual(sum(common(cs.refs[a], cs.refs[b]) > 1e-6 for a in ids for b in ids if a < b), 0)
        self.sound(model, *[cs.refs[i] for i in ids])
        cs.apply([{"tool": "join_walls", "ids": ids, "join": "none"}])
        self.assertEqual(self.joints(model), [])
        self.assertEqual({e.Representation.Representations[0].Items[0].SweptArea.is_a() for e in model.by_type("IfcWall")}, {"IfcRectangleProfileDef"})

    def test_kind_kept(self):
        """A wall edited later is mitred again where it still meets the other, at the new angle too, and moved away both ends are square."""
        model, cs, a, b = self.two("mitre")
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "start": [0, -2]}])
        self.assertEqual(self.joints(model), [("A", "ATEND", "B", "ATSTART", "MITRE")])
        self.assertAlmostEqual(measure(a)[0] + measure(b)[0], 0.6 * (math.sqrt(29) + 4), 5)
        self.sound(model, a, b)
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "end": [3, 0]}])
        self.assertEqual(self.joints(model), [])
        self.assertEqual(self.plan(b), {(5.1, 0.0), (5.1, 4.0), (4.9, 4.0), (4.9, 0.0)})

    def test_openings_stay(self):
        model, cs = made([wall([0, 0], [4, 0]), wall([5, 0], [5, 4]), opening("new-1"), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"}])
        self.assertAlmostEqual(measure(cs.refs["new-1"])[0], 0.6 * 5 - 0.4, 5)
        self.sound(model, cs.refs["new-1"])

    def test_refusals(self):
        two = [wall([0, 0], [4, 0]), wall([5, 1], [5, 4])]
        self.refused(two + [{"tool": "join_walls", "ids": ["new-1"], "join": "mitre"}], "two walls or more")
        self.refused(two + [wall([9, 9], [12, 9]), {"tool": "join_walls", "ids": ["new-1", "new-2", "new-3"], "join": "none"}], "no two of the walls")
        self.refused(two + [{"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "tee"}], "beyond its end")
        self.refused(two + [{"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "weld"}], "mitre, butt, tee or none")
        self.refused([wall([0, 0], [4, 0]), wall([0, 1], [4, 1]), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"}], "side by side")
        self.refused([wall([0, 0], [4, 0]), wall([5, 1], [5, 4], storey="Plan 2"), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"}], "one storey")
        self.refused([wall([0, 0], [4, 0]), wall([1, 0], [1, 4], name="B"), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre", "ends": ["start", "end"]}], "cross beyond")


class MitreStaysTest(GeometryTest):
    """A mitred end stays where it does not move (P-76); Bonsai's own walls are BonsaiWallTest's in test_core."""

    def corner(self):
        model, cs = made([wall([0, 0], [5, 0], name="A"), wall([5, 0], [5, 4], name="B"), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre"}])
        return model, cs, cs.refs["new-1"], cs.refs["new-2"]

    def test_the_other_end_moves(self):
        model, cs, a, b = self.corner()
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "start": [1, 0]}])
        self.assertEqual(self.plan(a), {(1.0, -0.1), (5.1, -0.1), (4.9, 0.1), (1.0, 0.1)})
        self.assertEqual(self.joints(model), [("A", "ATEND", "B", "ATSTART", "MITRE")])
        self.sound(model, a, b)

    def test_without_a_joint(self):
        """The cut stays also when no relationship says why it is there, through a new thickness and a new height."""
        model, cs, a, _b = self.corner()
        for r in model.by_type("IfcRelConnectsPathElements"):
            model.remove(r)
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "thickness": 0.4, "height": 2.5, "start": [1, 0]}, {"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual(self.plan(a), {(1.0, -0.2), (5.2, -0.2), (4.8, 0.2), (1.0, 0.2)})
        self.sound(model, a)

    def test_the_mitred_end_moves(self):
        model, cs, a, _b = self.corner()
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "end": [4, 0]}])
        self.assertEqual(self.plan(a), {(0.0, -0.1), (4.0, -0.1), (4.0, 0.1), (0.0, 0.1)})
        self.assertEqual(sum("square now" in n for n in cs.notes), 1, cs.notes)


class LeaningWallTest(GeometryTest):
    """create_wall's and edit_element's slant (P-292)."""
    TAN, COS = math.tan(math.radians(20)), math.cos(math.radians(20))
    LAYERS = {"tool": "define_type", "kind": "wall", "name": "Leaning", "layers": [{"material": "Wood", "thickness": 0.05}, {"material": "Stud", "thickness": 0.15}]}

    def test_body_and_window(self):
        """The body leans toward the wall's left, its thickness at right angles to its faces, with a window that leans with it."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.LAYERS, wall([0, 0], [4, 0], type="new-1", slant=20), opening("new-2", fill="window")], schema)
                e, window = cs.refs["new-2"], cs.refs["new-3"]
                half, far = 0.1 / self.COS, 3 * self.TAN
                outer = {(x, round(y, 4), z) for x in (0.0, 4.0) for y, z in ((-half, 0.0), (half, 0.0), (far - half, 3.0), (far + half, 3.0))}
                self.assertTrue(outer <= measure(e)[1], measure(e)[1])
                self.assertAlmostEqual(measure(e)[0], (4 * 3 / self.COS - 1 * 2) * 0.2, 5)
                self.assertEqual((quantities(e)["Width"], quantities(e)["Height"], quantities(e)["Length"]), (0.2, 3.0, 4.0))
                usage = el.get_material(e)
                self.assertEqual((usage.is_a(), usage.OffsetFromReferenceLine, usage.LayerSetDirection), ("IfcMaterialLayerSetUsage", -0.1, "AXIS2"))
                leaf = measure(window)[1]
                low, high = min(p[2] for p in leaf), max(p[2] for p in leaf)
                self.assertAlmostEqual(high - low, 2 * self.COS + 0.05 * math.sin(math.radians(20)), 3)
                self.assertAlmostEqual(sum(p[1] - p[2] * self.TAN for p in leaf), 0.0, 3, "in the middle between the faces")
                self.assertEqual(cs.parameters(e)["slant"], 20.0)
                self.assertEqual({k: cs.parameters(window)[k] for k in ("offset", "width", "sill", "height")}, {"offset": 1.0, "width": 1.0, "sill": 0.5, "height": 2.0})
                self.sound(model, e)

    def test_joints(self):
        """Leaning walls meet at the corner all the way up: a mitre's two bodies share its whole face, a butt and a tee stop at the
        other's leaning face."""
        steps = [wall([0, 0], [4, 0], name="A", slant=20), wall([4, 0], [4, 5], name="B", slant=-10)]
        for join in ("mitre", "butt", "tee"):
            with self.subTest(join):
                if join == "tee":
                    steps = [wall([4, 1], [0, 1], name="A", slant=-20), wall([4, -3], [4, 5], name="B", slant=-10)]
                model, cs = made(steps + [{"tool": "join_walls", "ids": ["new-1", "new-2"], "join": join}])
                a, b = cs.refs["new-1"], cs.refs["new-2"]
                shared = measure(a)[1] & measure(b)[1]
                if join == "mitre":
                    self.assertEqual(len(shared), 4, shared)
                elif join == "butt":
                    self.assertEqual(len(shared), 2, "the inner edge, from the floor to the top")
                gap = [(4 + (p[2] * math.tan(math.radians(10))) - p[0]) * math.cos(math.radians(10)) for p in measure(a)[1] if p[0] > 2]
                if join == "tee":
                    for g in gap:
                        self.assertAlmostEqual(g, 0.1, 3)
                self.assertEqual(b.Representation.Representations[0].RepresentationType, "Clipping" if join != "tee" else "SweptSolid")
                self.sound(model, a, b)

    def test_joined_by_the_app(self):
        """Without join_walls a corner of leaning walls is closed as one of upright walls, and an edit joins it anew."""
        model, cs = made([wall([0, 0], [4, 0], slant=15), wall([4, 0], [4, 3])])
        a, b = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual(len(model.by_type("IfcRelConnectsPathElements")), 1)
        self.sound(model, a, b)
        cs.apply([{"tool": "edit_element", "id": a.GlobalId, "height": 4, "start": [-1, 0]}, {"tool": "edit_element", "id": b.GlobalId, "slant": 5}])
        self.assertEqual(len(model.by_type("IfcRelConnectsPathElements")), 1)
        self.assertEqual(max(p[2] for p in measure(a)[1]), 4.0)
        self.sound(model, a, b)

    def test_leaned_and_raised(self):
        """edit_element leans a wall and raises it again, its door with it, and mirrored it leans the other way."""
        model, cs = made([wall([0, 0], [4, 0]), opening("new-1", fill="door", sill=0)])
        e, door = cs.refs["new-1"], cs.refs["new-2"]
        before = measure(e), measure(door)
        cs.apply([{"tool": "edit_element", "id": e.GlobalId, "slant": -20}])
        self.assertAlmostEqual(measure(e)[0], (4 * 3 / self.COS - 2 * 1) * 0.2 + self.sill(0.2, 1.0), 4)
        cs.apply([{"tool": "edit_element", "id": "new-2", "offset": 2, "height": 1.8}])
        self.assertEqual({k: cs.parameters(door)[k] for k in ("offset", "sill", "height")}, {"offset": 2.0, "sill": 0.0, "height": 1.8})
        cs.apply([{"tool": "edit_element", "id": "new-2", "offset": 1, "height": 2}, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [1, 0]}])
        self.assertAlmostEqual(max(p[1] for p in measure(e)[1]), 3 * self.TAN + 0.1 / self.COS, 3)
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "edit_element", "id": e.GlobalId, "slant": 0}])
        self.assertEqual((round(measure(e)[0], 6), e.Representation.Representations[0].Items[0].SweptArea.is_a()), (round(before[0][0], 6), "IfcRectangleProfileDef"))
        self.assertAlmostEqual(measure(door)[0], before[1][0], 6)

    def test_what_follows_is_told(self):
        """A door and a window that go with a wall that leans or moves are among what the change set changed (P-830)."""
        model, cs = made([wall([0, 0], [4, 0]), opening("new-1", fill="door", sill=0), opening("new-1", offset=2.5, fill="window")])
        e = cs.refs["new-1"]
        with_it = {x.id() for c in ("IfcDoor", "IfcWindow") for x in model.by_type(c)}
        self.assertEqual(len(with_it), 2)
        for step, told in (({"slant": 15}, True), ({"slant": 0}, True), ({"start": [1, 0], "end": [5, 0]}, True), ({"name": "V"}, False)):
            again = core.ChangeSet(model)
            again.apply([dict({"tool": "edit_element", "id": e.GlobalId}, **step)])
            self.assertIn(e.id(), again.changed)
            self.assertEqual(with_it & set(again.changed), with_it if told else set(), step)

    def sill(self, t, width):
        """The part of a door's opening that lies under the floor in a leaning wall, whose foot is level while the opening is square to it."""
        return width * (t / 2) ** 2 * self.TAN / 2

    def test_under_a_slab_and_a_roof(self):
        """extend_walls takes a leaning wall up to a slab's underside, and clips it under a roof's faces."""
        model, cs = made([wall([1, 1], [5, 1], slant=10, height=2), {"tool": "create_slab", "storey": "Plan 2", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2},
                          {"tool": "extend_walls", "ids": ["new-1"], "to": "new-2"}])
        self.assertAlmostEqual(max(p[2] for p in measure(cs.refs["new-1"])[1]), 2.8, 6)
        self.sound(model, cs.refs["new-1"])
        model, cs = made([wall([3, 0.5], [3, 5.5], slant=10, height=2), {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [6, 0], [6, 6], [0, 6]], "pitch": 30, "base": 3, "ridge": "x"},
                          {"tool": "extend_walls", "ids": ["new-1"], "to": "new-2"}])
        e = cs.refs["new-1"]
        under = 3 - 0.0
        self.assertGreater(max(p[2] for p in measure(e)[1]), under)
        self.assertEqual(e.Representation.Representations[0].RepresentationType, "Clipping")
        self.sound(model, e)

    def test_footing(self):
        """A leaning wall's strip footing lies centred under its foot."""
        _model, cs = made([wall([0, 0], [4, 0], slant=10), {"tool": "create_footings", "ids": ["new-1"], "width": 0.5, "depth": 0.3, "name": None, "type": None}])
        self.assertEqual(measure(cs.refs["new-2"])[1], {(x, y, z) for x in (0.0, 4.0) for y in (-0.25, 0.25) for z in (-0.3, 0.0)})

    def test_refusals(self):
        self.refused([wall([0, 0], [4, 0], slant=50)], "at most 45 degrees")
        self.refused([wall([0, 0], [4, 0], slant=20), opening("new-1", depth=0.05)], "leans")
        self.refused([wall([0, 0], [4, 0]), opening("new-1", depth=0.05), {"tool": "edit_element", "id": "new-1", "slant": 10}], "recess")


class CurvedWallTest(GeometryTest):
    """create_wall's and edit_element's through (P-291)."""
    ARC = dict(start=[0, 0], end=[4, 0], through=[2, 2])  # a half circle of radius 2 m, clockwise seen from above

    def arc(self, **more):
        return wall(**dict(self.ARC, **more))

    def close(self, e, places=2):
        """The kernel cuts the arcs in chords, so a curved body is a little less than its exact volume."""
        self.assertAlmostEqual(measure(e)[0], quantities(e)["NetVolume"], places)

    def test_body_axis_and_layers(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([LeaningWallTest.LAYERS, self.arc(type="new-1")], schema)
                e = cs.refs["new-2"]
                q = quantities(e)
                for name, value in (("Length", 2 * math.pi), ("Width", 0.2), ("Height", 3), ("NetVolume", 2 * math.pi * 0.2 * 3), ("NetSideArea", 6 * math.pi)):
                    self.assertAlmostEqual(q[name], value, 5, name)
                self.close(e)
                radii = {round(math.dist(p[:2], (2, 0)), 3) for p in measure(e)[1]}
                self.assertEqual(radii, {1.9, 2.1})
                body, axis = (next(r for r in e.Representation.Representations if r.RepresentationIdentifier == k) for k in ("Body", "Axis"))
                self.assertEqual((body.RepresentationType, axis.RepresentationType, axis.Items[0].is_a()), ("SweptSolid", "Curve2D", "IfcTrimmedCurve"))
                self.assertEqual(body.Items[0].SweptArea.OuterCurve.is_a(), "IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve")
                self.assertEqual(el.get_material(e).is_a(), "IfcMaterialLayerSetUsage")
                read = cs.parameters(e)
                self.assertEqual((read["start"], read["end"], read["through"], read["radius"]), ([0.0, 0.0], [4.0, 0.0], [2.0, 2.0], 2.0))
                self.assertEqual(rule_errors(model), [])

    def test_door_and_window(self):
        """An opening lies across the arc where offset says, its door in it, and follows a change of the arc."""
        model, cs = made([self.arc(), opening("new-1", offset=math.pi - 0.5, width=1, fill="door", sill=0), opening("new-1", offset=0.5, width=0.6, height=1, fill="window", sill=1)])
        e, door, window = (cs.refs["new-%d" % n] for n in (1, 2, 3))
        self.close(e)
        pts = measure(door)[1]
        self.assertAlmostEqual(sum(p[0] for p in pts) / len(pts), 2, 1)
        self.assertTrue(all(1.8 < p[1] < 2.2 for p in pts), pts)
        self.assertEqual({k: round(cs.parameters(window)[k], 6) for k in ("offset", "width", "sill", "height")}, {"offset": 0.5, "width": 0.6, "sill": 1.0, "height": 1.0})
        cs.apply([{"tool": "edit_element", "id": "new-3", "offset": 1, "width": 0.8}, {"tool": "edit_element", "id": e.GlobalId, "end": [0, 6], "thickness": 0.3, "height": 2.6}])
        read = cs.parameters(e)
        self.assertEqual((read["radius"], read["through"], read["thickness"], read["height"]), (3.0, [-3.0, 3.0], 0.3, 2.6))
        self.assertAlmostEqual(cs.parameters(window)["offset"], 1.0, 6)
        self.close(e)
        self.assertEqual(rule_errors(model), [])

    def test_mirrored_and_copied(self):
        model, cs = made([self.arc(through=[2, 1]), opening("new-1", offset=0.5, fill="window")])
        e, window = cs.refs["new-1"], cs.refs["new-2"]
        volume = measure(e)[0]
        cs.apply([{"tool": "copy_elements", "ids": [e.GlobalId], "dx": 0, "dy": 5, "dz": 0}, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [2, 0], "end": [2, 1]},
                  {"tool": "rotate_elements", "ids": [e.GlobalId], "about": [2, 0], "angle": 90}])
        copy = next(w for w in model.by_type("IfcWall") if w.id() != e.id())
        self.assertAlmostEqual(measure(copy)[0], volume, 4)
        self.assertAlmostEqual(measure(e)[0], volume, 4)
        self.assertEqual(sorted(cs.parameters(copy)["through"]), [2.0, 6.0])
        self.assertAlmostEqual(cs.parameters(window)["width"], 1.0, 6)
        self.assertEqual(rule_errors(model), [])

    def test_joints_and_room(self):
        """A room of three straight walls and an arc: every corner joined with neither gap nor overlap, the room up to the arc's face."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([wall([0, 0], [6, 0]), wall([6, 0], [6, 4]), wall([6, 4], [0, 4], through=[3, 5.5]), wall([0, 4], [0, 0]),
                                  {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": None}], schema)
                self.assertEqual(len(model.by_type("IfcRelConnectsPathElements")), 4)
                walls = [cs.refs["new-%d" % n] for n in range(1, 5)]
                self.close(walls[2])
                for w in walls[:2]:
                    self.close(w, 4)
                room = model.by_type("IfcSpace")[0]
                r = 3.75 - 0.1  # the arc's radius to its inner face; the arc's centre is (3, 1.75)
                half = 2.9
                exact = 5.8 * (1.75 - 0.1) + half * math.sqrt(r * r - half * half) + r * r * math.asin(half / r)
                self.assertAlmostEqual(quantities(room)["NetFloorArea"], exact, delta=0.1)
                self.assertGreaterEqual(len(model.by_type("IfcRelSpaceBoundary")), 6)
                self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        self.refused([self.arc(through=[2, 0])], "on a line")
        self.refused([self.arc(through=[2, 0.0001])], "on a line")
        self.refused([self.arc(slant=5)], "upright")
        self.refused([self.arc(through=[2, 2], thickness=4.5)], "radius")
        self.refused([self.arc(), opening("new-1", depth=0.05)], "straight wall")
        self.refused([self.arc(), {"tool": "edit_element", "id": "new-1", "slant": 5}], "upright")
        self.refused([wall([0, 0], [4, 0]), {"tool": "edit_element", "id": "new-1", "through": [2, 0]}], "on a line")
        slab = {"tool": "create_slab", "storey": "Plan 2", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2}
        for step in ({"tool": "split_wall", "id": "new-1", "at": 1}, {"tool": "merge_walls", "ids": ["new-1", "new-2"]},
                     {"tool": "align_walls", "ids": ["new-1"], "to": "new-2", "side": "centre"}, {"tool": "extend_walls", "ids": ["new-1"], "to": "new-3"},
                     {"tool": "create_footings", "ids": ["new-1"], "width": 0.5, "depth": 0.3, "name": None, "type": None}):
            with self.subTest(step["tool"]):
                self.refused([self.arc(), wall([4, 0], [8, 0]), slab, step], "curved")


class PitchedRoofTest(GeometryTest):
    """create_roof's pitches (P-294)."""
    RECT, L = [[0, 0], [10, 0], [10, 6], [0, 6]], [[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]]

    def roof(self, outline, pitches, **more):
        return dict({"tool": "create_roof", "storey": "Plan 1", "shape": "hip", "outline": outline, "pitch": None, "pitches": pitches, "overhang": 0, "thickness": 0.2, "ridge": None,
                     "base": 3, "name": None}, **more)

    @staticmethod
    def slabs(cs, ref="new-1"):
        return list(cs.refs[ref].IsDecomposedBy[0].RelatedObjects)

    def area(self, cs):
        """The plan area under the roof's faces, from their volumes: a face's volume over its thickness straight up."""
        return sum(measure(s)[0] / 0.2 * math.cos(self.pitch(s)) for s in self.slabs(cs))

    @staticmethod
    def pitch(slab):
        d = slab.Representation.Representations[0].Items[0].Position.Axis.DirectionRatios
        return math.atan2(math.hypot(d[0], d[1]), d[2])

    def test_unequal_over_a_rectangle(self):
        """Slopes of 30, 45, 45 and 30 degrees: hips and a ridge at height x tan, exact corners, and the undersides meet."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.roof(self.RECT, [45, 30, 45, 30])], schema)
                slabs = self.slabs(cs)
                self.assertEqual(len(slabs), 4)
                self.assertAlmostEqual(self.area(cs), 60, 4)
                in_from_end = 3 / math.tan(math.radians(30))  # 5.196 m: more than half the length, so the ends meet below the ridge
                self.assertGreater(in_from_end, 5)
                top = max(p[2] for s in slabs for p in measure(s)[1])
                self.assertAlmostEqual(top - 0.2 / math.cos(math.radians(45)), 3 + 5 * math.tan(math.radians(30)), 3)
                roof = cs.refs["new-1"]
                self.assertEqual(getattr(roof, "ShapeType", None) or roof.PredefinedType, "HIP_ROOF")
                self.assertEqual(rule_errors(model), [])

    def test_gable_and_order(self):
        """null is a gable, for the side its place in the list names, clockwise or not."""
        _model, cs = made([self.roof(self.RECT, [30, None, 30, 60])])
        self.assertEqual(sorted(round(math.degrees(self.pitch(s))) for s in self.slabs(cs)), [30, 30, 60])
        self.assertEqual(cs.refs["new-1"].PredefinedType, "FREEFORM")
        steep = next(s for s in self.slabs(cs) if self.pitch(s) > 0.9)
        self.assertEqual(min(p[0] for p in measure(steep)[1]), 0.0)
        self.assertLess(max(p[0] for p in measure(steep)[1]), 3)
        _model, turned = made([self.roof(self.RECT[::-1], [30, None, 30, 60])])  # its fourth side is again the one along x = 0
        steep = next(s for s in self.slabs(turned) if self.pitch(s) > 0.9)
        self.assertLess(max(p[0] for p in measure(steep)[1]), 3)

    def test_valley_and_overhang(self):
        """An L with a valley, its area with 0.5 m overhang that of the outline moved out, two of its sides gables."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.roof(self.L, [30, None, 30, 30, None, 30], overhang=0.5)], schema)
                self.assertAlmostEqual(self.area(cs), 11 * 5 + 5 * 5, 3)
                self.assertEqual(len(self.slabs(cs)), 4)
                low = min(p[2] for s in self.slabs(cs) for p in measure(s)[1])
                self.assertAlmostEqual(low, 3 - 0.5 * math.tan(math.radians(30)), 3)
                self.assertEqual(rule_errors(model), [])

    def test_walls_under_it(self):
        """A wall under one wing is clipped by the faces over it alone; one across the valley is refused."""
        steps = [wall([8, 0.2], [8, 3.8]), wall([0.2, 7], [3.8, 7]), wall([3, 3.5], [7, 6 - 2.4]), self.roof(self.L, [30] * 6)]
        model, cs = made(steps + [{"tool": "extend_walls", "ids": ["new-1", "new-2"], "to": "new-4"}])
        for ref in ("new-1", "new-2"):
            self.assertAlmostEqual(max(p[2] for p in measure(cs.refs[ref])[1]), 3 + 2 * math.tan(math.radians(30)), 2)
            self.assertAlmostEqual(measure(cs.refs[ref])[0], quantities(cs.refs[ref])["NetVolume"], 3)
        self.refused(steps + [{"tool": "extend_walls", "ids": ["new-3"], "to": "new-4"}], "valley")

    def test_corner_in_the_valley(self):
        """The walls of an L: the corner under the valley is mitred, and walls extended in the step that draws them end as those extended after it (1.77.0)."""
        c = [[0.15, 0.15], [9.85, 0.15], [9.85, 3.85], [3.85, 3.85], [3.85, 8.85], [0.15, 8.85]]
        steps = [wall(p, c[(i + 1) % 6], thickness=0.3) for i, p in enumerate(c)] + [self.roof([[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]], [30] * 6)]
        extend = lambda ids, to: {"tool": "extend_walls", "ids": ids, "to": to}
        refs = ["new-%d" % (i + 1) for i in range(6)]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made(steps + [extend(refs, "new-7")], schema)
                self.assertEqual([n for n in cs.notes if "mitred" in n], ["walls new-3 'Wall' and new-4 'Wall' were mitred where they meet under the valley of roof #%d" % cs.refs["new-7"].id()])
                later, first = made(steps, schema)
                core.ChangeSet(later).apply([extend([first.refs[r].GlobalId for r in refs], first.refs["new-7"].GlobalId)])
                for r in refs:
                    volume, points = measure(cs.refs[r])
                    self.assertEqual((round(volume, 4), sorted(points)), (round(measure(first.refs[r])[0], 4), sorted(measure(first.refs[r])[1])), r)
                    self.assertAlmostEqual(volume, quantities(cs.refs[r])["NetVolume"], 2)
                self.assertEqual(rule_errors(model), [])

    def test_typed_and_lifted(self):
        model, cs = made([{"tool": "define_type", "kind": "roof", "name": "Tak", "layers": [{"material": "Wood", "thickness": 0.2}]}, self.roof(self.L, [40, 25, 30, 30, 25, 40], thickness=None, type="new-1")])
        self.assertEqual({el.get_material(s).is_a() for s in self.slabs(cs, "new-2")}, {"IfcMaterialLayerSetUsage"})
        cs.apply([{"tool": "edit_element", "id": cs.refs["new-2"].GlobalId, "base": 4}])
        self.assertAlmostEqual(min(p[2] for s in self.slabs(cs, "new-2") for p in measure(s)[1]), 4, 4)
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        self.refused([self.roof(self.RECT, [30, 30, 30])], "one per side")
        self.refused([self.roof(self.RECT, [None] * 4)], "must slope")
        self.refused([self.roof(self.RECT, [30, 80, 30, 30])], "at most 75")
        self.refused([self.roof(self.RECT, [30] * 4, shape="gable")], "shape hip")
        self.refused([self.roof(None, [30] * 4)], "shape hip")
        self.refused([self.roof([[0, 0], [5, 0], [10, 0], [10, 6], [0, 6]], [30, 40, 30, 30, 30])], "one pitch")


class FallsTest(GeometryTest):
    """create_slab's falls (P-295)."""

    def deck(self, outline, drains, fall=None, depth=None, underside="level", **more):
        return dict({"tool": "create_slab", "storey": "Plan 1", "outline": outline, "thickness": 0.3, "name": "Deck",
                     "falls": {"drains": drains, "fall": fall, "depth": depth, "underside": underside}}, **more)

    def test_one_drain(self):
        """A pyramid cut out of the slab's top: volume, corners, the least fall along the diagonal and quantities."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.deck([[0, 0], [6, 0], [6, 8], [0, 8]], [[3, 4]], fall=1)], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(measure(e)[0], 48 * 0.3 - 48 * 0.05 / 3, 6)
                self.assertEqual(measure(e)[1], {(x, y, z) for x in (0.0, 6.0) for y in (0.0, 8.0) for z in (0.0, -0.3)} | {(3.0, 4.0, -0.05)})
                self.assertEqual((quantities(e)["GrossArea"], quantities(e)["Perimeter"]), (48.0, 28.0))
                self.assertNotIn("Width", quantities(e))
                self.assertEqual(e.Representation.Representations[0].RepresentationType, "Brep")
                self.assertTrue(any("1 % at the least" in n for n in cs.notes), cs.notes)
                self.sound(model, e)

    def test_two_drains_and_a_hole(self):
        """Two drains in an L share a level ridge midway; an opening through the deck leaves its net volume exact."""
        L = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]]
        hole = {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [7, 1], "width": 1, "length": 1, "depth": None, "side": None, "name": None}
        for underside in ("level", "parallel"):
            for schema in SCHEMAS:
                with self.subTest((underside, schema)):
                    model, cs = made([self.deck(L, [[2, 2], [7.5, 2], [2, 7]], depth=0.06, underside=underside), hole], schema)
                    e = cs.refs["new-1"]
                    self.sound(model, e)
                    self.assertAlmostEqual(quantities(e)["GrossVolume"], 60 * 0.3 - (60 * 0.06 / 3 if underside == "level" else 0), 6)
                    self.assertEqual(quantities(e)["NetArea"], 59.0)
                    self.assertTrue(any(abs(p[0] - 4.75) < 1e-6 and p[2] == 0.0 for p in measure(e)[1]), "the ridge between the first two")

    def test_typed_mirrored_and_moved(self):
        steps = [{"tool": "define_type", "kind": "slab", "name": "Deck", "layers": [{"material": "Screed", "thickness": 0.05}, {"material": "Concrete", "thickness": 0.2}]},
                 self.deck([[0, 0], [6, 0], [6, 4], [0, 4]], [[1, 1]], fall=2, underside="parallel", thickness=None, type="new-1")]
        model, cs = made(steps)
        e = cs.refs["new-2"]
        self.assertEqual((quantities(e)["Width"], el.get_material(e).is_a()), (0.25, "IfcMaterialLayerSetUsage"))
        volume = measure(e)[0]
        self.assertAlmostEqual(volume, 24 * 0.25, 6)
        cs.apply([{"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [0, 1]}, {"tool": "transform_elements", "ids": [e.GlobalId], "dx": 1, "dy": 0, "dz": 0}])
        self.assertAlmostEqual(measure(e)[0], volume, 6)
        self.assertEqual(min(measure(e)[1], key=lambda p: p[2])[:2], (0.0, 1.0))
        self.sound(model, e)

    def test_room_under_it(self):
        """A room between two such slabs has them as its floor and its ceiling."""
        box = [[0, 0], [4, 0], [4, 4], [0, 4]]
        model, cs = made([wall(a, b) for a, b in zip(box, box[1:] + box[:1])] + [self.deck(box, [[2, 2]], depth=0.02), self.deck(box, [[2, 2]], depth=0.05, storey="Plan 2"),
                         {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.7}])
        room = model.by_type("IfcSpace")[0]
        self.assertEqual({r.RelatedBuildingElement.id() for r in model.by_type("IfcRelSpaceBoundary") if r.RelatingSpace == room and r.RelatedBuildingElement.is_a("IfcSlab")},
                         {cs.refs["new-5"].id(), cs.refs["new-6"].id()})
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        box = [[0, 0], [6, 0], [6, 8], [0, 8]]
        self.refused([self.deck(box, [[7, 4]], fall=1)], "within the slab")
        self.refused([self.deck(box, [[3, 4]], fall=1, depth=0.1)], "one of the two")
        self.refused([self.deck(box, [[3, 4]], depth=0.295)], "not deep enough")
        self.refused([self.deck([[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]], [[8, 2]], fall=1)], "add a drain")
        self.refused([self.deck(box, [[3, 4]], fall=1, slope={"direction": 0, "angle": 2, "rise": None, "at": None})], "not both")
        self.refused([self.deck(box, [[3, 4]], fall=1), {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [1, 1], "width": 1, "length": 1, "depth": 0.1, "side": None, "name": None}], "recess")


class OffAxisTest(GeometryTest):
    """Openings in a wall whose body lies beside its axis, as other programs draw them (1.62.0)."""

    def off(self, how, y, schema):
        """A wall of 4 x 3 x 0.2 m whose profile, or whose solid, is moved y metres sideways."""
        model, cs = made([wall([0, 0], [4, 0]), wall([0, 5], [4, 5])], schema)
        w = cs.refs["new-1"]
        solid = next(r for r in w.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
        at = solid.SweptArea.Position if how == "profile" else solid.Position
        xyz = list(at.Location.Coordinates)
        at.Location = model.createIfcCartesianPoint([xyz[0], xyz[1] + y / cs.scale] + xyz[2:])
        return model, cs, w

    def test_through(self):
        """An opening goes through, its door stands in the wall, and it still goes through when moved along the wall or into the other one."""
        for schema in SCHEMAS:
            for how in ("profile", "solid"):
                for y in (0.1, -0.1, 0.5):
                    with self.subTest(schema=schema, how=how, y=y):
                        model, cs, w = self.off(how, y, schema)
                        cs.apply([opening(w.GlobalId, fill="door")])
                        self.assertAlmostEqual(measure(w)[0], 0.2 * (12 - 2), 6)
                        door = cs.refs["new-%d" % cs.n_created]
                        ys = [p[1] for p in measure(door)[1]]
                        self.assertAlmostEqual((min(ys) + max(ys)) / 2.0, y, 4)
                        self.assertEqual(rule_errors(model), [])
                        if how == "profile":
                            cs.apply([{"tool": "move_opening", "id": door.GlobalId, "wall_id": w.GlobalId, "offset": 2}])
                            self.assertAlmostEqual(measure(w)[0], 0.2 * 10, 6)
                            cs.apply([{"tool": "move_opening", "id": door.GlobalId, "wall_id": cs.refs["new-2"].GlobalId}])
                            self.assertAlmostEqual(measure(cs.refs["new-2"])[0], 0.2 * 10, 6)
                            cs.apply([{"tool": "move_opening", "id": door.GlobalId, "wall_id": w.GlobalId}])
                            self.assertAlmostEqual(measure(w)[0], 0.2 * 10, 6)

    def test_slab(self):
        """An opening in a slab lies in the plan where it is asked for, wherever the slab's profile is drawn."""
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2, "name": "S"}
        for how in ("profile", "solid"):
            with self.subTest(how):
                model, cs = made([slab])
                e = cs.refs["new-1"]
                solid = e.Representation.Representations[0].Items[0]
                if how == "profile":
                    solid.SweptArea = model.createIfcRectangleProfileDef("AREA", None, model.createIfcAxis2Placement2D(model.createIfcCartesianPoint([4 / cs.scale, 3 / cs.scale]), None), 6 / cs.scale, 4 / cs.scale)
                else:
                    x, y, z = solid.Position.Location.Coordinates
                    solid.Position.Location = model.createIfcCartesianPoint([x + 1 / cs.scale, y + 1 / cs.scale, z])
                cs.apply([{"tool": "create_slab_opening", "slab_id": e.GlobalId, "outline": None, "at": [5.5, 3.5], "width": 1, "length": 1, "depth": None, "side": None, "name": None}])
                self.assertAlmostEqual(measure(e)[0], 0.2 * (24 - 1), 6)
                self.assertEqual(max(p[0] for p in measure(e)[1]), 7.0)


class PathBeamTest(GeometryTest):
    """create_element's shape.path (P-297)."""

    def beam(self, path, ifc_class="IfcBeam", type=None, **shape):
        shape = dict({"profile": "rectangle", "x": 0.2, "y": 0.4, "radius": None, "outline": None, "depth": None, "along": None, "path": path}, **shape)
        return {"tool": "create_element", "storey": "Plan 1", "ifc_class": ifc_class, "predefined_type": None, "object_type": None, "name": "Beam", "at": None, "z": None,
                "rotation": None, "shape": shape, "stair": None, "part_of": None, "host": None, **({"type": type} if type else {})}

    def test_level_bend(self):
        """An L of 4 and 3 m at 2.8 m: mitred at the corner, exact corners, volume and quantities."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.beam([[0, 0, 2.8], [4, 0, 2.8], [4, 3, 2.8]])], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(measure(e)[0], 0.08 * 7, 6)
                plan = {(0.0, -0.1), (0.0, 0.1), (4.1, -0.1), (3.9, 0.1), (4.1, 3.0), (3.9, 3.0)}
                self.assertEqual(measure(e)[1], {p + (z,) for p in plan for z in (2.6, 3.0)})
                self.assertEqual((quantities(e)["Length"], quantities(e)["CrossSectionArea"]), (7.0, 0.08))
                self.assertEqual([(r.RepresentationIdentifier, r.RepresentationType) for r in e.Representation.Representations], [("Body", "Clipping"), ("Axis", "Curve3D")])
                self.sound(model, e)

    def test_knee_and_ring(self):
        """A frame's leg and rafter in one vertical plane, and a tube closed round a square."""
        model, cs = made([self.beam([[1, 1, 0], [1, 1, 3], [5, 1, 4]], profile="i", x=0.15, y=0.3, wall=0.0071, flange=0.0107),
                          self.beam([[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]], ifc_class="IfcMember", profile="rectangle_hollow", x=0.1, y=0.1, wall=0.01)])
        frame, ring = cs.refs["new-1"], cs.refs["new-2"]
        self.assertAlmostEqual(quantities(frame)["Length"], 3 + math.sqrt(17), 6)
        self.assertAlmostEqual(quantities(ring)["GrossSurfaceArea"], 0.4 * 8, 6)
        self.sound(model, frame, ring)
        low = {p for p in measure(frame)[1] if p[2] == 0.0}
        self.assertEqual({round(p[1], 4) for p in low} & {0.925, 1.075}, {0.925, 1.075}, "the flanges' width across the frame")

    def test_unsymmetric_profile(self):
        """An angle's volume depends on the side the path bends to, so only its length and section are stated."""
        _model, cs = made([self.beam([[0, 0], [2, 0], [2, 2]], profile="l", x=0.1, y=0.1, wall=0.01)])
        q = quantities(cs.refs["new-1"])
        self.assertEqual((q["Length"], q["CrossSectionArea"]), (4.0, 0.0019))
        self.assertNotIn("GrossVolume", q)

    def test_typed_mirrored(self):
        steps = [{"tool": "define_type", "kind": "beam", "name": "VKR", "layers": None, "profile": {"profile": "rectangle", "x": 0.1, "y": 0.2, "radius": None}, "material": "S355"},
                 self.beam([[0, 0, 3], [3, 0, 3], [4, 2, 3]], type="new-1", profile="type", x=None, y=None)]
        model, cs = made(steps)
        e = cs.refs["new-2"]
        self.assertEqual(el.get_material(e).is_a(), "IfcMaterialProfileSetUsage")
        volume = measure(e)[0]
        cs.apply([{"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [1, 0]}, {"tool": "copy_elements", "ids": [e.GlobalId], "dx": 0, "dy": 0, "dz": 1}])
        self.assertAlmostEqual(measure(e)[0], volume, 6)
        self.assertLess(min(p[1] for p in measure(e)[1]), -1.9)
        self.sound(model, e)

    def test_refusals(self):
        self.refused([self.beam([[0, 0, 0], [3, 0, 0], [3, 3, 2]])], "twist")
        self.refused([self.beam([[0, 0], [3, 0], [0, 0.1]])], "at most 150")
        self.refused([self.beam([[0, 0], [3, 0], [3, 0.05]])], "shorter than the mitres")
        self.refused([self.beam([[0, 0], [3, 0]], depth=2)], "leave shape.depth")
        self.refused([self.beam([[0, 0], [3, 0]], ifc_class="IfcWall")], "create_wall draws")
        self.refused([self.beam([[0, 0], [3, 0]], ifc_class="IfcElementAssembly")], "its parts have")
        self.refused([self.beam([[0, 0], [3, 0]], profile="polygon", outline=[[0, 0], [1, 1], [1, 0], [0, 1]])], "crosses itself")
        self.refused([self.beam([[0, 0], [3, 0]], ifc_class="IfcKerb")], "IfcKerb", schema="IFC4")
        self.refused([dict(self.beam([[0, 0], [3, 0]]), at=[1, 1])], "leave at")

    def test_kerb_rail_and_skirting(self):
        """A covering, a kerb and a rail along a path; the last two get their length and volume."""
        path = [[0, 0], [4, 0], [4, 3]]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.beam(path, ifc_class="IfcCovering", x=0.02, y=0.07)], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(measure(e)[0], 0.02 * 0.07 * 7, 6)
                self.assertEqual(rule_errors(model), [])
        model, cs = made([self.beam(path, ifc_class="IfcKerb", x=0.1, y=0.3), self.beam([[0, 5], [9, 5]], ifc_class="IfcRail", x=0.07, y=0.17)])
        kerb, rail = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(el.get_pset(kerb, "Qto_KerbBaseQuantities", "Length"), 7.0)
        self.assertAlmostEqual(el.get_pset(kerb, "Qto_KerbBaseQuantities", "Volume"), 0.21, 9)
        self.assertEqual(el.get_pset(rail, "Qto_RailBaseQuantities", "Length"), 9.0)
        self.assertAlmostEqual(el.get_pset(rail, "Qto_RailBaseQuantities", "Volume"), 9 * 0.07 * 0.17, 9)

    MOULDING = [[0, 0], [0.02, 0], [0.02, 0.05], [0.01, 0.07], [0, 0.07]]  # to the left of the path and up from it

    def test_polygon(self):
        """A profile drawn corner by corner stands across the path, x to its left and y up, and its volume and surface are the body's, on
        either side of the bends, closed, in height and with round bends."""
        import ifcopenshell.util.shape
        paths = {"left": [[0, 0], [4, 0], [4, 3]], "right": [[0, 0], [4, 0], [4, -3], [6, -4]], "ring": [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]], "up": [[0, 0, 0], [3, 0, 0], [5, 0, 1.5]]}
        for schema in SCHEMAS:
            for name, path in paths.items():
                with self.subTest(schema, path=name):
                    model, cs = made([self.beam(path, ifc_class="IfcCovering" if name == "ring" else "IfcMember", profile="polygon", x=None, y=None, outline=list(reversed(self.MOULDING)))], schema)
                    e = cs.refs["new-1"]
                    q = cs.qto_path(e)
                    self.assertAlmostEqual(measure(e)[0], q["GrossVolume"][1], 7)
                    if name == "ring":
                        self.assertTrue({(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 3.0, 0.0), (0.02, 0.02, 0.0), (3.98, 2.98, 0.0)} <= measure(e)[1], measure(e)[1])
                        self.assertAlmostEqual(q["GrossSurfaceArea"][1], q["OuterSurfaceArea"][1], 9)
                    if name == "ring":
                        self.assertEqual(rule_errors(model), [])
                    else:
                        self.assertAlmostEqual(quantities(e)["NetVolume"], q["GrossVolume"][1], 7)
                        self.sound(model, e)
            with self.subTest(schema, path="bends"):
                model, cs = made([self.beam(paths["left"], ifc_class="IfcMember", profile="polygon", x=None, y=None, outline=self.MOULDING, bend=0.5)], schema)
                e = cs.refs["new-1"]
                self.assertEqual((min(p[0] for p in measure(e)[1]), max(p[2] for p in measure(e)[1])), (0.0, 0.07))
                self.assertEqual(rule_errors(model), [])
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [1, 0]}])
                self.assertIn("not its own mirror image", str(caught.exception))

    def test_polygon_surface(self):
        """A square drawn from its corner round one bend: an inner side of 2 × 1.9 m and an outer one of 2 × 2 m, by hand."""
        _model, cs = made([self.beam([[0, 0], [2, 0], [2, 2]], profile="polygon", x=None, y=None, outline=[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1]])])
        q = quantities(cs.refs["new-1"])
        self.assertAlmostEqual(q["OuterSurfaceArea"], 0.1 * 4 + 0.1 * 3.8 + 2 * 0.1 * 3.9, 7)
        self.assertAlmostEqual(q["GrossVolume"], 0.01 * 3.9, 7)

    def test_any_class_along_a_path(self):
        """Any element with a body of its own, and its quantities where they are known."""
        path = [[0, 0], [4, 0], [4, 3]]
        for schema in SCHEMAS:
            for cls in ("IfcColumn", "IfcFooting", "IfcRailing", "IfcPlate", "IfcBuildingElementPart", "IfcBuildingElementProxy", "IfcFurniture") + (("IfcGeographicElement",) if schema != "IFC2X3" else ()) + (("IfcImpactProtectionDevice",) if schema.startswith("IFC4X3") else ()):
                with self.subTest(schema, cls=cls):
                    model, cs = made([self.beam(path, ifc_class=cls)], schema)
                    e = cs.refs["new-1"]
                    self.assertAlmostEqual(measure(e)[0], 0.08 * 7, 6)
                    self.assertTrue(cls not in ("IfcColumn", "IfcFooting", "IfcPlate") or "NetVolume" in quantities(e), quantities(e))
                    for key, v in quantities(e).items():
                        if key in ("GrossVolume", "NetVolume"):
                            self.assertAlmostEqual(v, 0.56, 6, key)
                        elif key == "Length":
                            self.assertAlmostEqual(v, 7.0, 6)
                    self.assertEqual(rule_errors(model), [])

    def test_skirting_of_a_type(self):
        """A covering type's layers lie across the profile, not along the path."""
        board = {"tool": "define_type", "kind": "covering", "name": "Skirting", "layers": [{"material": "Pine", "thickness": 0.015}], "profile": None, "material": None}
        model, cs = made([board, self.beam([[0, 0], [4, 0], [4, 3]], ifc_class="IfcCovering", type="new-1", x=0.015, y=0.07)])
        self.assertAlmostEqual(measure(cs.refs["new-2"])[0], 0.015 * 0.07 * 7, 6)
        self.assertEqual(rule_errors(model), [])
        self.refused([board, self.beam([[0, 0], [4, 0]], ifc_class="IfcCovering", type="new-1", x=0.02, y=0.07)], "neither side of the profile")


class CornersTest(GeometryTest):
    """join_walls' corners (1.64.0)."""
    ROOM = [([0, 0], [4, 0]), ([4, 0], [4, 3]), ([4, 3], [0, 3]), ([0, 3], [0, 0])]

    def lengths(self, corners, schema="IFC4", join="butt"):
        model, cs = made([wall(a, b) for a, b in self.ROOM] + [{"tool": "join_walls", "ids": ["new-1", "new-2", "new-3", "new-4"], "join": join, "corners": corners}], schema)
        walls = [cs.refs["new-%d" % i] for i in range(1, 5)]
        self.sound(model, *walls)
        return [round(measure(w)[0] / 0.6, 3) for w in walls], model, cs, walls  # 0.2 thick and 3 high

    def test_through_per_corner(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                self.assertEqual(self.lengths(None, schema)[0], [4.2, 3.0, 4.0, 2.8])
                got, model, cs, walls = self.lengths([{"walls": ["new-2", "new-1"], "through": "new-2"}, {"walls": ["new-3", "new-4"], "through": "new-4", "join": "butt"},
                                                      {"walls": ["new-2", "new-3"], "join": "mitre"}], schema)
                self.assertEqual(got, [4.0, 3.1, 3.9, 3.0])
                rel = lambda: {(r.RelatingElement.id(), r.RelatedElement.id()): r.Description for r in model.by_type("IfcRelConnectsPathElements")}  # noqa: E731
                self.assertEqual((rel()[(walls[1].id(), walls[0].id())], rel()[(walls[3].id(), walls[2].id())]), ("BUTT", "BUTT"))
                self.assertEqual(sorted(rel().values()), ["BUTT", "BUTT", "BUTT", "MITRE"])
                cs.apply([{"tool": "edit_element", "id": walls[1].GlobalId, "thickness": 0.3}])  # joined the same way again
                self.assertEqual(rel()[(walls[1].id(), walls[0].id())], "BUTT")
                self.sound(model, *walls)

    def test_none_and_two(self):
        got, model, cs, walls = self.lengths([{"walls": ["new-1", "new-2"], "join": "none"}], join="mitre")
        self.assertEqual(got, [4.0, 3.0, 4.0, 3.0])
        self.assertEqual((len(model.by_type("IfcRelConnectsPathElements")), len(cs.apart_of(walls[0], walls[1]))), (3, 1))
        model, cs = made([wall([0, 0], [4, 0]), wall([4, 0], [4, 3]), {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "mitre", "corners": [{"walls": ["new-1", "new-2"], "through": "new-2"}]}])
        self.assertEqual([round(measure(cs.refs["new-%d" % i])[0] / 0.6, 3) for i in (1, 2)], [3.9, 3.1])

    def test_refusals(self):
        room, step = [wall(a, b) for a, b in self.ROOM], {"tool": "join_walls", "ids": ["new-1", "new-2", "new-3"], "join": "butt"}
        for corners, why in (([{"walls": ["new-1", "new-4"]}], "two of ids"), ([{"walls": ["new-1", "new-3"]}], "do not meet"), ([{"walls": ["new-1", "new-2"], "through": "new-3"}], "one of the corner's two"),
                             ([{"walls": ["new-1", "new-2"], "through": "new-1", "join": "mitre"}], "through is"), ([{"walls": ["new-1", "new-2"]}, {"walls": ["new-2", "new-1"]}], "twice")):
            self.refused(room + [dict(step, corners=corners)], why)
        self.refused(room + [dict(step, join="none", corners=[{"walls": ["new-1", "new-2"]}])], "mitre or butt")


class ClipTest(GeometryTest):
    """clip_elements (P-293)."""
    COLUMN = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "object_type": None, "name": "C", "at": [2, 0], "z": 0, "rotation": 0,
              "shape": {"profile": "rectangle", "x": 0.4, "y": 0.4, "radius": None, "outline": None, "depth": 3, "along": "z"}, "stair": None, "part_of": None, "host": None}

    def test_wall_round_a_column(self):
        """The wall loses the column's place and gets it back; its gross volume stays and its net one is the kernel's."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([wall([0, 0], [4, 0]), self.COLUMN, opening("new-1", offset=0.3), {"tool": "clip_elements", "ids": ["new-1"], "by": "new-2"}], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(measure(e)[0], 0.2 * (4 * 3 - 0.4 * 3 - 2), 6)
                self.assertEqual((quantities(e)["GrossVolume"], quantities(e)["NetVolume"], quantities(e)["Length"]), (2.4, round(0.2 * 8.8, 9), 4.0))
                self.assertNotIn("NetSideArea", quantities(e))
                self.assertEqual(e.Representation.Representations[0].RepresentationType, "CSG")
                rel = next(r for r in e.ConnectedTo if r.is_a() == "IfcRelConnectsElements")
                self.assertEqual((rel.Name, rel.Description, rel.RelatedElement), ("Clipping", "OUTSIDE", cs.refs["new-2"]))
                self.sound(model, e)
                cs.apply([{"tool": "clip_elements", "ids": [e.GlobalId], "by": None, "remove": True}, {"tool": "edit_element", "id": e.GlobalId, "height": 2.8}])
                self.assertAlmostEqual(measure(e)[0], 0.2 * (4 * 2.8 - 2), 6)
                self.assertEqual(quantities(e)["NetSideArea"], round(4 * 2.8 - 2, 9))
                self.assertFalse(e.ConnectedTo)
                self.sound(model, e)

    def test_below_a_roof_and_above_a_slab(self):
        """A column is cut to a gable's two faces and to a sloping slab's top."""
        roof = {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, -3], [6, -3], [6, 3], [0, 3]], "pitch": 45, "base": 1, "ridge": "x", "overhang": 0, "thickness": 0.2, "name": None}
        tall = dict(self.COLUMN, shape=dict(self.COLUMN["shape"], depth=6))
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([tall, roof, {"tool": "clip_elements", "ids": ["new-1"], "by": "new-2", "keep": "below"}], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(measure(e)[0], 0.16 * (4 - 0.1), 6)
                self.assertEqual(max(p[2] for p in measure(e)[1]), 4.0)
                self.assertEqual((e.Representation.Representations[0].RepresentationType, len(self.rels(e))), ("Clipping", 2))
                self.sound(model, e)
                cs.apply([{"tool": "clip_elements", "ids": [e.GlobalId], "by": None, "remove": True}])
                self.assertAlmostEqual(measure(e)[0], 0.16 * 6, 6)
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, -2], [6, -2], [6, 2], [0, 2]], "thickness": 0.2, "name": None, "slope": {"direction": 0, "angle": None, "rise": 1.2, "at": None}}
        model, cs = made([self.COLUMN, slab, {"tool": "clip_elements", "ids": ["new-1"], "by": "new-2", "keep": "above"}])
        self.assertAlmostEqual(measure(cs.refs["new-1"])[0], 0.16 * (3 - 0.4), 6)
        self.sound(model, cs.refs["new-1"])

    @staticmethod
    def rels(e):
        return [r for r in e.ConnectedTo if r.is_a() == "IfcRelConnectsElements"]

    def test_wall_under_a_roof_and_a_beam(self):
        """A wall fitted under a roof and then cut by a beam keeps the roof's clipping when the beam's is taken off."""
        steps = [wall([3, 0.5], [3, 5.5]), {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [6, 0], [6, 6], [0, 6]], "pitch": 30, "base": 3, "ridge": "x"},
                 {"tool": "extend_walls", "ids": ["new-1"], "to": "new-2"}]
        beam = dict(self.COLUMN, ifc_class="IfcBeam", predefined_type="BEAM", at=[0, 3], z=3.5, shape=dict(self.COLUMN["shape"], x=0.2, y=0.3, depth=6, along="x"))
        model, cs = made(steps)
        fitted = measure(cs.refs["new-1"])[0]
        cs.apply([beam, {"tool": "clip_elements", "ids": ["new-1"], "by": "new-3"}])
        e = cs.refs["new-1"]
        self.assertAlmostEqual(measure(e)[0], fitted - 0.2 * 0.2 * 0.3, 6)
        self.sound(model, e)
        self.refused(steps + [beam, {"tool": "clip_elements", "ids": ["new-1"], "by": "new-3"}, {"tool": "edit_element", "id": "new-1", "height": 2}], "take the clipping off")
        cs.apply([{"tool": "clip_elements", "ids": ["new-1"], "by": None, "remove": True}])
        self.assertAlmostEqual(measure(e)[0], fitted, 6)
        self.assertEqual(e.Representation.Representations[0].RepresentationType, "Clipping")

    def test_refusals(self):
        far = dict(self.COLUMN, at=[2, 5])
        clip = {"tool": "clip_elements", "ids": ["new-1"], "by": "new-2"}
        self.refused([wall([0, 0], [4, 0]), far, clip], "do not overlap")
        self.refused([wall([0, 0], [4, 0]), self.COLUMN, dict(clip, ids=["new-2"], by="new-2")], "clip itself")
        self.refused([wall([0, 0], [4, 0]), self.COLUMN, dict(clip, keep="below")], "a slab or a roof")
        self.refused([wall([1.9, 0], [2.1, 0]), self.COLUMN, clip], "nothing would be left")
        self.refused([wall([0, 0], [4, 0]), self.COLUMN, clip, clip], "already")
        self.refused([wall([0, 0], [4, 0]), self.COLUMN, dict(clip, by=None, remove=True)], "not clipped")


class ReshapeTest(GeometryTest):
    """edit_element's form changes (P-74)."""
    BOX = [[0, 0], [10, 0], [10, 6], [0, 6]]

    def roof(self, shape="gable", outline=None, **more):
        return dict({"tool": "create_roof", "storey": "Plan 1", "shape": shape, "outline": outline or self.BOX, "pitch": 30, "overhang": 0.5, "thickness": 0.2, "ridge": None, "base": 3,
                     "name": "Roof"}, **more)

    @staticmethod
    def slabs(roof):
        return [o for r in roof.IsDecomposedBy for o in r.RelatedObjects if o.is_a("IfcSlab")]

    def plan_area(self, roof):
        from shapely.geometry import MultiPoint
        return sum(measure(s)[0] / 0.2 * math.cos(PitchedRoofTest.pitch(s)) for s in self.slabs(roof))

    def test_roof_longer_with_its_hole_and_dormer(self):
        """A gable roof made longer: its GlobalIds stay, and so do a roof light's place and the dormer's."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.roof()], schema)
                roof = cs.refs["new-1"]
                south = min(self.slabs(roof), key=lambda s: min(p[1] for p in measure(s)[1]))
                cs.apply([{"tool": "create_slab_opening", "slab_id": south.GlobalId, "outline": None, "at": [1, 1], "width": 1, "length": 1, "depth": None, "side": None, "name": None},
                          {"tool": "create_dormer", "roof_id": roof.GlobalId, "side": "-y", "shape": "shed", "center": 6, "width": 1.6, "height": 0.8, "setback": 0.8, "pitch": None}])
                hole = cs.refs["new-2"]
                parts = [p for d in cs.dormers(roof) for p in cs.parts_of(d)]
                before = [measure(p)[1] for p in parts]
                guids = {s.GlobalId for s in self.slabs(roof)}
                cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": [[-2, 0], [14, 0], [14, 6], [-2, 6]]}])
                self.assertEqual({s.GlobalId for s in self.slabs(roof)}, guids)
                self.assertEqual([measure(p)[1] for p in parts], before)
                self.assertEqual((min(p[0] for p in measure(south)[1]), max(p[0] for p in measure(south)[1])), (-2.5, 14.5))
                self.assertIn((1.0, 1.0), {p[:2] for p in measure(south)[1]}, "the roof light stays")
                self.assertEqual(hole.VoidsElements[0].RelatingBuildingElement, south)
                read = cs.parameters(roof)
                self.assertEqual((read["outline"], read["pitch"], read["overhang"], read["base"]), ([[-2.0, 0.0], [14.0, 0.0], [14.0, 6.0], [-2.0, 6.0]], 30.0, 0.5, 3.0))
                self.assertEqual(rule_errors(model), [])
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": [[-2, 0], [14, 0], [14, 8], [-2, 8]], "pitch": 35}])
                self.assertIn("dormers", str(caught.exception))

    def test_hip_to_an_l(self):
        """A hip roof gets an L for its outline: two more faces of the same type, the four it had still there, and back again."""
        layers = {"tool": "define_type", "kind": "roof", "name": "Tak", "layers": [{"material": "Wood", "thickness": 0.2}]}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([layers, self.roof("hip", overhang=0, thickness=None, type="new-1")], schema)
                roof = cs.refs["new-2"]
                guids = {s.GlobalId for s in self.slabs(roof)}
                cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": PitchedRoofTest.L}])
                self.assertEqual((len(self.slabs(roof)), guids <= {s.GlobalId for s in self.slabs(roof)}), (6, True))
                self.assertAlmostEqual(self.plan_area(roof), 60, 4)
                self.assertEqual({el.get_type(s).Name for s in self.slabs(roof)}, {"Tak"})
                self.assertEqual(len({s.Name for s in self.slabs(roof)}), 6, "a new one gets a number no other has (P-1988)")
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": self.BOX, "pitches": [30, None, 45, None]}])
                self.assertEqual((len(self.slabs(roof)), cs.parameters(roof)["pitches"]), (2, [30.0, None, 45.0, None]))
                self.assertAlmostEqual(self.plan_area(roof), 60, 4)
                cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": self.BOX, "pitches": [30, 30, 30, 30]}])
                self.assertEqual((len(self.slabs(roof)), len({s.Name for s in self.slabs(roof)})), (4, 4))
                self.assertEqual(rule_errors(model), [])

    def test_sloping_slab(self):
        """A sloping slab's outline, slope and thickness, its opening staying in the plan, and a level slab made to slope."""
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2, "name": None, "slope": {"direction": 0, "angle": None, "rise": 0.6, "at": None}}
        hole = {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [1, 1], "width": 1, "length": 1, "depth": None, "side": None, "name": None}
        cos = math.cos(math.atan(0.1))
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([slab, hole], schema)
                e = cs.refs["new-1"]
                self.assertEqual(cs.parameters(e)["slope"], {"direction": 0.0, "angle": round(math.degrees(math.atan(0.1)), 6), "rise": None, "at": [0.0, 0.0]})
                cs.apply([{"tool": "edit_element", "id": e.GlobalId, "outline": [[0, 0], [8, 0], [8, 4], [0, 4]], "thickness": 0.25}])
                self.assertAlmostEqual(measure(e)[0], 31 * 0.25 / cos, 6)
                self.assertIn((8.0, 4.0, 0.8), measure(e)[1])
                cs.apply([{"tool": "edit_element", "id": e.GlobalId, "slope": {"direction": 90, "angle": None, "rise": 0.4, "at": None}}, {"tool": "edit_element", "id": "new-2", "outline": [[2, 1], [4, 1], [4, 3]]}])
                self.assertAlmostEqual(measure(e)[0], 30 * 0.25 / cos, 6)
                self.assertIn((0.0, 4.0, 0.4), measure(e)[1])
                self.assertEqual(cs.parameters(cs.refs["new-2"])["outline"], [[2.0, 1.0], [4.0, 1.0], [4.0, 3.0]])
                self.sound(model, e)
        model, cs = made([dict(slab, slope=None), {"tool": "transform_elements", "ids": ["new-1"], "dx": 0, "dy": 0, "dz": 1}, {"tool": "edit_element", "id": "new-1", "slope": slab["slope"]}])
        self.assertTrue({(0.0, 0.0, 1.0), (6.0, 4.0, 1.6)} <= measure(cs.refs["new-1"])[1])
        self.sound(model, cs.refs["new-1"])

    def test_recesses(self):
        """The depth of a recess in a slab, from its underside, and in a wall, from its right face."""
        slab = {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.3, "name": None}
        model, cs = made([slab, {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [1, 1], "width": 1, "length": 1, "depth": 0.1, "side": "bottom", "name": None},
                          wall([0, 0], [4, 0]), opening("new-3", depth=0.05, side="right"),
                          {"tool": "edit_element", "id": "new-2", "depth": 0.2, "outline": [[1, 1], [3, 1], [3, 2], [1, 2]]}, {"tool": "edit_element", "id": "new-4", "depth": 0.12, "width": 1.5}])
        self.assertAlmostEqual(measure(cs.refs["new-1"])[0], 24 * 0.3 - 2 * 0.2, 6)
        self.assertAlmostEqual(measure(cs.refs["new-3"])[0], 2.4 - 3 * 0.12, 6)
        self.assertEqual({k: cs.parameters(cs.refs["new-2"])[k] for k in ("depth", "side")}, {"depth": 0.2, "side": "bottom"})
        self.assertEqual({k: cs.parameters(cs.refs["new-4"])[k] for k in ("depth", "side", "width")}, {"depth": 0.12, "side": "right", "width": 1.5})
        self.sound(model, cs.refs["new-1"], cs.refs["new-3"])
        for step, text in (({"id": "new-2", "depth": 0.3}, "does not stop inside"), ({"id": "new-4", "depth": 0.2}, "does not stop inside"), ({"id": "new-2", "width": 1}, "takes outline"),
                           ({"id": "new-4", "outline": [[0, 0], [1, 0], [1, 1]]}, "is in a wall"), ({"id": "new-2", "outline": [[9, 9], [10, 9], [10, 10]]}, "outside slab")):
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([dict({"tool": "edit_element"}, **step)])
            self.assertIn(text, str(caught.exception))

    @staticmethod
    def stair(**st):
        stair = dict({"risers": 16, "riser_height": 0.175, "tread_length": 0.27, "width": 1, "thickness": None, "landing": None}, **st)
        return {"tool": "create_element", "ifc_class": "IfcStair", "storey": "Plan 1", "name": "S", "predefined_type": None, "object_type": None, "type": None, "at": [1, 1], "z": None, "rotation": None,
                "shape": None, "stair": stair, "part_of": None, "host": None}

    def test_stair(self):
        """A stair moved, sized, turned and straightened: as one drawn with the same measures, the parts it keeps with their GlobalIds,
        materials and property sets."""
        edits = [({"stair": {"risers": 17, "landing": 1.2}, "width": 1.2}, self.stair(risers=17, riser_height=2.8 / 17, width=1.2, landing=1.2)),
                 ({"start": [2, 0], "end": [2, 5]}, None),
                 ({"stair": {"turn": "left", "first": 7}, "start": [1, 1]}, None),
                 ({"stair": {"angle": 180, "landing": 0}, "base": 0.5}, None),
                 ({"stair": {"turn": "straight", "riser_height": 0.14}}, None)]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([self.stair(), {"tool": "assign", "ids": ["new-1"], "material": "Concrete"}], schema)
                stair = cs.refs["new-1"]
                first = cs.stair_parts(stair)[0]
                guids, count = (stair.GlobalId, first.GlobalId), len(model.by_type("IfcPropertySet"))
                for step, like in edits:
                    before = cs.parameters(stair)
                    cs.apply([dict({"tool": "edit_element", "id": guids[0]}, **step)])
                    after = cs.parameters(stair)
                    self.assertEqual((stair.GlobalId, cs.stair_frame(stair)["flights"][0].GlobalId), guids)
                    self.assertAlmostEqual(after["stair"]["risers"] * after["stair"]["riser_height"], 2.8, 5)
                    for k, v in step.items():
                        want = v if k != "stair" else dict(before["stair"], **v)
                        if k != "stair":
                            self.assertEqual(after[k], v)
                        for x in v if k == "stair" else ():
                            self.assertEqual(after["stair"][x], {"straight": None, 0: None}.get(want[x], want[x]))
                    if like is not None:
                        twin, tw = made([like], schema)
                        order = lambda x: x.is_a()
                        for p, q in zip(sorted(cs.stair_parts(stair), key=order), sorted(tw.stair_parts(tw.refs["new-1"]), key=order)):
                            self.assertEqual(measure(p)[1], measure(q)[1])
                    parts = cs.stair_parts(stair)
                    self.assertEqual(len(model.by_type("IfcStair")), 1)
                    self.assertEqual(len(model.by_type("IfcStairFlight")), 1 if after["stair"]["turn"] is None else 2)
                    self.assertEqual({el.get_material(p).Name for p in parts}, {"Concrete"})
                    self.sound(model, *parts)
                self.assertEqual((len(cs.stair_parts(stair)), cs.stair_facts(stair)["risers"], after["end"] is not None), (1, 20, True))
                self.assertEqual(len(model.by_type("IfcPropertySet")), count, "no property set left behind")
                self.assertEqual(str(getattr(stair, "ShapeType" if schema == "IFC2X3" else "PredefinedType")), "STRAIGHT_RUN_STAIR")
        model, cs = made([self.stair(turn="left", landing=1)])
        for step, text in (({"end": [5, 5]}, "straight stair"), ({"stair": {"riser_height": 0.16}}, "does not divide"), ({"stair": {"width": 2}}, "takes no field width"), ({"height": 3}, "takes start, end")):
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([dict({"tool": "edit_element", "id": "new-1"}, **step)])
            self.assertIn(text, str(caught.exception))

    def test_terrain(self):
        """A height changed at a point, and points put into a triangle, onto an edge and onto the border: the surface stays closed."""
        ground = {"tool": "create_terrain", "grid": {"origin": [100, 200], "step": 10, "rows": [[1, 1, 1], [1, 1, 1], [1, 1, 1]]}, "points": None, "triangles": None, "name": None}
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, cs = made([ground], schema)
                e = cs.refs["new-1"]
                cs.apply([{"tool": "edit_element", "id": e.GlobalId, "heights": [[110, 210, 3], [107, 202, 2], [115, 210, 2.5], [105, 200, 0], [105, 200, 0.5]]}])
                read = cs.parameters(e)
                self.assertEqual({k: read[k] for k in ("points", "triangles", "low", "high")}, {"points": 12, "triangles": 8 + 2 + 2 + 1, "low": 0.5, "high": 3.0})
                _, _, points, triangles, _ = cs.terrain_of(e)
                area = [((points[b][0] - points[a][0]) * (points[c][1] - points[a][1]) - (points[b][1] - points[a][1]) * (points[c][0] - points[a][0])) / 2 for a, b, c in triangles]
                self.assertGreater(min(area), 0)
                self.assertAlmostEqual(sum(area) * cs.scale ** 2, 400, 6)
                edges = {}
                for t in triangles:
                    for a, b in zip(t, t[1:] + t[:1]):
                        edges[frozenset((a, b))] = edges.get(frozenset((a, b)), 0) + 1
                self.assertEqual(sorted(edges.values()).count(1), 9, "only the border's edges have one triangle")
                self.assertEqual(rule_errors(model), [])
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_element", "id": e.GlobalId, "heights": [[90, 200, 1]]}])
                self.assertIn("outside terrain", str(caught.exception))

    def test_slab_top(self):
        """A slab at a height of its own (P-288), level, sloping and with falls, a landing in a stair and a slab lifted with its opening."""
        slab = {"tool": "create_slab", "storey": "Plan 2", "outline": [[0, 0], [4, 0], [4, 4], [0, 4]], "thickness": 0.2, "name": None}
        falls = {"drains": [[2, 2]], "fall": 2, "depth": None, "underside": "level"}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([dict(slab, top=-1.5), dict(slab, top=0.5, slope={"direction": 0, "angle": None, "rise": 0.4, "at": None}), dict(slab, top=0.3, falls=falls),
                                  self.stair(turn="left"), dict(slab, top=1.4, part_of="new-4", storey=None, outline=[[3, 3], [5, 3], [4, 5]]),
                                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [1, 1], "width": 1, "length": 1, "depth": None, "side": None, "name": None}], schema)
                e = [cs.refs["new-%d" % n] for n in range(1, 6)]
                height = lambda x: (min(p[2] for p in measure(x)[1]), max(p[2] for p in measure(x)[1]))
                self.assertEqual([height(x) for x in e[:3] + e[4:]], [(1.3, 1.5), (3.299, 3.9), (3.1, 3.3), (1.2, 1.4)])
                self.assertEqual([cs.parameters(e[k])["top"] for k in (0, 1, 4)], [-1.5, 0.5, 1.4])
                self.assertEqual((e[4].PredefinedType, el.get_aggregate(e[4])), ("LANDING", e[3]))
                cs.apply([{"tool": "edit_element", "id": x.GlobalId, "top": top} for x, top in zip((e[0], e[1], e[2], e[4]), (-1, 0, 1, 1.5))])
                self.assertEqual([height(x) for x in e[:3] + e[4:]], [(1.8, 2.0), (2.799, 3.4), (3.8, 4.0), (1.3, 1.5)])
                cs.apply([{"tool": "edit_element", "id": e[0].GlobalId, "top": 0, "thickness": 0.3}, {"tool": "edit_element", "id": e[3].GlobalId, "base": 1}])
                self.assertEqual((height(e[0]), height(e[4])), ((2.7, 3.0), (2.3, 2.5)))
                self.sound(model, *e[:3], e[4])

    def test_roof_over_a_turned_outline(self):
        """Pitch and overhang of a roof over an outline that is no rectangle along the axes, read back as given; a turned roof too."""
        kite = [[0, 0], [6, -1], [8, 4], [3, 7], [-1, 4]]
        model, cs = made([self.roof("hip", kite), {"tool": "edit_element", "id": "new-1", "pitch": 40, "overhang": 0.2}])
        roof = cs.refs["new-1"]
        read = cs.parameters(roof)
        self.assertEqual((read["pitch"], read["overhang"]), (40.0, 0.2))
        for p in kite:
            self.assertLess(min(math.dist(p, q) for q in read["outline"]), 1e-4)
        model, cs = made([self.roof("shed", pitch=10), {"tool": "rotate_elements", "ids": ["new-1"], "about": [0, 0], "angle": 30}])
        roof = cs.refs["new-1"]
        outline = cs.parameters(roof)["outline"]
        cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "outline": outline, "overhang": 0.3}])
        self.assertAlmostEqual(self.plan_area(roof), 10.6 * 6.6, 3)
        for p, q in zip(outline, cs.parameters(roof)["outline"]):
            self.assertLess(math.dist(p, q), 1e-4)
        self.assertEqual(rule_errors(model), [])


class TypeEditTest(GeometryTest):
    """edit_type for profiled types, layers' roles and membranes, and a strip footing's sizes."""

    @staticmethod
    def profile(x, y):
        return {"profile": "rectangle", "x": x, "y": y, "radius": None, "wall": None, "flange": None, "fillet": None, "section": None}

    def test_profile_and_material(self):
        """A column, a beam and a footing under a wall follow their types' new profiles, the footing with its top where it was."""
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                types = [{"tool": "define_type", "kind": k, "name": k, "layers": None, "predefined_type": None, "material": "Pine", "material_category": "wood", "profile": self.profile(0.2, 0.3)} for k in ("column", "beam", "footing")]
                shape = {"profile": "type", "x": None, "y": None, "radius": None, "outline": None, "depth": 3, "along": "z"}
                element = {"tool": "create_element", "storey": "Plan 1", "name": None, "predefined_type": None, "object_type": None, "at": [9, 0], "z": None, "rotation": None, "stair": None, "part_of": None, "host": None}
                model, cs = made(types + [dict(element, ifc_class="IfcColumn", type="new-1", shape=shape), dict(element, ifc_class="IfcBeam", type="new-2", shape=dict(shape, along="x")),
                                          wall([0, 0], [5, 0]), {"tool": "create_footings", "ids": ["new-6"], "width": None, "depth": None, "name": None, "type": "new-3"}], schema)
                t, footing = cs.refs["new-3"], cs.refs["new-7"]
                self.assertEqual({k: round(quantities(footing)[k], 6) for k in ("Length", "Width", "Height")}, {"Length": 5.0, "Width": 0.2, "Height": 0.3})
                n = len(model.by_type("IfcProfileDef"))
                cs.apply([{"tool": "edit_type", "id": "new-%d" % i, "profile": self.profile(0.4, 0.5), "material": "Concrete", "material_category": "concrete"} for i in (1, 2, 3)] +
                         [{"tool": "edit_type", "id": t.GlobalId, "name": "Grund", "predefined_type": "STRIP_FOOTING"}])
                self.assertEqual([round(measure(cs.refs["new-%d" % i])[0], 6) for i in (4, 5, 7)], [0.6, 0.6, 1.0])
                self.assertEqual({round(p[2], 6) for p in measure(footing)[1]}, {0.0, -0.5})
                self.assertEqual({k: round(quantities(footing)[k], 6) for k in ("Length", "Width", "Height")}, {"Length": 5.0, "Width": 0.4, "Height": 0.5})
                profiles = cs.type_material(t, "IfcMaterialProfileSet")
                self.assertEqual((t.Name, profiles.Name, profiles.MaterialProfiles[0].Material.Name, len(model.by_type("IfcProfileDef"))), ("Grund", "Grund", "Concrete", n))
                self.sound(model, *[cs.refs["new-%d" % i] for i in (4, 5, 7)])
                for step, text in (({"id": "new-1", "layers": []}, "has no layers"), ({"id": "new-1", "material_category": "wood"}, "comes with material"), ({"id": "new-3", "profile": dict(self.profile(None, None), profile="circle", radius=1)}, "is a rectangle")):
                    with self.assertRaises(core.ModelOpsError) as caught:
                        cs.apply([dict({"tool": "edit_type"}, **step)])
                    self.assertIn(text, str(caught.exception))

    def test_material_alone(self):
        """A type with a material alone gets another in every schema, and in IFC4 and later a profile."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([{"tool": "define_type", "kind": "column", "name": "C", "layers": None, "predefined_type": None, "material": "Pine"}, {"tool": "edit_type", "id": "new-1", "material": "Oak"}], schema)
                self.assertEqual(el.get_material(cs.refs["new-1"]).Name, "Oak")
                step = {"tool": "edit_type", "id": "new-1", "profile": self.profile(0.1, 0.1)}
                if schema == "IFC2X3":
                    with self.assertRaises(core.ModelOpsError):
                        cs.apply([step])
                else:
                    cs.apply([step])
                    self.assertEqual(cs.type_material(cs.refs["new-1"], "IfcMaterialProfileSet").MaterialProfiles[0].Material.Name, "Oak")
                self.assertEqual(rule_errors(model), [])

    def test_roles_and_membranes(self):
        layers = [{"material": "Brick", "thickness": 0.1, "category": None, "role": "Weather screen"}, {"material": "Foil", "thickness": 0, "category": None, "role": None}, {"material": "Wool", "thickness": 0.1, "category": None, "role": "insulation"}]
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, cs = made([{"tool": "define_type", "kind": "wall", "name": "W", "predefined_type": None, "layers": layers}, dict(wall([0, 0], [4, 0]), type="new-1", thickness=None)], schema)
                s = cs.type_layers(cs.refs["new-1"])
                self.assertEqual([(x.Category, x.LayerThickness) for x in s.MaterialLayers], [("Weather screen", 0.1), (None, 0.0), ("Insulation", 0.1)])
                new = [{k: v for k, v in x.items() if k != "role"} for x in layers]
                cs.apply([{"tool": "edit_type", "id": "new-1", "layers": [dict(new[2], thickness=0.2), new[1], dict(layers[0], role=None), new[0]]}])
                self.assertEqual([(x.Material.Name, x.Category) for x in s.MaterialLayers], [("Wool", "Insulation"), ("Foil", None), ("Brick", None), ("Brick", "Weather screen")])
                self.assertAlmostEqual(measure(cs.refs["new-2"])[0], 0.4 * 12, 6)
                self.sound(model, cs.refs["new-2"])
        self.refused([{"tool": "define_type", "kind": "wall", "name": "W", "predefined_type": None, "layers": layers}], "layer 2: thickness must be greater", "IFC2X3")
        self.refused([{"tool": "define_type", "kind": "wall", "name": "W", "predefined_type": None, "layers": layers[1:2]}], "needs a layer with a thickness")


class JoinedFirstTest(unittest.TestCase):
    def test_rooms_read_the_walls_as_joined(self):
        """create_spaces after walls of the same change set gives the rooms it gives after them (1.77.0): an inner wall that ends short of the wall's face reaches it."""
        steps = [wall([0, 0], [6, 0], thickness=0.3), wall([6, 0], [6, 4], thickness=0.3), wall([6, 4], [0, 4], thickness=0.3), wall([0, 4], [0, 0], thickness=0.3), wall([3, 0.18], [3, 3.82], thickness=0.1)]
        rooms = {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 2.6, "default_name": "R{n}"}
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, _cs = made(steps + [rooms], schema)
                self.assertEqual([round(quantities(s)["NetFloorArea"], 4) for s in model.by_type("IfcSpace")], [2.8 * 3.7] * 2)


if __name__ == "__main__":
    unittest.main()
