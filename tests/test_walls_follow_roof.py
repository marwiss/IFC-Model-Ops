# SPDX-License-Identifier: AGPL-3.0-or-later
"""The walls that extend_walls connected to a roof (1.158.0) or a slab (1.159.0) follow it when it changes or moves."""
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
    return [w.Name for w, own in change.walls_under(roof) if not change.is_under(w, own, roof, faces)]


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
        """transform_elements on the roof alone takes the walls along in height; with the walls, before or after, nothing more is done."""
        up = lambda ids, z=0.3: {"tool": "transform_elements", "ids": ids, "dx": 0, "dy": 0, "dz": z}  # noqa: E731
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                roof, walls = model.by_type("IfcRoof")[0].GlobalId, [w.GlobalId for w in model.by_type("IfcWall")]
                was = kept(model)
                high = lambda: max(core.ChangeSet(model).parameters(w)["height"] for w in model.by_type("IfcWall"))  # noqa: E731
                before = high()
                for ops in ([up([roof] + walls)], [up([roof]), up(walls)], [up(walls), up([roof])]):
                    self.assertEqual([n for n in run(model, *ops) if "follow" in n or "the shape" in n], [])
                    self.assertAlmostEqual(high(), before, places=5)
                self.assertIn("follow roof", " ".join(run(model, up([roof]))))
                self.assertAlmostEqual(high(), before + 0.3, places=5)
                self.assertEqual((gaps(model), kept(model)), ([], was))

    def test_moved_away(self):
        """A roof moved from over its walls leaves them, with a note."""
        model = house("IFC4")
        told = [n for n in run(model, {"tool": "transform_elements", "ids": [model.by_type("IfcRoof")[0].GlobalId], "dx": 40, "dy": 0, "dz": 0}) if "the shape" in n]
        self.assertTrue(told and "does not stand under roof" in told[0], told)


def storey(schema):
    """Four walls under a slab they are extended to, a window in the first."""
    model = base_model(schema)
    core.ChangeSet(model).apply(
        [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}]
        + [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.4, "name": "W%d" % i} for i, (a, b) in enumerate(zip(RING, RING[1:]))]
        + [{"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Win"},
           {"tool": "create_slab", "storey": "Plan 2", "outline": RING[:-1], "thickness": 0.25, "name": "Slab"},
           {"tool": "extend_walls", "ids": ["new-1", "new-2", "new-3", "new-4"], "to": "new-6"}])
    return model


def heights(model):
    return [core.ChangeSet(model).parameters(w)["height"] for w in sorted(model.by_type("IfcWall"), key=lambda w: w.Name)]


class WallsFollowSlabTest(unittest.TestCase):
    def test_changes_and_moves(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = storey(schema)
                slab, was, errors = named(model, "Slab", "IfcSlab").GlobalId, kept(model), rule_errors(model)
                self.assertEqual(heights(model), [2.75] * 4)
                for op, want in (({"tool": "edit_element", "id": slab, "thickness": 0.3}, 2.7), ({"tool": "edit_element", "id": slab, "top": 0.1}, 2.8),
                                 ({"tool": "transform_elements", "ids": [slab], "dx": 0, "dy": 0, "dz": -0.2}, 2.6)):
                    self.assertIn("follow slab", " ".join(run(model, op)))
                    self.assertEqual(heights(model), [want] * 4)
                    self.assertEqual(kept(model), was)
                self.assertEqual([n for n in run(model, {"tool": "edit_element", "id": slab, "name": "Floor"}) if "follow" in n], [])
                self.assertEqual(rule_errors(model), errors)

    def test_own_height_and_none(self):
        """A lower top of its own stays, also one the same change set gives; a slab that comes down below the window leaves that wall; a slab made to slope says why."""
        model = storey("IFC4")
        slab, w1, w2 = named(model, "Slab", "IfcSlab").GlobalId, named(model, "W1").GlobalId, named(model, "W2").GlobalId
        down = lambda z: {"tool": "transform_elements", "ids": [slab], "dx": 0, "dy": 0, "dz": z}  # noqa: E731
        run(model, {"tool": "edit_element", "id": w1, "height": 2.2})
        run(model, down(0.1), {"tool": "edit_element", "id": w2, "height": 2.3})
        self.assertEqual(heights(model), [2.85, 2.2, 2.3, 2.85])
        notes = run(model, down(-0.95))
        self.assertEqual(heights(model), [2.85, 1.9, 1.9, 1.9])
        self.assertTrue(any("'W0' keeps the shape it had under slab" in n and "extend_walls" in n for n in notes), notes)
        notes = run(model, {"tool": "edit_element", "id": slab, "slope": {"direction": 0, "angle": 5, "rise": None, "at": None}})
        self.assertTrue(any("keep the shape they had under slab" in n for n in notes), notes)

    def test_type(self):
        """Another type, and other layers of the type, make the slab thicker, and the walls follow."""
        model = storey("IFC4")
        slab = named(model, "Slab", "IfcSlab").GlobalId
        layers = lambda t: [{"material": "Concrete", "thickness": t, "category": None, "role": None}]  # noqa: E731
        run(model, {"tool": "define_type", "kind": "slab", "name": "S", "predefined_type": None, "layers": layers(0.35)}, {"tool": "edit_element", "id": slab, "type": "new-1"})
        self.assertEqual(heights(model), [2.65] * 4)
        run(model, {"tool": "edit_type", "id": model.by_type("IfcSlabType")[0].GlobalId, "layers": layers(0.2)})
        self.assertEqual(heights(model), [2.8] * 4)


if __name__ == "__main__":
    unittest.main()
