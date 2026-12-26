# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for what copies are to each other (1.66.0): elements copied together keep the relationships the originals have to each other.

    python tests/test_copies.py -v
"""

import importlib.util
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.placement as placement  # noqa: E402

import ifc_model_ops as core  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_shapes import SCHEMAS, house, run  # noqa: E402


def wall(name, start, end, **fields):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": start, "end": end, "thickness": 0.2, "height": 3, "name": name}, **fields)


def between(model, ids):
    """The relationships that connect elements of ids, as (class, description, connection types, sorted names)."""
    out = []
    for r in model.by_type("IfcRelConnectsElements"):
        a, b = r.RelatingElement, r.RelatedElement
        if a.id() in ids and b.id() in ids:
            out.append((r.is_a(), r.Description, tuple(sorted((x.Name, t) for x, t in ((a, getattr(r, "RelatingConnectionType", None)),
                                                                                       (b, getattr(r, "RelatedConnectionType", None)))))))
    return sorted(out, key=str)


ROOM = [wall("W1", [0, 0], [6, 0]), wall("W2", [6, 0], [6, 4]), wall("W3", [6, 4], [0, 4]), wall("W4", [0, 4], [0, 0]),
        {"tool": "create_spaces", "storey": None, "rooms": None, "height": 2.5, "default_name": "Room {n}"}]


class CopiesTest(unittest.TestCase):
    def pair(self, schema, joint):
        model = house(schema)
        cs = run(model, wall("A", [0, 0], [4, 0]), wall("B", [4, 0], [4, 3]))
        ids = [cs.refs["new-1"].id(), cs.refs["new-2"].id()]
        run(model, {"tool": "join_walls", "ids": ids, "join": joint})
        return model, ids

    def test_joints(self):
        """Walls kept apart stay apart in their copies, and a mitre or a butt joint is one there too."""
        for schema in SCHEMAS:
            for joint in ("none", "mitre", "butt"):
                with self.subTest("%s %s" % (schema, joint)):
                    model, ids = self.pair(schema, joint)
                    was = between(model, ids)
                    self.assertTrue(was)
                    cs = run(model, {"tool": "copy_elements", "ids": ids, "dx": 10, "dy": 0, "dz": 0})
                    self.assertEqual(between(model, [cs.refs["new-1"].id(), cs.refs["new-2"].id()]), was)
                    self.assertEqual(between(model, ids), was)
                    self.assertEqual(rule_errors(model), [])

    def test_arrays(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, ids = self.pair(schema, "none")
                was = between(model, ids)
                run(model, {"tool": "array_elements", "ids": ids, "count": 3, "dx": 0, "dy": 10, "dz": 0, "assembly": None})
                walls = model.by_type("IfcWall")
                self.assertEqual(len(walls), 6)
                self.assertEqual(between(model, [w.id() for w in walls]), sorted(was * 3, key=str))

    def test_buildings(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, ids = self.pair(schema, "none")
                was = between(model, ids)
                building = model.by_type("IfcBuilding")[0]
                run(model, {"tool": "copy_building", "id": building.GlobalId, "at": [30, 0], "name": "Copy"})
                self.assertEqual(between(model, [w.id() for w in model.by_type("IfcWall")]), sorted(was * 2, key=str))

    def test_coverings(self):
        """A room copied with its walls, its flooring and a cladding: each covering's copy covers the copy of what the original covers."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, *ROOM)
                space, walls = model.by_type("IfcSpace")[0], model.by_type("IfcWall")
                run(model, {"tool": "create_coverings", "ids": [space.GlobalId], "predefined_type": "FLOORING", "thickness": 0.02, "name": "F"},
                    {"tool": "create_coverings", "ids": [walls[0].GlobalId], "predefined_type": "CLADDING", "thickness": 0.02, "side": "right", "name": "C"})
                given = [space] + list(walls) + list(model.by_type("IfcCovering"))
                cs = run(model, {"tool": "copy_elements", "ids": [x.GlobalId for x in given], "dx": 20, "dy": 0, "dz": 0})
                copy = {e.id(): cs.refs["new-%d" % (i + 1)] for i, e in enumerate(given)}
                self.assertEqual(len(model.by_type("IfcCovering")), 4)

                def hosts(c):
                    held = [r.RelatingBuildingElement for r in model.by_type("IfcRelCoversBldgElements") if c in r.RelatedCoverings]
                    held += [r.RelatedSpace if schema == "IFC2X3" else r.RelatingSpace for r in model.by_type("IfcRelCoversSpaces") if c in r.RelatedCoverings]
                    return held + [x for x in (el.get_container(c, should_get_direct=True), el.get_aggregate(c)) if x is not None and not x.is_a("IfcBuildingStorey")]
                for c in given[-2:]:
                    self.assertTrue(hosts(c))
                    self.assertEqual([x.id() for x in hosts(copy[c.id()])], [copy[x.id()].id() for x in hosts(c)], c.Name)
                    a, b = ((getattr(placement, "get_local_placement", None) or placement.get_placement)(x.ObjectPlacement)[:3, 3] for x in (c, copy[c.id()]))
                    self.assertAlmostEqual(b[0] - a[0], 20.0, 6)
                    self.assertAlmostEqual(b[1] - a[1], 0.0, 6)
                self.assertEqual(rule_errors(model), [])


