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

    def test_a_nosing(self):
        """How far the treads reach out in front of their risers (P-1466, 1.96.0): drawn, stated, read and changed."""
        for schema in SCHEMAS:
            for turn in (None, 90):
                with self.subTest("%s %s" % (schema, turn)):
                    model = house(schema)
                    st = dict(STEPS, risers=10, landing=1.0, thickness=0.05, tread_thickness=0.04, riser_thickness=0.02, stringers={"thickness": 0.05}, nosing=0.03)
                    if turn:
                        st.update(turn="left", angle=turn)
                    stair = run(model, element("IfcStair", at=[2, 2], rotation=0, stair=st, name="Oak")).refs["new-1"]
                    flights = [p for p in el.get_parts(stair) if p.is_a("IfcStairFlight")]
                    flights.sort(key=lambda f: f.Name)
                    n, s = (5 if turn else 10), core._ChangeSet(model).scale
                    volume = (n - 1) * 0.9 * (0.31 * 0.04 + 0.02 * 0.135)
                    self.assertAlmostEqual(measure(flights[0])[0], volume, 5)
                    self.assertAlmostEqual(min(p[0] for p in measure(flights[0])[1]), 2 - 0.03, 5)
                    for e, name in [(stair, "Pset_StairCommon")] + [(f, "Pset_StairFlightCommon") for f in flights]:
                        pset = el.get_pset(e, name)
                        self.assertAlmostEqual(pset["TreadLength"] * s, 0.28, 6)
                        if schema != "IFC2X3" or name == "Pset_StairFlightCommon":  # IFC2X3 has it for the flights only
                            self.assertAlmostEqual(pset["NosingLength"] * s, 0.03, 6)
                    now = core._ChangeSet(model).parameters(stair)["stair"]
                    self.assertEqual((now["nosing"], now["tread_length"], now["tread_thickness"], now["riser_thickness"]), (0.03, 0.28, 0.04, 0.02))
                    edit(model, stair, width=1.2)
                    self.assertEqual(core._ChangeSet(model).parameters(stair)["stair"]["nosing"], 0.03)
                    edit(model, stair, stair={"nosing": 0})
                    self.assertIsNone(core._ChangeSet(model).parameters(stair)["stair"].get("nosing"))
                    self.assertFalse((el.get_pset(flights[0], "Pset_StairFlightCommon") or {}).get("NosingLength"))
                    self.assertFalse((el.get_pset(stair, "Pset_StairCommon") or {}).get("NosingLength"))
                    refused(self, model, "less than the tread length", element("IfcStair", at=[6, 6], stair=dict(STEPS, tread_thickness=0.04, nosing=0.3)))
                    self.assertEqual(rule_errors(model), [])

    def nosing_kept(self, model, stair, volume):
        """The flights' volume is `volume` by the quantities and by the kernel's triangles, and the nosing is read, kept, taken off and put back."""
        flights = [p for p in el.get_parts(stair) if p.is_a("IfcStairFlight")]
        self.assertAlmostEqual(sum(quantity(f, "NetVolume") for f in flights), volume, 6)
        self.assertLess(abs(sum(measure(f)[0] for f in flights) - volume), 0.004 * volume)  # arcs are chords there
        fields = lambda: core._ChangeSet(model).parameters(stair)["stair"]  # noqa: E731
        was = fields()
        self.assertEqual(was["nosing"], 0.03)
        edit(model, stair, stair={"thickness": 0.25})
        self.assertEqual(dict(fields(), thickness=0), dict(was, thickness=0))
        edit(model, stair, stair={"nosing": 0})
        self.assertIsNone(fields().get("nosing"))
        self.assertFalse((el.get_pset(flights[0], "Pset_StairFlightCommon") or {}).get("NosingLength"))
        edit(model, stair, stair={"nosing": 0.03, "thickness": was["thickness"]})
        self.assertEqual(fields(), was)
        self.assertAlmostEqual(sum(quantity(f, "NetVolume") for f in flights), volume, 6)
        self.assertEqual(rule_errors(model), [])

    def test_a_nosing_of_a_solid_flight(self):
        """The risers of a solid flight lean out from their feet (P-1870, 1.100.0)."""
        for schema in SCHEMAS:
            for turn in ({}, {"turn": "right", "angle": 90}, {"turn": "left", "angle": 180}):
                with self.subTest("%s %s" % (schema, turn)):
                    model = house(schema)
                    st = dict(STEPS, risers=10, thickness=0.2, landing=1.0, **turn)
                    plain, nosed = run(model, element("IfcStair", at=[2, 12], stair=st), element("IfcStair", at=[2, 2], stair=dict(st, nosing=0.03))).refs.values()
                    flights = lambda e: sorted((p for p in el.get_parts(e) if p.is_a("IfcStairFlight")), key=lambda p: p.Name)  # noqa: E731
                    volume = sum(quantity(f, "NetVolume") for f in flights(plain)) + (8 if turn else 9) * 0.03 * 0.175 / 2
                    self.assertAlmostEqual(min(p[0] for p in measure(flights(nosed)[0])[1]), 2 - 0.03, 5)
                    self.nosing_kept(model, nosed, volume)
                    self.assertAlmostEqual(measure(run(model, element("IfcStairFlight", at=[8, 2], stair=dict(STEPS, nosing=0.02))).refs["new-1"])[0],
                                           measure(run(model, element("IfcStairFlight", at=[8, 4], stair=STEPS)).refs["new-1"])[0] + 7 * 0.02 * 0.175 / 2, 6)

    def test_a_nosing_of_a_spiral(self):
        """A spiral's front edges lie the nosing in front of their rays and parallel to them, as boards and as leaning risers (1.100.0)."""
        ri, ro, n, h, z = 0.2, 1.1, 13, 0.175, 0.03
        step = math.radians(270) / (n - 1)
        # In front of the ray: the strip between the circles (by its length over the nosing), and a triangle beside the ray for a riser.
        strip = sum(sign * (z * math.sqrt(r * r - z * z) + r * r * math.asin(z / r)) / 2 for sign, r in ((1, ro), (-1, ri)))
        for schema in SCHEMAS:
            for turn in ("left", "right"):
                for boards in (True, False):
                    with self.subTest("%s %s %s" % (schema, turn, boards)):
                        model = house(schema)
                        st = {"risers": n, "riser_height": h, "thickness": 0.2, "turn": turn, "spiral": {"inner_radius": ri, "outer_radius": ro, "angle": 270, "column": 0.1}, "nosing": z}
                        if boards:
                            st["tread_thickness"] = 0.05
                        got = run(model, element("IfcStair", at=[3, 3], stair=dict(st, nosing=None)), element("IfcStair", at=[8, 3], rotation=20, stair=st)).refs
                        plain = sum(quantity(p, "NetVolume") for p in el.get_parts(got["new-1"]) if p.is_a("IfcStairFlight"))
                        chord = 2 * ro * math.sin(math.asin(z / ro) / 2)  # from the ray's outer end to the front edge's
                        lean = z * (ro - ri) * h / 2
                        self.assertAlmostEqual(plain, (n - 1) * step * (ro ** 2 - ri ** 2) / 2 * 0.05, 6) if boards else self.assertGreater(chord, z)
                        self.nosing_kept(model, got["new-2"], plain + (n - 1) * (strip * 0.05 if boards else lean))

    def test_a_nosing_of_winding_steps(self):
        for schema in SCHEMAS:
            for turn, angle, k in (("left", 90, 3), ("right", 90, 4), ("left", 180, 7), ("right", 180, 6)):
                for boards in (True, False):
                    with self.subTest("%s %s %s %s" % (schema, turn, angle, boards)):
                        model = house(schema)
                        st = dict(STEPS, risers=14, first=4, winders=k, turn=turn, angle=angle, thickness=0.2, nosing=0.03)
                        if boards:
                            st["tread_thickness"] = 0.05
                        got = run(model, element("IfcStair", at=[3, 3], stair=dict(st, nosing=None)), element("IfcStair", at=[8, 3], rotation=20, stair=st)).refs
                        plain = sum(quantity(p, "NetVolume") for p in el.get_parts(got["new-1"]) if p.is_a("IfcStairFlight"))
                        # A straight tread's front is 1 m long, a winding step's as long as its ray from the corner to the square's side; a board
                        # that has the square's corner just behind its ray gains a triangle there.
                        rays = [math.radians(angle) * j / k for j in range(k)]
                        long = 13 - k + sum(1 / max(math.sin(a), abs(math.cos(a))) for a in rays)
                        self.assertFalse([a for a in rays for c in (math.pi / 4, 3 * math.pi / 4) if 1e-9 < a - c < 0.05])
                        self.nosing_kept(model, got["new-2"], plain + 0.03 * long * (0.05 if boards else 0.175 / 2))

    def test_what_a_nosing_cannot_be(self):
        model = house("IFC4")
        spiral = {"risers": 13, "riser_height": 0.175, "nosing": 0.03, "spiral": {"inner_radius": 0.02, "outer_radius": 1.0, "angle": 270}}
        refused(self, model, "at most its inner radius", element("IfcStair", at=[6, 6], stair=spiral))
        refused(self, model, "the winding steps' length", element("IfcStair", at=[6, 6], stair=dict(STEPS, risers=12, turn="left", winders=9, nosing=0.09)))
        refused(self, model, "less than the tread length", element("IfcStair", at=[6, 6], stair=dict(STEPS, nosing=0.28)))

    def test_the_ends_of_the_rails(self):
        """start and end of a railing along a stair: down to the tread or the floor above, out to the flight's side, or open (P-1645)."""
        for schema in SCHEMAS:
            for turn in ({}, {"turn": "left", "first": 4}):
                with self.subTest("%s %s" % (schema, turn)):
                    model = house(schema)
                    rails = lambda **ends: element("IfcRailing", storey=None, part_of="new-1", railing=dict({"path": None, "height": 0.9, "rail": 0.04, "sides": "both", "inset": 0.06}, **ends))  # noqa: E731
                    cs = run(model, element("IfcStair", at=[0, 0], stair=dict(STEPS, **turn)), rails(), rails(start="floor", end="wall"))
                    plain, ended = ([i.Directrix for i in next(r for r in cs.refs[k].Representation.Representations if r.RepresentationIdentifier == "Body").Items if i.is_a("IfcSweptDiskSolid")]
                                    for k in ("new-2", "new-3"))
                    at = lambda line: [[c * cs.scale for c in p.Coordinates] for p in line.Points]  # noqa: E731
                    self.assertEqual((len(plain), len(ended)), (2, 2))
                    for a, b in zip(map(at, plain), map(at, ended)):
                        self.assertEqual(len(b), len(a) + 2)
                        self.assertEqual(b[1:-1], a)
                        self.assertAlmostEqual(math.dist(b[0], b[1]), 0.88, 6)
                        self.assertEqual(b[0][:2], b[1][:2])
                        self.assertAlmostEqual(math.dist(b[-1], b[-2]), 0.06, 6)
                        self.assertAlmostEqual(b[-1][2], b[-2][2], 9)
                    self.assertAlmostEqual(math.dist(at(ended[0])[-1], at(ended[1])[-1]), STEPS["width"], 6, "at the flight's two sides")
                    self.assertEqual(rule_errors(model), [])
        model = house("IFC4")
        for words, rl in (("wall or floor or open", {"path": None, "start": "up"}), ("at least 0.01 m", {"path": None, "inset": 0, "end": "wall"}), ("with path null", {"path": [[0, 0], [1, 0]], "end": "floor"}),
                          ("ends in railing.wall", {"path": [[0, 0], [1, 0]], "wall": {"start": "wall"}, "end": "floor"})):
            refused(self, model, words, element("IfcStair", at=[0, 0], stair=STEPS), element("IfcRailing", storey=None if rl["path"] is None else "Plan 1", part_of="new-1" if rl["path"] is None else None, railing=rl))

    def test_a_railing_read_and_changed(self):
        """get_parameters reads a railing along a stair as it was made, edit_element changes it, and it follows its stair (P-1774, 1.93.0)."""
        def shape_of(e):
            return sorted(tuple(round(c, 4) for c in v) for v in measure(e)[1])
        full = {"path": None, "height": 1.0, "rail": 0.04, "spacing": 0.9, "panel": None, "sides": "both", "inset": 0.06, "start": "open", "end": "open"}
        stairs = [{}, {"turn": "left", "first": 4}, {"turn": "right", "angle": 90, "first": 4, "winders": 3}, {"spiral": {"inner_radius": 0.1, "angle": 270, "column": None}, "tread_length": None}]
        for schema in SCHEMAS:
            for n, turn in enumerate(stairs if schema == "IFC4" else stairs[:1]):
                for change in ({"start": "floor", "end": "wall"}, {"sides": "left", "end": "floor", "panel": 0.02}, {"sides": "right", "height": 0.9, "spacing": 0.6}):
                    with self.subTest(schema, stair=n, change=change):
                        model = house(schema)
                        rail = lambda **more: element("IfcRailing", storey=None, part_of="new-1", railing=dict(full, **more))  # noqa: E731
                        cs = run(model, element("IfcStair", at=[1, 2], stair=dict(STEPS, **turn)), rail(), rail(**change))
                        stair, a, b = (cs.refs["new-%d" % k] for k in (1, 2, 3))
                        got = core._ChangeSet(model).parameters(b)
                        self.assertEqual((got["kind"], got["stair"]), ("stair_railing", stair.id()))
                        want = dict(full, **change)
                        self.assertEqual({k: got["railing"][k] for k in want if k not in ("path", "spacing")}, {k: v for k, v in want.items() if k not in ("path", "spacing")})
                        self.assertLessEqual(got["railing"]["spacing"], want["spacing"] + 1e-4)
                        edit(model, a, railing=change)
                        self.assertEqual(shape_of(a), shape_of(b))
                        self.assertEqual(quantity(a, "Length"), quantity(b, "Length"))
                        edit(model, b, railing={"sides": "both", "start": "open", "end": "open", "panel": 0, "height": 1.0, "spacing": 0.9})
                        same = run(model, element("IfcRailing", storey=None, part_of=stair.GlobalId, railing=full)).refs["new-1"]
                        self.assertEqual(shape_of(b), shape_of(same))
                        self.assertEqual(rule_errors(model), [])
        model = house("IFC4")
        cs = run(model, element("IfcStair", at=[0, 0], stair=STEPS), element("IfcRailing", storey=None, part_of="new-1", railing=dict(full, start="floor", end="wall")))
        stair, a = cs.refs["new-1"], cs.refs["new-2"]
        read = core._ChangeSet(model).parameters(a)["railing"]  # its spacing is what its posts show, not what was asked for
        cs = run(model, {"tool": "edit_element", "id": stair.GlobalId, "width": 1.4, "stair": {"risers": 10, "riser_height": 0.18}})
        self.assertFalse(any("keeps its shape" in n for n in cs.notes), cs.notes)
        new = run(model, element("IfcRailing", storey=None, part_of=stair.GlobalId, railing=dict(read, path=None))).refs["new-1"]
        self.assertEqual(shape_of(a), shape_of(new))
        for words, rl in (("not path", {"path": [[0, 0], [1, 0]]}), ("what changes", {}), ("wall or floor or open", {"end": "up"}), ("half the flight", {"inset": 0.9})):
            refused(self, model, words, {"tool": "edit_element", "id": a.GlobalId, "railing": rl})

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
                self.assertEqual([x.ContainedInStructure[0].RelatingStructure.Name for x in (unit, basin, tap)], ["Plan 1"] * 3)
                near(self, spans(basin), ((1.95, 2.25), (2.05, 2.35), (0.8, 0.9)))
                run(model, {"tool": "transform_elements", "ids": [unit.GlobalId], "dx": 1, "dy": 0, "dz": 0})
                near(self, spans(basin), ((2.95, 3.25), (2.05, 2.35), (0.8, 0.9)))
                self.assertEqual(rule_errors(model), [])
        refused(self, house("IFC2X3"), "nested_in needs IFC4", element("IfcSanitaryTerminal", storey=None, nested_in="new-1", at=[0, 0]))


