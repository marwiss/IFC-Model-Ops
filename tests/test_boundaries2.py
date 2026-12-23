# SPDX-License-Identifier: AGPL-3.0-or-later
"""Second-level space boundaries (compute_space_boundaries) and walls kept apart (join_walls none), 1.62.0, catalogue 1.53.0."""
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
from test_core import base_model, rule_errors  # noqa: E402
from test_shapes import SCHEMAS, run  # noqa: E402
from test_stairs import refused  # noqa: E402


def wall(start, end, storey="Plan 1", **fields):
    return dict({"tool": "create_wall", "storey": storey, "start": start, "end": end, "thickness": 0.2, "height": 3}, **fields)


def house(schema):
    """A storey of one room beside two, the party wall of these meeting the long wall, a door between two and a window outside; a floor
    slab over and a room above all three."""
    model = base_model(schema)
    corners = [[0, 0], [10, 0], [10, 8], [0, 8], [0, 0]]
    run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3.2}], "grid": None},
        *[wall(a, b, s) for s in ("Plan 1", "Plan 2") for a, b in zip(corners, corners[1:])],
        wall([4, 0], [4, 8]), wall([4, 5], [10, 5]),
        {"tool": "create_slab", "storey": "Plan 2", "outline": corners[:4], "thickness": 0.2, "name": "Floor"},
        {"tool": "create_opening", "wall_id": "new-9", "fill": "door", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "name": "D"},
        {"tool": "create_opening", "wall_id": "new-1", "fill": "window", "offset": 5, "width": 1.2, "height": 1.2, "sill": 0.9, "name": "W"},
        {"tool": "create_spaces", "storey": "Plan 1", "rooms": None, "height": 3}, {"tool": "create_spaces", "storey": "Plan 2", "rooms": None, "height": 3})
    return model


def second(model):
    return [b for b in model.by_type("IfcRelSpaceBoundary") if core._ChangeSet.is_second(b)]


def area(cs, b):
    s = b.ConnectionGeometry.SurfaceOnRelatingElement
    ring = lambda c: [tuple(p.Coordinates) for p in c.Points]
    size = lambda r: abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(r, r[1:]))) / 2.0
    return (size(ring(s.OuterBoundary)) - sum(size(ring(c)) for c in s.InnerBoundaries or ())) * cs.scale ** 2


