# SPDX-License-Identifier: AGPL-3.0-or-later
"""Curved walls extended to a slab or under a roof, and walls that meet at another angle than a right one cut in the corner (1.123.0,
catalogue 1.107.0), in IFC2X3, IFC4 and IFC 4.3."""
import importlib.util
import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import SCHEMAS, GeometryTest, made, measure, opening, quantities, wall  # noqa: E402

T30 = math.tan(math.radians(30))
RECT = [[-1, -1], [7, -1], [7, 5], [-1, 5]]
GABLE = {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": RECT, "pitch": 30, "overhang": 0, "thickness": 0.2, "ridge": "x", "base": 2.5, "name": "R"}
SLAB = {"tool": "create_slab", "storey": "Plan 2", "outline": RECT, "thickness": 0.2}
ARC = wall([1, 0], [5, 0], through=[3, 3])


def extend(to, *ids):
    return {"tool": "extend_walls", "ids": list(ids) or ["new-1"], "to": to}


def under(p, base=2.5):
    """The underside of the gable roof over a point."""
    return base + min(p[1] + 1, 5 - p[1]) * T30


class CurvedUnderTest(GeometryTest):
    def fits(self, e, base=2.5):
        """Every corner of the wall's top lies in the roof's underside, and the volumes written are the body's."""
        volume, points = measure(e, 6)
        self.assertAlmostEqual(volume, quantities(e)["NetVolume"], 2)
        tops = [p for p in points if p[2] > 2.2]
        self.assertGreater(len(tops), 6)
        for p in tops:
            self.assertAlmostEqual(p[2], under(p, base), 3)

    def edit(self, model, e, **fields):
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_element", "id": e.GlobalId, **fields}])
        self.assertEqual(rule_errors(model), [])
        return cs

    def refuses(self, model, e, words, **fields):
        before = model.to_string()
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(ifcopenshell.file.from_string(before)).apply(
                [{"tool": "edit_element", "id": e.GlobalId, **fields}])
        self.assertIn(words, str(caught.exception))

    def test_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([ARC, opening("new-1", fill="window"), SLAB, extend("new-3")], schema)
                e = cs.refs["new-1"]
                self.assertAlmostEqual(max(p[2] for p in measure(e)[1]), 2.8, 6)
                self.assertAlmostEqual(cs.parameters(e)["height"], 2.8, 6)
                self.assertTrue(any(r.RelatedElement == cs.refs["new-3"] or r.RelatingElement == cs.refs["new-3"] for r in model.by_type("IfcRelConnectsElements", include_subtypes=False)))
                self.assertEqual(rule_errors(model), [])
        self.refused([wall([20, 0], [24, 0], through=[22, 2]), SLAB, extend("new-2")], "does not stand under")

    def test_gable(self):
        """Under both faces: the top follows them, highest under the ridge."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([ARC, opening("new-1", offset=0.4, height=1.4, fill="window"), GABLE, extend("new-3")], schema)
                e = cs.refs["new-1"]
                self.assertEqual(len(cs.wall_clips(e)), 2)
                self.assertAlmostEqual(cs.parameters(e)["height"], 2.5 + 3 * T30, 5)
                self.fits(e)
                q = quantities(e)
                self.assertAlmostEqual(q["GrossVolume"] - q["NetVolume"], 1.4 * 0.2, 2)
                self.assertEqual(cs.reached_roof(e), cs.refs["new-3"])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        self.refused([ARC, opening("new-1", offset=0.2, height=2.5, sill=0.4), dict(GABLE, base=2.0), extend("new-3")], "above the underside")
        self.refused([wall([20, 0], [24, 0], through=[22, 2]), GABLE, extend("new-2")], "does not stand under")
        corner = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]]
        hips = {"tool": "create_roof", "storey": "Plan 1", "shape": "hip", "outline": corner, "pitches": [30] * 6, "overhang": 0, "thickness": 0.2, "base": 3}
        self.refused([wall([1, 3.5], [7, 3.6], through=[4, 2.5]), wall([1, 1], [3, 1]), hips, extend("new-3")], "valley")

    def test_edited(self):
        """Moved, thicker, bent otherwise, given a height, let go: the cut is made anew each time."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([ARC, opening("new-1", offset=0.4, height=1.4, fill="window"), GABLE, extend("new-3")], schema)
                e, roof = cs.refs["new-1"], cs.refs["new-3"]
                for fields in ({"start": [0.5, 0], "through": [2.5, 3.2], "end": [4.5, 0]}, {"thickness": 0.3}, {"through": [2.5, 1.5]}):
                    cs = self.edit(model, e, **fields)
                    self.assertEqual(cs.reached_roof(e), roof)
                    self.fits(e)
                self.edit(model, e, through=[2.5, 3.2])
                cs = self.edit(model, e, height=3.0)
                self.assertAlmostEqual(max(p[2] for p in measure(e)[1]), 3.0, 5)
                self.assertAlmostEqual(measure(e)[0], quantities(e)["NetVolume"], 2)
                self.assertEqual(cs.reached_roof(e), roof)
                cs = self.edit(model, e, start=[0.8, 0])  # its own height stays
                self.assertAlmostEqual(cs.parameters(e)["height"], 3.0, 6)
                self.refuses(model, e, "at most", height=5)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "edit_element", "id": roof.GlobalId, "base": 3.0}, extend(roof.GlobalId, e.GlobalId)])
                self.fits(e, 3.0)
                cs = self.edit(model, e, uncut=True)
                self.assertEqual((cs.wall_clips(e), cs.reached_roof(e)), ([], None))
                self.assertTrue(any("no longer follows roof" in n for n in cs.notes), cs.notes)

    def test_bent_and_straightened(self):
        """A straight wall under the roof is bent, and made straight again, and follows the roof's underside each time."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([wall([2, 0], [2, 4]), opening("new-1", offset=1.5, height=1.4, fill="window"), GABLE, extend("new-3")], schema)
                e, roof = cs.refs["new-1"], cs.refs["new-3"]
                volume = quantities(e)["NetVolume"]
                cs = self.edit(model, e, through=[3, 2])
                self.assertEqual((cs.reached_roof(e), len(cs.wall_clips(e))), (roof, 2))
                self.fits(e)
                cs = self.edit(model, e, straight=True)
                self.assertEqual((cs.reached_roof(e), len(cs.wall_clips(e))), (roof, 2))
                self.assertAlmostEqual(quantities(e)["NetVolume"], volume, 5)
                self.assertAlmostEqual(measure(e)[0], volume, 4)

    def test_cut_alone(self):
        """Cut by a roof it is not connected to, as another program leaves one: the cut goes with it as it stands, and with no other arc."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([ARC, GABLE, extend("new-2")], schema)
                e = cs.refs["new-1"]
                cs.connect_to(e, None)
                volume, points = measure(e)
                self.edit(model, e, start=[1, 10], end=[5, 10], through=[3, 13])
                now, moved = measure(e)
                self.assertAlmostEqual(now, volume, 5)
                self.assertEqual({(round(p[0], 2), round(p[1] - 10, 2), round(p[2], 2)) for p in moved}, {tuple(round(v, 2) for v in p) for p in points})
                self.refuses(model, e, "when its arc changes", through=[3, 12])
                self.refuses(model, e, "extend_walls first", straight=True)
                self.edit(model, e, straight=True, height=2.4)
                self.assertAlmostEqual(measure(e)[0], 4 * 0.2 * 2.4, 5)

    def test_clad(self):
        model, cs = made([ARC, GABLE, extend("new-2"), {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02, "side": "right"}])
        self.assertEqual(rule_errors(model), [])

    def clads(self, model, c, base=2.5, thickness=0.02):
        """The cladding's upper edge lies in the roof's underside, and its area is the body's."""
        body = next(r for r in c.Representation.Representations if r.RepresentationIdentifier == "Body")
        self.assertEqual(body.RepresentationType, "Clipping")
        self.assertTrue(all(i.is_a("IfcBooleanClippingResult") for i in body.Items))
        volume, points = measure(c, 6)
        self.assertAlmostEqual(volume, quantities(c)["NetArea"] * thickness, 3)
        tops = [p for p in points if p[2] > 2.4]
        self.assertGreater(len(tops), 6)
        for p in tops:
            self.assertAlmostEqual(p[2], under(p, base), 3)
        self.assertEqual(rule_errors(model), [])

    def test_clad_under_the_roof(self):
        """The cladding follows the roof's faces on both sides of the wall, with a hole for the window, and is fitted again."""
        for schema in SCHEMAS:
            for side in ("left", "right"):
                with self.subTest(schema=schema, side=side):
                    model, cs = made([ARC, opening("new-1", offset=1.4, height=1.2, fill="window"), GABLE, extend("new-3"),
                                      {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02, "side": side}], schema)
                    e, c = cs.refs["new-1"], cs.refs["new-4"]
                    self.assertFalse(any("ends level" in n for n in cs.notes), cs.notes)
                    self.clads(model, c)
                    self.assertAlmostEqual(quantities(c)["GrossArea"] - quantities(c)["NetArea"], 1.2, 1)
                    items = [i.id() for i in c.Representation.Representations[0].Items]
                    fit = {"tool": "update_coverings", "ids": [c.GlobalId]}
                    core.ChangeSet(model).apply([fit])  # it fits already
                    self.assertEqual([i.id() for i in c.Representation.Representations[0].Items], items)
                    self.edit(model, e, through=[3, 2.5])
                    core.ChangeSet(model).apply([fit])
                    self.clads(model, c)
                    self.edit(model, e, uncut=True)
                    core.ChangeSet(model).apply([fit])
                    self.assertEqual(c.Representation.Representations[0].RepresentationType, "SweptSolid")
                    self.assertEqual(rule_errors(model), [])

    def test_clad_level(self):
        """A cladding that ends level below the roof stays so, and one below the eaves is cut by nothing."""
        for top, kind in ((3.3, "Clipping"), (2.0, "SweptSolid")):
            with self.subTest(top=top):
                model, cs = made([ARC, GABLE, extend("new-2"), {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02, "side": "left", "base": 0.0, "top": top}])
                e, c = cs.refs["new-1"], cs.refs["new-3"]
                for _ in range(2):
                    self.assertEqual(c.Representation.Representations[0].RepresentationType, kind)
                    self.assertAlmostEqual(max(p[2] for p in measure(c)[1]), top, 3)
                    self.assertAlmostEqual(measure(c)[0], quantities(c)["NetArea"] * 0.02, 3)
                    self.edit(model, e, thickness=0.3)
                    core.ChangeSet(model).apply([{"tool": "update_coverings", "ids": [c.GlobalId]}])

    def test_extremes(self):
        """arc_heights against a fine sampling, and arc_mean_height against its mean, for arcs and planes at random."""
        rnd, cs = random.Random(1), core.ChangeSet(made([])[0])
        for _ in range(150):
            r, sign = rnd.uniform(1, 6), rnd.choice((1, -1))
            sweep = rnd.uniform(0.2, 5.5)
            arc = {"c": (rnd.uniform(-3, 3), rnd.uniform(-3, 3)), "r": r, "a0": rnd.uniform(-3, 3), "sweep": sign * sweep, "sign": sign, "left": r - sign * 0.2, "right": r + sign * 0.2,
                   "from": (rnd.uniform(-0.05, 0.05), rnd.uniform(-0.05, 0.05)), "to": (sweep + rnd.uniform(-0.05, 0.05), sweep + rnd.uniform(-0.05, 0.05))}
            grads = [(rnd.uniform(-0.6, 0.6), rnd.uniform(-0.6, 0.6), rnd.uniform(6, 8)) for _ in range(rnd.randint(1, 4))]
            high, low = cs.arc_heights(arc, grads)
            zs, total, whole = [], 0.0, 0.0
            for i in range(41):
                share = i / 40
                rr = arc["right"] + (arc["left"] - arc["right"]) * share
                lo, hi = (v[0] + (v[1] - v[0]) * share for v in (arc["from"], arc["to"]))
                row = []
                for k in range(401):
                    a = arc["a0"] + sign * (lo + (hi - lo) * k / 400)
                    row.append(min(g[2] + g[0] * (arc["c"][0] + rr * math.cos(a)) + g[1] * (arc["c"][1] + rr * math.sin(a)) for g in grads))
                w = rr * (hi - lo) * (0.5 if i in (0, 40) else 1)
                total, whole = total + w * (sum(row) - (row[0] + row[-1]) / 2) / 400, whole + w
                zs += row
            # An end is a straight line between the faces, and the sampling bends it a little there, so it may reach a hair outside.
            self.assertGreaterEqual(high, max(zs) - 0.005)
            self.assertLessEqual(low, min(zs) + 0.005)
            self.assertAlmostEqual(high, max(zs), delta=0.05)
            self.assertAlmostEqual(low, min(zs), delta=0.05)
            roofs = [([0.0, 0.0, g[2]], [-g[0], -g[1], 1.0]) for g in grads]
            self.assertAlmostEqual(cs.arc_mean_height({"arc": arc, "base": 0.0, "height": high + 1, "roofs": roofs}), total / whole, 3)


