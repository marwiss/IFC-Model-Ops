"""create_opening in a wall whose shape is its parts (IfcRelAggregates), as other programs write one: no body and no axis of its own (1.141.0)."""
import os
import sys
import unittest

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
import ifc_model_ops as core  # noqa: E402
import ifcopenshell.api.aggregate  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import measure  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

HOLE = {"tool": "create_opening", "offset": 1, "width": 1, "height": 1, "sill": 1, "fill": None}


class OpeningInPartsTest(unittest.TestCase):
    def wall(self, schema, end=(5, 0), nested=False):
        """A wall 0.1 + 0.2 m thick of two parts, its left face 0.25 m from its line, with nothing drawn of its own."""
        model = house(schema)
        across = (0, 1) if end[1] == 0 else (-1, 0)
        run(model, *[{"tool": "create_wall", "storey": "Plan 1", "start": [d * across[0], d * across[1]], "end": [end[0] + d * across[0], end[1] + d * across[1]], "thickness": t, "height": 3, "name": n}
                     for d, t, n in ((0, 0.1, "in"), (0.15, 0.2, "out"), (0, 0.3, "whole"))])
        by = {w.Name: w for w in model.by_type("IfcWall")}
        by["whole"].Representation = None
        if nested:  # the outer part in a part of the wall
            run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": list(end), "thickness": 0.1, "height": 3, "name": "leaf"})
            leaf = next(w for w in model.by_type("IfcWall") if w.Name == "leaf")
            leaf.Representation = None
            ifcopenshell.api.aggregate.assign_object(model, products=[by["out"]], relating_object=leaf)
            ifcopenshell.api.aggregate.assign_object(model, products=[by["in"], leaf], relating_object=by["whole"])
        else:
            ifcopenshell.api.aggregate.assign_object(model, products=[by["in"], by["out"]], relating_object=by["whole"])
        return model, {n: w.GlobalId for n, w in by.items()}

    def test_through_all_the_parts(self):
        for schema in SCHEMAS:
            for end in ((5, 0), (0, 5)):
                for nested in (False, True):
                    with self.subTest(schema, end=end, nested=nested):
                        model, ids = self.wall(schema, end, nested)
                        errors = rule_errors(model)
                        cs = run(model, dict(HOLE, wall_id=ids["whole"]))
                        self.assertAlmostEqual(measure(model.by_guid(ids["in"]))[0], (15 - 1) * 0.1, 6)
                        self.assertAlmostEqual(measure(model.by_guid(ids["out"]))[0], (15 - 1) * 0.2, 6)
                        self.assertEqual(rule_errors(model), errors)
                        self.assertEqual(len(model.by_guid(ids["whole"]).HasOpenings), 1)
                        self.assertTrue(nested or any("are from before the opening" in n for n in cs.notes), cs.notes)

    def test_a_window_in_it(self):
        model, ids = self.wall("IFC4")
        run(model, dict(HOLE, wall_id=ids["whole"], fill="window"))
        window = model.by_type("IfcWindow")[0]
        self.assertEqual(el.get_container(window).Name, "Plan 1")
        middle = core._cs_placement(window.ObjectPlacement)[3][1]
        self.assertAlmostEqual(middle, 0.1, 6)  # between the outermost faces, -0.05 and 0.25

    def test_refused(self):
        model, ids = self.wall("IFC4")
        refused(self, model, "lies outside the parts of wall", dict(HOLE, wall_id=ids["whole"], offset=6))
        refused(self, model, "lies outside the parts of wall", dict(HOLE, wall_id=ids["whole"], sill=3.5))
        whole = model.by_guid(ids["whole"])
        whole.ObjectPlacement = model.createIfcLocalPlacement(None, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, model.createIfcDirection((0.0, 1.0, 0.0))))
        refused(self, model, "do not lie along the wall's own x axis", dict(HOLE, wall_id=ids["whole"]))

    def test_a_wall_with_a_body_is_as_it_was(self):
        model = house("IFC4")
        run(model, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [5, 0], "thickness": 0.3, "height": 3, "name": "W"})
        run(model, dict(HOLE, wall_id=model.by_type("IfcWall")[0].GlobalId))
        self.assertAlmostEqual(measure(model.by_type("IfcWall")[0])[0], 14 * 0.3, 6)


if __name__ == "__main__":
    unittest.main()
