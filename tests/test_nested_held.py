# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is nested in a ceiling, a cladding or a roof stays where it stands in the plan and follows the face it sits on (P-1492, 1.82.0)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None or importlib.util.find_spec("shapely") is None:
    raise unittest.SkipTest("needs IfcOpenShell and Shapely")
import ifcopenshell.util.placement  # noqa: E402
import numpy as np  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_parts import near, spans, wall  # noqa: E402
from test_shapes import house, measure, run  # noqa: E402

SCHEMAS = ("IFC4", "IFC4X3")
TAN = math.tan(math.radians(30))


def lamp(model, host, x, y, under, name="Lamp"):
    """A lamp of 0.1 x 0.1 x 0.05 m nested in the host with its top at the height `under`."""
    e = run(model, {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcLightFixture", "name": name, "at": [x, y], "z": round(under - 0.05, 9),
                    "shape": {"profile": "rectangle", "x": 0.1, "y": 0.1, "depth": 0.05}}).refs["new-1"]
    run(model, {"tool": "nest_elements", "ids": [e.id()], "host": host.id()})
    return e


def placement(e):
    """The element's axes and origin in the world."""
    return [[float(v) for v in col[:3]] for col in (getattr(ifcopenshell.util.placement, "get_local_placement", None) or ifcopenshell.util.placement.get_placement)(e.ObjectPlacement).T]


def axis3(model, m):
    point, turn = (lambda v: model.createIfcCartesianPoint([float(c) for c in v])), (lambda v: model.createIfcDirection([float(c) for c in v]))
    return model.createIfcAxis2Placement3D(point(m[:3, 3]), turn(m[:3, 2]), turn(m[:3, 0]))


def host_of(e):
    return e.Nests[0].RelatingObject


