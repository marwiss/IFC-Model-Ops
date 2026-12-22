# SPDX-License-Identifier: AGPL-3.0-or-later
"""Flights as parts of their own, stairs of boards and stringers, nested components, wall finishes per room, stair openings from the
clear height, volumes of earth, leader lines and pictures on a surface, 1.60.0, catalogue 1.51.0."""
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
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import measure  # noqa: E402
from test_parts import near, spans, wall  # noqa: E402
from test_shapes import SCHEMAS, edit, house, quantity, run  # noqa: E402

STEPS = {"risers": 8, "riser_height": 0.175, "tread_length": 0.28, "width": 1.0}


def element(cls, **more):
    return dict({"tool": "create_element", "ifc_class": cls, "storey": "Plan 1"}, **more)


def refused(test, model, words, *ops):
    with test.assertRaises(core.ModelOpsError) as got:
        core.ChangeSet(model).apply(list(ops))
    test.assertIn(words, str(got.exception))


class FlightTest(unittest.TestCase):
    def test_a_stair_of_three_flights(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                part = {"storey": None, "part_of": "new-1"}
                cs = run(model, element("IfcStair", predefined_type="TWO_QUARTER_TURN_STAIR", at=[1, 1], name="Stair"),
                         element("IfcStairFlight", at=[1, 1], rotation=0, stair=STEPS, name="First", **part),
                         element("IfcStairFlight", at=[4, 2], z=1.4, rotation=90, stair=dict(STEPS, risers=4), **part),
                         element("IfcStairFlight", at=[3, 4], z=2.1, stair=dict(STEPS, risers=4, end=[2, 4], tread_length=None), **part))
                stair, first, second, third = (cs.refs["new-%d" % n] for n in (1, 2, 3, 4))
                self.assertEqual([el.get_aggregate(f) for f in (first, second, third)], [stair] * 3)
                self.assertEqual(stair.ShapeType if schema == "IFC2X3" else stair.PredefinedType, "TWO_QUARTER_TURN_STAIR")
                near(self, spans(first), ((1, 1 + 7 * 0.28), (0.5, 1.5), (0, 7 * 0.175)))
                near(self, spans(second)[:2], ((3.5, 4.5), (2, 2 + 3 * 0.28)))
                near(self, spans(third)[:2], ((2, 3), (3.5, 4.5)))
                for f in (first, second):
                    self.assertAlmostEqual(quantity(f, "GrossVolume"), measure(f)[0], 6)
                values = el.get_pset(stair, "Pset_StairCommon")
                self.assertEqual((values["NumberOfRiser"], values["NumberOfTreads"]), (16, 13))
                self.assertNotIn("TreadLength", values)  # the third one's treads are longer
                self.assertEqual(el.get_pset(second, "Pset_StairFlightCommon")["NumberOfRiser"], 4)
                self.assertEqual(rule_errors(model), [])
                rail = run(model, element("IfcRailing", storey=None, part_of=stair.GlobalId, railing={"path": None, "height": 0.9})).refs["new-1"]
                self.assertIsNotNone(rail.Representation)

    def test_ramp_flights_and_refusals(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, element("IfcRamp", predefined_type="TWO_STRAIGHT_RUN_RAMP", at=[0, 0]),
                         element("IfcRampFlight", storey=None, part_of="new-1", at=[0, 0], ramp={"length": 6, "rise": 0.5, "width": 1.3}),
                         element("IfcRampFlight", at=[7.5, 0], z=0.5, ramp={"length": 6, "rise": 0.5}),
                         element("IfcStairFlight", at=[0, 5], stair=STEPS))
                near(self, spans(cs.refs["new-3"]), ((7.5, 13.5), (-0.6, 0.6), (0.5, 1.0)))
                self.assertIsNone(el.get_aggregate(cs.refs["new-3"]))
                self.assertEqual(rule_errors(model), [])
                ramp = cs.refs["new-1"].GlobalId
                refused(self, model, "is a part of an IfcStair", element("IfcStairFlight", storey=None, part_of=ramp, at=[0, 0], stair=STEPS))
                refused(self, model, "one flight has no landing or turn", element("IfcStairFlight", at=[0, 0], stair=dict(STEPS, landing=1, turn="left")))
                refused(self, model, "give part_of, or leave stair.stringers null", element("IfcStairFlight", at=[0, 0], stair=dict(STEPS, stringers={"thickness": 0.04})))
                refused(self, model, "ramp.rise", element("IfcRampFlight", at=[0, 0], ramp={"length": 1, "rise": 2}))

    def test_a_flight_more_on_a_straight_stair(self):
        model = house("IFC4")
        cs = run(model, element("IfcStair", at=[0, 0], stair=dict(STEPS, landing=1)))
        cs = run(model, element("IfcStairFlight", storey=None, part_of=cs.refs["new-1"].GlobalId, at=[2.96, 0], z=1.4, stair=STEPS))
        self.assertTrue(any("TWO_STRAIGHT_RUN_STAIR" in n for n in cs.notes), cs.notes)


class BoardsTest(unittest.TestCase):
    def test_treads_risers_and_stringers(self):
        for schema in SCHEMAS:
            for turn in (None, 90, 180):
                with self.subTest("%s %s" % (schema, turn)):
                    model = house(schema)
                    st = dict(STEPS, risers=10, landing=1.0, thickness=0.05, tread_thickness=0.04, riser_thickness=0.02, stringers={"thickness": 0.05})
                    if turn:
                        st.update(turn="left", angle=turn)
                    stair = run(model, element("IfcStair", at=[2, 2], rotation=30, stair=st, name="Oak")).refs["new-1"]
                    flights = [p for p in el.get_parts(stair) if p.is_a("IfcStairFlight")]
                    beams = [p for p in el.get_parts(stair) if p.is_a("IfcMember")]
                    self.assertEqual((len(flights), len(beams)), (2, 4) if turn else (1, 2))
                    n = 5 if turn else 10
                    self.assertEqual(len(flights[0].Representation.Representations[0].Items), 2 * (n - 1))
                    volume = (n - 1) * 0.9 * (0.28 * 0.04 + 0.02 * 0.135)
                    self.assertAlmostEqual(quantity(flights[0], "NetVolume"), volume, 6)
                    self.assertAlmostEqual(measure(flights[0])[0], volume, 5)
                    self.assertAlmostEqual(measure(beams[0])[0], quantity(beams[0], "NetVolume"), 5)
                    self.assertGreater(quantity(beams[0], "Length") + 1e-6, (n - 1) * math.hypot(0.28, 0.175))
                    self.assertNotIn("WaistThickness", el.get_pset(flights[0], "Pset_StairFlightCommon"))
                    self.assertEqual(rule_errors(model), [])
                    # changed, every part keeps its GlobalId
                    guids = {p.GlobalId for p in el.get_parts(stair)}
                    edit(model, stair, width=1.2, stair={"risers": 12, "riser_height": 0.17})
                    self.assertEqual({p.GlobalId for p in el.get_parts(stair)}, guids)
                    n = 6 if turn else 12
                    self.assertEqual(len(flights[0].Representation.Representations[0].Items), 2 * (n - 1))
                    self.assertAlmostEqual(quantity(flights[0], "NetVolume"), (n - 1) * 1.1 * (0.28 * 0.04 + 0.02 * 0.13), 6)
                    # and into one of a solid flight without stringers
                    edit(model, stair, stair={"tread_thickness": 0, "thickness": 0.2, "stringers": {"sides": "none"}})
                    self.assertEqual(len(flights[0].Representation.Representations[0].Items), 1)
                    self.assertFalse([p for p in el.get_parts(stair) if p.is_a("IfcMember")])
                    self.assertEqual(rule_errors(model), [])

    def test_railing_form_and_refusals(self):
        model = house("IFC4")
        stair = run(model, element("IfcStair", at=[0, 0], stair=dict(STEPS, stringers={"thickness": 0.06, "sides": "left", "depth": 0.3}))).refs["new-1"]
        cs = core.ChangeSet(model)
        f = cs.stair_frame(stair)
        self.assertEqual((f["width"], f["stair"]["stringers"]), (1.0, {"thickness": 0.06, "depth": 0.3, "sides": "left"}))
        self.assertAlmostEqual(cs.stair_facts(stair)["width"], 1.0)
        run(model, element("IfcRailing", storey=None, part_of=stair.GlobalId, railing={"path": None, "height": 0.9}))
        for words, st in (("give tread_thickness too", {"riser_thickness": 0.02}), ("to carry the treads", {"stringers": {"thickness": 0.05, "depth": 0.1}}),
                          ("leave less than 0.1 m", {"stringers": {"thickness": 0.48}}), ("at least 0.01 m under a riser", {"tread_thickness": 0.17})):
            refused(self, model, words, element("IfcStair", at=[0, 0], stair=dict(STEPS, **st)))

    def test_nested(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                box = {"profile": "rectangle", "x": 0.6, "y": 0.6, "depth": 0.9}
                cs = run(model, element("IfcFurniture", at=[2, 2], shape=box), element("IfcSanitaryTerminal", storey=None, nested_in="new-1", at=[2.1, 2.2], z=0.8, shape=dict(box, x=0.3, y=0.3, depth=0.1)),
                         element("IfcValve", storey=None, nested_in="new-2", at=[2, 2]))
                unit, basin, tap = (cs.refs["new-%d" % n] for n in (1, 2, 3))
                self.assertEqual((basin.Nests[0].RelatingObject, tap.Nests[0].RelatingObject), (unit, basin))
                self.assertFalse(basin.ContainedInStructure)
                near(self, spans(basin), ((1.95, 2.25), (2.05, 2.35), (0.8, 0.9)))
                run(model, {"tool": "transform_elements", "ids": [unit.GlobalId], "dx": 1, "dy": 0, "dz": 0})
                near(self, spans(basin), ((2.95, 3.25), (2.05, 2.35), (0.8, 0.9)))
                self.assertEqual(rule_errors(model), [])
        refused(self, house("IFC2X3"), "nested_in needs IFC4", element("IfcSanitaryTerminal", storey=None, nested_in="new-1", at=[0, 0]))


if __name__ == "__main__":
    unittest.main()