BOX = [wall([0, 0], [6, 0]), wall([6, 0], [6, 4]), wall([6, 4], [0, 4]), wall([0, 4], [0, 0])]  # 5.8 by 3.8 m inside
SPACES = {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [1, 1], "name": "Bath"}], "height": 2.7}


class FinishTest(unittest.TestCase):
    def room(self, schema, *more):
        model = house(schema)
        cs = run(model, *BOX, {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "fill": None},
                 {"tool": "create_opening", "wall_id": "new-3", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"}, SPACES, *more)
        return model, cs

    def test_a_room_s_walls(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = self.room(schema, {"tool": "create_coverings", "ids": ["new-7"], "predefined_type": "CLADDING", "thickness": 0.02, "name": "Tiles"})
                space, tiles = cs.refs["new-7"], cs.refs["new-8"]
                gross, holes = 2 * (5.8 + 3.8) * 2.7, 0.9 * 2.1 + 1.2 * 1.2
                self.assertAlmostEqual(quantity(tiles, "GrossArea"), gross, 4)
                self.assertAlmostEqual(quantity(tiles, "NetArea"), gross - holes, 4)
                corners = 4 * 0.02 * 0.02 * 2.7  # the mitred corners, which two faces share
                self.assertAlmostEqual(measure(tiles)[0], (gross - holes) * 0.02 - corners, 4)
                near(self, spans(tiles), ((0.1, 5.9), (0.1, 3.9), (0, 2.7)))
                self.assertEqual((tiles.PredefinedType, core.ChangeSet(model).covered_space(tiles)), ("CLADDING", space))
                self.assertEqual(rule_errors(model), [])
                # the room grows, and the finish with it
                run(model, edit_wall(cs.refs["new-1"], [0, 0], [7, 0]), edit_wall(cs.refs["new-2"], [7, 0], [7, 4]), edit_wall(cs.refs["new-3"], [7, 4], [0, 4]),
                    {"tool": "update_coverings", "ids": [space.GlobalId]})
                near(self, spans(tiles)[:2], ((0.1, 6.9), (0.1, 3.9)))
                self.assertAlmostEqual(quantity(tiles, "GrossArea"), gross + 2 * 2.7, 4)

    def test_height_and_ceiling(self):
        model, cs = self.room("IFC4", {"tool": "create_coverings", "ids": ["new-7"], "predefined_type": "CEILING", "thickness": 0.05, "height": 2.4},
                              {"tool": "create_coverings", "ids": ["new-7"], "predefined_type": "CLADDING", "thickness": 0.02},
                              {"tool": "create_coverings", "ids": ["new-7"], "predefined_type": "CLADDING", "thickness": 0.01, "base": 1, "height": 1})
        near(self, spans(cs.refs["new-9"])[2:], ((0, 2.4),))
        near(self, spans(cs.refs["new-10"])[2:], ((1, 2),))
        space = cs.refs["new-7"].GlobalId
        refused(self, model, "leave side null", {"tool": "create_coverings", "ids": [space], "predefined_type": "CLADDING", "thickness": 0.02, "side": "left"})
        refused(self, model, "and the room from 0 to 2.4 m", {"tool": "create_coverings", "ids": [space], "predefined_type": "CLADDING", "thickness": 0.02, "height": 2.6})

    def test_a_wall_that_ends_in_the_room(self):
        """It is finished on both sides and round its end."""
        model = house("IFC4")
        cs = run(model, *BOX, wall([3, 0], [3, 2], thickness=0.1), SPACES, {"tool": "create_coverings", "ids": ["new-6"], "predefined_type": "CLADDING", "thickness": 0.02})
        self.assertAlmostEqual(quantity(cs.refs["new-7"], "NetArea"), (2 * (5.8 + 3.8) + 2 * 1.9) * 2.7, 4)


def edit_wall(e, start, end):
    return {"tool": "edit_element", "id": e.GlobalId, "start": start, "end": end}


class StairWellTest(unittest.TestCase):
    SLAB = {"tool": "create_slab", "storey": "Plan 1", "outline": [[-3, -3], [9, -3], [9, 9], [-3, 9]], "thickness": 0.2}

    def test_from_the_clear_height(self):
        for schema in SCHEMAS:
            for turn, begins in ((None, 0.68), (90, 0.68), (180, 0.0)):
                with self.subTest("%s %s" % (schema, turn)):
                    model = house(schema)
                    st = {"risers": 16, "riser_height": 0.175, "tread_length": 0.28, "width": 1.0}
                    if turn:
                        st.update(turn="left", angle=turn)
                    cs = run(model, element("IfcStair", at=[1, 1], stair=st), dict(self.SLAB, top=2.8),
                             {"tool": "create_slab_opening", "slab_id": "new-2", "stair": "new-1", "clear_height": 2.0, "margin": 0.05})
                    slab, hole = cs.refs["new-2"], cs.refs["new-3"]
                    x, y, _ = spans(hole)
                    self.assertAlmostEqual(x[0], 1 + begins, 4)
                    if turn is None:
                        near(self, (x, y), ((1 + begins, 1 + 15 * 0.28), (0.45, 1.55)))
                        self.assertAlmostEqual(12 * 12 - quantity(slab, "NetArea"), (15 * 0.28 - begins) * 1.1, 3)
                    self.assertTrue(any("begins 0.68 m from the first riser" in n for n in cs.notes), cs.notes)
                    self.assertEqual(rule_errors(model), [])

    def test_refusals(self):
        model = house("IFC4")
        cs = run(model, element("IfcStair", at=[1, 1], stair=STEPS), dict(self.SLAB, top=4.2))
        stair, slab = cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
        well = {"tool": "create_slab_opening", "slab_id": slab, "stair": stair, "clear_height": 2}
        refused(self, model, "needs no opening", well)
        refused(self, model, "clear_height is required", dict(well, clear_height=None))
        refused(self, model, "leave outline", dict(well, at=[0, 0]))
        refused(self, model, "give stair too", dict(well, stair=None))


class EarthTest(unittest.TestCase):
    """A slope of 1:10 along x, 20 by 20 m, cut to a level."""
    GROUND = {"tool": "create_terrain", "grid": {"origin": [0, 0], "step": 2, "rows": [[0.2 * x for x in range(11)]] * 11}}
    PAD = [[5, 5], [15, 5], [15, 15], [5, 15]]

    def test_volumes(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                works = True if schema.startswith("IFC4X3") else None
                cs = run(model, self.GROUND, {"tool": "cut_terrain", "id": "new-1", "outline": self.PAD, "level": 1.0, "margin": 0.01, "earthworks": works})
                # 10 m of slope from 0.5 to 1.5: half is a wedge of 5 by 10 by 0.5 / 2
                note = next(n for n in cs.notes if "takes" in n)
                self.assertIn("takes 12.5", note)
                self.assertIn("fills 12.5", note)
                if works:
                    cut, fill = model.by_type("IfcEarthworksCut")[0], model.by_type("IfcEarthworksFill")[0]
                    self.assertEqual(cut.VoidsElements[0].RelatingBuildingElement, cs.refs["new-1"])
                    self.assertAlmostEqual(quantity(cut, "UndisturbedVolume"), 12.5, 1)
                    self.assertAlmostEqual(quantity(fill, "CompactedVolume"), 12.5, 1)
                    measure(cs.refs["new-1"])
                    run(model, {"tool": "cut_terrain", "id": cs.refs["new-1"].GlobalId, "outline": [[1, 1], [3, 1], [3, 3], [1, 3]], "level": 0, "earthworks": True})
                    self.assertEqual(len(model.by_type("IfcEarthworksCut")), 2)
                self.assertEqual(rule_errors(model), [])

    def test_exact_between_surfaces(self):
        """The volumes are those between the two surfaces, whatever the band is."""
        model = house("IFC4")
        cs = run(model, self.GROUND)
        ground = cs.refs["new-1"]

        def under():
            _, _, points, triangles, _ = core.ChangeSet(model).terrain_of(ground)
            total = 0.0
            for t in triangles:
                a, b, c = (points[i] for i in t)
                total += abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 6 * (a[2] + b[2] + c[2])
            return total * cs.scale ** 3
        for more in ({"slope": 0.5}, {"margin": 2}, {}):
            before = under()
            cs2 = core.ChangeSet(model)
            seen, measured = [], cs2.earth_volumes
            cs2.earth_volumes = lambda *a: seen.append(measured(*a)) or seen[-1]
            cs2.apply([dict({"tool": "cut_terrain", "id": ground.GlobalId, "outline": self.PAD, "level": 0.6 + 0.3 * len(more)}, **more)])
            self.assertAlmostEqual(under() - before, seen[0][1] - seen[0][0], 3)

    def test_refusals(self):
        old, new = house("IFC4"), house("IFC4X3_ADD2")
        for model, words, more in ((old, "earthworks needs IFC 4.3", {"level": 1}), (new, "give level too", {})):
            refused(self, model, words, self.GROUND, dict({"tool": "cut_terrain", "id": "new-1", "outline": self.PAD, "earthworks": True}, **more))


class LeaderTest(unittest.TestCase):
    def test_a_leader_line(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                line = [[2, 2, 1.2], [2.5, 2.5, 1.2], [3, 2.5, 1.2]]
                label = {"text": "Oak", "position": [2, 2, 1.2], "extent": [0.6, 0.2]}
                plan = {"tool": "create_drawing", "name": "Plan", "target_view": "PLAN_VIEW", "target_scale": 50, "storey": "Plan 1",
                        "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [1, 0, 0]}, "volume": {"width": 8, "height": 6, "near": 0, "far": 1.2},
                        "labels": [dict(label, leader=line), label]}
                e = run(model, plan).refs["new-1"]

                def labels():
                    return core.ChangeSet(model).drawing_facts(e)["labels"]
                self.assertEqual(labels()[0]["leader"], line)
                self.assertNotIn("leader", labels()[1])
                self.assertEqual(rule_errors(model), [])
                # the drawing turned: the line stays where it is
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [0, 1, 0]}})
                near(self, labels()[0]["leader"], line)
                run(model, {"tool": "update_drawing", "id": e.GlobalId, "labels": [label, dict(label, leader=line[:2])]})
                self.assertEqual([x.get("leader") for x in labels()], [None, line[:2]])
                self.assertEqual(len(model.by_type("IfcGeometricCurveSet")), 1)
                for bad in ([[0, 0, 0]], [[0, 0, 0], [0, 0, 0]], [[0, 0], [1, 1]], [[k, 0, 0] for k in range(21)]):
                    refused(self, model, "leader", dict(plan, name="B", labels=[dict(label, leader=bad)]))


class PictureTest(unittest.TestCase):
    LAY = {"tool": "set_surface_texture", "id": "new-1", "image": "bilder/orto foto.jpg", "extent": {"origin": [0, 0], "width": 40, "height": 20}}

    def uv(self, e):
        """{point in the plan: [u, v]} of the surface."""
        item = e.Representation.Representations[0].Items[0]
        got = item.HasTextures[0]
        return {tuple(round(c * 1.0, 6) for c in item.Coordinates.CoordList[i - 1]): got.TexCoords.TexCoordsList[j - 1]
                for t, k in zip(item.CoordIndex, got.TexCoordIndex) for i, j in zip(t, k)}

    def test_on_a_terrain(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, EarthTest.GROUND, self.LAY)
                e, s = cs.refs["new-1"], cs.scale
                image = model.by_type("IfcImageTexture")[0]
                self.assertEqual(image.URLReference, "bilder/orto%20foto.jpg")
                self.assertEqual(rule_errors(model), [])
                for cut in (None, {"tool": "cut_terrain", "id": e.GlobalId, "outline": EarthTest.PAD, "level": 1.0, "margin": 0.5}):
                    if cut:
                        run(model, cut)
                    for p, (u, v) in self.uv(e).items():
                        self.assertAlmostEqual(u, p[0] * s / 40, 5)
                        self.assertAlmostEqual(v, p[1] * s / 20, 5)
                    self.assertEqual(len(model.by_type("IfcIndexedTriangleTextureMap")), 1)
                    self.assertEqual(len(model.by_type("IfcImageTexture")), 1)
                    self.assertEqual(rule_errors(model), [])
                run(model, dict(self.LAY, id=e.GlobalId, extent=None, coordinates=[[0.5, 0.5]] * len(e.Representation.Representations[0].Items[0].Coordinates.CoordList), repeat=True))
                self.assertTrue(model.by_type("IfcImageTexture")[0].RepeatS)
                run(model, {"tool": "set_surface_texture", "id": e.GlobalId, "remove": True})
                for cls in ("IfcImageTexture", "IfcTextureVertexList", "IfcStyledItem", "IfcSurfaceStyle", "IfcIndexedTriangleTextureMap"):
                    self.assertEqual(len(model.by_type(cls)), 0, cls)

    def test_refused(self):
        model = house("IFC4")
        for bad in ("http://x.se/a.jpg", "data:image/png;base64,AA", "../a.jpg", "a/../../b.png", "/a.png", "C:\\a.png", "%2e%2e/a.png", "file:a.png", "a.svg", "", "a//b.png"):
            with self.subTest(bad):
                refused(self, model, "image", EarthTest.GROUND, dict(self.LAY, image=bad))
        refused(self, model, "beside the surface", EarthTest.GROUND, dict(self.LAY, extent={"origin": [100, 0], "width": 5, "height": 5}))
        refused(self, model, "give extent", EarthTest.GROUND, dict(self.LAY, extent=None))
        refused(self, model, "one for each point", EarthTest.GROUND, dict(self.LAY, extent=None, coordinates=[[0, 0]] * 3))
        refused(self, model, "one triangulated surface", BOX[0], self.LAY)
        refused(self, house("IFC2X3"), "IFC2X3 has no texture map", BOX[0], self.LAY)

    def test_a_copy_keeps_its_parts_and_looks(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                e = run(model, element("IfcStairFlight", at=[0, 0], stair=dict(STEPS, tread_thickness=0.04, riser_thickness=0.02))).refs["new-1"]
                items = e.Representation.Representations[0].Items
                style = model.createIfcSurfaceStyle("Oak", "BOTH", [model.create_entity("IfcSurfaceStyleShading", SurfaceColour=model.createIfcColourRgb(None, 0.5, 0.4, 0.3))])
                model.createIfcStyledItem(items[0], [model.createIfcPresentationStyleAssignment([style])] if schema == "IFC2X3" else [style], None)
                cs = run(model, {"tool": "set_shape_aspect", "id": e.GlobalId, "name": "Treads", "items": list(range(1, 8))}, {"tool": "copy_elements", "ids": [e.GlobalId], "dx": 3, "dy": 0, "dz": 0})
                new = cs.refs["new-1"]
                aspect, = new.Representation.HasShapeAspects
                self.assertEqual((aspect.Name, [i.id() for i in aspect.ShapeRepresentations[0].Items]), ("Treads", [i.id() for i in new.Representation.Representations[0].Items[:7]]))
                self.assertEqual(len(new.Representation.Representations[0].Items[0].StyledByItem), 1) if schema != "IFC2X3" else None
                self.assertEqual(len(e.Representation.HasShapeAspects), 1)
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "delete_elements", "ids": [e.GlobalId], "confirm": True})
                self.assertEqual(len(model.by_type("IfcShapeAspect")), 1)


class ClassDescriptionTest(unittest.TestCase):
    def test_descriptions(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                put = {"tool": "set_classification", "ids": ["new-1"], "system": "House classes", "code": "W1", "name": "Outer wall",
                       "system_description": "Used under the office's licence", "description": "A wall toward the open air"}
                cs = run(model, BOX[0], put)
                self.assertEqual(rule_errors(model), [])
                if schema == "IFC2X3":
                    self.assertTrue(any("no description of a classification" in n for n in cs.notes), cs.notes)
                    continue
                system, ref = model.by_type("IfcClassification")[0], model.by_type("IfcClassificationReference")[0]
                self.assertEqual((system.Description, ref.Description), (put["system_description"], put["description"]))
                cs = run(model, dict(put, ids=[model.by_type("IfcWall")[0].GlobalId], description="Another", system_description=None))
                self.assertEqual((system.Description, ref.Description, len(model.by_type("IfcClassificationReference"))), (put["system_description"], "Another", 1))
                self.assertTrue(any("is replaced" in n for n in cs.notes))


class PlanSymbolTest(unittest.TestCase):
    def curves(self, e):
        """The symbol's curves in metres in the door's coordinates, through its map."""
        cs = core.ChangeSet(e.file if hasattr(e.file, "by_type") else e.wrapped_data.file)
        rep, = cs.plan_reps(e)
        item, = rep.Items
        if item.is_a("IfcMappedItem"):
            rep = item.MappingSource.MappedRepresentation
        self.assertEqual((rep.RepresentationType, rep.ContextOfItems.ContextType, rep.ContextOfItems.TargetView), ("GeometricCurveSet", "Plan", "PLAN_VIEW"))
        return [[(round(x * cs.scale, 4), round(y * cs.scale, 4)) for x, y in pts] for pts in cs.symbol_points(rep)]

    def test_symbols_follow(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, *BOX, {"tool": "define_type", "kind": "door", "name": "D1", "operation": "SINGLE_SWING_LEFT", "width": 0.9, "height": 2.1},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": "new-5"}, {"tool": "create_opening", "wall_id": "new-3", "offset": 1, "type": "new-5"},
                         {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"},
                         {"tool": "create_plan_symbols"})
                kind, door, other, window = (cs.refs["new-%d" % n] for n in (5, 6, 7, 8))
                got = self.curves(door)
                d, r = got[2][0][1], 0.9 - 2 * got[0][1][0]
                hinge = got[0][1][0]
                self.assertEqual(got[2], [(hinge, d), (hinge, round(d + r, 4))])
                self.assertEqual((got[3][0], got[3][-1]), ((hinge, round(d + r, 4)), (round(hinge + r, 4), d)))
                self.assertEqual(len(kind.RepresentationMaps), 2)
                self.assertEqual(len(self.curves(window)), 5)
                self.assertEqual(rule_errors(model), [])
                # flipped by hand: the other hand's type has the symbol with the hinges on the right
                run(model, {"tool": "flip_fill", "ids": [door.GlobalId], "flip": "hand"})
                self.assertNotEqual(el.get_type(door), kind)
                self.assertEqual(self.curves(door)[2][0][0], round(0.9 - hinge, 4))
                self.assertEqual(self.curves(other)[2][0][0], hinge)
                run(model, {"tool": "flip_fill", "ids": [door.GlobalId, window.GlobalId], "flip": "side"})
                self.assertEqual(self.curves(door)[2][0][0], hinge)
                # the type made wider, a window made wider, a copy, and a door more
                run(model, {"tool": "edit_fill_type", "type": kind.GlobalId, "lining_depth": 0.12, "operation": "DOUBLE_DOOR_SINGLE_SWING"}, {"tool": "edit_element", "id": window.GlobalId, "width": 1.5})
                self.assertEqual(len(self.curves(other)), 6)
                self.assertEqual(max(p[0] for c in self.curves(other) for p in c), 0.9)
                self.assertAlmostEqual(self.curves(window)[1][1][0] - self.curves(window)[0][0][0], 1.5, 3)
                cs = run(model, {"tool": "copy_elements", "ids": [other.GlobalId], "dx": -2, "dy": 0, "dz": 0}, {"tool": "create_opening", "wall_id": BOXES(model)[3], "offset": 1, "type": kind.GlobalId})
                for e in (cs.refs["new-1"], cs.refs["new-2"]):
                    self.assertEqual(len(self.curves(e)), 6)
                self.assertEqual(rule_errors(model), [])
                self.assertGreater(measure(other)[0], 0)
                run(model, {"tool": "create_plan_symbols", "remove": True})
                for cls in ("IfcGeometricCurveSet",):
                    self.assertEqual(len(model.by_type(cls)), 0)
                self.assertEqual(rule_errors(model), [])

    def test_operations(self):
        """Every operation of the catalogue draws, each within reach of the opening."""
        model = house("IFC4")
        ops = [o for o in core.ChangeSet.DOOR_OPERATIONS if o != "NOTDEFINED"]  # which says no way to draw
        cs = run(model, *[{"tool": "define_type", "kind": "door", "name": o, "operation": o, "width": 1.0, "height": 2.1} for o in ops], wall([0, 0], [30, 0]),
                 *[{"tool": "create_opening", "wall_id": "new-%d" % (len(ops) + 1), "offset": 1 + 2 * i, "type": "new-%d" % (i + 1)} for i in range(len(ops))], {"tool": "create_plan_symbols"})
        counts = {o: len(self.curves(cs.refs["new-%d" % (len(ops) + 2 + i)])) for i, o in enumerate(ops)}
        self.assertEqual(counts, {"SINGLE_SWING_LEFT": 4, "SINGLE_SWING_RIGHT": 4, "DOUBLE_SWING_LEFT": 6, "DOUBLE_SWING_RIGHT": 6, "DOUBLE_DOOR_SINGLE_SWING": 6,
                                  "DOUBLE_DOOR_DOUBLE_SWING": 10, "SLIDING_TO_LEFT": 5, "SLIDING_TO_RIGHT": 5, "DOUBLE_DOOR_SLIDING": 8})

    def test_another_program_s_symbol_stays(self):
        model = house("IFC4")
        window = run(model, *BOX, {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"}).refs["new-5"]
        cs = core.ChangeSet(model)
        theirs = model.createIfcShapeRepresentation(cs.plan_annotation_context(), "Annotation", "Annotation2D", [cs.annotation_curve([(0.0, 0.0), (1.0, 0.0)])])
        window.Representation.Representations = list(window.Representation.Representations) + [theirs]
        cs = run(model, {"tool": "create_plan_symbols"}, {"tool": "edit_element", "id": window.GlobalId, "width": 1.0})
        self.assertTrue(any("another form" in n for n in cs.notes), cs.notes)
        self.assertIn(theirs, window.Representation.Representations)
        run(model, {"tool": "create_plan_symbols", "ids": [window.GlobalId], "replace": True})
        self.assertEqual(len(self.curves(window)), 5)
        plain = run(model, {"tool": "create_opening", "wall_id": BOXES(model)[0], "offset": 1, "width": 0.9, "height": 2.1, "fill": "door"}, {"tool": "create_plan_symbols"})
        self.assertTrue(any("no operation that says" in n for n in plain.notes), plain.notes)
        refused(self, model, "is no door", {"tool": "create_plan_symbols", "ids": [model.by_type("IfcWall")[0].GlobalId]})
        refused(self, house("IFC4"), "no doors or windows", {"tool": "create_plan_symbols"})


def BOXES(model):
    return [w.GlobalId for w in sorted(model.by_type("IfcWall"), key=lambda w: w.id())]


class ArrayTest(unittest.TestCase):
    POST = {"profile": "rectangle", "x": 0.1, "y": 0.1, "depth": 2}

    def places(self, model):
        return sorted(tuple(round(c[0], 3) for c in spans(e)[:2]) for e in model.by_type("IfcMember"))

    def test_a_row_in_an_assembly(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, element("IfcMember", at=[1, 1], shape=self.POST), {"tool": "create_assembly", "ids": ["new-1"], "name": "Row"},
                         {"tool": "array_elements", "ids": ["new-1"], "count": 4, "dx": 0.6, "dy": 0, "dz": 0, "assembly": "new-2"})
                row, first = cs.refs["new-2"], cs.refs["new-1"]
                self.assertEqual({k: v for k, v in core.ChangeSet(model).array_facts(row).items() if k != "ids"}, {"count": 4, "step": [0.6, 0, 0], "rows": {"count": 1, "step": None}})
                guids = {e.GlobalId for e in model.by_type("IfcMember")}
                cs = run(model, {"tool": "edit_array", "id": row.GlobalId, "count": 5, "step": [0.5, 0, 0], "rows": {"count": 2, "step": [0, 3, 0]}})
                self.assertEqual(self.places(model), sorted((round(0.95 + 0.5 * i, 3), round(0.95 + 3 * j, 3)) for i in range(5) for j in range(2)))
                self.assertLess(guids, {e.GlobalId for e in model.by_type("IfcMember")})
                self.assertEqual(len(el.get_parts(row)), 10)
                self.assertFalse(cs.refs)
                facts = core.ChangeSet(model).array_facts(row)
                self.assertEqual((facts["count"], facts["step"], facts["rows"]), (5, [0.5, 0, 0], {"count": 2, "step": [0, 3, 0]}))
                refused(self, model, "needs confirm", {"tool": "edit_array", "id": row.GlobalId, "count": 2})
                run(model, {"tool": "edit_array", "id": row.GlobalId, "count": 2, "rows": {"count": 1}, "confirm": True})
                self.assertEqual(self.places(model), [(0.95, 0.95), (1.45, 0.95)])
                self.assertIn(first, model.by_type("IfcMember"))
                self.assertEqual(rule_errors(model), [])

    def test_a_group_and_refusals(self):
        model = house("IFC4")
        cs = run(model, element("IfcMember", at=[1, 1], shape=self.POST), {"tool": "create_group", "name": "Posts", "ids": ["new-1"]})
        group = cs.refs["new-2"]
        refused(self, model, "step is required", {"tool": "edit_array", "id": group.GlobalId, "count": 3})
        run(model, {"tool": "edit_array", "id": group.GlobalId, "count": 3, "step": [1, 1, 0]})
        self.assertEqual(self.places(model), [(0.95, 0.95), (1.95, 1.95), (2.95, 2.95)])
        self.assertTrue(all(e.ContainedInStructure for e in model.by_type("IfcMember")))
        self.assertEqual(len(group.IsGroupedBy[0].RelatedObjects), 3)
        refused(self, model, "already", {"tool": "edit_array", "id": group.GlobalId, "count": 3})
        refused(self, model, "the same way", {"tool": "edit_array", "id": group.GlobalId, "rows": {"count": 2, "step": [2, 2, 0]}})
        run(model, {"tool": "transform_elements", "ids": [model.by_type("IfcMember")[1].GlobalId], "dx": 0.3, "dy": 0, "dz": 0})
        refused(self, model, "even row or grid", {"tool": "edit_array", "id": group.GlobalId, "count": 4})
        refused(self, model, "must name an assembly", {"tool": "edit_array", "id": model.by_type("IfcMember")[0].GlobalId, "count": 4})


class LandingNoteTest(unittest.TestCase):
    def test_no_note_for_a_landing(self):
        shape = {"profile": "rectangle", "x": 1, "y": 1, "depth": 0.2}
        cs = run(house("IFC4"), element("IfcStair", predefined_type="TWO_STRAIGHT_RUN_STAIR", at=[1, 1]),
                 element("IfcSlab", storey=None, predefined_type="LANDING", part_of="new-1", at=[1, 1], z=1.4, shape=shape))
        self.assertEqual((cs.refs["new-2"].PredefinedType, [n for n in cs.notes if "create_slab" in n]), ("LANDING", []))
        cs = run(house("IFC4"), element("IfcSlab", predefined_type="LANDING", at=[1, 1], shape=shape))
        self.assertTrue([n for n in cs.notes if "create_slab" in n], "a slab by itself still gets the hint")


class TurningStairTest(unittest.TestCase):
    """Spiral stairs and stairs that wind through their turn."""

    FIELDS = {"risers": 16, "riser_height": 0.175, "tread_length": 0.26, "thickness": 0.2, "landing": None}
    WINDING = dict(FIELDS, width=1.0, turn="left", winders=3, first=5)
    SPIRAL = dict(FIELDS, tread_length=None, width=0.9, turn="right", tread_thickness=0.05, spiral={"inner_radius": 0.15, "angle": 390, "column": 0.15})

    def flight(self, cs, stair):
        return next(p for p in cs.parts_of(stair) if p.is_a("IfcStairFlight"))

    def test_spiral(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, element("IfcStair", at=[6, 6], rotation=30, name="S", stair=self.SPIRAL),
                         element("IfcRailing", storey=None, part_of="new-1", railing={"path": None, "height": 0.9, "sides": "left"}))
                stair, rail = cs.refs["new-1"], cs.refs["new-2"]
                flight, column = self.flight(cs, stair), next(p for p in cs.parts_of(stair) if p.is_a("IfcColumn"))
                self.assertEqual(stair.ShapeType if schema == "IFC2X3" else stair.PredefinedType, "SPIRAL_STAIR")
                volume = 15 * 0.05 * math.pi * (1.05 ** 2 - 0.15 ** 2) * 26 / 360
                self.assertAlmostEqual(quantity(flight, "GrossVolume"), volume, 6)
                self.assertAlmostEqual(measure(flight)[0], volume, 3)
                near(self, spans(column), ((5.85, 6.15), (5.85, 6.15), (0, 2.8)), 2)
                self.assertAlmostEqual(spans(rail)[2][1], 2.8 + 0.9, 2)
                self.assertEqual(rule_errors(model), [])
                # The foot: turning right, the centre lies to the right of the way it rises at 30 degrees.
                walk = cs.turning_walk(cs.turning_of(stair)["plan"], 0.0)[0]
                self.assertAlmostEqual(walk[0][1], 0.6)
                again = core.ChangeSet(model)
                self.assertEqual(again.stair_frame(stair)["stair"]["spiral"], {"inner_radius": 0.15, "angle": 390.0, "column": 0.15})
                self.assertAlmostEqual(again.stair_facts(stair)["run"], math.radians(390) * 0.6, 5)
                ids = (flight.GlobalId, column.GlobalId)
                edit(model, stair, stair={"spiral": {"angle": 330}, "tread_thickness": 0}, width=1.1)
                after = core.ChangeSet(model)
                self.assertEqual((flight.GlobalId, column.GlobalId), ids)
                now = after.stair_frame(stair)
                self.assertEqual((now["stair"]["spiral"]["angle"], round(now["width"], 6), "tread_thickness" in now["stair"]), (330.0, 1.1, False))
                self.assertAlmostEqual(quantity(flight, "GrossVolume"), measure(flight)[0], 2)
                self.assertEqual(rule_errors(model), [])

    def test_winders(self):
        for schema in SCHEMAS:
            for more, form in (({}, "QUARTER_WINDING_STAIR"), ({"angle": 180, "winders": 6, "turn": "right", "tread_thickness": 0.04, "landing": 1.0}, "HALF_WINDING_STAIR"), ({"first": 1}, "QUARTER_WINDING_STAIR")):
                with self.subTest(schema, form=form, more=more):
                    model = house(schema)
                    cs = run(model, element("IfcStair", at=[1, 1], name="S", stair=dict(self.WINDING, **more)),
                             element("IfcRailing", storey=None, part_of="new-1", railing={"path": None, "height": 0.9, "panel": 0.02}))
                    stair = cs.refs["new-1"]
                    flight = self.flight(cs, stair)
                    self.assertEqual(stair.ShapeType if schema == "IFC2X3" else stair.PredefinedType, form)
                    self.assertAlmostEqual(quantity(flight, "GrossVolume"), measure(flight)[0], 6)
                    near(self, spans(flight)[2:], ((0.135 if "landing" in more else 0.0, 2.625),))
                    if not more:  # four treads, the square, and eight treads less one riser to the left of it
                        near(self, spans(flight)[:2], ((1.0, 1 + 4 * 0.26 + 1.0), (0.5, 1.5 + 8 * 0.26)))
                    self.assertAlmostEqual(spans(cs.refs["new-2"])[2][1], 3.7, 2)
                    self.assertEqual(rule_errors(model), [])
                    st = core.ChangeSet(model).stair_frame(stair)["stair"]
                    self.assertEqual((st["winders"], st["first"], st["angle"], st["landing"]), (more.get("winders", 3), more.get("first", 5), more.get("angle", 90), more.get("landing")))

    def test_more_turns(self):
        """1.153.0: a stair that winds through two and three quarter turns."""
        turn = lambda way, first, k=3: {"turn": way, "first": first, "winders": k}  # noqa: E731
        # what is made, its form, and where the top ends for steps of 0.26 and a width of 1.0 (from [1, 1], upwards along x)
        cases = (({"first": 4, "more_turns": [turn("left", 4)]}, "TWO_QUARTER_WINDING_STAIR", (-1, 0)),
                 ({"first": 4, "more_turns": [turn("right", 1)]}, "TWO_QUARTER_WINDING_STAIR", (1, 0)),
                 ({"first": 3, "turn": "right", "tread_thickness": 0.04, "nosing": 0.03, "more_turns": [turn("right", 3, 4)]}, "TWO_QUARTER_WINDING_STAIR", (-1, 0)),
                 ({"first": 2, "more_turns": [turn("left", 2), turn("left", 3)]}, "THREE_QUARTER_WINDING_STAIR", (0, -1)),
                 ({"first": 2, "tread_thickness": 0.04, "more_turns": [turn("right", 2), turn("left", 2, 2)]}, "THREE_QUARTER_WINDING_STAIR", (0, 1)))
        for schema in SCHEMAS:
            for more, form, heading in cases:
                with self.subTest(schema, more=more):
                    model = house(schema)
                    cs = run(model, element("IfcStair", at=[1, 1], name="S", stair=dict(self.WINDING, **more)),
                             element("IfcRailing", storey=None, part_of="new-1", railing={"path": None, "height": 0.9, "sides": "left"}))
                    stair = cs.refs["new-1"]
                    flight = self.flight(cs, stair)
                    self.assertEqual(stair.ShapeType if schema == "IFC2X3" else stair.PredefinedType, form)
                    self.assertAlmostEqual(quantity(flight, "GrossVolume"), measure(flight)[0], 5)
                    self.assertAlmostEqual(spans(flight)[2][1], 2.625, 3)
                    self.assertAlmostEqual(spans(cs.refs["new-2"])[2][1], 3.7, 2)
                    self.assertEqual(rule_errors(model), [])
                    again = core.ChangeSet(model)
                    st = again.stair_frame(stair)["stair"]
                    given = dict(self.WINDING, **more)
                    self.assertEqual({k: st[k] for k in ("turn", "first", "winders", "more_turns")}, {k: given[k] for k in ("turn", "first", "winders", "more_turns")})
                    plan = again.turning_of(stair)["plan"]
                    near(self, (again.turning_top(plan)[2:],), (heading,))
                    ks = [plan["k"]] + [m[2] for m in plan["more"]]
                    self.assertAlmostEqual(again.stair_facts(stair)["run"], (15 - sum(ks)) * 0.26 + len(ks) * math.pi / 4, 5)

    def test_more_turns_edited(self):
        model = house("IFC4X3_ADD2")
        cs = run(model, element("IfcStair", at=[4, 4], name="S", stair=dict(self.WINDING, first=None, more_turns=[{"turn": "left", "winders": 3}])))
        stair = cs.refs["new-1"]
        st = core.ChangeSet(model).stair_frame(stair)["stair"]
        self.assertEqual((st["first"], st["more_turns"][0]["first"]), (3, 4), "nine straight steps and the last riser, evenly")
        ident = self.flight(cs, stair).GlobalId
        steps = (({"more_turns": [{"turn": "right", "first": 2, "winders": 4}]}, "TWO_QUARTER_WINDING_STAIR", 1), ({"risers": 18, "riser_height": None}, "TWO_QUARTER_WINDING_STAIR", 1),
                 ({"more_turns": []}, "QUARTER_WINDING_STAIR", 0), ({"more_turns": [{"turn": "left", "winders": 3}, {"turn": "left", "winders": 3}]}, "THREE_QUARTER_WINDING_STAIR", 2),
                 ({"winders": 0}, "QUARTER_TURN_STAIR", 0), ({"winders": 3, "more_turns": [{"turn": "left", "winders": 3}]}, "TWO_QUARTER_WINDING_STAIR", 1),
                 ({"turn": "straight"}, "STRAIGHT_RUN_STAIR", 0))
        for fields, form, many in steps:
            with self.subTest(form, fields=fields):
                edit(model, stair, stair=fields)
                f = core.ChangeSet(model).stair_frame(stair)
                self.assertEqual((stair.PredefinedType, len(f["stair"].get("more_turns") or [])), (form, many))
                self.assertIn(ident, [p.GlobalId for p in f["flights"]])
                self.assertEqual(rule_errors(model), [])

    def test_a_winding_flight_of_a_stair(self):
        """1.153.0: a flight that winds, with a landing and a straight flight after it in the same stair."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                own = dict(self.WINDING, risers=9, first=3)
                own.pop("landing")
                cs = run(model, element("IfcStair", at=None, predefined_type="NOTDEFINED", name="S"), element("IfcStairFlight", storey=None, part_of="new-1", at=[1, 1], name="F", stair=own))
                flight = cs.refs["new-2"]
                self.assertEqual("WINDER" if schema == "IFC2X3" else flight.PredefinedType, "WINDER")
                self.assertAlmostEqual(quantity(flight, "GrossVolume"), measure(flight)[0], 6)
                near(self, spans(flight), ((1.0, 1 + 2 * 0.26 + 1.0), (0.5, 1.5 + 3 * 0.26), (0.0, 8 * 0.175)))
                self.assertEqual(rule_errors(model), [])

    def test_more_turns_refused(self):
        model = house("IFC4")
        turn = {"turn": "left", "first": 3, "winders": 3}
        for more, words in (({"more_turns": [dict(turn, first=1)]}, "are a half turn"), ({"more_turns": [turn] * 3}, "one or two turns after the first"),
                            ({"more_turns": [turn], "angle": 180, "winders": 6}, "follow a quarter turn"), ({"more_turns": [turn], "winders": None}, "the turns after one that winds"),
                            ({"more_turns": [dict(turn, turn="straight")]}, "must be left or right"), ({"more_turns": [dict(turn, winders=1)]}, "a whole number from 2 to"),
                            ({"more_turns": [dict(turn, first=9)]}, "and it has 16")):
            with self.subTest(words):
                refused(self, model, words, element("IfcStair", at=[1, 1], stair=dict(self.WINDING, **more)))

    def test_one_form_becomes_another(self):
        model = house("IFC4X3_ADD2")
        cs = run(model, element("IfcStair", at=[4, 4], rotation=90, name="S", stair=dict(self.FIELDS, width=1.0)))
        stair = cs.refs["new-1"]
        flight = self.flight(cs, stair).GlobalId
        steps = (({"turn": "left"}, "QUARTER_TURN_STAIR"), ({"winders": 3}, "QUARTER_WINDING_STAIR"), ({"angle": 180, "winders": 6}, "HALF_WINDING_STAIR"), ({"winders": 0}, "HALF_TURN_STAIR"),
                 ({"spiral": {"inner_radius": 0.5}}, "SPIRAL_STAIR"), ({"spiral": {"column": 0.1}, "tread_length": 0.28}, "SPIRAL_STAIR"), ({"winders": 4, "turn": "right"}, "QUARTER_WINDING_STAIR"), ({"turn": "straight"}, "STRAIGHT_RUN_STAIR"))
        for fields, form in steps:
            with self.subTest(form, fields=fields):
                edit(model, stair, stair=fields)
                f = core.ChangeSet(model).stair_frame(stair)
                self.assertEqual(stair.PredefinedType, form)
                self.assertIn(flight, [p.GlobalId for p in f["flights"]])
                self.assertEqual(rule_errors(model), [])
                if form == "SPIRAL_STAIR":
                    near(self, (tuple(f["start"]),), ((3.0, 4.0),))  # its foot stays at [4, 4], and it turns left
                    column = next((p for p in cs.parts_of(stair) if p.is_a("IfcColumn")), None)
                    self.assertEqual(column is not None, "column" in fields["spiral"])
        near(self, (tuple(f["start"]),), ((4.0, 4.0),))
        self.assertEqual([p.is_a() for p in cs.parts_of(stair)], ["IfcStairFlight"], "no column and no landing is left")
        self.assertNotIn("WalkingLineOffset", {k for k, v in (el.get_pset(stair, "Pset_StairCommon") or {}).items() if v is not None})

    def test_opening(self):
        model = house("IFC4")
        cs = run(model, element("IfcStair", at=[5, 5], name="S", stair=dict(self.SPIRAL, landing=None)),
                 {"tool": "create_slab", "storey": "Plan 1", "outline": [[1, 1], [9, 1], [9, 9], [1, 9]], "thickness": 0.2, "top": 2.8, "name": "Upper"},
                 {"tool": "create_slab_opening", "slab_id": "new-2", "outline": None, "at": None, "width": None, "length": None, "depth": None, "side": None, "name": "Well", "stair": "new-1", "clear_height": 2.0, "margin": 0.05})
        (x0, x1), (y0, y1) = spans(cs.refs["new-3"])[:2]
        self.assertTrue(3.85 < x0 < 5 < x1 < 6.15 and 3.85 < y0 and y1 < 6.15 and x1 - x0 > 1.0, (x0, x1, y0, y1))

    def test_refused(self):
        model = house("IFC4")
        for more, words in (({"spiral": {"inner_radius": 0.1, "angle": 360}}, "one of stair.spiral.angle and stair.tread_length"),
                            ({"tread_length": None, "spiral": {"inner_radius": 0.1, "angle": 360, "column": 0.2}}, "at most the inner radius"),
                            ({"tread_length": None, "spiral": {"inner_radius": 0.1, "angle": 1000}}, "each step at most 60"),
                            ({"spiral": {"inner_radius": 0.1, "outer_radius": 0.9}}, "is not outer_radius - inner_radius"),
                            ({"spiral": {"inner_radius": 0.1}, "winders": 3, "turn": "left"}, "every step of a spiral winds"),
                            ({"winders": 3}, "wind through a turn"), ({"winders": 3, "turn": "left", "angle": 180}, "from 4 to"),
                            ({"winders": 3, "turn": "left", "first": 6}, "from 1 to 5"),
                            ({"winders": 3, "turn": "left", "stringers": {"thickness": 0.05}}, "without risers between them and stringers")):
            with self.subTest(words):
                refused(self, model, words, element("IfcStair", at=[1, 1], stair=dict(self.FIELDS, risers=8, width=1.0, **more)))
        refused(self, model, "is made with its stair", element("IfcStairFlight", at=[1, 1], stair=dict(self.FIELDS, width=1.0, spiral={"inner_radius": 0.1})))
        refused(self, model, "predefined_type that or null", element("IfcStair", at=[1, 1], predefined_type="STRAIGHT_RUN_STAIR", stair=self.WINDING))


if __name__ == "__main__":
    unittest.main()
