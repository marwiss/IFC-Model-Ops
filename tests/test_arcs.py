# SPDX-License-Identifier: AGPL-3.0-or-later
"""True arcs in the outlines of slabs, flat roofs and openings in slabs (P-1521, 1.83.0)."""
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
import ifcopenshell.util.element  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

H = math.sqrt(0.5)
BAY = [[0, 0], [4, 0, 6, 2], [4, 4], [0, 4]]  # a square of 4 m with a half circle of 2 m on its east side
BAY_AREA = 16 + 2 * math.pi


def circle(x, y, r):
    """A circle as three arcs."""
    at = lambda d: [x + r * math.cos(math.radians(d)), y + r * math.sin(math.radians(d))]  # noqa: E731
    return [at(d) + at(d + 60) for d in (0, 120, 240)]


def slab(outline=BAY, **more):
    return dict({"tool": "create_slab", "storey": "Plan 1", "outline": outline, "thickness": 0.2, "name": "S"}, **more)


def curve(e):
    return e.Representation.Representations[0].Items[0].SweptArea.OuterCurve


class ArcTest(unittest.TestCase):
    def read(self, model, e, key="outline"):
        return core._ChangeSet(model).parameters(e)[key]

    def near(self, a, b, places=5):
        self.assertEqual([len(p) for p in a], [len(p) for p in b])
        for p, q in zip(a, b):
            for v, w in zip(p, q):
                self.assertAlmostEqual(v, w, places)

    def test_an_elements_own_profile(self):
        """create_element's and edit_element's polygon with arcs (P-1466, 1.96.0)."""
        make = lambda outline, **more: {"tool": "create_element", "storey": "Plan 1", "ifc_class": more.pop("cls", "IfcPlate"), "name": "P", "shape": dict({"profile": "polygon", "outline": outline, "depth": 0.1}, **more)}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, make(BAY)).refs["new-1"]
                self.assertTrue(curve(e).is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                self.near(self.read(model, e), BAY)
                self.assertAlmostEqual(quantity(e, "GrossVolume"), BAY_AREA * 0.1, 2)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": circle(2, 2, 1), "base": 0.5})
                self.near(self.read(model, e), circle(2, 2, 1))
                self.assertAlmostEqual(quantity(e, "GrossVolume"), math.pi * 0.1, 2)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "shape": {"depth": 0.2}})
                self.near(self.read(model, e), circle(2, 2, 1))
                # a skirting with a rounded top round a corner, its outline given clockwise
                s = run(model, make([[0, 0], [0, 0.08, 0.02 * (1 - H), 0.08 + 0.02 * H], [0.02, 0.1], [0.02, 0]], cls="IfcCovering", path=[[0, 0, 0], [3, 0, 0], [3, 2, 0]], depth=None)).refs["new-1"]
                self.assertEqual(len(s.Representation.Representations[0].Items), 2)
                self.assertAlmostEqual(measure(s)[0], (0.02 * 0.08 + math.pi * 0.02 ** 2 / 4) * 5, 3)
                refused(self, model, "crosses itself", make([[0, 0], [4, 0, -0.5, 2], [4, 4], [0, 4]]))
                self.assertEqual(rule_errors(model), [])

    def test_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, slab()).refs["new-1"]
                self.assertTrue(curve(e).is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                self.near(self.read(model, e), BAY)
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "GrossArea"), BAY_AREA, 6)
                    self.assertAlmostEqual(quantity(e, "GrossVolume"), BAY_AREA * 0.2, 6)
                    self.assertAlmostEqual(quantity(e, "Perimeter"), 12 + 2 * math.pi, 6)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "thickness": 0.3})
                self.near(self.read(model, e), BAY)
                other = [[0, 0], [4, 0, 5, 2], [4, 4], [0, 4]]
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": other})
                self.near(self.read(model, e), other)
                run(model, {"tool": "edit_element", "id": e.GlobalId, "outline": [p[:2] for p in BAY]})
                self.assertTrue(curve(e).is_a("IfcPolyline"))
                self.assertEqual(rule_errors(model), [])

    def test_openings(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                got = run(model, slab(), {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(2, 2, 1)},
                          {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(4, 2, 0.5), "depth": 0.05, "side": "top"})
                e, hole = got.refs["new-1"], got.refs["new-2"]
                self.near(self.read(model, hole), circle(2, 2, 1))
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "NetArea"), BAY_AREA - math.pi, 4)
                    self.assertAlmostEqual(quantity(e, "NetVolume"), (BAY_AREA - math.pi) * 0.2 - math.pi * 0.25 * 0.05, 4)
                run(model, {"tool": "edit_element", "id": hole.GlobalId, "outline": circle(1.5, 2, 0.5)})
                run(model, {"tool": "edit_element", "id": e.GlobalId, "thickness": 0.3})
                self.near(self.read(model, hole), circle(1.5, 2, 0.5))
                self.assertEqual(rule_errors(model), [])

    def test_mirrored_and_moved(self):
        model = house("IFC4")
        got = run(model, slab(), {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(2, 2, 1)})
        e, hole = got.refs["new-1"], got.refs["new-2"]
        run(model, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 0], "end": [0, 1]})
        self.assertIn([-6, 2], [p[2:] for p in self.read(model, e)])
        self.assertAlmostEqual(quantity(e, "GrossArea"), BAY_AREA, 6)
        self.assertAlmostEqual(quantity(e, "NetArea"), BAY_AREA - math.pi, 4)
        self.assertEqual({len(p) for p in self.read(model, hole)}, {4})

    def test_rooms_and_zones(self):
        """create_spaces' and create_spatial's outlines with arcs (P-1869, 1.100.0): the profile, the quantities, what bounds the room."""
        clockwise = [[0, 0], [0, 4], [4, 4, 6, 2], [4, 0]]
        for schema in SCHEMAS:
            for outline in (BAY, clockwise, circle(2, 2, 2)):
                with self.subTest("%s %s" % (schema, len(outline))):
                    model = house(schema)
                    area, around = (4 * math.pi, 4 * math.pi) if len(outline) == 3 else (BAY_AREA, 12 + 2 * math.pi)
                    moved = [[v + (20 if i % 2 == 0 else 0) for i, v in enumerate(p)] for p in outline]
                    cs = run(model, {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": None, "index": None, "outline": moved, "name": "Bay", "long_name": None}], "height": 2.5},
                             {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Drawn", "outline": [[v + (30 if i % 2 == 0 else 0) for i, v in enumerate(p)] for p in outline], "height": 2})
                    for ref, height in (("new-1", 2.5), ("new-2", 2)):
                        e = cs.refs[ref]
                        self.assertTrue(curve(e).is_a("IfcCompositeCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"))
                        self.assertAlmostEqual(quantity(e, "GrossFloorArea"), area, 5)
                        self.assertAlmostEqual(quantity(e, "GrossPerimeter"), around, 5)
                        self.assertAlmostEqual(quantity(e, "NetVolume"), area * height, 5)
                        self.assertLess(abs(measure(e)[0] - area * height), 0.01 * area * height)
                    self.assertTrue(any("%.4g m²" % area in n for n in cs.notes), cs.notes)
                    if importlib.util.find_spec("ifc5d"):  # what measures needs it, as in the other tests; the rest does not
                        run(model, {"tool": "compute_quantities", "ids": None})
                        self.assertLess(abs(quantity(cs.refs["new-1"], "GrossFloorArea") - area), 0.01 * area)
                    refused(self, model, "overlaps the space", {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Over", "outline": moved})
                    self.assertEqual(rule_errors(model), [])
        zone = run(house("IFC4"), {"tool": "create_spatial", "ifc_class": "IfcSpatialZone", "parent": None, "name": "Z", "outline": BAY, "height": 3}).refs["new-1"]
        self.assertAlmostEqual(core.ChangeSet.solid_volume(zone), BAY_AREA * 3, 0)

    def test_a_room_round_a_curved_wall(self):
        """A room drawn along a curved wall is bounded by it, and a wall that moves leaves its arcs."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                t = 0.2
                r = 3 - t / 2  # the room inside a half circle of 3 m, its walls' faces
                x, a = math.sqrt(r * r - 0.01), math.asin(0.1 / r)
                cs = run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [33, 0], "end": [27, 0], "through": [30, 3], "thickness": t, "height": 2.5},
                         {"tool": "create_wall", "storey": "Plan 1", "start": [27, 0], "end": [33, 0], "thickness": t, "height": 2.5},
                         {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": None, "index": None, "name": "Apse", "long_name": None,
                                                                                   "outline": [[30 - x, 0.1], [30 + x, 0.1, 30 + r * H, r * H], [30, r, 30 - r * H, r * H]]}]})
                space = cs.refs["new-3"]
                self.assertAlmostEqual(quantity(space, "GrossFloorArea"), r * r * (math.pi - 2 * a - math.sin(2 * a)) / 2, 5)
                bounds = {b.RelatedBuildingElement for b in space.BoundedBy}
                self.assertEqual(bounds & {cs.refs["new-1"], cs.refs["new-2"]}, {cs.refs["new-1"], cs.refs["new-2"]})
                cs = run(model, {"tool": "edit_element", "id": cs.refs["new-2"].GlobalId, "start": [27, -0.5], "end": [33, -0.5]})
                self.assertTrue(any("its outline has arcs" in n for n in cs.notes), cs.notes)
                self.assertEqual(rule_errors(model), [])

    def test_property_lines(self):
        """A plot's boundary with arcs and the setback line inside it, parallel to them (P-1869, 1.100.0)."""
        # 40 by 30 m, its east side a road's curve that bulges 5 m out, its west one 5 m in, and a round corner of 5 m in the north-west
        plot = [[0, 0], [40, 0, 45, 15], [40, 30], [5, 30, 5 - 5 * H, 25 + 5 * H], [0, 25, 5, 12.5]]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_property_line", "outline": plot}, {"tool": "create_property_line", "kind": "setback", "boundary": "new-1", "distances": [4]},
                         {"tool": "create_property_line", "points": [[0, 0, 5, 1], [10, 0], [20, 0]], "kind": "easement"})
                line, setback, open_line = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                self.near(cs.property_corners(line)[0], plot, 4)
                self.assertTrue(cs.property_corners(line)[1])
                got, closed = cs.property_corners(open_line)
                self.near(got, [[0, 0, 5, 1], [10, 0], [20, 0]], 4)
                self.assertFalse(closed)
                inner = cs.property_corners(setback)[0]
                east, north = core._cs_circle((40, 0), (45, 15), (40, 30)), core._cs_circle((5, 30), (5 - 5 * H, 25 + 5 * H), (0, 25))
                west = core._cs_circle((0, 25), (5, 12.5), (0, 0))
                arcs = [a for _, _, a in core._cs_sides(inner) if a is not None]
                self.assertEqual(len(inner), len(plot), inner)
                self.assertEqual(sorted(round(a[1], 2) for a in arcs), sorted(round(r, 2) for r in (east[1] - 4, north[1] - 4, west[1] + 4)))
                run(model, {"tool": "edit_property_line", "id": line.GlobalId, "outline": [[p[0] + 100, p[1]] + ([p[2] + 100, p[3]] if len(p) == 4 else []) for p in plot]})
                self.near(core._ChangeSet(model).property_corners(setback)[0], [(p[0] + 100, p[1]) + ((p[2] + 100, p[3]) if len(p) == 4 else ()) for p in inner], 3)
                self.assertEqual(rule_errors(model), [])
        model = house("IFC4")
        cs = run(model, {"tool": "create_property_line", "outline": circle(0, 0, 20)}, {"tool": "create_property_line", "kind": "setback", "boundary": "new-1", "distances": [5]})
        self.assertAlmostEqual(core._cs_outline_sizes(cs.property_corners(cs.refs["new-2"])[0])[0], math.pi * 225, 2)
        refused(self, model, "has no next one", {"tool": "create_property_line", "points": [[0, 0], [10, 0, 15, 1]], "kind": "easement"})
        refused(self, model, "crosses itself", {"tool": "create_property_line", "outline": [[0, 0], [4, 0, -0.5, 2], [4, 4], [0, 4]]})

    def test_a_junction_box(self):
        """define_type's kind junction_box, by which IFC2X3 knows a box in a cable (P-1895, 1.100.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                box = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFlowFitting" if schema == "IFC2X3" else "IfcJunctionBox", "type": "new-1", "name": "Box", "at": [1, 1],
                       "shape": {"profile": "rectangle", "x": 0.08, "y": 0.08, "depth": 0.05}}
                cs = run(model, {"tool": "define_type", "kind": "junction_box", "name": "Box", "predefined_type": None if schema == "IFC2X3" else "POWER"}, box)
                self.assertEqual(ifcopenshell.util.element.get_type(cs.refs["new-2"]), cs.refs["new-1"])
                self.assertTrue(cs.refs["new-1"].is_a("IfcJunctionBoxType"))
                self.assertEqual(rule_errors(model), [])

    def test_straight_pieces_are_noted(self):
        model = house("IFC4")
        got = run(model, slab(slope={"direction": 0, "angle": 2}))
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        self.assertTrue(curve(got.refs["new-1"]).is_a("IfcPolyline"))
        got = run(model, slab(slope={"direction": 0, "angle": 2}, name="T", outline=[[20, 0], [24, 0], [24, 4], [20, 4]]),
                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": circle(22, 2, 1)})
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        e = run(model, slab(name="U")).refs["new-1"]
        got = run(model, {"tool": "split_slab", "id": e.GlobalId, "line": [[2, -1], [2, 5]]})
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        e = run(model, slab(name="V")).refs["new-1"]
        run(model, {"tool": "edit_element", "id": e.GlobalId, "falls": {"drains": [[2, 2]], "fall": 1, "depth": None, "underside": "level"}})
        run(model, {"tool": "edit_element", "id": e.GlobalId, "level": True, "outline": BAY})
        self.near(self.read(model, e), BAY)

    def test_roof(self):
        roof = lambda **more: dict({"tool": "create_roof", "storey": "Plan 1", "shape": "flat", "outline": [[2 * p for p in c] for c in BAY], "pitch": 0, "overhang": 0.5, "thickness": 0.2, "ridge": None, "base": 3, "name": "R"}, **more)  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, roof()).refs["new-1"]
                got = core._ChangeSet(model).parameters(e)
                self.near(got["outline"], roof()["outline"])
                self.assertEqual((got["overhang"], got["shape"], got["base"]), (0.5, "flat", 3))
                run(model, {"tool": "edit_element", "id": e.GlobalId, "overhang": 0})
                if schema != "IFC2X3":
                    self.assertAlmostEqual(quantity(e, "GrossArea"), 4 * BAY_AREA, 5)
                self.near(self.read(model, e), roof()["outline"])
                self.assertEqual(rule_errors(model), [])
        got = run(model, roof(shape="shed", pitch=5))
        self.assertTrue(any("straight pieces" in n for n in got.notes), got.notes)
        refused(self, model, "flat or a shed roof", roof(shape="hip", pitch=30))

    def test_refused(self):
        model = house("IFC4")
        for outline, why in (([[0, 0, 1], [4, 0], [4, 4]], "[x, y, tx, ty]"), ([[0, 0, 0, 0], [4, 0], [4, 4]], "three different points"), ([[0, 0, 2, 4.5], [4, 0], [4, 4], [0, 4]], "crosses itself")):
            refused(self, model, why, slab(outline))


if __name__ == "__main__":
    unittest.main()
