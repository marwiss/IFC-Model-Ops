# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small change writes the rows it was asked to, in the first change set and in every one after it: no owner history is put on what
nobody touched, and space boundaries that are as they were keep their instances (1.156.2), as do the joins of walls (1.156.3)."""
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
                self.assertEqual(classes(rows), [], "nothing to write anew, no owner history either (1.156.3)")

    @staticmethod
    def joins(model):
        return {r.id(): str(r) for r in model.by_type("IfcRelConnectsPathElements")}

    def test_joins_as_they_were(self):
        """A wall moves along the walls it stands against, or is thicker: their joins are the same rows, one change set after another."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                before = self.joins(model)
                self.assertEqual(len(before), 6)
                inner, wall = named(model, "Inner").GlobalId, named(model, "W0").GlobalId
                for n, op in enumerate(({"tool": "transform_elements", "ids": [inner], "dx": 0.5, "dy": 0, "dz": 0}, {"tool": "edit_element", "id": inner, "thickness": 0.12},
                                        {"tool": "edit_element", "id": wall, "thickness": 0.3})):
                    model, _, gone = changed(model, 1000 * (n + 1), op)
                    self.assertEqual({i: r for i, r in self.joins(model).items() if i in before and i not in gone}.keys(), before.keys(), op)
                    self.assertEqual({r.GlobalId for r in model.by_type("IfcRelConnectsPathElements")}, {before[i].split("'")[1] for i in before}, op)
                    if n < 2:
                        self.assertEqual(self.joins(model), before, op)
                self.assertEqual(rule_errors(model), [])

    def test_joins_that_end(self):
        """A wall that moves away loses its joins, and gets new ones where it meets others; the other walls' joins stay."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                inner = named(model, "Inner")
                own = {r.id() for r in list(inner.ConnectedTo) + list(inner.ConnectedFrom)}
                before = self.joins(model)
                model, _, _ = changed(model, 1000, {"tool": "transform_elements", "ids": [inner.GlobalId], "dx": 20, "dy": 0, "dz": 0})
                self.assertEqual(self.joins(model), {i: r for i, r in before.items() if i not in own})
                self.assertEqual(rule_errors(model), [])

    def test_another_programs_join(self):
        """The name, the text, an owner history of its own and priorities that fit the layers stay on a join of another program's; a history
        whose join is gone goes with it."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                model = house(schema)
                inner = named(model, "Inner")
                rels = list(inner.ConnectedTo) + list(inner.ConnectedFrom)
                user = model.create_entity("IfcPersonAndOrganization", model.create_entity("IfcPerson", "someone", "Someone"), model.create_entity("IfcOrganization", "o", "O"))
                app = model.create_entity("IfcApplication", user.TheOrganization, "2", "Other", "other")
                for r in rels:
                    r.Name, r.Description = "J", "Structural"
                    r.OwnerHistory = model.create_entity("IfcOwnerHistory", user, app, None, "NOCHANGE", None, None, None, 5)
                history = inner.OwnerHistory
                layers = [model.create_entity("IfcMaterialLayer", model.create_entity("IfcMaterial", n), 0.05) for n in ("A", "B")]
                model.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=[inner],
                                    RelatingMaterial=model.create_entity("IfcMaterialLayerSet", layers))
                for r in rels:
                    side = "RelatingPriorities" if r.RelatingElement == inner else "RelatedPriorities"
                    setattr(r, side, [50, 20])
                before = {r.id(): str(r) for r in rels}
                moved, _, gone = changed(model, 1000, {"tool": "transform_elements", "ids": [inner.GlobalId], "dx": 0.5, "dy": 0, "dz": 0})
                self.assertEqual({i: str(moved.by_id(i)) for i in before}, before)
                away, _, gone = changed(model, 1000, {"tool": "transform_elements", "ids": [inner.GlobalId], "dx": 20, "dy": 0, "dz": 0})
                self.assertLessEqual(set(before), set(gone))
                self.assertEqual([h for h in away.by_type("IfcOwnerHistory") if h.OwningApplication.ApplicationIdentifier == "other" and h != away.by_type("IfcOwnerHistory")[0]], [])


if __name__ == "__main__":
    unittest.main()
