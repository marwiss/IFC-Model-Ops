# SPDX-License-Identifier: AGPL-3.0-or-later
"""The gap under a door's leaf, leaf_gap (1.165.0; Dataspatium's P-3041): drawn, read from the form, and kept."""
import importlib.util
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
from test_fill_parts import DOOR, WINDOW, back, drawn, hole, parts, split  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

PLAIN = {k: v for k, v in DOOR.items() if k != "lining_thickness"}
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3")


def model_of(define, schema="IFC4X3", unit="METRE"):
    """(a model with a wall and two doors or windows of a type, the type, they)."""
    model = house(schema)
    if unit != "METRE":  # what is made is drawn in millimetres
        next(u for u in model.by_type("IfcUnitAssignment")[0].Units if getattr(u, "UnitType", None) == "LENGTHUNIT").Prefix = "MILLI"
    sill = {"sill": 0.9} if define["kind"] == "window" else {}
    run(model, wall((0, 0), (8, 0)), define, hole(1, **sill), hole(4, side="right", **sill))
    fills = list(model.by_type("IfcDoor" if define["kind"] == "door" else "IfcWindow"))
    return model, el.get_type(fills[0]), fills


def solids(t):
    """The boxes of a type's body, in metres."""
    cs = core.ChangeSet(t.file)
    return [[[round(c * cs.scale, 5) + 0.0 for c in p] for p in cs.solids_box([i])] for i in t.RepresentationMaps[0].MappedRepresentation.Items]


def leaves(t):
    """(underside, top) of each leaf: what stands higher than a metre on a rectangle of its own and is not of the light above."""
    return [(b[0][2], b[1][2]) for b in solids(t) if b[1][2] - b[0][2] > 1.0 and b[0][2] < 0.4 and b[0][0] > 0.02]


def facts(t):
    return core.ChangeSet(t.file).fill_type_facts(t)


def edit(model, t, **more):
    return run(model, dict({"tool": "edit_fill_type", "type": t.GlobalId}, **more))


