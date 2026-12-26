# SPDX-License-Identifier: AGPL-3.0-or-later
"""Falls on a slab that stands already, a slab made level, a curved wall made straight and a storey's texts cleared (edit_element,
edit_storey), 1.59.0, catalogue 1.50.0."""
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
from test_geometry import measure  # noqa: E402
from test_shapes import SCHEMAS, edit, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

OUTLINE = [[0, 0], [6, 0], [6, 4], [0, 4]]


def zs(e):
    z = [q[2] for q in measure(e)[1]]
    return min(z), max(z)


class FallsTest(unittest.TestCase):
    def test_falls_on_a_slab(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_slab", "outline": OUTLINE, "thickness": 0.3, "top": 1},
                         {"tool": "create_slab_opening", "slab_id": "new-1", "outline": [[1, 1], [2, 1], [2, 2], [1, 2]]})
                e, hole = cs.refs["new-1"], cs.refs["new-2"]
                n = len(model.by_type("IfcRoot"))
                p = edit(model, e, falls={"drains": [[4, 3]], "fall": None, "depth": 0.05, "underside": None})
                self.assertEqual((p["falls"], p["top"], p["thickness"]), ({"drains": [[4, 3]], "fall": None, "depth": 0.05, "underside": "level"}, 1, 0.3))
                self.assertEqual((zs(e), len(model.by_type("IfcRoot"))), ((0.7, 1), n))
                self.assertEqual(e.HasOpenings[0].RelatedOpeningElement, hole)
                self.assertTrue(any(q[:2] == (1.0, 1.0) for q in measure(e)[1]))
                self.assertEqual(rule_errors(model), [])
                # Its outline and thickness change with the falls kept, the drains move, and it is level again.
                p = edit(model, e, outline=[[0, 0], [8, 0], [8, 4], [0, 4]], thickness=0.4)
                self.assertEqual((p["falls"]["depth"], p["thickness"], max(q[0] for q in measure(e)[1])), (0.05, 0.4, 8))
                p = edit(model, e, falls={"drains": [[2, 3], [6, 1]], "fall": 1, "depth": None, "underside": "parallel"}, top=2)
                self.assertEqual((len(p["falls"]["drains"]), p["falls"]["underside"], p["top"]), (2, "parallel", 2))
                p = edit(model, e, name="Wet room")
                self.assertEqual(p["name"], "Wet room")
                p = edit(model, e, level=True)
                self.assertNotIn("falls", p)
                self.assertEqual((p["top"], p["thickness"], zs(e)), (2, 0.4, (1.6, 2)))
                self.assertEqual(rule_errors(model), [])
                with self.assertRaisesRegex(core.DataspatiumError, "level already"):
                    edit(model, e, level=True)
                # A sloping slab gets falls, and a slab with falls slopes.
                edit(model, e, slope={"direction": 0, "angle": 5, "rise": None, "at": None})
                p = edit(model, e, falls={"drains": [[4, 2]], "fall": 2, "depth": None, "underside": "level"})
                self.assertIn("falls", p)
                p = edit(model, e, slope={"direction": 90, "angle": 5, "rise": None, "at": None})
                self.assertEqual(p["slope"]["direction"], 90)
                self.assertEqual(rule_errors(model), [])

    def test_two_drains_that_part_a_slab_aslant(self):
        """The line midway between them meets the outline between its corners, which a later step does not take for a corner that hides the drain (1.128.0)."""
        model = house("IFC4")
        cs = run(model, {"tool": "create_slab", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.3,
                         "falls": {"drains": [[2.5, 0.8], [4.7, 2.5]], "fall": None, "depth": 0.05, "underside": "level"}})
        p = edit(model, cs.refs["new-1"], thickness=0.4)
        self.assertEqual((p["thickness"], p["falls"]["drains"]), (0.4, [[2.5, 0.8], [4.7, 2.5]]))
        self.assertEqual(rule_errors(model), [])

    def test_a_typed_slab(self):
        model = house("IFC4")
        cs = run(model, {"tool": "define_type", "kind": "slab", "name": "S", "layers": [{"material": "Concrete", "thickness": 0.2}]},
                 {"tool": "create_slab", "outline": OUTLINE, "type": "new-1"})
        e = cs.refs["new-2"]
        p = edit(model, e, falls={"drains": [[3, 2]], "fall": 1, "depth": None, "underside": None})  # refused before 1.156.0
        self.assertEqual((p["type"], p["thickness"], p["falls"]["underside"], el.get_material(e, should_inherit=False)), ("S", 0.2, "level", None))
        p = edit(model, e, falls={"drains": [[3, 2]], "fall": 1, "depth": None, "underside": "parallel"})
        self.assertEqual((p["type"], p["thickness"]), ("S", 0.2))
        for fields, why in (({"falls": p["falls"], "level": True}, "one of"), ({"falls": dict(p["falls"], drains=[[9, 9]])}, "drain")):
            with self.assertRaisesRegex(core.DataspatiumError, why):
                edit(model, e, **fields)


    def test_a_typed_slab_over_a_level_underside(self):
        """It keeps its type, whose layers are thicker than it toward the drain, is measured as it is, follows the type's layers when they change, and leaves the type's other slab as it was (1.156.1)."""
        box, layers = [[0, 0], [6, 0], [6, 4], [0, 4]], [{"material": "Felt", "thickness": 0.01}, {"material": "Insulation", "thickness": 0.2}, {"material": "Concrete", "thickness": 0.2}]
        lost = 24 * 0.05 / 3  # the pyramid down to the drain
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "define_type", "kind": "slab", "name": "S", "layers": layers}, {"tool": "define_type", "kind": "slab", "name": "T", "layers": layers[1:]},
                         {"tool": "create_slab", "outline": box, "type": "new-1"}, {"tool": "create_slab", "outline": [[x + 10, y] for x, y in box], "type": "new-1"})
                e, other, thick, thin = cs.refs["new-3"], cs.refs["new-4"], cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId
                if importlib.util.find_spec("ifc5d"):  # what measures needs it; the sets that create_slab wrote are followed without
                    run(model, {"tool": "compute_quantities", "ids": [e.GlobalId, other.GlobalId]})
                qto = lambda x: {k: v for q in el.get_psets(x, qtos_only=True).values() for k, v in q.items() if k != "id"}  # noqa: E731
                state = lambda x: (el.get_type(x).Name, el.get_material(x, should_inherit=False), round(measure(x)[0], 5), qto(x))  # noqa: E731
                before, was = state(e), state(other)

                def uneven(name, thickness):
                    got = state(e)
                    self.assertEqual(got[:2], (name, None))
                    self.assertAlmostEqual(got[2], 24 * thickness - lost, 4)
                    self.assertAlmostEqual(got[3]["GrossVolume"], got[2], 4)
                    self.assertNotIn("Width", got[3], "it is not of one thickness")
                    self.assertEqual(rule_errors(model), [])
                edit(model, e, falls={"drains": [[3, 2]], "fall": None, "depth": 0.05, "underside": "level"})
                uneven("S", 0.41)
                self.assertEqual(state(other), was)
                thicker = {"tool": "edit_type", "id": el.get_type(e).GlobalId, "layers": [layers[0], dict(layers[1], thickness=0.25), layers[2]]}
                cs = run(model, thicker)
                self.assertFalse(any("kept its body" in n for n in cs.notes), cs.notes)
                uneven("S", 0.46)
                self.assertAlmostEqual(state(other)[2], 24 * 0.46, 4)
                refused(self, model, "is not deep enough for a drain", dict(thicker, layers=[dict(layers[0], thickness=0.03)]))
                uneven("S", 0.46)
                run(model, {"tool": "layers_to_parts", "ids": [e.GlobalId], "layers": [{"layer": 1, "as": "membrane"}, {"layer": 2, "as": "insulation", "taper": True}, {"layer": 3, "as": "solid"}]})
                volumes = {el.get_material(p).Name: measure(p)[0] for p in el.get_parts(e)}
                for name, volume in (("Felt", 0.24), ("Insulation", 6 - lost), ("Concrete", 4.8)):
                    self.assertAlmostEqual(volumes[name], volume, 4, name)
                run(model, {"tool": "parts_to_layers", "ids": [e.GlobalId]})
                run(model, dict(thicker, layers=layers))
                uneven("S", 0.41)
                self.assertEqual(state(other)[2:], was[2:])
                edit(model, e, type=thin)
                uneven("T", 0.4)
                edit(model, e, type=thick)
                edit(model, e, level=True)
                got = state(e)
                self.assertEqual((got[0], got[1].is_a(), got[2], got[3]), (before[0], before[1].is_a(), before[2], before[3]))


