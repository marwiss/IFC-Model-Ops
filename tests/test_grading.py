# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ground formed under and beside a road (grade_terrain, 1.65.0, catalogue 1.56.0): its height, its slopes, that it stays closed and
is as it was outside, and its volumes against those of sections across the line."""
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
from test_core import rule_errors  # noqa: E402
from test_shapes import run  # noqa: E402
from test_stairs import SCHEMAS, house, refused  # noqa: E402

SECTION = [[-4.2, -0.7], [0, -0.6], [4.2, -0.7]]


def hills(n=41, step=3.0, origin=(-10, -60), wave=2.0):
    """A grid of n by n heights that rises and falls."""
    return {"tool": "create_terrain", "grid": {"origin": list(origin), "step": step, "rows": [[round(10 + wave * math.sin(i * step / 14) + 0.8 * math.cos(j * step / 9), 4) for i in range(n)] for j in range(n)]}}


def road(**fields):
    return dict({"tool": "create_alignment", "name": "Road", "start": [5, -20], "direction": 10, "horizontal": [{"type": "line", "length": 30}, {"type": "arc", "length": 40, "start_radius": 40}],
                 "start_height": 10.8, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.01}]}, **fields)


def surface(model, e):
    _, _, points, triangles, flags = core.ChangeSet(model).terrain_of(e)
    return points, triangles, flags


def area(points, t):
    a, b, c = (points[i] for i in t)
    return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2


def ground(model, e):
    """The height of a terrain at a place, in file units."""
    points, triangles, _ = surface(model, e)
    return core._GroundIndex(points, triangles, 1.0).at


def sections(at, line, side, start, end, step=0.5):
    """(cut, fill) by the mean areas of sections along a line, as the app reckons them (Dataspatium's data/road-masses)."""
    under = lambda x: -0.6 - 0.1 * abs(x) / 4.2
    n, d = int(round((end - start) / step)), 0.05
    out = []
    for i in range(n + 1):
        m = line.frame(start + (end - start) * i / n, "plan")
        z = lambda x: at(m[3][0] + m[1][0] * x, m[3][1] + m[1][1] * x) - m[3][2]
        cut = fill = 0.0
        for k in range(int(8.4 / d)):
            x = -4.2 + d * (k + 0.5)
            over = z(x) - under(x)
            cut, fill = cut + max(over, 0) * d, fill + max(-over, 0) * d
        for way in (-1, 1):
            up, t = z(way * 4.2) > -0.7, d / 2
            while True:
                level = -0.7 + (t if up else -t) / side
                over = z(way * (4.2 + t)) - level
                if (over <= 0) if up else (over >= 0):
                    break
                cut, fill, t = cut + max(over, 0) * d, fill + max(-over, 0) * d, t + d
        out.append((cut, fill))
    return tuple(sum((a[k] + b[k]) / 2 for a, b in zip(out, out[1:])) * (end - start) / n for k in (0, 1))


class GradeTest(unittest.TestCase):
    def test_only_the_strip_along_the_line_is_looked_at_closer(self):
        """Of a large terrain a strip as wide as the slopes may reach is chosen, with every triangle that touches it, large ones too (1.67.0)."""
        cs = core.ChangeSet(house("IFC4X3_ADD2"))
        rows = [[(x, y, 0.0) for y in (-4.0, 4.0)] for x in range(0, 201, 2)]
        for step, most in ((3.0, 0.45), (40.0, 1.0)):
            n = int(900 / step) + 1
            points = [(-350.0 + step * i, -450.0 + step * j, 0.0) for j in range(n) for i in range(n)]
            triangles = [t for j in range(n - 1) for i in range(n - 1) for k in [j * n + i] for t in ((k, k + 1, k + n + 1), (k, k + n + 1, k + n))]
            kept = set(cs.grade_beside(points, triangles, rows))
            self.assertLessEqual(len(kept), most * len(triangles))
            far = cs.GRADE_FAR
            for k, t in enumerate(triangles):
                xs, ys = [points[i][0] for i in t], [points[i][1] for i in t]
                if max(xs) >= -far and min(xs) <= 200 + far and max(ys) >= -4 - far and min(ys) <= 4 + far:
                    self.assertIn(k, kept)

    def closed(self, model, e, was):
        """Every edge has two triangles, or is of the border the terrain had; every triangle faces up; the whole covers what it did."""
        points, triangles, _ = surface(model, e)
        self.assertGreater(min(area(points, t) for t in triangles), 0)
        edges = [(t[m], t[(m + 1) % 3]) for t in triangles for m in range(3)]
        self.assertEqual(len(edges), len(set(edges)))
        # the border as the terrain had it, so no crack inside
        mine = set(edges)
        long = sum(math.dist(points[a][:2], points[b][:2]) for a, b in edges if (b, a) not in mine)
        old = {(t[m], t[(m + 1) % 3]) for t in was[1] for m in range(3)}
        self.assertAlmostEqual(long, sum(math.dist(was[0][a][:2], was[0][b][:2]) for a, b in old if (b, a) not in old), 3)
        self.assertAlmostEqual(sum(area(points, t) for t in triangles) / sum(area(was[0], t) for t in was[1]), 1, 6)

    def test_road_along_an_alignment(self):
        model = house("IFC4X3_ADD2")
        cs = run(model, hills(), road())
        e = cs.refs["new-1"]
        guid, was, before = e.GlobalId, surface(model, e), ground(model, e)
        line = core.ChangeSet(model).alignment_line(cs.refs["new-2"])
        cs = run(model, {"tool": "grade_terrain", "id": guid, "alignment": "Road", "section": SECTION, "slope": 1 / 1.5, "earthworks": True})
        self.assertEqual(model.by_guid(guid), e)
        self.closed(model, e, was)
        now = ground(model, e)
        for d in (0, 7.3, 21, 33.9, 48, 70):  # the ground under the layers, and up or down the slopes beside them
            m = line.frame(d, "plan")
            place = lambda x: (m[3][0] + m[1][0] * x, m[3][1] + m[1][1] * x)
            for x in (-4.1, -2, 0, 3, 4.1):
                self.assertAlmostEqual(now(*place(x)), m[3][2] - 0.6 - 0.1 * abs(x) / 4.2, 1, (d, x))
            for x in (-4.7, 4.7):
                edge = m[3][2] - 0.7
                old = before(*place(x))
                want = min(old, edge + 0.5 / 1.5) if old > edge else max(old, edge - 0.5 / 1.5)
                self.assertAlmostEqual(now(*place(x)), want, 1, (d, x))
        for x, y in ((-5, -55), (100, 50), (0, 30), (60, -50)):
            self.assertAlmostEqual(now(x, y), before(x, y), 6)
        # the volumes of the road's own stretch agree with the sections' within 2 per cent
        cut, fill = sections(before, line, 1.5, 0, line.length)
        note = next(n for n in cs.notes if "own stretch" in n).split()
        self.assertGreater(min(cut, fill), 20)
        self.assertLess(abs(float(note[note.index("takes") + 1]) / cut - 1), 0.02, (cut, cs.notes))
        self.assertLess(abs(float(note[note.index("fills") + 1]) / fill - 1), 0.02, (fill, cs.notes))
        # the whole is what lies between the two surfaces
        solid = lambda s: sum(area(s[0], t) * sum(s[0][i][2] for i in t) / 3 for t in s[1])
        words = next(n for n in cs.notes if "of ground away" in n).split()
        moved = float(words[words.index("fills") + 1]) - float(words[words.index("takes") + 1])
        self.assertLess(abs(solid(surface(model, e)) - solid(was) - moved), 0.5)
        self.assertEqual((len(model.by_type("IfcEarthworksCut")), len(model.by_type("IfcEarthworksFill"))), (1, 1))
        self.assertEqual(rule_errors(model), [])
        # and once more on the ground it left: nothing is moved
        cs = run(model, {"tool": "grade_terrain", "id": guid, "alignment": "Road", "from": 10, "to": 60, "section": SECTION, "slope": 1 / 1.5})
        self.closed(model, e, was)
        words = next(n for n in cs.notes if "own stretch" in n).split()
        self.assertLess(float(words[words.index("takes") + 1]) + float(words[words.index("fills") + 1]), 3)

    def test_path_in_both_schemas(self):
        """A drive with a corner, flat ground of two triangles only, and a file in millimetres."""
        import ifcopenshell.api.unit
        plane = {"tool": "create_terrain", "points": [[0, 0, 0], [60, 0, 0], [60, 60, 0], [0, 60, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        for schema in SCHEMAS[1:]:
            for milli in (False, True):
                with self.subTest(schema=schema, milli=milli):
                    model = house(schema)
                    if milli:
                        ifcopenshell.api.unit.assign_unit(model, units=[ifcopenshell.api.unit.add_si_unit(model, unit_type="LENGTHUNIT", prefix="MILLI")])
                    e = run(model, plane).refs["new-1"]
                    was = surface(model, e)
                    cs = run(model, {"tool": "grade_terrain", "id": e.GlobalId, "path": [[45, 10, -1], [45, 20, -1], [50, 25, -1]], "section": [[2, 0], [-2, 0]], "slope": 0.5})
                    if not milli:
                        self.closed(model, e, was)
                    k = 1000 if milli else 1
                    at = ground(model, e)
                    self.assertAlmostEqual(at(45 * k, 15 * k) / k, -1, 6)
                    self.assertAlmostEqual(at(48 * k, 15 * k) / k, -0.5, 6)
                    self.assertAlmostEqual(at(45 * k, 9 * k) / k, -0.5, 6)
                    self.assertAlmostEqual(at(20 * k, 20 * k) / k, 0, 6)
                    # 4 by 1 metres and two slopes of 2 by 1 / 2: 6 m³ a metre, over 10 + sqrt(50) metres
                    words = next(n for n in cs.notes if "own stretch" in n).split()
                    self.assertAlmostEqual(float(words[words.index("takes") + 1]) / (6 * (10 + math.sqrt(50))), 1, 2)
                    self.assertEqual(rule_errors(model), [])

    def test_an_alignment_with_a_corner_forms_the_ground_as_a_path_does(self):
        path = [[45, 10, -1], [45, 20, -1], [50, 25, -1]]
        plane = {"tool": "create_terrain", "points": [[0, 0, 0], [60, 0, 0], [60, 60, 0], [0, 60, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        line = road(start=[45, 10], direction=90, horizontal=[{"type": "line", "length": 10}, {"type": "line", "length": math.sqrt(50), "turn": -45}], start_height=-1,
                    vertical=[{"type": "gradient", "length": None, "start_gradient": 0}])
        got = []
        for along in ({"path": path}, {"alignment": "Road"}):
            model = house("IFC4X3_ADD2")
            e = run(model, plane, line).refs["new-1"]
            was = surface(model, e)
            run(model, dict({"tool": "grade_terrain", "id": e.GlobalId, "section": [[2, 0], [-2, 0]], "slope": 0.5}, **along))
            self.closed(model, e, was)
            got.append(ground(model, e))
        for x, y in ((45, 15), (48, 15), (43.2, 20.5), (46.5, 19.5), (47, 22), (45.5, 23.5), (44, 23), (50, 20), (20, 20)):
            self.assertAlmostEqual(got[0](x, y), got[1](x, y), 5, (x, y))
        model = house("IFC4X3_ADD2")
        e = run(model, plane, dict(line, horizontal=[{"type": "line", "length": 10}, {"type": "line", "length": 10, "turn": 150}])).refs["new-1"]
        refused(self, model, "turns back on itself", {"tool": "grade_terrain", "id": e.GlobalId, "section": [[2, 0], [-2, 0]], "slope": 0.5, "alignment": "Road"})

    def test_the_road_on_the_ground_itself(self):
        """Where the edge lies on the ground already, there is no slope and nothing breaks."""
        model = house("IFC4")
        e = run(model, {"tool": "create_terrain", "grid": {"origin": [0, 0], "step": 5, "rows": [[0] * 9] * 9}}).refs["new-1"]
        was = surface(model, e)
        run(model, {"tool": "grade_terrain", "id": e.GlobalId, "path": [[10, 10, 0], [30, 10, 0]], "section": [[-2, 0], [2, 0]], "slope": 0.5})
        self.closed(model, e, was)
        self.assertAlmostEqual(ground(model, e)(20, 10), 0, 9)

    def test_refusals(self):
        old, new = house("IFC4"), house("IFC4X3_ADD2")
        line = {"path": [[0, 0, 10], [40, 0, 10]]}
        step = lambda **f: dict({"tool": "grade_terrain", "id": "new-1", "section": SECTION, "slope": 0.5}, **f)
        for model, words, more in ((old, "give one of alignment and path", {}), (old, "needs IFC 4.3", {"alignment": "Road"}), (old, "earthworks needs IFC 4.3", dict(line, earthworks=True)),
                                   (old, "does not reach under the road 0 m along", {"path": [[-30, 0, 10], [40, 0, 10]]}), (old, "within 50 m", {"path": [[20, 0, 70], [40, 0, 70]], "slope": 0.1}),
                                   (old, "ends before the slope", {"path": [[0, -50, 14], [40, -50, 14]], "slope": 0.1}), (old, "apart across the line", dict(line, section=[[0, 0], [0, 1]])),
                                   (old, "not a stretch of the line", dict(line, to=80)), (old, "slopes run into each other", {"path": [[20, 0, 18], [22, 0, 18], [23, 2, 18], [22, 4, 18], [20, 4, 18]], "slope": 0.5}),
                                   (new, "no heights", {"alignment": "Flat"})):
            with self.subTest(words):
                refused(self, model, words, hills(), *([road(name="Flat", start_height=None, vertical=None)] if words == "no heights" else []), step(**more))
        guid = run(new, hills()).refs["new-1"].GlobalId
        run(new, {"tool": "cut_terrain", "id": guid, "outline": [[18, -4], [24, -4], [24, 4], [18, 4]], "level": None})
        refused(self, new, "taken away", step(id=guid, **line))

    def test_a_road_that_widens_and_leans(self):
        """sections (1.119.0): the ground lies as the sections say at their distances, and evenly between them."""
        path = [[45, 10, -1], [45, 50, -1]]
        plane = {"tool": "create_terrain", "points": [[0, 0, 0], [90, 0, 0], [90, 90, 0], [0, 90, 0]], "triangles": [[0, 1, 2], [0, 2, 3]]}
        rows = [{"distance": 5, "outline": [[2, 0], [0, 0], [-2, 0]]}, {"distance": 14.3, "outline": [[-2, 0], [0, 0], [2, 0]]}, {"distance": 30.3, "outline": [[-4, -0.4], [0, 0], [2, 0.2]]}]
        step = {"tool": "grade_terrain", "slope": 0.5, "sections": rows}
        line = road(start=[45, 10], direction=90, horizontal=[{"type": "line", "length": 40}], start_height=-1, vertical=[{"type": "gradient", "length": None, "start_gradient": 0}])
        for schema, along in (("IFC4", {"path": path}), ("IFC4X3_ADD2", {"alignment": "Road"})):
            model = house(schema)
            cs = run(model, plane, *([line] if "alignment" in along else []))
            e = cs.refs["new-1"]
            was = surface(model, e)
            cs = run(model, dict(step, id=e.GlobalId, **along))
            self.closed(model, e, was)
            at = ground(model, e)
            # x is the way to the right of a line that goes along y
            for x, y, z in ((45, 20, -1), (46.9, 24.3, -1), (48.9, 40.3, -1.39), (43.1, 40.3, -0.81), (47.9, 32.3, -1 - 0.2 * 2.9 / 3), (45, 60, 0), (46.9, 14.5, -0.75)):
                self.assertAlmostEqual(at(x, y), z, 5, (schema, x, y))
            # a prism of 4 by 1 with slopes of 2, and then the mean of three sections by Simpson
            size = lambda t: sum(((1 + a) + (1 + b)) / 2 * w for a, b, w in ((0.4 * t, 0, 2 + 2 * t), (0, -0.2 * t, 2))) + (1 + 0.4 * t) ** 2 + (1 - 0.2 * t) ** 2
            words = next(n for n in cs.notes if "own stretch" in n).split()
            self.assertAlmostEqual(float(words[words.index("takes") + 1]) / (9.3 * size(0) + 16 / 6 * (size(0) + 4 * size(0.5) + size(1))), 1, 2)
            self.assertEqual(rule_errors(model), [])
            for words, more in (("give one of section, the same", {"section": SECTION}), ("give one of section, the same", {"sections": None}), ("leave from and to null", {"from": 5}),
                                ("section 2 has 2 points and the first one 3", {"sections": [rows[0], {"distance": 9, "outline": [[0, 0], [1, 0]]}]}), ("the outline of section 1 lie at least 0.01 m apart", {"sections": [dict(rows[0], outline=[[0, 0], [0, 1]]), rows[1]]}),
                                ("not a stretch of the line", {"sections": [rows[0], dict(rows[1], distance=80)]}), ("at least 0.01 m further", {"sections": rows[::-1]})):
                refused(self, model, words, dict(step, id=e.GlobalId, **dict(along, **more)))

    def test_from_and_to(self):
        """Only the stretch given is formed."""
        model = house("IFC4")
        e = run(model, hills()).refs["new-1"]
        before = ground(model, e)
        run(model, {"tool": "grade_terrain", "id": e.GlobalId, "path": [[0, 0, 11], [80, 0, 11]], "from": 30, "to": 45, "section": SECTION, "slope": 1})
        now = ground(model, e)
        self.assertAlmostEqual(now(37, 0), 10.4, 6)
        self.assertAlmostEqual(now(15, 0), before(15, 0), 9)
        self.assertAlmostEqual(now(65, 0), before(65, 0), 9)


if __name__ == "__main__":
    unittest.main()