class ReferenceLineTest(unittest.TestCase):
    """Walls whose layers lie to one side of their Axis, as Bonsai draws them (IfcMaterialLayerSetUsage.OffsetFromReferenceLine)."""

    def bounds(self, model):
        return sorted((s.LongName or s.Name, b.RelatedBuildingElement.Name, round(area(core.ChangeSet(model), b), 2)) for s in model.by_type("IfcSpace") for b in s.BoundedBy)

    def aside(self, model):
        """Every wall's Axis moved to a face of the wall, its body where it stood."""
        for w in model.by_type("IfcWall"):
            for r in w.Representation.Representations:
                if r.RepresentationIdentifier == "Axis":
                    line = [p for p in core._topo_curve(r.Items[0])]
                    r.Items = [model.createIfcPolyline([model.createIfcCartesianPoint((float(x), float(y) - 0.1 / core.ChangeSet(model).scale)) for x, y in line])]

    def test_the_layers_on_one_side_of_the_axis(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, {"tool": "compute_space_boundaries", "level": 1})
                before, rooms = self.bounds(model), [[round(r["area"], 3) for r in s["rooms"]] for s in core._ifc_topology(model)]
                self.assertTrue(before)
                self.aside(model)
                run(model, {"tool": "compute_space_boundaries", "level": 1})
                self.assertEqual(self.bounds(model), before)
                self.assertEqual([[round(r["area"], 3) for r in s["rooms"]] for s in core._ifc_topology(model)], rooms)

    def test_a_room_a_fraction_of_a_millimetre_from_its_walls(self):
        model = house("IFC4")
        run(model, {"tool": "compute_space_boundaries", "level": 1})
        walls = lambda: sorted((s.id(), b.RelatedBuildingElement.id()) for s in model.by_type("IfcSpace") for b in s.BoundedBy)
        before = walls()
        for s in model.by_type("IfcSpace"):
            solid = next(r for r in s.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
            pts = [tuple(float(c) for c in p) for p in core._cs_profile_points(solid.SweptArea)]
            cx, cy = (sum(p[k] for p in pts) / len(pts) for k in (0, 1))
            gap = 0.0003 / core.ChangeSet(model).scale
            pts = [(x + (gap if x < cx else -gap), y + (gap if y < cy else -gap)) for x, y in pts]
            solid.SweptArea = model.createIfcArbitraryClosedProfileDef("AREA", None, model.createIfcPolyline([model.createIfcCartesianPoint(p) for p in pts + ([pts[0]] if pts[0] != pts[-1] else [])]))
        run(model, {"tool": "compute_space_boundaries", "level": 1})
        self.assertEqual(walls(), before)


class SecondLevelTest(unittest.TestCase):
    def test_a_house(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                first = {b.GlobalId for b in model.by_type("IfcRelSpaceBoundary")}
                cs = run(model, {"tool": "compute_space_boundaries"})
                both = second(model)
                self.assertEqual({b.GlobalId for b in model.by_type("IfcRelSpaceBoundary") if b not in both}, first, "the first level stays")
                self.assertTrue(both)
                self.assertEqual({(b.Name, b.Description) for b in both}, {("2ndLevel", "2a"), ("2ndLevel", "2b")})
                for space in model.by_type("IfcSpace"):  # the second level covers the first, but for slivers
                    for e in {b.RelatedBuildingElement for b in space.BoundedBy}:
                        own = [b for b in space.BoundedBy if b.RelatedBuildingElement == e]
                        a, b = (sum(area(cs, x) for x in own if (x in both) == level) for level in (False, True))
                        self.assertAlmostEqual(a, b, 2, (space.Name, e.Name))
                between = [b for b in both if b.Description == "2a" and b.InternalOrExternalBoundary == "INTERNAL"]
                [long_wall] = {b.RelatedBuildingElement for b in between if b.RelatedBuildingElement.is_a("IfcWall") and len([x for x in between if x.RelatedBuildingElement == b.RelatedBuildingElement]) == 4}
                self.assertEqual(sorted(round(area(cs, b), 2) for b in between if b.RelatedBuildingElement == long_wall), [8.4, 8.4, 14.4, 14.4], "the big room's side in two, against each of the others")
                [end] = [b for b in both if b.RelatedBuildingElement == long_wall and b.Description == "2b"]
                self.assertAlmostEqual(area(cs, end), 0.2 * 3, 3, "behind it the end of the party wall")
                window = [b for b in both if b.RelatedBuildingElement.is_a("IfcWindow")]
                self.assertEqual([(b.Description, b.InternalOrExternalBoundary) for b in window], [("2a", "EXTERNAL")])
                if schema != "IFC2X3":
                    for b in between:
                        self.assertEqual(b.CorrespondingBoundary.CorrespondingBoundary, b)
                        self.assertNotEqual(b.CorrespondingBoundary.RelatingSpace, b.RelatingSpace)
                        self.assertEqual(b.CorrespondingBoundary.RelatedBuildingElement, b.RelatedBuildingElement)
                        self.assertAlmostEqual(area(cs, b), area(cs, b.CorrespondingBoundary), 4)
                    self.assertEqual({b.is_a() for b in both}, {"IfcRelSpaceBoundary2ndLevel"})
                    self.assertTrue(window[0].ParentBoundary.RelatedBuildingElement.is_a("IfcWall") and window[0].ParentBoundary in both)
                    self.assertEqual([b for b in both if b not in between and b.CorrespondingBoundary is not None], [])
                self.assertEqual(rule_errors(model), [])
                n, guids = len(list(model)), sorted(b.GlobalId for b in both)
                run(model, {"tool": "compute_space_boundaries", "spaces": None, "level": 2})
                self.assertEqual((len(list(model)), sorted(b.GlobalId for b in second(model))), (n, guids), "the same again")

    def test_some_and_after_a_change(self):
        model = house("IFC4")
        big = model.by_type("IfcSpace")[0]
        cs = run(model, {"tool": "compute_space_boundaries", "spaces": [big.GlobalId]})
        self.assertEqual({b.RelatingSpace for b in second(model)}, {big})
        self.assertTrue(any("CorrespondingBoundary" in n for n in cs.notes))
        run(model, {"tool": "compute_space_boundaries"})
        [w] = [e for e in model.by_type("IfcWall") if e.HasOpenings and e.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement.is_a("IfcWindow")]
        before = {b.GlobalId for b in second(model)}
        cs = run(model, {"tool": "edit_element", "id": w.GlobalId, "thickness": 0.3})
        self.assertEqual({b.GlobalId for b in second(model)}, before, "worked out anew, each keeping its GlobalId (1.78.0)")
        self.assertTrue(any("follow the change" in n and " boundaries of " in n for n in cs.notes), cs.notes)
        self.as_computed(model)
        # A second level another program wrote is not touched, which a note says.
        for b in second(model):
            b.Description = None
        cs = run(model, {"tool": "edit_element", "id": w.GlobalId, "thickness": 0.35})
        self.assertTrue(any("as they were before the change" in n for n in cs.notes), cs.notes)
        run(model, {"tool": "compute_space_boundaries"})
        self.assertEqual(rule_errors(model), [])

    def said(self, model):
        """The second level: each boundary's space, element, kind and area, and what it corresponds to."""
        cs = core._ChangeSet(model)
        name = lambda b: (b.RelatingSpace.GlobalId, b.RelatedBuildingElement.GlobalId)  # noqa: E731
        return sorted(name(b) + (b.Description, b.InternalOrExternalBoundary, round(area(cs, b), 3), name(b.CorrespondingBoundary) if getattr(b, "CorrespondingBoundary", None) is not None else ()) for b in second(model))

    def as_computed(self, model):
        before = self.said(model)
        run(model, {"tool": "compute_space_boundaries"})
        self.assertEqual(self.said(model), before)

    def test_follows(self):
        """A moved party wall, a room taken away and one made anew: as if all were computed again (1.78.0)."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, {"tool": "compute_space_boundaries"})
                [party] = [e for e in model.by_type("IfcWall") if core._ChangeSet(model).wall_frame(e)["start"] == (4.0, 5.0)] or [None]
                was = self.said(model)
                run(model, {"tool": "transform_elements", "ids": [party.GlobalId], "dx": 0, "dy": -1, "dz": 0})
                self.assertNotEqual(self.said(model), was)
                self.as_computed(model)
                room = model.by_type("IfcSpace")[-1]
                storey = room.Decomposes[0].RelatingObject.Name
                run(model, {"tool": "delete_elements", "ids": [room.GlobalId], "confirm": True})
                self.as_computed(model)
                n = len(second(model))
                run(model, {"tool": "create_spaces", "storey": storey, "rooms": None, "height": 3})
                self.assertGreater(len(second(model)), n)
                self.as_computed(model)
                self.assertEqual(rule_errors(model), [])

    def test_first_level_alone(self):
        model = house("IFC4X3_ADD2")
        for b in list(model.by_type("IfcRelSpaceBoundary")):
            core._ChangeSet(model).unbound(b)
        run(model, {"tool": "compute_space_boundaries", "level": 1})
        self.assertEqual({b.is_a() for b in model.by_type("IfcRelSpaceBoundary")}, {"IfcRelSpaceBoundary1stLevel"})

    def test_refusals(self):
        model = house("IFC4")
        refused(self, model, "level is 1 or 2", {"tool": "compute_space_boundaries", "level": 3})
        refused(self, model, "must name spaces", {"tool": "compute_space_boundaries", "spaces": [model.by_type("IfcWall")[0].GlobalId]})
        refused(self, base_model("IFC4"), "no space with a shape", {"tool": "compute_space_boundaries"})


class ApartTest(unittest.TestCase):
    """join_walls none lasts."""

    @staticmethod
    def joined(model):
        return len(model.by_type("IfcRelConnectsPathElements"))

    @staticmethod
    def apart(model):
        return [r for r in model.by_type("IfcRelConnectsElements") if r.Name == "Apart"]

    def corner(self, schema, *more):
        model = base_model(schema)
        cs = run(model, {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, wall([0, 0], [4, 0]), wall([4, 0], [4, 4]), *more)
        return model, cs.refs["new-1"].GlobalId, cs.refs["new-2"].GlobalId

    def test_apart_in_later_change_sets(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, a, b = self.corner(schema)
                self.assertEqual(self.joined(model), 1)
                run(model, {"tool": "join_walls", "ids": [a, b], "join": "none"})
                self.assertEqual((self.joined(model), len(self.apart(model))), (0, 1))
                run(model, {"tool": "edit_element", "id": a, "thickness": 0.3}, {"tool": "edit_element", "id": b, "end": [4, 5]})
                self.assertEqual((self.joined(model), len(self.apart(model))), (0, 1), "not joined by an edit of either")
                run(model, {"tool": "join_walls", "ids": [b, a], "join": "none"})
                self.assertEqual(len(self.apart(model)), 1, "said once")
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "join_walls", "ids": [b, a], "join": "mitre"})
                self.assertEqual((self.joined(model), len(self.apart(model))), (1, 0), "joined again when the person says so")

    def test_before_they_are_joined(self):
        model, a, b = self.corner("IFC4", {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "none"})
        self.assertEqual((self.joined(model), len(self.apart(model))), (0, 1))

    def test_split_merged_and_deleted(self):
        model, a, b = self.corner("IFC4", {"tool": "join_walls", "ids": ["new-1", "new-2"], "join": "none"})
        cs = run(model, {"tool": "split_wall", "id": a, "at": 2})
        new = cs.refs["new-1"]
        self.assertEqual({r.RelatedElement.GlobalId for r in self.apart(model)}, {b})
        self.assertEqual({frozenset((r.RelatingElement.GlobalId, r.RelatedElement.GlobalId)) for r in model.by_type("IfcRelConnectsPathElements")} & {frozenset((new.GlobalId, b))}, set())
        run(model, {"tool": "delete_elements", "ids": [b], "confirm": True})
        self.assertEqual(self.apart(model), [])


if __name__ == "__main__":
    unittest.main()
