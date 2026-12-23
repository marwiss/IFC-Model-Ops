# SPDX-License-Identifier: AGPL-3.0-or-later
"""Roofs of two pitches and roofs with dormers whose measures change (P-1468), and roofs mirrored exactly (P-1469)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None or importlib.util.find_spec("shapely") is None:
    raise unittest.SkipTest("needs IfcOpenShell and Shapely")
from test_core import rule_errors  # noqa: E402
from test_roof_outlines import L, SLANT, T, roof, turned  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

BOX = [[1, 2], [13, 2], [13, 12], [1, 12]]
KINDS = ("IfcSlab", "IfcWall", "IfcWindow", "IfcOpeningElement")


def solids(model):
    """{GlobalId: (class, the corners of its body in the world, its volume)}, metres."""
    import ifcopenshell.geom
    from ifcopenshell.util.shape import get_volume
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    for kind in KINDS:
        for e in model.by_type(kind):
            geometry = ifcopenshell.geom.create_shape(settings, e).geometry
            v = geometry.verts
            out[e.GlobalId] = (e.is_a(), sorted({tuple(round(c, 4) for c in v[i:i + 3]) for i in range(0, len(v), 3)}), get_volume(geometry))
    return out


def dormer(r, side, shape="gable"):
    return {"tool": "create_dormer", "roof_id": r.GlobalId, "side": side, "shape": shape, "width": 2, "height": 1.2, "window_width": 1.0}


class Compared(unittest.TestCase):
    def alike(self, one, two, tol=0.003):
        """Two lists of (class, corners, volume) hold the same bodies; one may have a corner more on a straight edge."""
        self.assertEqual(sorted(x[0] for x in one), sorted(x[0] for x in two))
        left = list(two)
        for kind, a, volume in one:
            hit = None
            for x in left:
                few, many = sorted((a, x[1]), key=len)
                if x[0] == kind and abs(x[2] - volume) < 0.002 + 0.001 * volume and all(min(math.dist(p, q) for q in many) < tol for p in few):
                    hit = x
                    break
            self.assertIsNotNone(hit, "%s at %s" % (kind, a[:2]))
            left.remove(hit)


class TwoPitchesTest(Compared):
    NEW = {"pitch": 20, "lower_pitch": 70, "break": 1.3, "overhang": 0.2}

    def test_read_and_changed(self):
        """A gambrel or mansard roof becomes the one create_roof makes with the new measures, slab by slab."""
        for schema in SCHEMAS:
            for shape, outline, more in (("mansard", BOX, {}), ("gambrel", BOX, {}), ("gambrel", BOX, {"ridge": "y"}), ("mansard", SLANT, {}), ("mansard", L, {}), ("gambrel", T, {}),
                                         ("gambrel", turned(BOX, 20), {})):
                with self.subTest("%s %s %d %s" % (schema, shape, len(outline), more)):
                    model = house(schema)
                    made = dict({"pitch": 25, "lower_pitch": 65, "break": 1.0}, **more)
                    r = run(model, roof(outline, shape, **made)).refs["new-1"]
                    p = core.ChangeSet(model).parameters(r)
                    self.assertEqual((p["shape"], p["kind"]), (shape, "roof"))
                    for key, value in (("pitch", 25), ("lower_pitch", 65), ("break", 1), ("overhang", 0.4), ("thickness", 0.2), ("base", 3)):
                        self.assertAlmostEqual(p[key], value, 4, key)
                    ids = [x.GlobalId for x in r.IsDecomposedBy[0].RelatedObjects]
                    run(model, dict({"tool": "edit_element", "id": r.GlobalId}, **self.NEW))
                    self.assertEqual([x.GlobalId for x in r.IsDecomposedBy[0].RelatedObjects], ids)
                    other = house(schema)
                    run(other, roof(outline, shape, **dict(self.NEW, **more)))
                    self.alike(list(solids(model).values()), list(solids(other).values()))
                    self.assertEqual(rule_errors(model), [])

    def test_a_new_outline(self):
        model = house("IFC4")
        r = run(model, roof(BOX, "gambrel", pitch=25, ridge="y", **{"break": 1})).refs["new-1"]
        run(model, {"tool": "edit_element", "id": r.GlobalId, "outline": [[0, 0], [15, 0], [15, 9], [0, 9]], "base": 2.8})
        p = core.ChangeSet(model).parameters(r)
        self.assertEqual((p["outline"], p["base"], round(p["direction"]) % 180), ([[0, 0], [15, 0], [15, 9], [0, 9]], 2.8, 90), "the ridge keeps its direction")
        run(model, {"tool": "edit_element", "id": r.GlobalId, "outline": L})
        self.assertEqual((core.ChangeSet(model).parameters(r)["shape"], r.PredefinedType), ("gambrel", "GAMBREL_ROOF"))
        self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        cs = run(model, roof(BOX, "mansard", pitch=25), roof(BOX, "gable"))
        m, g = cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
        for words, who, more in (("not pitches", m, {"pitches": [30, 30, 30, 30]}), ("steeper than pitch", m, {"pitch": 62}), ("break must leave", m, {"break": 6}),
                                 ("one tier of faces", g, {"lower_pitch": 60}), ("one tier of faces", g, {"break": 1})):
            refused(self, model, words, dict({"tool": "edit_element", "id": who}, **more))


class DormersTest(Compared):
    def test_a_new_pitch(self):
        """The dormers of a roof with another pitch and overhang are those create_dormer makes on it, and keep their GlobalIds."""
        for schema in SCHEMAS:
            for shape, side, kind, more in (("gable", "-y", "gable", {}), ("gable", "+x", "shed", {"ridge": "y"}), ("hip", "+y", "shed", {}), ("hip", "-x", "gable", {}), ("shed", "-y", "gable", {})):
                with self.subTest("%s %s %s %s" % (schema, shape, side, kind)):
                    model, other = house(schema), house(schema)
                    r = run(model, roof(BOX, shape, pitch=40, **more)).refs["new-1"]
                    run(model, dormer(r, side, kind))
                    ids = {e.GlobalId for e in model.by_type("IfcRoot")}
                    run(model, {"tool": "edit_element", "id": r.GlobalId, "pitch": 33, "overhang": 0.6})
                    q = run(other, roof(BOX, shape, pitch=33, overhang=0.6, **more)).refs["new-1"]
                    run(other, dormer(q, side, kind))
                    self.alike(list(solids(model).values()), list(solids(other).values()))
                    self.assertEqual(ids - {e.GlobalId for e in model.by_type("IfcRoot")}, set())
                    self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        r = run(model, roof(BOX, "gable", pitch=40)).refs["new-1"]
        run(model, dormer(r, "-y", "shed"))
        refused(self, model, "2 degrees gentler", {"tool": "edit_element", "id": r.GlobalId, "pitch": 11})
        refused(self, model, "does not fit", {"tool": "edit_element", "id": r.GlobalId, "pitch": 20})
        d = next(x for rel in r.IsDecomposedBy for x in rel.RelatedObjects if x.is_a("IfcRoof"))
        wall = next(x for x in d.IsDecomposedBy[0].RelatedObjects if x.is_a("IfcWall"))
        run(model, {"tool": "delete_elements", "ids": [wall.GlobalId], "confirm": True})
        refused(self, model, "is not of the form create_dormer gives it", {"tool": "edit_element", "id": r.GlobalId, "pitch": 38})


class MirrorTest(Compared):
    def reflected(self, bodies, a, b):
        u = (b[0] - a[0], b[1] - a[1])
        n = math.hypot(*u)
        u = (u[0] / n, u[1] / n)

        def at(p):
            d = (p[0] - a[0], p[1] - a[1])
            k = 2.0 * (d[0] * u[0] + d[1] * u[1])
            return (a[0] + k * u[0] - d[0], a[1] + k * u[1] - d[1], p[2])
        return {i: (kind, [at(p) for p in pts], v) for i, (kind, pts, v) in bodies.items()}

    def test_every_roof(self):
        """A mirrored roof lies where its mirror image does, body by body, and mirrored again where it lay."""
        shapes = (("gable", BOX, {"direction": 30}), ("hip", BOX, {}), ("shed", SLANT, {"direction": 200}), ("flat", SLANT, {}), ("mansard", L, {}), ("gambrel", BOX, {"pitch": 25}),
                  ("hip", SLANT, {"pitches": [30, None, 40, 35], "pitch": None}))
        for schema in SCHEMAS:
            for a, b in (([20, -5], [20, 9]), ([15, 0], [20, 9])):
                for shape, outline, more in shapes:
                    with self.subTest("%s %s %s" % (schema, shape, b)):
                        model = house(schema)
                        r = run(model, roof(outline, shape, **more)).refs["new-1"]
                        before, was = solids(model), core.ChangeSet(model).parameters(r)
                        flip = {"tool": "mirror_elements", "ids": [r.GlobalId], "start": a, "end": b}
                        run(model, flip)
                        now, there = solids(model), self.reflected(before, a, b)
                        for i in before:
                            self.alike([now[i]], [there[i]])
                        p = core.ChangeSet(model).parameters(r)
                        self.assertEqual((p["kind"], p["shape"]), ("roof", was["shape"]))
                        if shape == "gable" and a[0] == b[0]:
                            self.assertAlmostEqual(p["direction"], 150, 4)
                        self.assertEqual(rule_errors(model), [])
                        run(model, flip)
                        for i, body in solids(model).items():
                            self.alike([body], [before[i]])

    def test_with_dormer_and_roof_light(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                r = run(model, roof(BOX, "gable", pitch=40)).refs["new-1"]
                face = next(x for x in r.IsDecomposedBy[0].RelatedObjects if x.Name == "Roof 1")
                run(model, dormer(r, "-y"), {"tool": "create_slab_opening", "slab_id": face.GlobalId, "outline": [[3, 3], [4, 3], [4, 4], [3, 4]]})
                before = solids(model)
                run(model, {"tool": "mirror_elements", "ids": [r.GlobalId], "start": [15, 0], "end": [20, 9]})
                now, there = solids(model), self.reflected(before, [15, 0], [20, 9])
                self.assertEqual(set(now), set(before))
                for i in before:
                    self.alike([now[i]], [there[i]])
                run(model, {"tool": "edit_element", "id": r.GlobalId, "pitch": 38})
                self.assertEqual(rule_errors(model), [])

    def test_a_new_outline_after(self):
        """The gable that ran at 30 degrees runs at 150, also over another outline."""
        model = house("IFC4")
        r = run(model, roof([[0, 0], [8, 0], [8, 5], [0, 5]], "gable", direction=30)).refs["new-1"]
        run(model, {"tool": "mirror_elements", "ids": [r.GlobalId], "start": [10, -5], "end": [10, 9]})
        for outline in ([[12, 0], [20, 0], [20, 6], [12, 6]], [[12, 0], [20, 0], [21, 6], [12, 6]]):
            run(model, {"tool": "edit_element", "id": r.GlobalId, "outline": outline})
            p = core.ChangeSet(model).parameters(r)
            self.assertEqual((p["outline"], round(p["direction"], 4)), ([[float(c) for c in q] for q in outline], 150.0))


if __name__ == "__main__":
    unittest.main()