class SkewCornerTest(GeometryTest):
    @staticmethod
    def turned(angle, length=4.0):
        """The end of a wall from [4, 0], where another from [0, 0] ends, with an angle in degrees between them."""
        a = math.radians(180 - angle)
        return [4 + length * math.cos(a), length * math.sin(a)]

    def test_corner(self):
        """Two walls that meet at any angle share neither volume nor leave a gap: together their lines' length times the thickness, less the
        point that a sharp corner has further out than the thickness from where the lines cross (1.124.0)."""
        for schema in SCHEMAS:
            for angle in (30, 45, 60, 120, 135, 160):
                with self.subTest(schema=schema, angle=angle):
                    model, cs = made([wall([0, 0], [4, 0]), wall([4, 0], self.turned(angle))], schema)
                    a, b = cs.refs["new-1"], cs.refs["new-2"]
                    self.assertFalse(any("as drawn" in n for n in cs.notes), cs.notes)
                    self.sound(model, a, b)
                    half = math.radians(angle) / 2
                    off = max(0.0, 0.1 / math.sin(half) - 0.2)
                    self.assertAlmostEqual(measure(a)[0] + measure(b)[0], (8 * 0.2 - off ** 2 * math.tan(half)) * 3, 4)
                    if off > 1e-9:
                        self.assertEqual([w.Representation.Representations[0].RepresentationType for w in (a, b)], ["Clipping"] * 2)
                        self.assertAlmostEqual(max(math.dist(p[:2], (4, 0)) for w in (a, b) for p in measure(w)[1] if p[0] > 3.9), math.hypot(0.2, off * math.tan(half)), 3)
                    self.assertEqual([r.Description for r in model.by_type("IfcRelConnectsPathElements")], ["MITRE"])
                    core.ChangeSet(model).apply([{"tool": "edit_element", "id": b.GlobalId, "thickness": 0.3}])  # cut anew
                    self.sound(model, a, b)
                    self.assertEqual([r.Description for r in model.by_type("IfcRelConnectsPathElements")], ["MITRE"])

    def test_sharp_corner_kept(self):
        """The cut across a sharp corner's point stays when the walls are moved, copied, mirrored, split and merged, fitted under a roof, and
        goes when they are parted or meet at a wider angle."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([wall([0, 0], [4, 0]), wall([4, 0], self.turned(30))], schema)
                a, b = cs.refs["new-1"], cs.refs["new-2"]
                both = measure(a)[0] + measure(b)[0]

                def step(*ops):
                    done = core.ChangeSet(model)
                    done.apply(list(ops))
                    self.assertEqual(rule_errors(model), [])
                    return done
                cs = step({"tool": "split_wall", "id": a.GlobalId, "at": 2})
                parts = [w for w in model.by_type("IfcWall") if w != b]
                self.assertEqual(len(parts), 2)
                self.assertAlmostEqual(sum(measure(w)[0] for w in parts + [b]), both, 4)
                step({"tool": "merge_walls", "ids": [w.GlobalId for w in parts]})
                walls = model.by_type("IfcWall")
                self.assertEqual(len(walls), 2)
                self.sound(model, *walls)
                self.assertAlmostEqual(sum(measure(w)[0] for w in walls), both, 4)
                a = next(w for w in walls if w != b)
                step({"tool": "edit_element", "id": a.GlobalId, "height": 2.5})
                self.sound(model, a, b)
                self.assertAlmostEqual(measure(a)[0] / 2.5 + measure(b)[0] / 3, both / 3, 4)
                step({"tool": "edit_element", "id": b.GlobalId, "end": self.turned(90)})
                self.sound(model, a, b)
                self.assertEqual([w.Representation.Representations[0].RepresentationType for w in (a, b)], ["SweptSolid"] * 2)

    def tips(self, *walls):
        """How many planes cut the points off the walls' ends."""
        out = []
        for w in walls:
            cs = core._ChangeSet(w.file)
            out.append(sum(tip for *_, tip in cs.end_planes(cs.wall_form(w))))
        return out

    def apart(self, a, b):
        """The volume that the two walls share."""
        import ifcopenshell.geom
        import numpy as np
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shared, levels = 0.0, np.linspace(0.05, 2.95, 7)
        for z in levels:
            plans = []
            for e in (a, b):
                g = ifcopenshell.geom.create_shape(settings, e).geometry
                v, faces = np.array(g.verts).reshape(-1, 3), np.array(g.faces).reshape(-1, 3)
                lines = []
                for f in v[faces]:
                    cut = [p + (q - p) * (z - p[2]) / (q[2] - p[2]) for p, q in zip(f, np.roll(f, -1, axis=0)) if (p[2] - z) * (q[2] - z) < 0]
                    if len(cut) == 2 and math.dist(cut[0][:2], cut[1][:2]) > 1e-9:
                        lines.append([tuple(np.round(p[:2], 7)) for p in cut])
                from shapely import polygonize
                from shapely.geometry import LineString
                plans.append(unary_union([Polygon(p.exterior) for p in polygonize([LineString(x) for x in lines]).geoms]))
                self.assertGreater(plans[-1].area, 0.1)
            shared += plans[0].intersection(plans[1]).area * 3.0 / len(levels)
        return shared

    def test_sharp_corner_thicknesses(self):
        """Walls of different thickness: the cut goes across both, and each wall's volume is what is written."""
        for schema in SCHEMAS:
            for angle in (20, 30):
                with self.subTest(schema=schema, angle=angle):
                    model, cs = made([wall([0, 0], [4, 0], thickness=0.3), wall([4, 0], self.turned(angle), thickness=0.1)], schema)
                    a, b = cs.refs["new-1"], cs.refs["new-2"]
                    self.sound(model, a, b)
                    self.assertEqual(self.tips(a, b), [1, 1])
                    self.assertAlmostEqual(self.apart(a, b), 0, 4)
                    self.assertLess(max(math.dist(p[:2], (4, 0)) for w in (a, b) for p in measure(w)[1] if p[0] > 3.9), 0.5)

    def test_sharp_corner_copied_and_mirrored(self):
        """Copies and mirrored copies of the two walls of a sharp corner have the volumes and the cut of the originals."""
        lean = {"slant": 10}
        for first, second in (({}, {}), ({"thickness": 0.3}, {}), (lean, lean), ({}, {"through": [2.6, 1.2]})):
            for tool in ({"tool": "copy_elements", "dx": 0, "dy": 10, "dz": 0}, {"tool": "mirror_elements", "start": [0, -5], "end": [1, -5]}):
                with self.subTest(first=first, second=second, tool=tool["tool"]):
                    model, cs = made([wall([0, 0], [4, 0], **first), wall([4, 0], self.turned(30), **second)])
                    a, b = cs.refs["new-1"], cs.refs["new-2"]
                    self.assertEqual(self.tips(a, b), [1, 1])
                    was = sorted(round(measure(w)[0], 4) for w in (a, b))
                    done = core.ChangeSet(model)
                    done.apply([dict(tool, ids=[a.GlobalId, b.GlobalId])])
                    walls = model.by_type("IfcWall")
                    got = [w for w in walls if w not in (a, b)] or walls
                    self.assertEqual(rule_errors(model), [])
                    for w in got:  # the kernel draws an arc as chords
                        self.assertAlmostEqual(measure(w)[0], quantities(w)["NetVolume"], 2 if "through" in second else 4)
                    self.assertEqual(self.tips(*got), [1, 1])
                    for x, y in zip(was, sorted(measure(w)[0] for w in got)):
                        self.assertAlmostEqual(x, y, 3)

    def test_sharp_corner_of_leaning_walls(self):
        """The point is cut off where one or both walls lean, along the corner's own edge, so that it is cut alike all the way up."""
        for schema in SCHEMAS:
            for angle in (30, 45) if schema == "IFC4X3_ADD2" else (30,):
                for s1, s2 in ((10, 10), (10, -10), (0, 12), (-15, 5)) if schema == "IFC4X3_ADD2" else ((0, 12),):
                    with self.subTest(schema=schema, angle=angle, slants=(s1, s2)):
                        model, cs = made([wall([0, 0], [4, 0], slant=s1 or None), wall([4, 0], self.turned(angle), slant=s2)], schema)
                        a, b = cs.refs["new-1"], cs.refs["new-2"]
                        self.assertEqual([r.Description for r in model.by_type("IfcRelConnectsPathElements")], ["MITRE"])
                        self.assertEqual(self.tips(a, b), [1, 1])
                        self.sound(model, a, b)
                        self.assertAlmostEqual(self.apart(a, b), 0, 4)
                        foot = [p for w in (a, b) for p in measure(w)[1] if p[2] == 0.0 and p[0] > 3.9]
                        self.assertLess(max(math.dist(p[:2], (4, 0)) for p in foot), 0.3)
                        core.ChangeSet(model).apply([{"tool": "edit_element", "id": a.GlobalId, "height": 2.5}])
                        self.sound(model, a, b)
                        self.assertEqual(self.tips(a, b), [1, 1])
                        core.ChangeSet(model).apply([{"tool": "transform_elements", "ids": [a.GlobalId, b.GlobalId], "dx": 1, "dy": 2, "dz": 0}])
                        self.sound(model, a, b)
                        self.assertEqual(self.tips(a, b), [1, 1])

    def test_leaning_wall_keeps_its_cut_alone(self):
        """One wall of a sharp corner mirrored or moved by itself as it stands keeps both the corner's cut and the point's."""
        model, cs = made([wall([0, 0], [4, 0], slant=10), wall([4, 0], self.turned(30), slant=10)])
        a, b = cs.refs["new-1"], cs.refs["new-2"]
        volume = measure(a)[0]
        core.ChangeSet(model).apply([{"tool": "mirror_elements", "ids": [a.GlobalId], "start": [0, -5], "end": [1, -5]}])
        new = [w for w in model.by_type("IfcWall") if w != b]
        for w in new:
            self.sound(model, w)
            self.assertAlmostEqual(measure(w)[0], volume, 4)
            self.assertEqual(self.tips(w), [1])

    def test_sharp_corner_of_curved_walls(self):
        """The point is cut off where one or both walls curve, and goes when the corner is parted, the wall is straightened or curved anew."""
        for schema in SCHEMAS:
            for first, second in (({}, {"through": [2.6, 1.2]}), ({"through": [2, 0.2]}, {"through": [2.6, 1.2]}), ({"through": [2, 0.2]}, {})):
                with self.subTest(schema=schema, first=first, second=second):
                    model, cs = made([wall([0, 0], [4, 0], **first), wall([4, 0], self.turned(30), **second)], schema)
                    a, b = cs.refs["new-1"], cs.refs["new-2"]
                    curved = [w for w, more in ((a, first), (b, second)) if more]
                    self.assertEqual(self.tips(a, b), [1, 1])
                    self.assertEqual([r.Description for r in model.by_type("IfcRelConnectsPathElements")], ["MITRE"])
                    self.assertEqual(rule_errors(model), [])
                    for w in (a, b):
                        self.assertAlmostEqual(measure(w)[0], quantities(w)["NetVolume"], 2)
                    self.assertAlmostEqual(self.apart(a, b), 0, 2)
                    self.assertLess(max(math.dist(p[:2], (4, 0)) for w in (a, b) for p in measure(w)[1] if p[0] > 3.9), 0.3)
                    core.ChangeSet(model).apply([{"tool": "edit_element", "id": curved[0].GlobalId, "thickness": 0.3}])  # cut anew
                    self.assertEqual(self.tips(a, b), [1, 1])
                    self.assertEqual(rule_errors(model), [])
                    core.ChangeSet(model).apply([{"tool": "edit_element", "id": curved[0].GlobalId, "straight": True}])
                    self.assertEqual(rule_errors(model), [])
                    core.ChangeSet(model).apply([{"tool": "delete_elements", "ids": [w.GlobalId for w in (a, b) if w != curved[-1]], "confirm": True}])
                    last = model.by_type("IfcWall")[0]
                    core.ChangeSet(model).apply([{"tool": "edit_element", "id": last.GlobalId, "height": 2.5}])
                    self.assertEqual(rule_errors(model), [])

    def test_sharp_curved_corner_under_a_roof(self):
        model, cs = made([wall([0, 0], [5, 0]), wall([5, 0], [0, 2.5], through=[2.8, 1.6]), GABLE, extend("new-3", "new-1", "new-2")])
        self.assertEqual(rule_errors(model), [])
        self.assertEqual(self.tips(cs.refs["new-1"], cs.refs["new-2"]), [1, 1])
        for n in (1, 2):
            self.assertAlmostEqual(measure(cs.refs["new-%d" % n])[0], quantities(cs.refs["new-%d" % n])["NetVolume"], 1)

    def test_sharp_corner_under_a_roof(self):
        model, cs = made([wall([0, 0], [5, 0]), wall([5, 0], [0, 2.5]), GABLE, extend("new-3", "new-1", "new-2")])
        self.assertEqual(rule_errors(model), [])
        for n in (1, 2):
            e = cs.refs["new-%d" % n]
            self.assertAlmostEqual(measure(e)[0], quantities(e)["NetVolume"], 2)
            self.assertEqual((len(cs.wall_form(e)["ends"]), cs.reached_roof(e)), (1, cs.refs["new-3"]))

    def test_right_angle(self):
        """A right angle is the butt it was."""
        model, cs = made([wall([0, 0], [4, 0]), wall([4, 0], [4, 4])])
        self.assertEqual(self.plan(cs.refs["new-1"]), {(0, -0.1), (0, 0.1), (4.1, -0.1), (4.1, 0.1)})

    def test_tee(self):
        for schema in SCHEMAS:
            for angle in (45, 60, 120):
                with self.subTest(schema=schema, angle=angle):
                    model, cs = made([wall([0, 0], [8, 0]), wall(self.turned(angle), [4, 0])], schema)
                    a, b = cs.refs["new-1"], cs.refs["new-2"]
                    self.sound(model, a, b)
                    self.assertAlmostEqual(min(p[1] for p in measure(b)[1]), 0.1, 4)
                    self.assertAlmostEqual(measure(a)[0], 8 * 0.2 * 3, 4)
                    self.assertAlmostEqual(measure(b)[0], (4 - 0.1 / math.sin(math.radians(angle))) * 0.2 * 3, 4)
                    self.assertEqual(rule_errors(model), [])

    def test_room(self):
        """A room with a slanting wall: closed corners, and an area of what the faces enclose."""
        model, cs = made([wall([0, 0], [6, 0]), wall([6, 0], [4, 4]), wall([4, 4], [0, 4]), wall([0, 4], [0, 0]), {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": None}])
        self.sound(model, *(cs.refs["new-%d" % n] for n in range(1, 5)))
        total = sum(measure(cs.refs["new-%d" % n])[0] for n in range(1, 5))
        self.assertAlmostEqual(total, (6 + math.sqrt(20) + 4 + 4) * 0.2 * 3, 4)

    def test_under_a_roof(self):
        """Walls of a skew corner fitted under a gable roof have their tops in its faces."""
        model, cs = made([wall([0, 0], [6, 0]), wall([6, 0], [4, 4]), wall([4, 4], [0, 4]), wall([0, 4], [0, 0]), GABLE, extend("new-5", "new-1", "new-2", "new-3", "new-4")])
        self.assertEqual(rule_errors(model), [])
        for n in range(1, 5):  # the middle plane of a wall with slanting ends stands for it in the quantities
            self.assertAlmostEqual(measure(cs.refs["new-%d" % n])[0], quantities(cs.refs["new-%d" % n])["NetVolume"], 2)
        for p in measure(cs.refs["new-2"], 6)[1]:
            if p[2] > 2:
                self.assertAlmostEqual(p[2], under(p), 4)


if __name__ == "__main__":
    unittest.main()
