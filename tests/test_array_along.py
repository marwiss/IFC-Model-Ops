# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of array_along (1.115.0): a row of an element and its copies along an alignment.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_array_along
"""
import math
import unittest

from test_planning import HAS_IFCOPENSHELL, Case, rule_errors

LINE = {"tool": "create_alignment", "name": "Track", "start": [0, 0], "direction": 0, "start_height": 5, "vertical": [{"type": "gradient", "length": None, "start_gradient": 0.005}],
        "horizontal": [{"type": "line", "length": 60}, {"type": "arc", "length": 60, "start_radius": 600}], "rail_head_distance": 1.5,
        "cant": [{"type": "linear", "length": 60, "left": [0, 0], "right": [0, 0.09]}, {"type": "constant", "length": 60, "left": [0, 0], "right": [0.09, 0.09]}]}
SLEEPER = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcTrackElement", "predefined_type": "SLEEPER", "name": "Sleeper", "at": [0, 0], "z": -0.2, "rotation": 0,
           "shape": {"profile": "rectangle", "x": 0.3, "y": 2.5, "radius": None, "outline": None, "depth": 0.2, "along": "z"}}


def row(**fields):
    return dict({"tool": "array_along", "id": "new-2", "alignment": "Track", "count": 101, "spacing": 0.6, "distance": 10, "offset_vertical": -0.4, "follow": "cant"}, **fields)


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class ArrayAlongTest(Case):
    def test_sleepers_that_share_a_shape_and_lean(self):
        import ifcopenshell.util.element as el
        model, cs = self.start("IFC4X3_ADD2", [LINE, SLEEPER, {"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_TrackElementOccurrenceSleeper", "properties": {"HasSpecialEquipment": False}},
                                               {"tool": "define_type_from_element", "id": "new-2", "name": "Concrete sleeper"}, row()])
        made = model.by_type("IfcTrackElement")
        self.assertEqual((len(made), len({e.GlobalId for e in made}), len({e.ObjectPlacement.id() for e in made})), (101, 101, 101))
        self.assertEqual(len({el.get_type(e).id() for e in made}), 1)
        self.assertEqual(len({e.Representation.Representations[0].Items[0].MappingSource.id() for e in made}), 1, "one shape for all")
        self.assertEqual({el.get_psets(e, psets_only=True)["Pset_TrackElementOccurrenceSleeper"]["HasSpecialEquipment"] for e in made}, {False})
        [rel] = [r for r in model.by_type("IfcRelPositions") if made[0] in r.RelatedProducts]
        self.assertEqual({e.id() for e in rel.RelatedProducts}, {e.id() for e in made})
        at = [e.ObjectPlacement.RelativePlacement.Location.DistanceAlong.wrappedValue * cs.scale for e in made]
        self.assertEqual([round(d, 6) for d in at], [round(10 + 0.6 * k, 6) for k in range(101)])
        lean = [e.ObjectPlacement.CartesianPosition.Axis.DirectionRatios for e in made]
        self.assertAlmostEqual(abs(lean[0][1]), 0.01, 3)  # 15 mm there, on the way up
        self.assertAlmostEqual(math.hypot(lean[-1][0], lean[-1][1]), 0.06, 2)  # 90 mm in 1.5 m
        self.assertEqual([cs.refs["new-%d" % k].GlobalId for k in range(4, 104)], [e.GlobalId for e in made[1:]])
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))

    def test_the_row_follows_the_line(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE, SLEEPER, row(count=3, spacing=20)])
        cs.apply([{"tool": "edit_alignment", "id": "Track", "start": [0, 100]}])
        ys = [e.ObjectPlacement.CartesianPosition.Location.Coordinates[1] * cs.scale for e in model.by_type("IfcTrackElement")]
        self.assertEqual([round(y, 1) for y in ys], [100, 100, 100])

    def test_the_spacing_over_the_outer_rail(self):
        """outer_offset (1.120.0): on the line's straight part as before, and in a bend either way so much closer along the line."""
        for way in (1, -1):
            line = dict(LINE, horizontal=[{"type": "line", "length": 60}, {"type": "arc", "length": 60, "start_radius": 300 * way}])
            model, cs = self.start("IFC4X3_ADD2", [line, SLEEPER, row(count=100, distance=30, outer_offset=0.75)])
            made = model.by_type("IfcTrackElement")
            at = [e.ObjectPlacement.RelativePlacement.Location.DistanceAlong.wrappedValue * cs.scale for e in made]
            gaps = [b - a for a, b in zip(at, at[1:])]
            self.assertAlmostEqual(max(abs(g - 0.6) for g in gaps[:49]), 0, 6)
            self.assertAlmostEqual(max(abs(g - 0.6 / (1 + 0.75 / 300)) for g in gaps[51:]), 0, 6)
            own = cs.alignment_line(cs.refs["new-1"])
            outer = [own.frame(d, "plan", -0.75 * way)[3][:2] for d in at]
            self.assertLess(max(abs(math.dist(a, b) - 0.6) for a, b in zip(outer, outer[1:])), 1e-5)

    def test_refused_with_nothing_changed(self):
        model, cs = self.start("IFC4X3_ADD2", [LINE, SLEEPER])
        n = len(list(model))
        for fields, words in (({"count": 1}, "from 2 to 2000"), ({"count": 2001}, "from 2 to 2000"), ({"spacing": 0}, "at least 0.01"), ({"count": 201}, "would stand 130 m along the line, which is 120 m long"),
                              ({"station": 3}, "give one of distance"), ({"distance": None}, "give one of distance"), ({"follow": "up"}, "follow must be"), ({"alignment": "Nowhere"}, "Nowhere"),
                              ({"distance": -1}, "along the line"), ({"outer_offset": -1}, "from 0 to 10"), ({"outer_offset": 11}, "from 0 to 10")):
            self.refused(cs, row(**fields), words)
        self.assertEqual(len(list(model)), n)

    def test_a_row_in_an_assembly_which_then_stays(self):
        import ifcopenshell.util.element as el
        rail = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcRail", "predefined_type": "RAIL", "name": "Rail",
                "shape": {"profile": "rectangle", "x": 0.07, "y": 0.17, "radius": None, "outline": None, "depth": None, "along": "z", "alignment": {"id": "Track", "offset_lateral": 0.75}}}
        model, cs = self.start("IFC4X3_ADD2", [LINE, SLEEPER, rail, {"tool": "create_assembly", "ids": ["new-3", "new-2"], "name": "Turnout", "predefined_type": "TURNOUTPANEL"}, row(count=5)])
        [a] = model.by_type("IfcElementAssembly")
        self.assertEqual(sorted(e.is_a() for e in el.get_parts(a)), ["IfcRail"] + ["IfcTrackElement"] * 5)
        self.assertEqual((cs.findings()[1], rule_errors(model)), (0, []))
        n = len(list(model))
        for op in ({"tool": "transform_elements", "dx": 5, "dy": 0, "dz": 0}, {"tool": "rotate_elements", "angle": 90, "about": [0, 0]}, {"tool": "copy_elements", "dx": 0, "dy": 20, "dz": 0},
                   {"tool": "mirror_elements", "start": [0, 5], "end": [10, 5]}, {"tool": "place_along", "alignment": "Track", "distance": 3}):
            self.refused(cs, dict(op, ids=[a.GlobalId]), "stands along an alignment and would stay there")
        self.assertEqual(len(list(model)), n)


if __name__ == "__main__":
    unittest.main()