def place_absolutely(model, cls):
    """Every product of the class placed in the world, where it stands, as some programs write openings, doors and parts."""
    made = []
    for p in model.by_type(cls):
        m = (getattr(placement, "get_local_placement", None) or placement.get_placement)(p.ObjectPlacement)
        origin, z, x = ([float(v) for v in m[:3, k]] for k in (3, 2, 0))
        made.append((p.ObjectPlacement, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(origin), model.createIfcDirection(z), model.createIfcDirection(x))))
    for own, axis in made:
        own.PlacementRelTo, own.RelativePlacement = None, axis


class PlacedApartTest(unittest.TestCase):
    """Openings, doors and parts that a file places in the world instead of in their wall or whole go along with it (1.66.0)."""

    def test_moves(self):
        steps = {"move": {"tool": "transform_elements", "dx": 1, "dy": 2, "dz": 0.5}, "turn": {"tool": "rotate_elements", "angle": 30, "about": [1, 1]},
                 "mirror": {"tool": "mirror_elements", "start": [0, 1], "end": [5, 2]}, "copy": {"tool": "copy_elements", "dx": 0, "dy": 9, "dz": 0},
                 "split": {"tool": "split_wall", "at": 3.5}, "longer": {"tool": "edit_element", "start": [0, 0], "end": [6, 1]}}
        for schema in SCHEMAS:
            model = house(schema)
            cs = run(model, wall("W", [0, 0], [6, 0]),
                     {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                     {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcStair", "name": "S", "at": [2, 3],
                      "stair": {"risers": 10, "riser_height": 0.17, "tread_length": 0.27, "width": 1, "thickness": 0.2, "landing": 1.2}})
            ids, text = {"wall": cs.refs["new-1"].GlobalId, "stair": model.by_type("IfcStair")[0].GlobalId}, model.to_string()
            for name, step in steps.items():
                for what in ("wall",) if name in ("split", "longer") else ("wall", "stair"):
                    with self.subTest("%s %s %s" % (schema, name, what)):
                        found = []
                        for apart in (False, True):
                            m = ifcopenshell.file.from_string(text)
                            if apart:
                                for cls in ("IfcOpeningElement", "IfcDoor", "IfcStairFlight", "IfcSlab"):
                                    place_absolutely(m, cls)
                            core.ChangeSet(m).apply([dict(step, **({"id": ids[what]} if name in ("split", "longer") else {"ids": [ids[what]]}))])
                            found.append(sorted((p.is_a(), [round(float(v), 5) + 0.0 for v in (getattr(placement, "get_local_placement", None) or placement.get_placement)(p.ObjectPlacement).ravel()])
                                                for p in m.by_type("IfcElement")))
                        self.assertEqual(found[1], found[0])


class SharedTest(unittest.TestCase):
    """What two elements share (a file where what is alike has been written once) stays the other's when one of them changes (1.66.0)."""

    LEVELS = ("shape", "representation", "item", "profile")

    def twins(self, schema, level):
        """A wall, a column and a slab, each with a twin 20 m away that has the same shape, representations, items or profiles."""
        model = house(schema)
        steps = [wall("W", [0, 0], [6, 0]), {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C", "at": [2, 2],
                                             "shape": {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3}},
                 {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2, "name": "S"}]
        cs = run(model, *steps)
        ones = [cs.refs["new-%d" % k] for k in (1, 2, 3)]
        cs = run(model, {"tool": "copy_elements", "ids": [e.id() for e in ones], "dx": 0, "dy": 20, "dz": 0})
        twins = [cs.refs["new-%d" % k] for k in (1, 2, 3)]
        for a, b in zip(ones, twins):
            if level == "shape":
                b.Representation = a.Representation
            elif level == "representation":
                b.Representation.Representations = a.Representation.Representations
            else:
                for x, y in zip(a.Representation.Representations, b.Representation.Representations):
                    if level == "item":
                        y.Items = x.Items
                    elif x.RepresentationIdentifier == "Body":
                        y.Items[0].SweptArea = x.Items[0].SweptArea
        return model, ones, twins

    def box(self, e):
        import ifcopenshell.geom
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(settings, e)
        v = shape.geometry.verts
        return [round(f(v[k::3]), 5) + 0.0 for k in range(3) for f in (min, max)]

    def test_shapes(self):
        steps = [lambda w, c, s: [{"tool": "edit_element", "id": w, "end": [7, 0], "height": 2.5}],
                 lambda w, c, s: [{"tool": "edit_element", "id": c, "shape": {"profile": "rectangle", "x": 0.6, "y": 0.4, "depth": 2}}],
                 lambda w, c, s: [{"tool": "edit_element", "id": s, "outline": [[0, 0], [9, 0], [9, 4], [0, 4]], "thickness": 0.3}],
                 lambda w, c, s: [{"tool": "split_wall", "id": w, "at": 2}],
                 lambda w, c, s: [wall("X", [6, 0], [6, 3]), {"tool": "join_walls", "ids": [w, "new-1"], "join": "mitre"}],
                 lambda w, c, s: [{"tool": "delete_elements", "ids": [w, c, s], "confirm": True}]]
        for schema in SCHEMAS:
            for level in self.LEVELS[1 if schema == "IFC2X3" else 0:]:
                for k, step in enumerate(steps):
                    with self.subTest("%s %s %d" % (schema, level, k)):
                        model, ones, twins = self.twins(schema, level)
                        was, mine = [self.box(e) for e in twins], [self.box(e) for e in ones]
                        run(model, *step(*[e.GlobalId for e in ones]))
                        self.assertEqual([self.box(e) for e in twins], was)
                        if k < 3:
                            self.assertNotEqual(self.box(ones[k]), mine[k])

    def test_placements(self):
        for schema in SCHEMAS[1:]:
            with self.subTest(schema):
                model, ones, twins = self.twins(schema, "profile")
                twins[1].ObjectPlacement = ones[1].ObjectPlacement
                was = self.box(twins[1])
                run(model, {"tool": "transform_elements", "ids": [ones[1].GlobalId], "dx": 1, "dy": 0, "dz": 0})
                self.assertEqual(self.box(twins[1]), was)
                self.assertAlmostEqual(self.box(ones[1])[0], was[0] + 1.0, 5)

    def test_quantities(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, ones, twins = self.twins(schema, "profile")
                sets = [next(r.RelatingPropertyDefinition for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties")
                             and r.RelatingPropertyDefinition.Name == "Qto_WallBaseQuantities") for e in (ones[0], twins[0])]
                sets[1].Quantities = sets[0].Quantities
                was = el.get_psets(twins[0], qtos_only=True)["Qto_WallBaseQuantities"]["Length"]
                run(model, {"tool": "edit_element", "id": ones[0].GlobalId, "end": [8, 0]})
                self.assertEqual(el.get_psets(twins[0], qtos_only=True)["Qto_WallBaseQuantities"]["Length"], was)
                self.assertAlmostEqual(el.get_psets(ones[0], qtos_only=True)["Qto_WallBaseQuantities"]["Length"], was + 2.0, 6)


class TurnedStoreyTest(unittest.TestCase):
    def test_which_way_a_wall_faces(self):
        """The map conversion says which way north lies in every schema, in IFC2X3 as ePSet_MapConversion, also without a TrueNorth."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, *ROOM[:4])
                run(model, {"tool": "set_site", "latitude": 59.5, "longitude": 15.0, "crs": "EPSG:3006", "eastings": 500000, "northings": 6600000, "rotation": 90})
                for c in model.by_type("IfcGeometricRepresentationContext", include_subtypes=False):
                    c.TrueNorth = None
                self.assertEqual(core._topo_north(model)[2], "map")
                self.assertEqual([round(v, 6) + 0.0 for v in core._topo_north(model)[:2]], [0.0, 1.0])

    def test_a_space(self):
        """A space moves in its storey's plane, as any element does, also where the storey is turned (1.66.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, *ROOM)
                model.by_type("IfcBuildingStorey")[0].ObjectPlacement.RelativePlacement = model.createIfcAxis2Placement3D(
                    model.createIfcCartesianPoint((5.0, 0.0, 0.0)), model.createIfcDirection((0.0, 0.0, 1.0)), model.createIfcDirection((0.0, 1.0, 0.0)))
                space = model.by_type("IfcSpace")[0]
                before = (getattr(placement, "get_local_placement", None) or placement.get_placement)(space.ObjectPlacement)[:3, 3]
                run(model, {"tool": "transform_elements", "ids": [space.GlobalId], "dx": 2, "dy": 0, "dz": 0})
                after = (getattr(placement, "get_local_placement", None) or placement.get_placement)(space.ObjectPlacement)[:3, 3]
                self.assertEqual([round(float(b - a), 6) + 0.0 for a, b in zip(before, after)], [0.0, 2.0, 0.0])

    STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 2", "elevation": 3}, {"name": "Plan 3", "elevation": 6.5}], "grid": None}

    def test_storeys(self):
        """One copy in each storey named (1.67.0): in the same place in its plane, contained there with its door, the refs a storey at a time."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, self.STOREYS)
                cs = run(model, wall("A", [1, 1], [5, 1]), {"tool": "create_opening", "wall_id": "new-1", "fill": "door", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "type": None},
                         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "at": [2, 3], "z": 0.1, "rotation": 30,
                          "shape": {"profile": "rectangle", "x": 0.3, "y": 0.2, "radius": None, "outline": None, "depth": 2.8, "along": "z"}})
                own = [cs.refs["new-1"], cs.refs["new-3"]]
                cs = run(model, {"tool": "copy_elements", "ids": [e.id() for e in own], "dx": 0, "dy": 0, "dz": 0, "storeys": ["Plan 2", "Plan 3"]})
                made = [cs.refs["new-%d" % (i + 1)] for i in range(4)]
                self.assertEqual([(e.is_a(), el.get_container(e).Name) for e in made], [(own[0].is_a(), "Plan 2"), ("IfcColumn", "Plan 2"), (own[0].is_a(), "Plan 3"), ("IfcColumn", "Plan 3")])
                for e, new, rise in ((own[0], made[0], 3), (own[1], made[1], 3), (own[0], made[2], 6.5), (own[1], made[3], 6.5)):
                    a, b = (getattr(placement, "get_local_placement", None) or placement.get_placement)(e.ObjectPlacement), (getattr(placement, "get_local_placement", None) or placement.get_placement)(new.ObjectPlacement)
                    a[2][3] += rise / core._ChangeSet(model).scale
                    self.assertTrue(abs(a - b).max() < 1e-6, (a, b))
                doors = {el.get_container(d).Name: (getattr(placement, "get_local_placement", None) or placement.get_placement)(d.ObjectPlacement)[:3, 3] for d in model.by_type("IfcDoor")}
                self.assertEqual(sorted(doors), ["Plan 1", "Plan 2", "Plan 3"])
                self.assertTrue(abs(doors["Plan 3"][:2] - doors["Plan 1"][:2]).max() < 1e-6 and doors["Plan 3"][2] > doors["Plan 2"][2] > doors["Plan 1"][2])
                self.assertEqual(rule_errors(model), [])

    def test_storeys_moved(self):
        """dx, dy and the turn hold in the storey copied to; a room is a part of its new storey."""
        model = house("IFC4")
        run(model, self.STOREYS)
        cs = run(model, *ROOM)
        space = model.by_type("IfcSpace")[0]
        walls = [w.id() for w in model.by_type("IfcWall")]
        cs = run(model, {"tool": "copy_elements", "ids": walls + [space.id()], "dx": 10, "dy": 0, "dz": 0, "angle": 90, "about": [0, 0], "storeys": ["Plan 3"]})
        new = cs.refs["new-5"]
        self.assertEqual((new.is_a(), new.Decomposes[0].RelatingObject.Name, space.Decomposes[0].RelatingObject.Name), ("IfcSpace", "Plan 3", "Plan 1"))
        self.assertAlmostEqual((getattr(placement, "get_local_placement", None) or placement.get_placement)(new.ObjectPlacement)[2][3] * core._ChangeSet(model).scale, 6.5, 6)
        self.assertEqual(len(between(model, [cs.refs["new-%d" % (i + 1)].id() for i in range(4)])), len(between(model, walls)))
        self.assertEqual(rule_errors(model), [])

    def test_storeys_refused(self):
        model = house("IFC4")
        run(model, self.STOREYS)
        cs = run(model, wall("A", [1, 1], [5, 1]), {"tool": "create_opening", "wall_id": "new-1", "fill": "door", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "type": None})
        door, ids = model.by_type("IfcDoor")[0], [cs.refs["new-1"].id()]
        op = {"tool": "copy_elements", "ids": ids, "dx": 0, "dy": 0, "dz": 0}
        for bad, said in (({"storeys": ["Plan 1"]}, "leave that storey out"), ({"storeys": []}, "null for the elements' own"), ({"storeys": ["Plan 2", "Plan 2"]}, "listed twice"),
                          ({"storeys": ["Plan 9"]}, "no storey named"), ({"storeys": ["Plan 2"], "ids": [door.id()]}, "not alone")):
            with self.subTest(said):
                before = model.to_string()
                with self.assertRaises(core.ModelOpsError) as caught:
                    run(model, dict(op, **bad))
                self.assertIn(said, str(caught.exception))
                self.assertEqual(len(model.by_type("IfcWall")), 1 if before else 0)
        run(model, dict(op, storeys=["Plan 1"], dy=4))
        self.assertEqual({el.get_container(w).Name for w in model.by_type("IfcWall")}, {"Plan 1"})

    def test_unknown_door(self):
        """A door type whose leaf moves in a way nobody knows says so (1.67.0), with the geometry of a closed one."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, {"tool": "define_type", "kind": "door", "name": "D9", "layers": None, "operation": "NOTDEFINED", "width": 1, "height": 2.1})
                t = cs.refs["new-1"]
                self.assertEqual((t.OperationType, bool(t.RepresentationMaps)), ("NOTDEFINED", True))
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "edit_fill_type", "type": t.id(), "operation": "SLIDING_TO_LEFT", "width": 1, "height": 2.1})
                self.assertEqual(t.OperationType, "SLIDING_TO_LEFT")
                run(model, {"tool": "edit_fill_type", "type": t.id(), "operation": "NOTDEFINED", "width": 1, "height": 2.1})
                self.assertEqual(t.OperationType, "NOTDEFINED")


if __name__ == "__main__":
    unittest.main()
