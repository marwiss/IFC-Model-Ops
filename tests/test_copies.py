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
                    a, b = (placement.get_local_placement(x.ObjectPlacement)[:3, 3] for x in (c, copy[c.id()]))
                    self.assertAlmostEqual(b[0] - a[0], 20.0, 6)
                    self.assertAlmostEqual(b[1] - a[1], 0.0, 6)
                self.assertEqual(rule_errors(model), [])


def place_absolutely(model, cls):
    """Every product of the class placed in the world, where it stands, as some programs write openings, doors and parts."""
    made = []
    for p in model.by_type(cls):
        m = placement.get_local_placement(p.ObjectPlacement)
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
                            found.append(sorted((p.is_a(), [round(float(v), 5) + 0.0 for v in placement.get_local_placement(p.ObjectPlacement).ravel()])
                                                for p in m.by_type("IfcElement")))
                        self.assertEqual(found[1], found[0])


if __name__ == "__main__":
    unittest.main()
