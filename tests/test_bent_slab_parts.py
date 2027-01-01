# SPDX-License-Identifier: AGPL-3.0-or-later
"""Joists and sheets of a width in a slab with a curved edge, and in one that falls toward drains (P-3293, 1.177.0)."""
import importlib.util
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
from test_core import rule_errors  # noqa: E402
from test_cut_slab_parts import CASES  # noqa: E402
from test_framing import measure  # noqa: E402
from test_layer_parts import parts  # noqa: E402
from test_rebuilt_parts import drawn, facts  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_slab_parts import FRAME, HOLE, RULES, THICK, TYPE, slab, state  # noqa: E402
from test_stairs import refused  # noqa: E402

BOW = [[0, 0], [4, 0], [4, 4, 2, 6], [0, 4]]  # a half circle of 2 m on a square
OUTLINES = {"a half circle": (BOW, 16 + 2 * math.pi), "rounded corners": ([[1, 0], [6, 0], [6, 3, 5.707106781, 3.707106781], [5, 4], [0, 4], [0, 1, 0.292893219, 0.292893219]], 24 - 2 * (1 - math.pi / 4)),
            "bent inwards": ([[0, 0], [6, 0], [6, 4], [5, 4, 3, 2.5], [1, 4]], None), "a circle": ([[0, 2, 1, 2 - 3 ** 0.5], [3, 2 - 3 ** 0.5, 4, 2], [3, 2 + 3 ** 0.5, 1, 2 + 3 ** 0.5]], 4 * math.pi)}
#: under boards and the wool that takes up the fall: plywood, joists and a ceiling, which lie level
DECK = [("Cork", 0.02), ("Board", 0.018), ("Wool", 0.16), ("Plywood", 0.018), ("Mineral wool", 0.22), ("Gypsum", 0.013)]
DECK_TYPE = {"tool": "define_type", "kind": "slab", "name": "TB1", "layers": [{"material": m, "thickness": t} for m, t in DECK]}
DECK_RULES = [{"layer": 1, "as": "membrane"}, {"layer": 2, "as": "sheet", "width": 1.2}, {"layer": 3, "as": "insulation", "taper": True}, {"layer": 4, "as": "sheet", "width": 1.2}, dict(FRAME, layer=5), {"layer": 6, "as": "cladding"}]


