# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of follow (1.77.0): the walls joined to one that is moved, or whose end is, go with it, each along its own line, so that corners
stay closed and rooms whole, in IFC2X3, IFC4 and IFC 4.3.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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
from test_core import rule_errors  # noqa: E402
from test_geometry import SCHEMAS, made, measure, quantities, wall  # noqa: E402

# A house 6 by 4 m with a wall across its middle, 3 m from the left, which ends against the lower and the upper wall.
HOUSE = [wall([0, 0], [6, 0]), wall([6, 0], [6, 4]), wall([6, 4], [0, 4]), wall([0, 4], [0, 0]), wall([3, 0], [3, 4], thickness=0.1)]


class FollowTest(unittest.TestCase):
    def step(self, model, op):
        cs = core.ChangeSet(model)
        cs.apply([op])
        self.assertEqual(rule_errors(model), [])
        return cs

    @staticmethod
    def lines(cs, model, walls):
        return [[tuple(round(c, 6) + 0.0 for c in cs.wall_frame(w)[k]) for k in ("start", "end")] for w in walls]

    def house(self, schema, more=()):
        model, cs = made(HOUSE + list(more), schema)
        return model, [cs.refs["new-%d" % i] for i in range(1, 6)], cs

    def test_a_wall_moved(self):
        """The upper wall 1 m up: the sides and the inner wall reach it, the volumes are those of a house drawn so, and the rooms are fitted."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, w, _ = self.house(schema, [{"tool": "create_spaces", "storey": "Plan 1"}, {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1, "height": 1, "sill": 1}])
                cs = self.step(model, {"tool": "transform_elements", "ids": [w[2].GlobalId], "dx": 0.5, "dy": 1, "dz": 0, "follow": True})
                self.assertEqual(self.lines(cs, model, w), [[(0, 0), (6, 0)], [(6, 0), (6, 5)], [(6, 5), (0, 5)], [(0, 5), (0, 0)], [(3, 0), (3, 5)]], "it moves across itself alone")
                high = [wall([0, 0], [6, 0]), wall([6, 0], [6, 5]), wall([6, 5], [0, 5]), wall([0, 5], [0, 0]), wall([3, 0], [3, 5], thickness=0.1)]
                drawn, other = made(high + [{"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1, "height": 1, "sill": 1}], schema)
                self.assertEqual([round(measure(x)[0], 5) for x in w], [round(measure(other.refs["new-%d" % i])[0], 5) for i in range(1, 6)])
                self.assertEqual([round(quantities(s)["NetFloorArea"], 3) for s in model.by_type("IfcSpace")], [round(2.85 * 4.8, 3)] * 2)
                self.assertEqual(len(model.by_type("IfcRelConnectsPathElements")), len(drawn.by_type("IfcRelConnectsPathElements")))
                self.assertFalse(any("Joined" in n or "left as drawn" in n for n in cs.notes), cs.notes)

    def test_without(self):
        model, w, _ = self.house("IFC4")
        cs = self.step(model, {"tool": "transform_elements", "ids": [w[2].GlobalId], "dx": 0, "dy": 1, "dz": 0})
        self.assertEqual(self.lines(cs, model, w[1:2]), [[(6, 0), (6, 4)]])

    def test_walls_moved_together(self):
        """Two walls and the corner between them; and a wall that ends in walls that stay is held by their lines."""
        model, w, _ = self.house("IFC4X3_ADD2")
        cs = self.step(model, {"tool": "transform_elements", "ids": [w[1].GlobalId, w[2].GlobalId], "dx": 1, "dy": 0.5, "dz": 0, "follow": True})
        self.assertEqual(self.lines(cs, model, w), [[(0, 0), (7, 0)], [(7, 0), (7, 4.5)], [(7, 4.5), (0, 4.5)], [(0, 4.5), (0, 0)], [(3, 0), (3, 4.5)]])
        cs = self.step(model, {"tool": "transform_elements", "ids": [w[4].GlobalId], "dx": 1, "dy": 0.3, "dz": 0, "follow": True})
        self.assertEqual(self.lines(cs, model, w[4:]), [[(4, 0), (4, 4.5)]])
        for op, words in (({"dx": 0, "dy": 1}, "only move along itself"), ({"ids": [w[2].GlobalId], "dx": 0, "dy": -4.6}, "nothing would be left")):
            with self.assertRaisesRegex(core.DataspatiumError, words):
                core.ChangeSet(model).apply([{"tool": "transform_elements", "ids": [w[4].GlobalId], "dz": 0, "follow": True, **op}])

    def test_drawn_in_the_same_step(self):
        """Walls the change set has just drawn follow as those of the file."""
        _, w, cs = self.house("IFC4", [{"tool": "transform_elements", "ids": ["new-1"], "dx": 0, "dy": -1, "dz": 0, "follow": True}])
        self.assertEqual(self.lines(cs, None, w), [[(0, -1), (6, -1)], [(6, -1), (6, 4)], [(6, 4), (0, 4)], [(0, 4), (0, -1)], [(3, -1), (3, 4)]])

    def test_the_same_twice(self):
        """Joins made for a step and undone by the next get the GlobalIds that the change set's id gives, the same each time it is applied."""
        import ifcopenshell
        text = made([], "IFC4")[0].to_string()
        steps = HOUSE + [{"tool": "transform_elements", "ids": ["new-1"], "dx": 0, "dy": -1, "dz": 0, "follow": True}]
        files = []
        for _ in range(2):
            model = ifcopenshell.file.from_string(text)
            cs = core.ChangeSet(model, "the same twice")
            cs.apply([dict(x) for x in steps])
            derived = {g for _, _, g in cs.derived}
            self.assertTrue(all(r.GlobalId in derived for r in model.by_type("IfcRelConnectsPathElements")))
            files.append(model.to_string())
        self.assertEqual(*files)

    def test_an_end(self):
        """An end drawn out along its wall takes the corner's wall with it; one taken elsewhere takes the corner."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, w, _ = self.house(schema)
                cs = self.step(model, {"tool": "edit_element", "id": w[0].GlobalId, "end": [7, 0], "follow": True, "height": 2.5})
                self.assertEqual(self.lines(cs, model, w), [[(0, 0), (7, 0)], [(7, 0), (7, 4)], [(7, 4), (0, 4)], [(0, 4), (0, 0)], [(3, 0), (3, 4)]])
                self.assertAlmostEqual(cs.wall_frame(w[0])["height"], 2.5)
                cs = self.step(model, {"tool": "edit_element", "id": w[2].GlobalId, "start": [7, 6], "follow": True})
                self.assertEqual(self.lines(cs, model, w), [[(0, 0), (7, 0)], [(7, 0), (7, 6)], [(7, 6), (0, 4)], [(0, 4), (0, 0)], [(3, 0), (3, round(4 + 3 * 2 / 7, 6))]])
                cs = self.step(model, {"tool": "edit_element", "id": w[2].GlobalId, "height": 2, "follow": True})
                self.assertTrue(any("follow takes along" in n for n in cs.notes))


if __name__ == "__main__":
    unittest.main()
