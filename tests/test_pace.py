# SPDX-License-Identifier: AGPL-3.0-or-later
"""What was made faster on large models in 1.98.0 gives what it gave: the shape a name is told by, the records by STEP id and the schema
check of some instances."""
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
from test_core import examples, base_model  # noqa: E402
from test_shapes import SCHEMAS, house  # noqa: E402

WALL = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3}


def told_by(rep):
    """The points of a representation as the versions 1.82.0 to 1.97.0 went through them."""
    points, left, seen = [], [rep], set()
    while left and len(points) < 400:
        x = left.pop()
        if x.id() in seen:
            continue
        seen.add(x.id())
        if x.is_a("IfcCartesianPoint"):
            points.append(x.Coordinates)
        elif x.is_a("IfcCartesianPointList"):
            points.extend(x.CoordList)
        elif not x.is_a("IfcRepresentationContext"):
            left.extend(core._ifc_instances_in(tuple(x)))
    return points


class PaceTest(unittest.TestCase):
    def test_the_points_of_a_shape(self):
        """The same points in the same order, or a chain written by an older core would not find what its steps name."""
        model = base_model()
        core.ChangeSet(model).apply(examples())
        read = 0
        for rep in model.by_type("IfcShapeRepresentation"):
            points = []
            core._ifc_shape_points(rep, points)
            self.assertEqual(points, told_by(rep), rep)
            read += len(points)
        self.assertGreater(read, 1000)

    def test_the_records_by_step_id(self):
        made = core._Created()
        for i, name in ((1, "a"), (2, "b"), (1, "c")):
            made.append({"id": i, "name": name})
        self.assertEqual([r["name"] for r in made.of(1)], ["a", "c"])
        self.assertFalse(made.of(3))
        del made[1:]
        self.assertEqual((made, [r["name"] for r in made.of(1)], list(made.of(2))), ([{"id": 1, "name": "a"}], ["a"], []))
        cs = core.ChangeSet(house("IFC4"))
        cs.created = [{"id": 7}]
        self.assertEqual(list(cs.created.of(7)), [{"id": 7}])

    def test_what_goes_leaves_each_relationship_once(self):
        """delete_elements takes what goes out of a relationship's list in one go (leave_lists, 1.109.0): the file is the one it was when each
        object was taken out for itself, and the list of a storey's elements is written once."""
        def left(cs):
            out = {}
            for e in cs.m:
                own = [sorted(x.id() for x in v) if e.is_a("IfcRelationship") and not e.is_a("IfcRelNests") and isinstance(v, tuple) and v and hasattr(v[0], "id") else str(v) for v in tuple(e)]
                out[e.id()] = (e.is_a(), own)
            return out
        import ifcopenshell
        for schema in SCHEMAS:
            model = house(schema)
            core.ChangeSet(model).apply([WALL, {**WALL, "start": [0, 5], "end": [6, 5]}, {"tool": "create_opening", "wall_id": "new-1", "fill": "door", "offset": 1, "width": 1, "height": 2},
                                         {"tool": "create_group", "ids": ["new-1", "new-2"], "name": "G"}])
            text = model.to_string()
            walls, storey = [w.GlobalId for w in model.by_type("IfcWall")], model.by_type("IfcBuildingStorey")[0].GlobalId
            for ids, more in ((walls[:1], {}), (walls[1:], {}), (walls, {}), ([storey], {"contents": "delete"}), (walls[:1] + [storey], {"contents": "delete"})):
                with self.subTest(schema=schema, n=len(ids), **more):
                    files = []
                    for each in (True, False):
                        cs = core.ChangeSet(ifcopenshell.file.from_string(text))
                        if each:
                            cs.leave_lists = lambda gone: None
                        cs.apply([{"tool": "delete_elements", "ids": ids, "confirm": True, **more}])
                        files.append((left(cs), cs.deleted, cs.notes))
                    self.assertEqual(*files)

    def test_the_check_of_some_instances(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = core.ChangeSet(model)
                cs.apply([WALL, {**WALL, "start": [0, 5], "end": [6, 5]}])
                a, b = (cs.refs["new-%d" % n] for n in (1, 2))
                ids = [r["id"] for r in cs.created]
                self.assertEqual((cs.findings(), cs.findings(ids=ids), cs.findings(ids=[])), (([], 0),) * 3)
                point = a.ObjectPlacement.RelativePlacement.Location
                point.Coordinates = ()
                whole = cs.findings()
                self.assertGreater(whole[1], 0)
                self.assertEqual(cs.findings(ids=[point.id(), 10 ** 9]), whole)
                self.assertEqual(cs.findings(ids=[b.id()]), ([], 0), "the fault lies outside what is checked")
                point.Coordinates = (0.0, 0.0, 0.0)
                b.GlobalId = a.GlobalId
                self.assertEqual(cs.findings(ids=[a.id()])[1], 1, "a GlobalId is held to the whole model")
                self.assertEqual(len(list(model)), len({e.id() for e in model}), "the model is itself again")
                self.assertGreater(len(list(model)), 10)


if __name__ == "__main__":
    unittest.main()
