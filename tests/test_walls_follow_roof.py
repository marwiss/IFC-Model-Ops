# SPDX-License-Identifier: AGPL-3.0-or-later
"""The walls that extend_walls connected to a roof follow it when edit_element changes the roof (1.158.0)."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402
from test_rows_asked import RING, SCHEMAS, named  # noqa: E402

LSHAPE = [[0, 0], [8, 0], [8, 4], [4, 4], [4, 8], [0, 8]]


def house(schema, ring=RING, **roof):
    """Walls joined in the corners, a window in the first, under a roof they are all fitted to."""
    model = base_model(schema)
    pairs = list(zip(ring, ring[1:]))
    refs = ["new-%d" % (i + 1) for i in range(len(pairs))]
    core.ChangeSet(model).apply(
        [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        + [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W%d" % i} for i, (a, b) in enumerate(pairs)]
        + [{"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Win"},
           dict({"tool": "create_roof", "storey": "Plan 1", "outline": ring[:-1], "shape": "gable", "pitch": 27, "overhang": 0.4, "thickness": 0.2, "base": 2.6, "direction": 0, "name": "Roof"}, **roof)])
    walls = [named(model, "W%d" % i).GlobalId for i in range(len(refs))]
    core.ChangeSet(model).apply([{"tool": "extend_walls", "ids": walls, "to": model.by_type("IfcRoof")[0].GlobalId}])
    return model


def run(model, *ops):
    change = core.ChangeSet(model)
    change.apply(list(ops))
    return change.notes


def roof_edit(model, **fields):
    return dict({"tool": "edit_element", "id": model.by_type("IfcRoof")[0].GlobalId}, **fields)


def gaps(model):
    """The walls that are not cut as the roof is now."""
    change, roof = core.ChangeSet(model), model.by_type("IfcRoof")[0]
    faces = change.roof_faces(roof)
    return [w.Name for w, own in change.walls_under(roof) if not change.under_roof(w, own, roof, faces)]


def kept(model):
    """What the walls keep: their ids, openings, joins and connections, by GlobalId."""
    return {(e.is_a(), e.GlobalId) for c in ("IfcWall", "IfcOpeningElement", "IfcWindow", "IfcRelConnectsElements", "IfcRelVoidsElement") for e in model.by_type(c)}


class WallsFollowRoofTest(unittest.TestCase):
    def test_pitch_and_base(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                self.assertEqual(gaps(model), [])
                was, errors = kept(model), rule_errors(model)
                for fields in ({"pitch": 30}, {"base": 2.8}, {"pitch": 24, "base": 2.7}):
                    notes = " ".join(run(model, roof_edit(model, **fields)))
                    self.assertIn("'W3' follow roof", notes)
                    self.assertNotIn("keep the shape", notes)
                    self.assertEqual(gaps(model), [])
                    self.assertEqual(len(was), len(kept(model)))
                    self.assertEqual(kept(model), was)
                self.assertEqual(rule_errors(model), errors)

    def test_outline_with_a_valley(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema, LSHAPE + LSHAPE[:1], shape="hip", direction=None)
                self.assertEqual(gaps(model), [])
                self.assertIn("follow roof", " ".join(run(model, roof_edit(model, pitch=33))))
                self.assertEqual(gaps(model), [])

    def test_only_what_the_change_reaches(self):
        """A wider overhang moves no underside, so the walls are not touched or told of."""
        model = house("IFC4")
        before = {w.id(): str([str(x) for x in model.traverse(w)]) for w in model.by_type("IfcWall")}
        self.assertEqual([n for n in run(model, roof_edit(model, overhang=0.6)) if "follow" in n], [])
        self.assertEqual({w.id(): str([str(x) for x in model.traverse(w)]) for w in model.by_type("IfcWall")}, before)

    def test_own_top(self):
        """A wall with a level top of its own below the roof keeps it."""
        model = house("IFC4")
        gable = named(model, "W1")
        run(model, {"tool": "edit_element", "id": gable.GlobalId, "height": 3.0})
        run(model, roof_edit(model, pitch=30))
        self.assertAlmostEqual(core.ChangeSet(model).parameters(gable)["height"], 3.0, places=6)
        self.assertEqual(gaps(model), [])

    def test_cannot_follow(self):
        """A roof that comes down below the window's top: the wall with it keeps its shape, and the others follow."""
        model = house("IFC4")
        wall = named(model, "W0")
        notes = run(model, roof_edit(model, base=2.0))
        told = [n for n in notes if "keeps the shape" in n]
        self.assertEqual(len(told), 1, notes)
        self.assertIn("above the underside", told[0])
        self.assertIn('"extend_walls", "ids": ["%s"]' % wall.GlobalId, told[0])
        run(model, {"tool": "delete_elements", "ids": [model.by_type("IfcWindow")[0].GlobalId, model.by_type("IfcOpeningElement")[0].GlobalId], "confirm": True})
        self.assertEqual(gaps(model), ["W0"])

    def test_moved_roof(self):
        """transform_elements on the roof alone tells of the walls; with the walls it does not."""
        model = house("IFC4")
        roof, walls = model.by_type("IfcRoof")[0].GlobalId, [w.GlobalId for w in model.by_type("IfcWall")]
        up = lambda ids: {"tool": "transform_elements", "ids": ids, "dx": 0, "dy": 0, "dz": 0.3}  # noqa: E731
        self.assertEqual([n for n in run(model, up([roof] + walls)) if "the shape" in n], [])
        told = [n for n in run(model, up([roof])) if "the shape" in n]
        self.assertEqual(len(told), 1)
        self.assertIn("extend_walls", told[0])
        run(model, {"tool": "extend_walls", "ids": walls, "to": roof})
        self.assertEqual(gaps(model), [])


if __name__ == "__main__":
    unittest.main()