class LeafGapTest(unittest.TestCase):
    def test_drawn_and_read(self):
        """Only the leaf's underside differs from the door without a gap, in every schema, way of opening and threshold, and the gap is read from the form."""
        for schema in SCHEMAS:
            for way, wide in (("SINGLE_SWING_LEFT", 0.9), ("DOUBLE_SWING_RIGHT", 0.9), ("DOUBLE_DOOR_SINGLE_SWING", 1.6), ("SLIDING_TO_RIGHT", 0.9), ("DOUBLE_DOOR_SLIDING", 1.8)):
                if schema == "IFC4" and way not in ("SINGLE_SWING_LEFT", "DOUBLE_DOOR_SINGLE_SWING"):
                    continue  # drawn as in the other two
                for more, foot in (({}, 0.025), ({"threshold_thickness": 0}, 0.0), ({"threshold_thickness": 0.015, "transom_offset": 2.1, "height": 2.6, "casing_thickness": 0.07}, 0.015)):
                    with self.subTest(schema=schema, way=way, more=more):
                        step = dict(PLAIN, operation=way, width=wide, **more)
                        unit = "MILLI" if way == "SINGLE_SWING_LEFT" else "METRE"
                        held, plain, _ = model_of(step, schema, unit)  # held: an element lives as long as its file
                        model, t, _ = model_of(dict(step, leaf_gap=0.02), schema, unit)
                        self.assertEqual(facts(plain)["leaf_gap"], 0.0)
                        self.assertEqual(facts(t)["leaf_gap"], 0.02)
                        was, now = leaves(plain), leaves(t)
                        self.assertEqual(len(was), 2 if "DOUBLE_DOOR" in way else 1)
                        self.assertEqual({a for a, _ in was}, {foot})
                        self.assertEqual(now, [(round(foot + 0.02, 5), top) for _, top in was])
                        self.assertEqual(sum(a != b for a, b in zip(solids(plain), solids(t))), len(was), "the rest is as it was")
                        self.assertEqual(rule_errors(held), [])
                        self.assertEqual(rule_errors(model), [])

    def test_stays_and_goes(self):
        for schema in SCHEMAS:
            model, t, doors = model_of(PLAIN, schema)
            edit(model, t, leaf_gap=0.02)
            self.assertEqual((facts(t)["leaf_gap"], leaves(t)), (0.02, [(0.045, 2.075)]), schema)
            edit(model, t, lining_depth=0.12, operation="DOUBLE_DOOR_SINGLE_SWING")
            self.assertEqual((facts(t)["leaf_gap"], [a for a, _ in leaves(t)]), (0.02, [0.045, 0.045]))
            edit(model, t, threshold_thickness=0)  # it is measured from the floor then
            self.assertEqual((facts(t)["leaf_gap"], [a for a, _ in leaves(t)]), (0.02, [0.02, 0.02]))
            cs = edit(model, t, threshold_thickness=0.03, leaf_gap=0.1)
            self.assertEqual([a for a, _ in leaves(t)], [0.13, 0.13])
            self.assertFalse([n for n in cs.notes if "does not say" in n])
            edit(model, t, leaf_gap=0)
            self.assertEqual((facts(t)["leaf_gap"], [a for a, _ in leaves(t)]), (0.0, [0.03, 0.03]))
            self.assertEqual({d.GlobalId for d in doors}, {d.GlobalId for d in model.by_type("IfcDoor")})
            self.assertEqual(rule_errors(model), [])

    def test_the_leafs_depth_stays_in_ifc2x3(self):
        model, t, _ = model_of(PLAIN, "IFC2X3")
        edit(model, t, frame_depth=0.05)
        edit(model, t, lining_depth=0.12)
        self.assertEqual(facts(t)["frame_depth"], 0.05)

    def test_no_property_says_it(self):
        model, t, _ = model_of(dict(PLAIN, leaf_gap=0.02))
        self.assertFalse([k for values in el.get_psets(t).values() for k in values if "gap" in k.lower()])

    def test_the_other_hand_and_another_size(self):
        model, t, doors = model_of(dict(PLAIN, leaf_gap=0.02))
        run(model, {"tool": "flip_fill", "ids": [doors[0].GlobalId], "flip": "hand"})
        other = el.get_type(doors[0])
        self.assertNotEqual(other, t)
        self.assertEqual((facts(other)["leaf_gap"], leaves(other)), (0.02, leaves(t)))
        run(model, dict(PLAIN, name="Unused", leaf_gap=0.02))  # a type without doors, given another size
        new = next(x for x in model.by_type("IfcDoorType") if x.Name == "Unused")
        self.assertEqual(facts(new)["leaf_gap"], 0.02, "its lining says how large it is")
        edit(model, new, width=1.0, height=2.3, frame_depth=0.04)
        self.assertEqual((facts(new)["leaf_gap"], leaves(new)), (0.02, [(0.045, 2.275)]))

    def test_to_parts_and_back(self):
        for define in (dict(PLAIN, leaf_gap=0.02), dict(PLAIN, leaf_gap=0.015, threshold_thickness=0, operation="DOUBLE_DOOR_SINGLE_SWING", width=1.6), dict(PLAIN, leaf_gap=0.01, height=2.6, transom_offset=2.1, casing_thickness=0.08)):
            for schema in SCHEMAS[1:]:
                model, t, _ = model_of(define, schema)
                before = drawn(t)
                split(model, t)
                self.assertTrue(parts(t))
                self.assertAlmostEqual(facts(t)["leaf_gap"], define["leaf_gap"], 6)
                back(model, t)
                self.assertEqual(drawn(t), before)
                self.assertEqual(rule_errors(model), [])

    def test_a_leaf_raised_in_its_own_type(self):
        """As a door gets a gap by hand: divided, its leaf drawn 2 cm higher, and taken back without losing anything."""
        for unit in ("METRE", "MILLI"):
            model, t, _ = model_of(PLAIN, unit=unit)
            split(model, t)
            leaf = next(el.get_type(p) for p in parts(t) if p.Name == "Leaf")
            solid = core.ChangeSet(model).type_solids(leaf.GlobalId)["solids"][0]
            (x, y, z), high = solid["point"], round(solid["depth"] - 0.02, 6)
            form = {"outline": solid["outline"], "point": [x, y, z + 0.02], "x_axis": solid["x_axis"], "z_axis": solid["z_axis"], "depth": high}
            run(model, {"tool": "set_type_solids", "type": leaf.GlobalId, "solids": [form]})
            self.assertEqual(facts(t)["leaf_gap"], 0.02)
            back(model, t)
            self.assertEqual((facts(t)["leaf_gap"], leaves(t)), (0.02, [(0.045, 2.075)]))
            self.assertEqual(rule_errors(model), [])

    def test_a_form_that_does_not_say_it(self):
        model, t, _ = model_of(dict(PLAIN, leaf_gap=0.02))
        leaf = max(t.RepresentationMaps[0].MappedRepresentation.Items, key=lambda i: i.Depth)
        leaf.Depth = leaf.Depth - 0.3  # its top is not where it is drawn
        self.assertIsNone(facts(t)["leaf_gap"])
        cs = edit(model, t, frame_depth=0.04)
        self.assertTrue([n for n in cs.notes if "does not say how far its leaf is above" in n], cs.notes)
        self.assertEqual(facts(t)["leaf_gap"], 0.0)
        leaf = max(t.RepresentationMaps[0].MappedRepresentation.Items, key=lambda i: i.Depth)
        leaf.Depth = leaf.Depth - 0.3
        cs = edit(model, t, leaf_gap=0.01)  # what is given is known
        self.assertFalse([n for n in cs.notes if "does not say" in n])
        self.assertEqual(facts(t)["leaf_gap"], 0.01)

    def test_refused(self):
        model, t, _ = model_of(PLAIN)
        for gap in (-0.01, 0.11):
            refused(self, model, "leaf_gap must be 0 to 0.1 m", {"tool": "edit_fill_type", "type": t.GlobalId, "leaf_gap": gap})
        refused(self, model, "leaves nothing", dict(PLAIN, name="Low", height=0.3, threshold_thickness=0.15, leaf_gap=0.1))
        model, w, _ = model_of(WINDOW)
        refused(self, model, "a window type has no leaf_gap", {"tool": "edit_fill_type", "type": w.GlobalId, "leaf_gap": 0.02})
        self.assertNotIn("leaf_gap", facts(w))


if __name__ == "__main__":
    unittest.main()
