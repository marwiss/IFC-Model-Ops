# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of split_slab, of a door type's transom, threshold and casings, and of a roof's thickness and direction as get_parameters gives
them (1.72.0, catalogue 1.63.0)."""

import unittest

from test_core import base_model, core

STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}
BOX = [[0, 0], [10, 0], [10, 6], [0, 6]]


def slab(outline=BOX, **more):
    return dict({"tool": "create_slab", "storey": "Plan 2", "outline": outline, "thickness": 0.2, "name": "Floor"}, **more)


class Steps(unittest.TestCase):
    schema = "IFC4X3"

    def start(self, *steps, schema=None):
        model = base_model(schema or self.schema)
        cs = core.ChangeSet(model)
        cs.apply([STOREY] + list(steps))
        return model, cs

    def sound(self, cs):
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))


class SplitTest(Steps):
    @staticmethod
    def area(ring):
        return abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2.0

    def corners(self, cs, e):
        return sorted({tuple(round(c, 4) for c in p) for p in cs.parameters(e)["outline"]})

    def test_in_two(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3", "IFC4", "IFC2X3"):
            model, cs = self.start({"tool": "define_type", "kind": "slab", "name": "BJ1", "predefined_type": None, "layers": [{"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]},
                                   slab(thickness=None, type="new-1", status="existing"), {"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_SlabCommon", "properties": {"LoadBearing": True}},
                                   {"tool": "create_slab_opening", "slab_id": "new-2", "at": [1, 1], "width": 1, "length": 1, "name": "A"},
                                   {"tool": "create_slab_opening", "slab_id": "new-2", "at": [8, 1], "width": 1, "length": 1, "name": "B"},
                                   {"tool": "create_slab_opening", "slab_id": "new-2", "at": [8, 4], "width": 1, "length": 1, "depth": 0.05, "name": "C"}, schema=schema)
            first = cs.refs["new-2"]
            guid, holes = first.GlobalId, {r.RelatedOpeningElement.Name: r.RelatedOpeningElement.GlobalId for r in first.HasOpenings}
            cs.apply([{"tool": "split_slab", "id": "new-2", "line": [[6, 1], [6, 5]]}])
            new = cs.refs["new-6"]
            self.assertEqual((first.GlobalId, new.is_a(), new.Name), (guid, "IfcSlab", "Floor"))
            self.assertEqual(self.corners(cs, first), [(0, 0), (0, 6), (6, 0), (6, 6)])
            self.assertEqual(self.corners(cs, new), [(6, 0), (6, 6), (10, 0), (10, 6)])
            self.assertEqual(cs.parameters(first)["top"], cs.parameters(new)["top"])
            self.assertEqual(el.get_type(first), el.get_type(new))
            self.assertEqual({r.RelatedOpeningElement.Name: r.RelatedOpeningElement.GlobalId for x in (first, new) for r in x.HasOpenings}, holes, schema)
            self.assertEqual([[r.RelatedOpeningElement.Name for r in x.HasOpenings] for x in (first, new)], [["A"], ["B", "C"]])
            self.assertEqual([(h["kind"], [round(c, 4) for c in h["plan"][0]]) for h in cs.slab_holes(new)], [("through", [8, 1]), ("top", [8, 4])])
            self.assertEqual(len(model.by_type("IfcOpeningElement")), 3, "none left over")
            common = [el.get_pset(x, "Pset_SlabCommon") for x in (first, new)]
            self.assertEqual([c["LoadBearing"] for c in common], [True, True])
            self.assertNotEqual(common[0]["id"], common[1]["id"])
            areas = [el.get_pset(x, "Qto_SlabBaseQuantities") for x in (first, new)]
            self.assertAlmostEqual(areas[0]["NetArea"], 35.0, 3)
            self.assertAlmostEqual(areas[1]["GrossArea"], 24.0, 3)
            self.sound(cs)

    def test_which_part_and_where(self):
        ell = [[0, 0], [10, 0], [10, 4], [6, 4], [6, 8], [4, 8], [4, 4], [0, 4]]
        _, cs = self.start(slab(ell))
        cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[4, 4], [6, 4]]}])  # from corner to corner
        self.assertEqual(self.corners(cs, cs.refs["new-2"]), [(4, 4), (4, 8), (6, 4), (6, 8)])
        self.assertAlmostEqual(self.area(cs.parameters(cs.refs["new-1"])["outline"]), 40)
        # Of two alike the left one keeps the slab, whichever way the outline runs.
        for ring in (BOX, BOX[::-1]):
            for line, left in (([[5, 0], [5, 6]], 0), ([[5, 6], [5, 0]], 5)):
                _, cs = self.start(slab(ring), {"tool": "split_slab", "id": "new-1", "line": line})
                self.assertEqual(self.corners(cs, cs.refs["new-1"])[0], (left, 0))
        # A slab with two wings: over one of them only.
        u = [[0, 0], [9, 0], [9, 6], [6, 6], [6, 2], [3, 2], [3, 6], [0, 6]]
        _, cs = self.start(slab(u))
        self.refused(cs, {"tool": "split_slab", "id": "new-1", "line": [[0, 4], [9, 4]]}, "2 places")
        cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[6.5, 4], [8, 4]]}])
        self.assertEqual(self.corners(cs, cs.refs["new-2"]), [(6, 4), (6, 6), (9, 4), (9, 6)])

    def test_slope_and_falls(self):
        _, cs = self.start(slab(slope={"direction": 0, "angle": 5, "rise": None, "at": [0, 0]}))
        plane = cs.parameters(cs.refs["new-1"])["slope"]
        cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[4, 0], [6, 6]]}])
        for k in ("new-1", "new-2"):
            p = cs.parameters(cs.refs[k])
            self.assertAlmostEqual(p["slope"]["angle"], plane["angle"], 4)
            f = cs.sloped_frame(cs.refs[k])
            self.assertAlmostEqual(f["sloped"][2](10, 3), 10 * 0.0874887, 4)
        self.sound(cs)
        falls = {"drains": [[2, 3], [8, 3]], "fall": None, "depth": 0.03, "underside": "level"}
        _, cs = self.start(slab(falls=falls))
        self.refused(cs, {"tool": "split_slab", "id": "new-1", "line": [[9, 0], [9, 6]]}, "would have none")
        cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[5, 0], [5, 6]]}])
        self.assertEqual([cs.parameters(cs.refs[k])["falls"]["drains"] for k in ("new-1", "new-2")], [[[2, 3]], [[8, 3]]])
        self.sound(cs)

    def test_what_lies_on_it(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4", "IFC2X3"):
            _, cs = self.start(slab(), {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "INSULATION", "thickness": 0.1, "side": "top"}, schema=schema)
            c = cs.refs["new-2"]
            cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[6, 0], [6, 6]]}])
            all_ = [x for x in cs.m.by_type("IfcCovering")]
            self.assertEqual(len(all_), 2)
            twin = next(x for x in all_ if x != c)
            self.assertAlmostEqual(el.get_pset(c, "Qto_CoveringBaseQuantities")["NetArea"], 36, 3)
            self.assertAlmostEqual(el.get_pset(twin, "Qto_CoveringBaseQuantities")["NetArea"], 24, 3)
            self.assertGreater(min(p[0] for p in cs.world_points(twin)), 5.99)
            host = [x for x in (cs.refs["new-1"], cs.refs["new-3"]) for y in cs.coverings_of(x) + cs.direct_parts(x) if y == twin]
            self.assertEqual({x.id() for x in host}, {cs.refs["new-3"].id()})
            self.sound(cs)

    def test_what_is_connected(self):
        model, cs = self.start(slab(), *[{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.5, "name": n}
                                         for a, b, n in (([1, 0.1], [4, 0.1], "West"), ([7, 0.1], [9, 0.1], "East"), ([1, 5.9], [9, 5.9], "Long"))])
        import ifcopenshell.guid
        floor = cs.refs["new-1"]
        for k in ("new-2", "new-3", "new-4"):
            model.create_entity("IfcRelConnectsElements", GlobalId=ifcopenshell.guid.new(), RelatingElement=cs.refs[k], RelatedElement=floor, Name="TOP")
        cs.apply([{"tool": "split_slab", "id": "new-1", "line": [[6, 0], [6, 6]]}])
        got = sorted((r.RelatingElement.Name, r.RelatedElement == floor) for r in model.by_type("IfcRelConnectsElements") if r.is_a() == "IfcRelConnectsElements")
        self.assertEqual(got, [("East", False), ("Long", False), ("Long", True), ("West", True)])

    def test_refused(self):
        _, cs = self.start(slab(), {"tool": "create_slab_opening", "slab_id": "new-1", "at": [5, 1], "width": 2, "length": 1, "name": "Hole"},
                           {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 2.5},
                           {"tool": "create_roof", "storey": "Plan 2", "shape": "gable", "outline": BOX, "pitch": 30})
        face = next(p for p in cs.direct_parts(cs.refs["new-4"]))
        n = len(cs.m.by_type("IfcSlab"))
        for op, words in (({"id": "new-1", "line": [[6, 0], [6, 6]]}, "reaches across the line"), ({"id": "new-1", "line": [[20, 0], [20, 6]]}, "does not cross"),
                          ({"id": "new-1", "line": [[0, 0], [10, 0]]}, "slab"), ({"id": "new-1", "line": [[2, 2], [2, 2]]}, "the same"),
                          ({"id": "new-3", "line": [[2, -1], [2, 1]]}, "split_wall"),
                          ({"id": face.GlobalId, "line": [[5, 0], [5, 6]]}, "a slab of roof")):
            self.refused(cs, dict({"tool": "split_slab"}, **op), words)
            self.assertEqual(len(cs.m.by_type("IfcSlab")), n)


class DoorExtrasTest(Steps):
    def door(self, schema=None, wall=0.15, **more):
        return self.start(dict({"tool": "define_type", "kind": "door", "name": "D1", "layers": None, "predefined_type": None, "width": 1, "height": 2.5, "lining_depth": 0.15}, **more),
                          {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": wall, "height": 3, "name": "W"},
                          {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "sill": 0, "fill": "door", "type": "new-1"}, schema=schema)

    @staticmethod
    def bounds(model, t):
        import ifcopenshell.geom
        import ifcopenshell.util.shape as shape
        settings = ifcopenshell.geom.settings()
        got = ifcopenshell.geom.create_shape(settings, t.RepresentationMaps[0].MappedRepresentation)
        v = shape.get_vertices(got)
        return [round(float(x), 3) + 0.0 for x in (*v.min(axis=0), *v.max(axis=0))]

    def items(self, t):
        return len(t.RepresentationMaps[0].MappedRepresentation.Items)

    def test_all_of_them(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3", "IFC4", "IFC2X3"):
            model, cs = self.door(schema)
            t = cs.refs["new-1"]
            plain, facts = self.items(t), cs.fill_type_facts(t)
            self.assertEqual([facts[k] for k in core._ChangeSet.DOOR_EXTRAS], [None, None, 0.15, 0.025, None, None], schema)
            self.assertEqual(self.bounds(model, t)[0:3:2] + self.bounds(model, t)[3::2], [0, 0, 1, 2.5])
            cs.apply([{"tool": "edit_fill_type", "type": "new-1", "transom_offset": 2.1, "threshold_thickness": 0.015, "threshold_depth": 0.1, "casing_thickness": 0.07, "casing_depth": 0.015}])
            facts = cs.fill_type_facts(t)
            self.assertEqual([facts[k] for k in core._ChangeSet.DOOR_EXTRAS], [2.1, 0.05, 0.1, 0.015, 0.015, 0.07])
            self.assertGreater(self.items(t), plain + 3)
            b = self.bounds(model, t)
            self.assertEqual((b[0], b[2], b[3], b[5]), (-0.02, 0, 1.02, 2.52), "the casings reach 2 cm past a lining of 5")
            self.assertTrue(b[1] <= -0.015 and b[4] >= 0.165)
            lining = el.get_pset(t, "Pset_DoorLiningProperties") if schema == "IFC4X3" else next(p for p in t.HasPropertySets if p.is_a("IfcDoorLiningProperties")).get_info()
            self.assertAlmostEqual(lining["TransomOffset"] * cs.scale, 2.1)
            self.assertAlmostEqual(lining["CasingThickness"] * cs.scale, 0.07)
            self.sound(cs)
            # What is not given stays; 0 takes away.
            cs.apply([{"tool": "edit_fill_type", "type": "new-1", "transom_thickness": 0, "casing_thickness": 0, "threshold_thickness": 0}])
            facts = cs.fill_type_facts(t)
            self.assertEqual([facts[k] for k in ("transom_offset", "casing_depth", "casing_thickness")], [None, None, None])
            self.assertFalse(facts["threshold_thickness"])
            self.assertEqual(self.items(t), plain - 1)
            cs.apply([{"tool": "edit_fill_type", "type": "new-1", "frame_depth": 0.04}])
            self.assertEqual(self.items(t), plain - 1, "still without a threshold")
            self.assertFalse([n for n in cs.notes if "lies inside wall" in n])

    def test_threshold_follows(self):
        _, cs = self.door()
        cs.apply([{"tool": "edit_fill_type", "type": "new-1", "lining_depth": 0.1}])
        self.assertAlmostEqual(cs.fill_type_facts(cs.refs["new-1"])["threshold_depth"], 0.1)

    def test_defined_with_them(self):
        _, cs = self.door(transom_offset=2.05, transom_thickness=0.06, casing_thickness=0.06, wall=0.3)
        facts = cs.fill_type_facts(cs.refs["new-1"])
        self.assertEqual([facts[k] for k in ("transom_offset", "transom_thickness", "casing_depth", "casing_thickness")], [2.05, 0.06, 0.02, 0.06])
        self.assertTrue([n for n in cs.notes if "lies inside wall" in n], "the lining is shallower than the wall")

    def test_refused(self):
        _, cs = self.door()
        for more, words in (({"transom_offset": 2.45}, "transom_offset must be"), ({"transom_offset": 0.5}, "transom_offset"), ({"transom_thickness": 0.05}, "needs transom_offset"),
                            ({"casing_depth": 0.01}, "casing_thickness"), ({"casing_thickness": 0.02}, "casing_thickness"), ({"operation": "SLIDING_TO_LEFT", "casing_thickness": 0.07}, "sliding"),
                            ({"operation": "SLIDING_TO_LEFT", "transom_offset": 2.1}, "sliding")):
            self.refused(cs, dict({"tool": "edit_fill_type", "type": "new-1"}, **more), words)
        cs.apply([{"tool": "define_type", "kind": "window", "name": "F1", "layers": None, "predefined_type": None}])
        self.refused(cs, {"tool": "edit_fill_type", "type": "new-4", "casing_thickness": 0.07}, "a door type's")


class RoofReadingTest(Steps):
    def test_thickness_and_direction(self):
        for shape, way in (("gable", 0), ("gable", 90), ("gable", 30), ("shed", 0), ("shed", 270), ("shed", 30), ("hip", None)):
            outline = [[0, 0], [8.66025404, 5], [5.66025404, 10.19615242], [-3, 5.19615242]] if way == 30 else BOX
            _, cs = self.start({"tool": "create_roof", "storey": "Plan 2", "shape": shape, "outline": outline, "pitch": 25, "thickness": 0.3, "direction": way})
            p = cs.parameters(cs.refs["new-1"])
            self.assertAlmostEqual(p["thickness"], 0.3, 4)
            self.assertEqual(None if p["direction"] is None else round(p["direction"], 3), way, shape)


if __name__ == "__main__":
    unittest.main()
