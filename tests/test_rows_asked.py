# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small change writes the rows it was asked to, in the first change set and in every one after it: no owner history is put on what
nobody touched, and space boundaries that are as they were keep their instances (1.156.2)."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
RING = [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]]
APP = {"identifier": "Prov", "name": "Provprogrammet", "version": "1.0", "developer": "Provbolaget"}


def house(schema):
    """Two rooms with an inner wall between them and a window, both levels of space boundaries, and a wall that stands by itself."""
    model = base_model(schema)
    core.ChangeSet(model).apply(
        [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        + [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W%d" % i} for i, (a, b) in enumerate(zip(RING, RING[1:]))]
        + [{"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 4], "thickness": 0.1, "height": 2.7, "name": "Inner"},
           {"tool": "create_wall", "storey": "Plan 1", "start": [10, 0], "end": [14, 0], "thickness": 0.1, "height": 2.7, "name": "Alone"},
           {"tool": "create_slab", "storey": "Plan 1", "outline": RING[:-1], "thickness": 0.25, "name": "Floor"},
           {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Win"},
           {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [2, 2], "name": "West"}, {"at": [5, 2], "name": "East"}], "height": 2.5},
           {"tool": "compute_space_boundaries", "spaces": None}])
    return model


def named(model, name, cls="IfcWall"):
    return next(e for e in model.by_type(cls) if e.Name == name)


def changed(model, when, *ops):
    """The model read from its file and changed by a change set of its own: (the model, the rows it had that are written otherwise, as
    {id: (before, after)}, the ids that are gone)."""
    model = ifcopenshell.file.from_string(model.to_string())
    was = {e.id(): str(e) for e in model}
    core.ChangeSet(model, history={"application": APP, "time": when}).apply(list(ops))
    now = {e.id(): str(e) for e in model}
    return model, {i: (was[i], now[i]) for i in was if i in now and was[i] != now[i]}, [i for i in was if i not in now]


def classes(rows):
    return sorted(a.split("=")[1].split("(")[0] for a, _ in rows.values())


class RowsAskedTest(unittest.TestCase):
    def test_small_changes(self):
        """An attribute, a property, a move, a new element and a deleted one, one change set after another."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                wall, alone = named(model, "W0").GlobalId, named(model, "Alone").GlobalId
                # The element's own row tells of the change where it has an owner history, which every IfcRoot of IFC2X3 has.
                own = ["IfcWall"] if schema == "IFC2X3" else []
                fire = lambda v: {"tool": "set_properties", "ids": [wall], "pset": "Pset_WallCommon", "properties": {"FireRating": v}}  # noqa: E731
                told = lambda v: {"tool": "set_attributes", "items": [{"id": wall, "description": v}]}  # noqa: E731
                steps = [("attribute", told("a"), ["IfcWall"]), ("attribute again", told("b"), ["IfcWall"]), ("attribute a third time", told("c"), ["IfcWall"]),
                         ("a new property", fire("EI 60"), own), ("a property", fire("EI 30"), ["IfcPropertySingleValue"] + own),
                         ("a move", {"tool": "transform_elements", "ids": [alone], "dx": 1, "dy": 0, "dz": 0}, ["IfcCartesianPoint"] + own),
                         ("a new wall", {"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [24, 0], "thickness": 0.1, "height": 2.7, "name": "N"},
                          ["IfcRelContainedInSpatialStructure"]),
                         ("an attribute after it", told("d"), ["IfcWall"]),
                         ("a deleted wall", {"tool": "delete_elements", "ids": [alone], "confirm": True}, ["IfcRelContainedInSpatialStructure"]),
                         ("an attribute last", told("e"), ["IfcWall"])]
                for n, (what, op, want) in enumerate(steps):
                    model, rows, _ = changed(model, 1000 * (n + 1), op)
                    self.assertEqual(classes(rows), sorted(want), what)
                self.assertEqual(rule_errors(model), [])
                if schema == "IFC2X3":
                    self.assertEqual([str(e) for e in model.by_type("IfcRoot") if e.OwnerHistory is None], [])

    def test_mixed_histories(self):
        """IFC4 and later: a changed element that has an owner history gets it updated, and one without stays without, also when the file has
        histories; what is made has one."""
        for schema in SCHEMAS[1:]:
            with self.subTest(schema=schema):
                model = house(schema)
                model, _, _ = changed(model, 1000, {"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [24, 0], "thickness": 0.1, "height": 2.7, "name": "N"})
                new, old = named(model, "N"), named(model, "W0")
                self.assertEqual((new.OwnerHistory.ChangeAction, old.OwnerHistory), ("ADDED", None))
                bare = {e.GlobalId for e in model.by_type("IfcRoot") if e.OwnerHistory is None}
                model, rows, _ = changed(model, 2000, {"tool": "set_attributes", "items": [{"id": new.GlobalId, "description": "a"}, {"id": old.GlobalId, "description": "b"}]})
                self.assertEqual(classes(rows), ["IfcWall", "IfcWall"])
                h = named(model, "N").OwnerHistory
                self.assertEqual((h.ChangeAction, h.CreationDate, h.LastModifiedDate), ("MODIFIED", 1000, 2000))
                self.assertEqual({e.GlobalId for e in model.by_type("IfcRoot") if e.OwnerHistory is None}, bare)
                self.assertEqual(rule_errors(model), [])

    def test_no_application_for_nothing(self):
        """Where no owner history is written, no application and no user are left in the file either."""
        model = house("IFC4")
        model, _, _ = changed(model, 1000, {"tool": "set_attributes", "items": [{"id": named(model, "W0").GlobalId, "description": "a"}]})
        self.assertEqual([len(model.by_type(c)) for c in ("IfcOwnerHistory", "IfcApplication", "IfcPerson", "IfcOrganization")], [0, 0, 0, 0])

    def test_boundaries_as_they_were(self):
        """The inner wall moves: the boundaries keep their GlobalIds and STEP ids, and those whose face is as it was their geometry too."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                before = {b.id(): b.GlobalId for b in model.by_type("IfcRelSpaceBoundary")}
                outer = {b.id(): b.ConnectionGeometry.id() for b in model.by_type("IfcRelSpaceBoundary")
                         if (b.RelatedBuildingElement.Name, b.RelatingSpace.Name) in (("W1", "East"), ("W3", "West"), ("Win", "West"))}
                self.assertEqual(len(outer), 6, "three faces, at both levels")
                model, rows, gone = changed(model, 1000, {"tool": "transform_elements", "ids": [named(model, "Inner").GlobalId], "dx": 0.5, "dy": 0, "dz": 0})
                self.assertEqual({b.id(): b.GlobalId for b in model.by_type("IfcRelSpaceBoundary")}, before)
                self.assertEqual({i: model.by_id(i).ConnectionGeometry.id() for i in outer}, outer)
                self.assertEqual([i for i in outer if i in rows], [])
                self.assertEqual(rule_errors(model), [])
                model, rows, gone = changed(model, 2000, {"tool": "compute_space_boundaries", "spaces": None})
                self.assertEqual(classes(rows), ["IfcSpace", "IfcSpace"] if schema == "IFC2X3" else [], "nothing to write anew")


if __name__ == "__main__":
    unittest.main()