class BentSlabPartsTest(unittest.TestCase):
    def test_curved_edges(self):
        """Joists and sheets end at the arc, a member is bent along it, together they are as much as the slab, and it comes back as it was."""
        for schema in SCHEMAS:
            for name, (outline, area) in OUTLINES.items():
                unit = "mm" if name == "a circle" else None
                with self.subTest(schema, outline=name):
                    model = house(schema)
                    if unit:
                        run(model, {"tool": "set_units", "length": unit, "convert": True})
                    guid = run(model, TYPE, slab(outline)).refs["new-2"].GlobalId
                    before, errors = state(model.by_guid(guid)), rule_errors(model)
                    run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
                    e = model.by_guid(guid)
                    self.assertEqual(rule_errors(model), errors)
                    made = parts(e)
                    self.assertAlmostEqual(sum(quantity(p, "NetVolume") if p.is_a("IfcBeam") else measure(p)[0] for p in made), before[-1], delta=1e-3 * before[-1])
                    for p in parts(e, "IfcPlate") + [p for p in parts(e, "IfcBeam") if p.Name == "Joist"]:  # not those bent along an arc, whose inner side the kernel draws in chords of 11 degrees
                        self.assertAlmostEqual(quantity(p, "NetVolume"), measure(p)[0], delta=5e-3 * measure(p)[0], msg=p.Name)
                    if area:
                        boards = [p for p in parts(e, "IfcPlate")]
                        self.assertAlmostEqual(sum(quantity(p, "NetVolume") for p in boards), area * 0.022, delta=1e-4 * area * 0.022)
                    curves = {c.is_a() for p in made for c in model.traverse(p.Representation) if c.is_a() in ("IfcIndexedPolyCurve", "IfcTrimmedCurve")}
                    self.assertEqual(curves, {"IfcTrimmedCurve" if schema == "IFC2X3" else "IfcIndexedPolyCurve"})
                    self.assertTrue(all(len(c.Points.CoordList if c.is_a("IfcIndexedPolyCurve") else c.Points) < 40 for p in made for c in model.traverse(p.Representation) if c.is_a() in ("IfcIndexedPolyCurve", "IfcPolyline")))
                    told = facts(model, guid)
                    self.assertEqual((told["refused"], told["lost"], told["unknown"]), (None, [], []))
                    self.assertEqual([(r.get("spacing"), r.get("width")) for r in told["rules"]], [(None, None), (None, 1.2), (0.6, None), (None, None)])
                    if name == "a half circle":
                        bent = max((p for p in parts(e, "IfcBeam") if "joist" in p.Name and p.Name != "Joist"), key=lambda p: quantity(p, "Length"))
                        self.assertAlmostEqual(quantity(bent, "Length"), math.pi * (2 - 0.0225), delta=0.06)
                    run(model, {"tool": "parts_to_layers", "ids": [guid]})
                    self.assertEqual(state(model.by_guid(guid)), before)
                    self.assertEqual(rule_errors(model), errors)

    def test_a_curved_edge_that_slopes_or_is_cut(self):
        """Rafters end at the arc as joists do, and what cuts the slab cuts those too."""
        for name, more, cut in (("slopes", {"slope": {"direction": 90, "angle": 20}}, ()), ("is cut", {}, CASES["both"])):
            with self.subTest(name):
                model = house("IFC4")
                guid = run(model, TYPE, slab(BOW, **more), *cut).refs["new-2"].GlobalId
                before, errors = state(model.by_guid(guid)), rule_errors(model)
                run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
                e = model.by_guid(guid)
                self.assertEqual(rule_errors(model), errors)
                self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), before[-1], delta=3e-3 * before[-1])
                told = facts(model, guid)
                self.assertEqual((told["refused"], told["lost"], told["unknown"]), (None, [], []))
                run(model, {"tool": "parts_to_layers", "ids": [guid]})
                self.assertEqual(state(model.by_guid(guid)), before)

    def test_falls(self):
        """Sheets are sawn along the lines between the drains where they follow the top, and joists lie level under the layer that takes up the fall."""
        for schema in SCHEMAS:
            for drains, unit in (([[1.5, 2], [4.5, 2]], None), ([[3, 1]], "mm")):
                with self.subTest(schema, unit=unit):
                    model = house(schema)
                    if unit:
                        run(model, {"tool": "set_units", "length": unit, "convert": True})
                    falls = {"drains": drains, "fall": 1.5, "underside": "level"}
                    guid = run(model, DECK_TYPE, slab(falls=falls), HOLE).refs["new-2"].GlobalId
                    volume, errors, solid = measure(model.by_guid(guid))[0], rule_errors(model), model.by_guid(guid).Representation.Representations[0].Items[0].get_info(recursive=True)
                    run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": DECK_RULES})
                    e = model.by_guid(guid)
                    self.assertEqual(rule_errors(model), errors)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), volume, 4)
                    boards, ply = [[p for p in parts(e, "IfcPlate") if p.Name.startswith(n)] for n in ("Board", "Plywood")]
                    self.assertEqual(len(ply), 4)
                    self.assertGreater(len(boards), 8)
                    for p in boards + ply + parts(e, "IfcBeam"):
                        self.assertAlmostEqual(quantity(p, "NetVolume"), measure(p)[0], 5, p.Name)
                    told = facts(model, guid)
                    self.assertEqual((told["refused"], told["lost"], told["unknown"]), (None, [], []))
                    self.assertEqual([(r.get("spacing"), r.get("width"), r.get("taper")) for r in told["rules"]], [(None, None, None), (None, 1.2, None), (None, None, True), (None, 1.2, None), (0.6, None, None), (None, None, None)])
                    here = drawn(e)
                    run(model, {"tool": "parts_to_layers", "ids": [guid]}, {"tool": "layers_to_parts", "ids": [guid]})
                    self.assertEqual(drawn(model.by_guid(guid)), here)
                    run(model, {"tool": "parts_to_layers", "ids": [guid]})
                    self.assertEqual(next(r for r in model.by_guid(guid).Representation.Representations if r.RepresentationIdentifier == "Body").Items[0].get_info(recursive=True), solid)
                    self.assertEqual(rule_errors(model), errors)
        model = house("IFC4")  # with a parallel underside every layer follows the top
        guid = run(model, TYPE, slab(falls={"drains": [[1.5, 2], [4.5, 2]], "fall": 1.5, "underside": "parallel"})).refs["new-2"].GlobalId
        before = state(model.by_guid(guid))
        run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": [RULES[1], {"layer": 4, "as": "sheet", "width": 0.9}]})
        self.assertAlmostEqual(sum(measure(p)[0] for p in parts(model.by_guid(guid))), 24 * THICK, 4)
        self.assertEqual(facts(model, guid)["lost"], [])
        self.assertEqual([r.get("width") for r in facts(model, guid)["rules"]], [None, 1.2, None, 0.9])
        run(model, {"tool": "parts_to_layers", "ids": [guid]})
        self.assertEqual(state(model.by_guid(guid)), before)
        refused(self, model, "where a joist would have to bend too", {"tool": "layers_to_parts", "ids": [guid], "layers": [FRAME]})
        guid = run(model, DECK_TYPE, slab(falls={"drains": [[3, 2]], "fall": 1.5, "underside": "level"})).refs["new-2"].GlobalId
        refused(self, model, "takes up the fall, so it is one body", {"tool": "layers_to_parts", "ids": [guid], "layers": [{"layer": 3, "as": "sheet", "taper": True, "width": 1.2}]})

    def test_a_member_with_slanting_ends_is_as_long_as_it_is(self):
        """Its length was the thickness of its layer, when it was drawn as a slice of the slab."""
        model = house("IFC4")
        guid = run(model, TYPE, slab([[0, 0], [6, 0], [7, 4], [0, 3]])).refs["new-2"].GlobalId
        run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        lengths = {p.Name: quantity(p, "Length") for p in parts(model.by_guid(guid), "IfcBeam")}
        self.assertGreater(min(lengths.values()), 2.0, lengths)


if __name__ == "__main__":
    unittest.main()
