# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the geometry operations of 1.57.0 (catalogue 1.48.0): walls joined with a mitre, a butt or a tee, mitred ends that stay,
in IFC2X3, IFC4 and IFC 4.3. Bodies are measured with IfcOpenShell's kernel, against exact volumes and corners and against the base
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
        self.refused(two + [{"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "none"}], "not joined")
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


if __name__ == "__main__":
    unittest.main()