class NestedTest(unittest.TestCase):
    def stands(self, e, x, y, top):
        near(self, spans(e), ((x - 0.05, x + 0.05), (y - 0.05, y + 0.05), (top - 0.05, top)))

    def room(self, schema):
        model = house(schema)
        ring = [[0, 0], [5, 0], [5, 4], [0, 4]]
        cs = run(model, *[wall(a, b, thickness=0.2, height=3) for a, b in zip(ring, ring[1:] + ring[:1])], {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 3})
        room = model.by_type("IfcSpace")[0]
        ceiling = run(model, {"tool": "create_coverings", "ids": [room.GlobalId], "predefined_type": "CEILING", "thickness": 0.013, "height": 2.4}).refs["new-1"]
        return model, cs.refs["new-2"], room, ceiling

    def test_ceiling(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, side, room, ceiling = self.room(schema)
                e = lamp(model, ceiling, 4, 1, 2.4)
                top = lamp(model, ceiling, 1, 1, 2.413 + 0.05, "Box on top")
                run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId], "height": 2.6})
                self.stands(e, 4, 1, 2.6)
                self.stands(top, 1, 1, 2.663)
                self.assertEqual([x.ContainedInStructure[0].RelatingStructure.Name for x in (e, top)], ["Plan 1"] * 2)
                # Another placement than the ceiling's own, as another program may write it, and a placement two share.
                e.ObjectPlacement.PlacementRelTo = model.by_type("IfcBuildingStorey")[0].ObjectPlacement
                e.ObjectPlacement.RelativePlacement.Location.Coordinates = (4.0, 1.0, 2.55)
                self.stands(e, 4, 1, 2.6)
                run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId], "height": 2.5})
                self.stands(e, 4, 1, 2.5)
                self.assertEqual(e.ObjectPlacement.PlacementRelTo, ceiling.ObjectPlacement)
                other = model.create_entity("IfcBuildingElementProxy", GlobalId="0000000000000000000001", Name="Shares", ObjectPlacement=ceiling.ObjectPlacement)
                run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId], "height": 2.3})
                self.assertNotEqual(other.ObjectPlacement, ceiling.ObjectPlacement)
                self.stands(e, 4, 1, 2.3)
                self.stands(top, 1, 1, 2.363)
                model.remove(other)
                cs = run(model, {"tool": "update_coverings", "ids": [ceiling.GlobalId]})
                self.assertEqual(cs.changed, {})
                # The room gets smaller: the ceiling is fitted, and the lamp outside it is told of.
                cs = run(model, {"tool": "edit_element", "id": side.GlobalId, "start": [3, 0], "end": [3, 4]},
                         {"tool": "update_coverings", "ids": [ceiling.GlobalId]})
                self.stands(top, 1, 1, 2.363)
                self.stands(e, 4, 1, 2.3)
                self.assertTrue(any("'Lamp' keeps its place in the plan" in n for n in cs.notes), cs.notes)
                self.assertEqual(rule_errors(model), [])

    def test_slab_covering(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_slab", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2, "top": 3},
                         {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "MEMBRANE", "thickness": 0.01, "side": "bottom"})
                slab, film = cs.refs["new-1"], cs.refs["new-2"]
                e = lamp(model, film, 2, 1, spans(film)[2][0])
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.3}, {"tool": "update_coverings", "ids": [film.GlobalId]})
                self.stands(e, 2, 1, spans(film)[2][0])
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "slope": {"direction": 0, "angle": 10}}, {"tool": "update_coverings", "ids": [film.GlobalId]})
                low, high = spans(film)[2]
                x0, x1 = spans(film)[0]
                t = 0.01 / math.cos(math.radians(10))
                at = spans(e)
                near(self, at[:2], ((1.95, 2.05), (0.95, 1.05)))
                self.assertTrue(low < at[2][1] < high - t)
                self.assertAlmostEqual(at[2][1], low + (2 - x0) * math.tan(math.radians(10)), 2)

    def test_ordinary_slab(self):
        """What is let into a slab, hangs under it or stands on it follows its faces, however the slab changes (P-1568, 1.93.0)."""
        ring = [[0, 0], [6, 0], [6, 4], [0, 4]]
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                slab = run(model, {"tool": "create_slab", "outline": ring, "thickness": 0.2, "top": 3}).refs["new-1"]
                hung, sunk, box = lamp(model, slab, 2, 1, 2.8), lamp(model, slab, 3, 2, 2.85, "Downlight"), lamp(model, slab, 5, 3, 3, "Floor box")
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.3})
                self.stands(hung, 2, 1, 2.7)
                self.stands(sunk, 3, 2, 2.75)
                self.stands(box, 5, 3, 3)
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "top": 3.5})
                self.stands(hung, 2, 1, 3.2)
                self.stands(box, 5, 3, 3.5)
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "slope": {"direction": 0, "angle": 10}})
                tilt = math.tan(math.radians(10))
                low, x0 = spans(slab)[2][0], spans(slab)[0][0]
                near(self, spans(hung)[:2], ((1.95, 2.05), (0.95, 1.05)))  # plumb under the slope
                self.assertAlmostEqual(spans(hung)[2][1], low + (2 - x0) * tilt, 2)
                M = placement(sunk)
                self.assertAlmostEqual(M[2][2], math.cos(math.radians(10)), 6)
                self.assertAlmostEqual(M[0][2], math.sin(math.radians(10)), 6)
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "slope": {"direction": 0, "angle": 20}})
                self.assertAlmostEqual(placement(sunk)[2][2], math.cos(math.radians(20)), 6)
                run(model, {"tool": "edit_element", "id": slab.GlobalId, "thickness": 0.2})
                self.assertAlmostEqual(placement(sunk)[2][2], math.cos(math.radians(20)), 6)
                self.assertEqual({host_of(x) for x in (hung, sunk, box)}, {slab})
                self.assertEqual(rule_errors(model), [])

    def test_slab_with_falls_and_split(self):
        ring = [[0, 0], [6, 0], [6, 4], [0, 4]]
        for schema in SCHEMAS:
            for underside in ("level", "parallel"):
                with self.subTest("%s %s" % (schema, underside)):
                    model = house(schema)
                    slab = run(model, {"tool": "create_slab", "outline": ring, "thickness": 0.2, "top": 3}).refs["new-1"]
                    under, stood = lamp(model, slab, 1.5, 2, 2.8), lamp(model, slab, 1.5, 2, 3.05, "On it")
                    run(model, {"tool": "edit_element", "id": slab.GlobalId, "falls": {"drains": [[3, 2]], "fall": None, "depth": 0.06, "underside": underside}})
                    self.stands(under, 1.5, 2, 2.8 if underside == "level" else 2.77)
                    self.stands(stood, 1.5, 2, 3.02)
                    run(model, {"tool": "edit_element", "id": slab.GlobalId, "top": 4})
                    self.stands(under, 1.5, 2, 3.8 if underside == "level" else 3.77)
                    run(model, {"tool": "edit_element", "id": slab.GlobalId, "level": True})
                    self.stands(under, 1.5, 2, 3.8)
                    self.stands(stood, 1.5, 2, 4.05)
                    self.assertEqual(rule_errors(model), [])
            model = house(schema)
            slab = run(model, {"tool": "create_slab", "outline": ring, "thickness": 0.2, "top": 3}).refs["new-1"]
            a, b = lamp(model, slab, 1, 1, 2.8), lamp(model, slab, 5, 1, 2.8, "Other")
            new = run(model, {"tool": "split_slab", "id": slab.GlobalId, "line": [[4, -1], [4, 5]]}).refs["new-1"]
            self.assertEqual((host_of(a), host_of(b), len(model.by_type("IfcLightFixture"))), (slab, new, 2))
            self.stands(a, 1, 1, 2.8)
            self.stands(b, 5, 1, 2.8)
            run(model, {"tool": "edit_element", "id": new.GlobalId, "thickness": 0.25})
            self.stands(b, 5, 1, 2.75)
            self.assertEqual(rule_errors(model), [])

    def test_along_a_roof(self):
        """What lies along a roof's slope turns with it when the pitch changes, and back again (P-1568, 1.93.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, roof, _ = self.roof(schema, [[0, 0], [8, 0], [8, 6], [0, 6]])
                slab = self.slab_over(roof, 2, 1)
                e = lamp(model, slab, 2, 1, 3 + TAN)
                c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
                rel = lambda m: (getattr(ifcopenshell.util.placement, "get_local_placement", None) or ifcopenshell.util.placement.get_placement)(m.ObjectPlacement)  # noqa: E731
                world = np.eye(4)
                world[:3, 0], world[:3, 1], world[:3, 2], world[:3, 3] = (1, 0, 0), (0, c, s), (0, -s, c), (2, 1, 3 + TAN)
                e.ObjectPlacement.RelativePlacement = axis3(model, np.linalg.inv(rel(slab)) @ world)
                self.assertEqual(e.ObjectPlacement.PlacementRelTo, slab.ObjectPlacement)
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "pitch": 45})
                M = placement(e)
                near(self, (M[0], M[2]), ((1, 0, 0), (0, -math.sin(math.radians(45)), math.cos(math.radians(45)))))
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "pitch": 30})
                M = placement(e)
                near(self, (M[2], M[3]), ((0, -s, c), (2, 1, 3 + TAN)))
                self.assertEqual(rule_errors(model), [])

    def test_cladding(self):
        for schema in SCHEMAS:
            for side, y in (("left", 1), ("right", -1)):
                with self.subTest("%s %s" % (schema, side)):
                    model = house(schema)
                    cs = run(model, wall([0, 0], [6, 0], thickness=0.3, height=3), {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02, "side": side})
                    w, c = cs.refs["new-1"], cs.refs["new-2"]
                    face = lambda: spans(c)[1][1 if y > 0 else 0]
                    e = lamp(model, c, 2, face() + y * 0.05, 2)
                    run(model, {"tool": "edit_element", "id": w.GlobalId, "thickness": 0.5}, {"tool": "update_coverings", "ids": [c.GlobalId]})
                    self.stands(e, 2, face() + y * 0.05, 2)

    def roof(self, schema, outline, shape="gable"):
        model = house(schema)
        cs = run(model, {"tool": "create_roof", "storey": "Plan 1", "shape": shape, "outline": outline, "pitch": 30, "overhang": 0.4, "thickness": 0.2, "base": 3})
        return model, model.by_type("IfcRoof")[0], cs

    def slab_over(self, roof, x, y):
        from shapely.geometry import MultiPoint, Point
        return next(s for r in roof.IsDecomposedBy for s in r.RelatedObjects if MultiPoint([q[:2] for q in measure(s)[1]]).convex_hull.contains(Point(x, y)))

    def test_rectangular_roof(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, roof, _ = self.roof(schema, [[0, 0], [8, 0], [8, 6], [0, 6]])
                slab = self.slab_over(roof, 2, 1)
                e, inner = lamp(model, slab, 2, 1, 3 + TAN), lamp(model, roof, 6, 5, 3 + TAN, "In the roof")
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "pitch": 45, "overhang": 0.6, "base": 3.5})
                for x, at in ((e, (2, 1)), (inner, (6, 5))):
                    self.stands(x, *at, 4.5)
                self.assertEqual((host_of(e), host_of(inner)), (slab, roof))
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "base": 3})
                self.stands(e, 2, 1, 4)
                self.assertEqual(rule_errors(model), [])

    def test_reshaped_roof(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, roof, _ = self.roof(schema, [[0, 0], [8, 0], [8, 6], [0, 6]], "hip")
                e, end = (lamp(model, self.slab_over(roof, *at), *at, 3 + TAN, name) for at, name in (((4, 1), "Lamp"), ((1, 3), "At the end")))
                was = self.slab_over(roof, 1, 3)
                wool = run(model, {"tool": "create_coverings", "ids": [was.GlobalId], "predefined_type": "INSULATION", "thickness": 0.1, "side": "bottom"}).refs["new-1"]
                deep = lamp(model, wool, 1, 2.5, 3 + TAN - 0.1 / math.cos(math.radians(30)), "Under the wool")
                gone = was.GlobalId
                # The outline grows past the old corner, so that the roof's placement moves; the ends become gables, and their slabs go.
                cs = run(model, {"tool": "edit_element", "id": roof.GlobalId, "outline": [[-1, -0.5], [9, -0.5], [9, 6.5], [-1, 6.5]], "pitches": [30, None, 30, None]})
                self.assertNotIn(gone, [s.GlobalId for s in model.by_type("IfcSlab")])
                self.stands(e, 4, 1, 3 + 1.5 * TAN)
                self.stands(end, 1, 3, 3 + 3.5 * TAN)
                self.stands(deep, 1, 2.5, 3 + 3 * TAN)
                self.assertEqual({host_of(x).is_a() for x in (end, deep)}, {"IfcSlab"})
                self.assertEqual([x.ContainedInStructure[0].RelatingStructure.Name for x in (e, end, deep)], ["Plan 1"] * 3)
                self.assertEqual(len([n for n in cs.notes if "moved over to" in n]), 2)
                self.assertEqual(len([n for n in cs.notes if "for which the new roof has no face" in n]), 1)
                self.assertEqual(rule_errors(model), [])

    def test_out_of_reach(self):
        model, roof, _ = self.roof("IFC4", [[0, 0], [8, 0], [8, 6], [0, 6]], "hip")
        e = lamp(model, self.slab_over(roof, 7.5, 3), 7.5, 3, 3 + 0.5 * TAN)
        cs = run(model, {"tool": "edit_element", "id": roof.GlobalId, "outline": [[0, 0], [6, 0], [6, 6], [0, 6]]})
        near(self, spans(e)[:2], ((7.45, 7.55), (2.95, 3.05)))
        self.assertTrue(any("does not reach any more" in n for n in cs.notes), cs.notes)


if __name__ == "__main__":
    unittest.main()
