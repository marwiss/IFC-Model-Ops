# SPDX-License-Identifier: AGPL-3.0-or-later
"""What was made faster on large models in 1.98.0 gives what it gave: the shape a name is told by, the records by STEP id and the schema
check of some instances."""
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

    def test_a_dense_shape_goes_with_its_faces(self):
        """The file is the one it was when each face was removed with its product (take_faces, 1.114.0), and with defer write gives the same
        file, whether the bodies are the product's own, styled or shared with another."""
        import ifcopenshell
        import tempfile

        def brep(m, n=40):
            ring = [[m.create_entity("IfcCartesianPoint", (math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n), z)) for i in range(n)] for z in (0.0, 1.0)]
            face = lambda p: m.create_entity("IfcFace", [m.create_entity("IfcFaceOuterBound", m.create_entity("IfcPolyLoop", p), True)])  # noqa: E731
            sides = [face([ring[0][i], ring[0][(i + 1) % n], ring[1][(i + 1) % n], ring[1][i]]) for i in range(n)]
            return m.create_entity("IfcFacetedBrep", m.create_entity("IfcClosedShell", [face(ring[0][::-1]), face(ring[1])] + sides))

        def written(m, ids, **more):
            cs = core.ChangeSet(ifcopenshell.file.from_string(m), **more)
            if not more:
                cs.take_faces = lambda gone: []
            for i in ids:  # a step each
                cs.apply([{"tool": "delete_elements", "ids": [i], "confirm": True}])
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "x.ifc")
                cs.write(path)
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            return text[text.index("DATA;"):], len(list(cs.m)), text.count("\n#")
        for schema in SCHEMAS:
            model = house(schema)
            cs = core.ChangeSet(model)
            cs.apply([dict(WALL, start=[0, 5 * i], end=[6, 5 * i]) for i in range(5)] + [{"tool": "set_properties", "ids": ["new-1", "new-2", "new-4"], "pset": "Own", "properties": {"A": 1.5, "B": "b"}}])
            walls = [cs.refs["new-%d" % (i + 1)] for i in range(5)]
            bodies = [next(r for r in w.Representation.Representations if r.RepresentationIdentifier == "Body") for w in walls]
            for r in bodies:
                r.RepresentationType, r.Items = "Brep", [brep(model)]
            color = model.create_entity("IfcSurfaceStyle", "Red", "BOTH", [model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0))])
            style = color if schema != "IFC2X3" else model.create_entity("IfcPresentationStyleAssignment", [color])
            model.create_entity("IfcStyledItem", bodies[0].Items[0], [style])
            model.create_entity("IfcStyledItem", bodies[1].Items[0].Outer.CfsFaces[3], [style])  # a face with a colour of its own
            bodies[2].Items[0].Outer.CfsFaces[4].Bounds[0].Bound.Polygon = bodies[4].Items[0].Outer.CfsFaces[4].Bounds[0].Bound.Polygon  # shared points
            text, going = model.to_string(), [w.GlobalId for w in walls[:4]]
            for ids in ([going[0]], [going[3]], going, going[::-1]):
                with self.subTest(schema=schema, n=len(ids), first=ids[0] == going[0]):
                    before, now, deferred = written(text, ids), written(text, ids, defer=False), written(text, ids, defer=True)
                    self.assertEqual(before[0], now[0])
                    self.assertEqual(before[0], deferred[0])
                    self.assertGreater(deferred[1], deferred[2] + 150, "the faces are still in the model")
                    self.assertEqual(now[1], now[2])

    def test_every_example_written_with_what_is_left_loose(self):
        """The catalogue's examples applied with defer and written by the change set give the instances that they give without it (their order is
        IfcOpenShell's, which goes through sets)."""
        import ifcopenshell
        import re
        import tempfile
        files, start = [], base_model().to_string()
        for defer in (False, True):
            cs = core.ChangeSet(ifcopenshell.file.from_string(start), changeset_id="x", defer=defer)
            cs.apply(examples())
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "x.ifc")
                cs.write(path)
                with open(path, encoding="utf-8") as fh:
                    files.append(sorted(re.sub(r"'[0-9A-Za-z_$]{22}'|'20[-0-9]+T[0-9:]+'", "''", re.sub(r"#\d+", "#", x)) for x in fh.read().splitlines() if x[:1] == "#" and "IFCOWNERHISTORY" not in x))
        self.assertEqual(*files)

    def test_a_block_of_the_file_without_what_is_loose(self):
        data = b"DATA;\n#1=A(#3);\n#2=B();\n#3=C('#2=');\n#7=D();\n#8=E();\nENDSEC;\n"
        for loose, left in (((2,), b"DATA;\n#1=A(#3);\n#3=C('#2=');\n#7=D();\n#8=E();\nENDSEC;\n"), ((1, 2), b"DATA;\n#3=C('#2=');\n#7=D();\n#8=E();\nENDSEC;\n"),
                            ((1, 2, 3, 7, 8), b"DATA;\nENDSEC;\n"), ((8,), b"DATA;\n#1=A(#3);\n#2=B();\n#3=C('#2=');\n#7=D();\nENDSEC;\n"), ((9,), data)):
            table = bytearray(10)
            for i in loose:
                table[i] = 1
            kept, n = core.ChangeSet.without_loose(data, table)
            self.assertEqual((b"".join(kept), n), (left, len(loose) if loose != (9,) else 0))
        self.assertEqual(core.ChangeSet.without_loose(b"#2=B();\n#1=A();\n#3=C();\n", bytearray(b"\0\1\1\1")), (None, 0))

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