class StraightWallTest(unittest.TestCase):
    def test_straight(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "create_wall", "start": [0, 0], "end": [6, 0], "through": [3, 1.5], "height": 3, "thickness": 0.2},
                         {"tool": "create_opening", "wall_id": "new-1", "offset": 3, "width": 1, "height": 1, "sill": 1, "fill": "window"})
                e, window = cs.refs["new-1"], cs.refs["new-2"]
                length = core._ChangeSet(model).arc_frame(e)["length"]
                with self.assertRaisesRegex(core.DataspatiumError, "not both"):
                    edit(model, e, straight=True, through=[3, 1])
                p = edit(model, e, straight=True, height=2.5)
                self.assertEqual((p["start"], p["end"], p["height"], p["thickness"]), ([0, 0], [6, 0], 2.5, 0.2))
                self.assertNotIn("through", p)
                w = core._ChangeSet(model).parameters(window)
                self.assertAlmostEqual(w["offset"] + 0.5, 3.5 / length * 6, 5)
                self.assertEqual((w["width"], w["height"], w["sill"]), (1, 1, 1))
                volume, pts = measure(e)
                self.assertAlmostEqual(volume, 6 * 0.2 * 2.5 - 0.2, 4)
                self.assertEqual((min(q[1] for q in pts), max(q[1] for q in pts)), (-0.1, 0.1))
                ys = [q[1] for q in measure(window)[1]]
                self.assertAlmostEqual(min(ys) + max(ys), 0, 4)
                self.assertAlmostEqual(next(v["Length"] for v in el.get_psets(e, qtos_only=True).values()), 6, 6)
                self.assertEqual(rule_errors(model), [])
                with self.assertRaisesRegex(core.DataspatiumError, "straight already"):
                    edit(model, e, straight=True)


class StoreyTextTest(unittest.TestCase):
    def test_cleared(self):
        model = house("IFC4")
        s, = model.by_type("IfcBuildingStorey")
        run(model, {"tool": "edit_storey", "storey": "Plan 1", "description": "Entrance", "long_name": "Ground floor"})
        run(model, {"tool": "edit_storey", "storey": "Plan 1", "description": "", "long_name": None})
        self.assertEqual((s.Description, s.LongName), (None, "Ground floor"))
        run(model, {"tool": "edit_storey", "storey": "Plan 1", "long_name": ""})
        self.assertIsNone(s.LongName)


if __name__ == "__main__":
    unittest.main()
