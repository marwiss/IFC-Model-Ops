# SPDX-License-Identifier: AGPL-3.0-or-later
"""Walls that a roof cuts drawn longer and higher with the cut kept (1.118.0, catalogue 1.102.0), an element right on the site, and pressures."""

import math
import unittest

import ifc_model_ops as core

try:
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.element as el
    from test_core import base_model
except ImportError:
    ifcopenshell = None

T30 = math.tan(math.radians(30))
RIDGE = 2.5 + 2.1 * T30  # the walls' outer faces span 4.2 m, the ridge in the middle


def top_at(e, axis, value):
    """The highest point of an element's body at a place along the world's x or y."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    v = ifcopenshell.geom.create_shape(settings, e).geometry.verts
    return max(v[i + 2] for i in range(0, len(v), 3) if abs(v[i + axis] - value) < 1e-4)


@unittest.skipIf(ifcopenshell is None, "IfcOpenShell is missing")
class CutWallTest(unittest.TestCase):
    def house(self, schema="IFC4X3_ADD2", connected=True):
        """A gable roof over 6 by 4 metres with a partition across it, x 3, from y 1 to y 3, fitted under both faces, with a window."""
        model = base_model(schema)
        cs = core.ChangeSet(model)
        wall = lambda a, b, name: {"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.5, "name": name}  # noqa: E731
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  wall([0, 0], [6, 0], "S"), wall([6, 0], [6, 4], "E"), wall([6, 4], [0, 4], "N"), wall([0, 4], [0, 0], "W"),
                  {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": None, "pitch": 30, "overhang": 0.4, "thickness": 0.2, "ridge": "x", "base": None, "name": "R"},
                  wall([3, 1], [3, 3], "P"),
                  {"tool": "create_opening", "wall_id": "new-6", "offset": 0.5, "width": 0.8, "height": 1.2, "sill": 0.9, "fill": "window", "name": "F"},
                  {"tool": "extend_walls", "ids": ["new-6"], "to": "new-5"}])
        w = cs.refs["new-6"]
        if not connected:  # as another program leaves one: the cut alone
            cs.connect_to(w, None)
        return model, w

    def edit(self, model, w, **fields):
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_element", "id": w.GlobalId, **fields}])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        return cs

    def refused(self, model, w, words, **fields):
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(ifcopenshell.file.from_string(model.to_string())).apply([{"tool": "edit_element", "id": w.GlobalId, **fields}])
        self.assertIn(words, str(caught.exception))

    @staticmethod
    def place(e):
        return [round(v, 6) for v in core._cs_placement(e.ObjectPlacement)[3]]

    def test_longer_and_higher(self):
        """Longer in both directions, lower, higher again: the cut follows both faces, and the window stays where it is."""
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            for connected in (True, False):
                with self.subTest(schema=schema, connected=connected):
                    model, w = self.house(schema, connected)
                    window = model.by_type("IfcWindow")[0]
                    at = self.place(window)
                    cs = self.edit(model, w, start=[3, 0.5], end=[3, 3.8])
                    self.assertEqual((len(cs.wall_clips(w)), cs.reached_roof(w) is not None), (2, connected))
                    self.assertEqual(self.place(window), at)
                    self.assertAlmostEqual(cs.wall_frame(w)["height"], RIDGE, 6)
                    for y, z in ((0.5, 2.5 + 0.6 * T30), (2.0, RIDGE), (3.8, 2.5 + 0.3 * T30)):
                        self.assertAlmostEqual(top_at(w, 1, y), z, 4)
                    self.assertAlmostEqual(cs.parameters(w)["cut"], RIDGE, 5)
                    cs = self.edit(model, w, height=3.0)  # level at 3 m, and under the faces where they are lower
                    self.assertEqual((len(cs.wall_clips(w)), cs.reached_roof(w) is not None), (2, connected))
                    self.assertAlmostEqual(top_at(w, 1, 0.5), 2.5 + 0.6 * T30, 4)
                    self.assertAlmostEqual(max(top_at(w, 1, y) for y in (0.5, 3.8, 0.5 + (0.5 - 0.6 * T30) / T30)), 3.0, 4)
                    cs = self.edit(model, w, start=[3, 0.8])  # its own height stays with another length
                    self.assertAlmostEqual(cs.wall_frame(w)["height"], 3.0, 6)
                    self.assertEqual(len(cs.wall_clips(w)), 2)
                    cs = self.edit(model, w, start=[3, 0.2], height=3.4)
                    self.assertAlmostEqual(cs.wall_frame(w)["height"], 3.4, 6)
                    self.assertAlmostEqual(top_at(w, 1, 0.2), 2.5 + 0.3 * T30, 4)
                    self.assertEqual(self.place(window), at)

    def test_refused(self):
        """What the cut leaves no room for is refused in words, and nothing is lost in silence."""
        for connected in (True, False):
            with self.subTest(connected=connected):
                model, w = self.house(connected=connected)
                self.refused(model, w, "at most %.4g m above its foot" % RIDGE, height=4.5)
                self.refused(model, w, "at most %.4g m above its foot" % RIDGE, height=4.5, start=[3, 0.5])
                self.refused(model, w, "uncut true", start=[3, -4.45])  # the face comes down to the foot there
                self.refused(model, w, "would reach beyond", height=2.0)  # the window's top is at 2.1 m
        model, w = self.house(connected=False)
        self.refused(model, w, "is not known", start=[2, 0.5], end=[4, 2.5])
        self.refused(model, w, "another lean", slant=5)
        self.refused(model, model.by_type("IfcWall")[0], "no roof's cut", uncut=True)

    def test_uncut_and_like(self):
        for connected in (True, False):
            with self.subTest(connected=connected):
                model, w = self.house(connected=connected)
                cs = self.edit(model, w, uncut=True, height=4.5)
                rep, item = cs.body_item(w)
                self.assertEqual((rep.RepresentationType, item.is_a(), cs.reached_roof(w), item.Depth), ("SweptSolid", "IfcExtrudedAreaSolid", None, 4.5))
                self.assertEqual(any("no longer follows roof" in n for n in cs.notes), connected)
        model, w = self.house()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_wall", "like": w.GlobalId, "start": [10, 0], "end": [10, 3], "name": "L"}])
        self.assertEqual((cs.wall_clips(cs.refs["new-1"]), len(cs.wall_clips(w))), ([], 2))

    def test_moved_mirrored_split(self):
        """A cut without a connection goes with a wall that moves as it stands, turns over with one that is mirrored, and stays on both
        parts of one that is split, which merge again; a wall with another cut does not merge."""
        model, w = self.house(connected=False)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_element", "id": w.GlobalId, "start": [4, 1], "end": [4, 3]}])
        self.assertAlmostEqual(top_at(w, 1, 2.0), RIDGE, 4)
        self.assertAlmostEqual(top_at(w, 1, 1.0), 2.5 + 1.1 * T30, 4)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "split_wall", "id": w.GlobalId, "at": 1.5}])
        part = cs.refs["new-1"]
        self.assertAlmostEqual(top_at(w, 1, 2.0), RIDGE, 4)
        self.assertAlmostEqual(top_at(part, 1, 3.0), 2.5 + 1.1 * T30, 4)
        cs.apply([{"tool": "merge_walls", "ids": [w.GlobalId, "new-1"]}])
        self.assertAlmostEqual(top_at(w, 1, 3.0), 2.5 + 1.1 * T30, 4)
        self.assertAlmostEqual(top_at(w, 1, 2.0), RIDGE, 4)
        cs.apply([{"tool": "edit_element", "id": w.GlobalId, "end": [4, 2.6]}, {"tool": "mirror_elements", "ids": [w.GlobalId], "start": [0, 2], "end": [6, 2]}])
        self.assertAlmostEqual(top_at(w, 1, 3.0), 2.5 + 1.1 * T30, 4)  # y 1 to 2.6 is y 1.4 to 3 now
        self.assertAlmostEqual(top_at(w, 1, 1.4), 2.5 + 1.5 * T30, 4)
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [4, 3], "end": [4, 5], "thickness": 0.2, "height": round(RIDGE, 9), "name": "X"}])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "merge_walls", "ids": [w.GlobalId, "new-2"]}])
        self.assertRegex(str(caught.exception), "differ in .*the roof's cut|runs the other way")


@unittest.skipIf(ifcopenshell is None, "IfcOpenShell is missing")
class SiteAndPressureTest(unittest.TestCase):
    def test_borehole_on_the_site(self):
        """A borehole with a stratum right on the site, in a model without a storey; without being named, the site is not taken."""
        model = base_model()
        site = model.by_type("IfcSite")[0]
        for given in (site.GlobalId, "Site", "site"):
            with self.subTest(storey=given):
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_element", "storey": given, "ifc_class": "IfcBorehole", "name": "BH", "at": [5, 6], "z": 12, "shape": None},
                          {"tool": "create_element", "ifc_class": "IfcGeotechnicalStratum", "predefined_type": "SOLID", "name": "Clay", "at": [5, 6], "z": 9, "part_of": "new-1",
                           "shape": {"profile": "circle", "radius": 0.1, "depth": 3, "along": "z"}},
                          {"tool": "set_properties", "ids": ["new-2"], "pset": "Pset_SolidStratumCapacity", "properties": {"CohesionBehaviour": 25000}}])
                hole, clay = cs.refs["new-1"], cs.refs["new-2"]
                self.assertEqual((hole.ContainedInStructure[0].RelatingStructure, el.get_aggregate(clay), clay.ContainedInStructure), (site, hole, ()))
                self.assertEqual([round(v, 6) for v in core._cs_placement(clay.ObjectPlacement)[3]], [5, 6, 9])
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(model).apply([{"tool": "create_element", "ifc_class": "IfcBorehole", "at": [0, 0], "shape": None}])
        self.assertIn("or give a site", str(caught.exception))
        with self.assertRaises(core.ModelOpsError):
            core.ChangeSet(model).apply([{"tool": "create_wall", "storey": "Site", "start": [0, 0], "end": [3, 0]}])

    def test_storey_goes_first(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Site", "elevation": 0}], "grid": None},
                  {"tool": "create_element", "storey": "Site", "ifc_class": "IfcColumn", "at": [0, 0], "shape": {"profile": "circle", "radius": 0.1, "depth": 3, "along": "z"}}])
        self.assertTrue(el.get_container(cs.refs["new-1"]).is_a("IfcBuildingStorey"))

    def cohesion(self, unit=None):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(([{"tool": "set_units", "pressure": unit}] if unit else []) + [
            {"tool": "create_element", "storey": "Site", "ifc_class": "IfcGeotechnicalStratum", "predefined_type": "SOLID", "name": "Clay", "at": [0, 0],
             "shape": {"profile": "circle", "radius": 0.1, "depth": 3, "along": "z"}},
            {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_SolidStratumCapacity", "properties": {"CohesionBehaviour": 25}}])
        return model, model.by_type("IfcPropertySingleValue")[-1]

    def test_pressure(self):
        model, p = self.cohesion("kPa")
        self.assertEqual((p.Name, p.NominalValue.is_a(), p.NominalValue.wrappedValue), ("CohesionBehaviour", "IfcPressureMeasure", 25.0))
        unit = next(u for u in model.by_type("IfcSIUnit") if u.UnitType == "PRESSUREUNIT")
        self.assertEqual((unit.Prefix, unit.Name), ("KILO", "PASCAL"))
        cs = core.ChangeSet(model)
        self.assertEqual(cs.project_facts()["units"]["pressure"], "kPa")
        with self.assertRaises(core.ModelOpsError):
            core.ChangeSet(model).apply([{"tool": "set_units", "pressure": "MPa"}])
        cs.apply([{"tool": "set_units", "pressure": "MPa", "convert": True}])
        self.assertAlmostEqual(p.NominalValue.wrappedValue, 0.025, 12)
        self.assertEqual(sum(1 for u in model.by_type("IfcSIUnit") if u.UnitType == "PRESSUREUNIT"), 1)
        self.assertEqual(cs.findings()[1], 0)
        # A model without the unit counts in pascals: the values are recalculated from there, or the choice is asked for.
        model, p = self.cohesion()
        self.assertIsNone(core.ChangeSet(model).project_facts()["units"]["pressure"])
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(model).apply([{"tool": "set_units", "pressure": "kPa"}])
        self.assertIn("pressure from Pa to kPa", str(caught.exception))
        core.ChangeSet(model).apply([{"tool": "set_units", "pressure": "kPa", "convert": True}])
        self.assertAlmostEqual(p.NominalValue.wrappedValue, 0.025, 12)


if __name__ == "__main__":
    unittest.main()
