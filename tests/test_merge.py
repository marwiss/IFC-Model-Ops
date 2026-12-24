# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of merge_models (B-199): a model and its linked models made one file, in IFC2X3, IFC4 and IFC 4.3. A federation that
shares its site, building and storeys gets one building with both models' contents; a GlobalId both models have with other
content is renewed, kept or replaced as asked; other schemas and units are refused; the result passes IfcOpenShell's checks, and
the inputs stay as they were. Also the command line's merge.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
import contextlib
import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
import ifcopenshell.util.placement as placement  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
SHARED = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}],
           "grid": {"x_spacing": 6, "x_count": 2, "y_spacing": 5, "y_count": 2}},
          {"tool": "define_type", "kind": "wall", "name": "EW1", "layers": [{"material": "Concrete", "thickness": 0.2, "category": "concrete", "role": "load_bearing"}]}]


def copy(model):
    return ifcopenshell.file.from_string(model.to_string())


def reopened(model):
    """The model written as a STEP file and read back."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "m.ifc")
        model.write(path)
        return ifcopenshell.open(path)


def contents(model):
    """{storey name: sorted names of what it contains}."""
    return {s.Name: sorted(e.Name for r in s.ContainsElements for e in r.RelatedElements) for s in model.by_type("IfcBuildingStorey")}


def occurrences(t):
    """The names of a type's occurrences, in each schema's form."""
    rels = t.ObjectTypeOf if t.file.schema == "IFC2X3" else t.Types
    return sorted(o.Name for r in rels for o in r.RelatedObjects)


def federation(schema):
    """The shared model (site, building, two storeys, a grid and a wall type), and the architect's and the engineer's models made
    from it: a wall with a window and a fire rating on Plan 1, and a wall on Plan 2 and a column on Plan 1, both walls of the type."""
    shared = base_model(schema)
    cs = core.ChangeSet(shared)
    cs.apply(SHARED)
    wall_type = cs.refs["new-1"].GlobalId
    arch = copy(shared)
    core.ChangeSet(arch).apply([
        {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "A1", "type": wall_type},
        {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "W1"},
        {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}])
    struct = copy(shared)
    core.ChangeSet(struct).apply([
        {"tool": "create_wall", "storey": "Plan 2", "start": [0, 5], "end": [6, 5], "thickness": 0.2, "height": 3, "name": "S1", "type": wall_type},
        {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C1", "at": [6, 5],
         "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}])
    return arch, struct


class MergeTest(unittest.TestCase):
    def merged(self, base, others, **kw):
        """merge_models, with the inputs checked unchanged, the GlobalIds unique and the result valid once written and read back."""
        before = [m.to_string() for m in [base] + others]
        result, report = core.merge_models(base, others, **kw)
        self.assertEqual([m.to_string() for m in [base] + others], before, "the inputs stay as they were")
        self.assertEqual(report["issues"], [])
        guids = [e.GlobalId for e in result.by_type("IfcRoot")]
        self.assertEqual(len(guids), len(set(guids)), "every GlobalId once")
        self.assertEqual(len(result.by_type("IfcProject")), 1)
        self.assertEqual(rule_errors(reopened(result)), [])
        return result, report

    def test_federation_shares_the_building(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                arch, struct = federation(schema)
                m, report = self.merged(arch, [struct])
                self.assertEqual(len(m.by_type("IfcSite")), 1)
                self.assertEqual(len(m.by_type("IfcBuilding")), 1)
                self.assertEqual(len(m.by_type("IfcGrid")), 1)
                self.assertEqual(contents(m), {"Plan 1": ["A1", "C1", "Grid", "W1"], "Plan 2": ["S1"]})
                [wall_type] = m.by_type("IfcWallType")
                self.assertEqual(occurrences(wall_type), ["A1", "S1"], "one type, both models' walls of it")
                self.assertEqual([x.Name for x in m.by_type("IfcMaterial")], ["Concrete"])
                self.assertEqual(len(m.by_type("IfcGeometricRepresentationContext")), len(arch.by_type("IfcGeometricRepresentationContext")))
                [one] = report["inputs"]
                self.assertEqual(one["products_added"], 2)
                self.assertGreaterEqual(one["objects_merged"], 6, "project's site, building, storeys, grid, type ...")
                self.assertEqual(one["relationships_joined"], 1, "the type's occurrences")
                # The containment of Plan 1 differs between the two (each added its own), so it is renewed; the rest is the same.
                self.assertEqual([(c["ifc_class"], c["resolution"]) for c in report["conflicts"]], [("IfcRelContainedInSpatialStructure", "new")])
                s1 = next(w for w in m.by_type("IfcWall") if w.Name == "S1")
                self.assertEqual([round(float(v), 6) for v in (getattr(placement, "get_local_placement", None) or placement.get_placement)(s1.ObjectPlacement)[:3, 3]], [0.0, 5.0, 3.0])
                self.assertEqual(s1.ObjectPlacement.PlacementRelTo.PlacesObject[0].Name, "Plan 2", "placed in the base's storey")
                self.assertTrue(arch.by_id(s1.ObjectPlacement.PlacementRelTo.id()), "the base's own placement")

    def test_models_that_share_nothing(self):
        """Two models made apart: the other's site comes under the base's project beside the base's, with its building and storey."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                arch, _ = federation(schema)
                other = base_model(schema)
                core.ChangeSet(other).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Level 0", "elevation": 0}], "grid": None},
                                             {"tool": "create_wall", "storey": "Level 0", "start": [20, 0], "end": [24, 0], "thickness": 0.3, "height": 3, "name": "X1"}])
                m, report = self.merged(arch, [other])
                [project] = m.by_type("IfcProject")
                self.assertEqual(sorted(s.is_a() for r in project.IsDecomposedBy for s in r.RelatedObjects), ["IfcSite", "IfcSite"])
                self.assertEqual(len(m.by_type("IfcBuilding")), 2)
                self.assertEqual(contents(m)["Level 0"], ["X1"])
                self.assertEqual(report["conflicts"], [])
                self.assertEqual(report["inputs"][0]["objects_merged"], 0)

    def clash(self, schema="IFC4X3_ADD2"):
        """The architect's model, and the engineer's that has A1 by its GlobalId with another name and a wall of its own."""
        arch, struct = federation(schema)
        a1 = next(w for w in arch.by_type("IfcWall") if w.Name == "A1")
        other = copy(arch)
        other.by_guid(a1.GlobalId).Name = "A1 changed"
        core.ChangeSet(other).apply([{"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [0, 5], "thickness": 0.2, "height": 3, "name": "S2"}])
        return arch, other, a1

    def test_clash_renewed(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                arch, other, a1 = self.clash(schema)
                m, report = self.merged(arch, [other])
                walls = {w.Name: w.GlobalId for w in m.by_type("IfcWall")}
                self.assertEqual(sorted(walls), ["A1", "A1 changed", "S2"])
                self.assertEqual(walls["A1"], a1.GlobalId, "the base's keeps its GlobalId")
                renewed = [c for c in report["conflicts"] if c["ifc_class"] == "IfcWall"]
                self.assertEqual(renewed, [{"input": 1, "global_id": a1.GlobalId, "ifc_class": "IfcWall", "base_class": "IfcWall",
                                            "resolution": "new", "new_global_id": walls["A1 changed"]}])
                self.assertGreaterEqual(report["inputs"][0]["global_ids_renewed"], 1)

    def test_clash_kept(self):
        arch, other, a1 = self.clash()
        m, report = self.merged(arch, [other], guid_conflict="base")
        self.assertEqual(sorted(w.Name for w in m.by_type("IfcWall")), ["A1", "S2"])
        self.assertEqual(m.by_guid(a1.GlobalId).Name, "A1")
        self.assertEqual(m.by_guid(a1.GlobalId).id(), a1.id())
        self.assertEqual(contents(m), {"Plan 1": ["A1", "Grid", "W1"], "Plan 2": ["S2"]})
        self.assertEqual({c["resolution"] for c in report["conflicts"]}, {"base"})
        self.assertGreaterEqual(report["inputs"][0]["kept_base"], 1)

    def test_clash_replaced(self):
        arch, other, a1 = self.clash()
        m, report = self.merged(arch, [other], guid_conflict="other")
        self.assertEqual(sorted(w.Name for w in m.by_type("IfcWall")), ["A1 changed", "S2"])
        wall = m.by_guid(a1.GlobalId)
        self.assertEqual((wall.Name, wall.id()), ("A1 changed", a1.id()), "the other's content in the base's instance")
        self.assertEqual(contents(m), {"Plan 1": ["A1 changed", "Grid", "W1"], "Plan 2": ["S2"]})
        self.assertGreaterEqual(report["inputs"][0]["replaced_base"], 1)

    def test_three_models(self):
        """The base and two others: each other is merged into what the ones before made."""
        arch, struct = federation("IFC4")
        mep = copy(struct)
        core.ChangeSet(mep).apply([{"tool": "create_element", "storey": "Plan 2", "ifc_class": "IfcColumn", "name": "C2", "at": [0, 5],
                                    "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}])
        m, report = self.merged(arch, [struct, mep])
        self.assertEqual(contents(m), {"Plan 1": ["A1", "C1", "Grid", "W1"], "Plan 2": ["C2", "S1"]})
        self.assertEqual([r["input"] for r in report["inputs"]], [1, 2])
        self.assertEqual(report["inputs"][1]["products_added"], 1, "the third brings its own column; the rest the second brought")

    def test_refusals(self):
        arch, struct = federation("IFC4X3_ADD2")
        with self.assertRaises(core.ModelOpsError) as caught:
            core.merge_models(arch, [federation("IFC4")[1]])
        self.assertIn("same schema", str(caught.exception))
        mm = copy(struct)
        next(u for u in mm.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT").Prefix = "MILLI"
        with self.assertRaises(core.ModelOpsError) as caught:
            core.merge_models(arch, [mm])
        self.assertIn("length in millimetre", str(caught.exception))
        self.assertEqual(caught.exception.code, "units")
        with self.assertRaises(core.ModelOpsError):
            core.merge_models(arch, [struct], guid_conflict="mine")
        with self.assertRaises(core.ModelOpsError):
            core.merge_models(arch, [])

    def test_units_converted(self):
        """units="convert" merges a model in millimetres into one in metres and the other way, everything its size and place (1.77.0)."""
        from test_units import MM, boxes
        for schema in SCHEMAS:
            with self.subTest(schema):
                arch, struct = federation(schema)
                sizes = {**boxes(arch), **boxes(struct)}
                mm = copy(struct)
                core.ChangeSet(mm).apply([MM])
                text = mm.to_string()
                for base, other, words in ((arch, mm, ["mm", "m"]), (mm, arch, ["m", "mm"])):
                    m, report = self.merged(base, [other], units="convert")
                    self.assertEqual(report["inputs"][0]["units"]["length"], words)
                    self.assertEqual(sorted(w.Name for w in m.by_type("IfcWall")), ["A1", "S1"])
                    self.assertEqual(len(m.by_type("IfcWallType")), 1, "the type both have is one")
                    got = boxes(m)
                    self.assertEqual(set(got), set(sizes))
                    for k, v in sizes.items():
                        for x, y in zip(got[k][:-1], v[:-1]):
                            self.assertAlmostEqual(x, y, 4)
                self.assertEqual(mm.to_string(), text, "the input is not changed")
                self.assertIsNone(self.merged(arch, [struct], units="convert")[1]["inputs"][0]["units"])

    ANGLED = ("U", "I", "L", "arc", "turned", "ramp")

    def angled(self, schema):
        """The engineer's model with what counts in angles: a pitched roof, profiles with sloping flanges, an arc cut by its parameters, a
        solid turned round an axis, and a slope as a property."""
        m = federation(schema)[1]
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "create_roof", "storey": "Plan 2", "outline": [[0, 0], [6, 0], [6, 5], [0, 5]], "pitch": 27, "shape": "hip", "thickness": 0.2, "name": "R"}])
        [column] = m.by_type("IfcColumn")
        context = column.Representation.Representations[0].ContextOfItems
        storey = next(s for s in m.by_type("IfcBuildingStorey") if s.Name == "Plan 1")
        point = lambda *x: m.createIfcCartesianPoint([float(v) for v in x])  # noqa: E731
        flat = m.createIfcAxis2Placement2D(point(0, 0), None)
        place, up = m.createIfcAxis2Placement3D(point(0, 0, 0), None, None), m.createIfcDirection([0.0, 0.0, 1.0])
        u = m.create_entity("IfcUShapeProfileDef", ProfileType="AREA", ProfileName="U", Position=flat, Depth=0.2, FlangeWidth=0.075, WebThickness=0.0085, FlangeThickness=0.0115, FlangeSlope=math.radians(8))
        steel = m.create_entity("IfcLShapeProfileDef", ProfileType="AREA", ProfileName="L", Position=flat, Depth=0.1, Width=0.1, Thickness=0.01, LegSlope=math.radians(3))
        i = m.create_entity("IfcTShapeProfileDef", ProfileType="AREA", ProfileName="I", Position=flat, Depth=0.2, FlangeWidth=0.2, WebThickness=0.01, FlangeThickness=0.015, FlangeSlope=math.radians(4))
        circle = m.createIfcCircle(flat, 1.5)
        cut = m.create_entity("IfcTrimmedCurve", circle, [m.create_entity("IfcParameterValue", 0.0)], [m.create_entity("IfcParameterValue", math.radians(100))], True, "PARAMETER")
        chord = m.createIfcPolyline([point(1.5 * math.cos(math.radians(100)), 1.5 * math.sin(math.radians(100))), point(1.5, 0)])
        ring = m.createIfcCompositeCurve([m.createIfcCompositeCurveSegment("CONTINUOUS", True, c) for c in (cut, chord)], False)
        arc = m.create_entity("IfcArbitraryClosedProfileDef", "AREA", "arc", ring)
        box = m.create_entity("IfcRectangleProfileDef", "AREA", "box", m.createIfcAxis2Placement2D(point(2, 0), None), 0.4, 0.3)
        axis = m.createIfcAxis1Placement(point(0, 0, 0), m.createIfcDirection([0.0, 1.0, 0.0]))
        solids = [(n, m.createIfcExtrudedAreaSolid(p, place, up, 2.0)) for n, p in (("U", u), ("I", i), ("L", steel), ("arc", arc))]
        solids.append(("turned", m.createIfcRevolvedAreaSolid(box, place, axis, math.radians(70))))
        import ifcopenshell.api.pset
        for n, (name, solid) in enumerate(solids):
            e = m.create_entity("IfcBeam", GlobalId=ifcopenshell.guid.new(), OwnerHistory=column.OwnerHistory, Name=name)
            e.ObjectPlacement = m.createIfcLocalPlacement(storey.ObjectPlacement, m.createIfcAxis2Placement3D(point(10 + 5 * n, 0, 0), None, None))
            e.Representation = m.createIfcProductDefinitionShape(None, None, [m.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])])
            m.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=column.OwnerHistory, RelatedElements=[e], RelatingStructure=storey)
        pset = ifcopenshell.api.pset.add_pset(m, product=column, name="Pset_ColumnCommon")
        pset.HasProperties = [m.create_entity("IfcPropertySingleValue", "Slope", None, m.create_entity("IfcPlaneAngleMeasure", math.radians(83)), None)]
        return m

    def slope(self, m):
        import ifcopenshell.util.element
        import ifcopenshell.util.unit
        c = next(c for c in m.by_type("IfcColumn") if c.Name == "C1")
        return ifcopenshell.util.element.get_psets(c)["Pset_ColumnCommon"]["Slope"] * ifcopenshell.util.unit.calculate_unit_scale(m, "PLANEANGLEUNIT")

    def test_angles_converted(self):
        """A model in degrees merged into one in radians and the other way (P-770): roofs, profiles, arcs and slopes keep their size."""
        from test_units import boxes
        for schema in SCHEMAS:
            with self.subTest(schema):
                arch, rad = federation(schema)[0], self.angled(schema)
                sizes = {**boxes(arch), **boxes(rad)}
                self.assertTrue({e.GlobalId for e in rad.by_type("IfcBeam")} <= set(sizes))
                deg = copy(rad)
                core.ChangeSet(deg).apply([{"tool": "set_units", "angle": "deg", "convert": True}])
                turned = copy(arch)
                core.ChangeSet(turned).apply([{"tool": "set_units", "angle": "deg", "convert": True}])
                for base, other, words in ((arch, deg, ["deg", "rad"]), (turned, rad, ["rad", "deg"])):
                    with self.assertRaises(core.ModelOpsError) as caught:
                        core.merge_models(base, [other])
                    self.assertEqual(caught.exception.code, "units")
                    self.assertIn("plane angle in", str(caught.exception))
                    m, report = self.merged(base, [other], units="convert")
                    self.assertEqual(report["inputs"][0]["units"], {"angle": words})
                    got = boxes(m)
                    self.assertEqual(set(got), set(sizes))
                    for k, v in sizes.items():
                        for x, y in zip(got[k][:-1], v[:-1]):
                            self.assertAlmostEqual(x, y, 4, m.by_guid(k).Name)
                    self.assertAlmostEqual(self.slope(m), math.radians(83), 9)
                    alone, done = core.convert_units(other, base)
                    self.assertEqual(done, {"angle": words})
                    self.assertAlmostEqual(self.slope(alone), math.radians(83), 9)
                same, done = core.convert_units(rad, arch)
                self.assertIs(same, rad)
                self.assertEqual(done, {})

    def test_angle_unit_as_files_write_it(self):
        """A degree written with fewer decimals is a degree, also in the base, and a model that differs from it by them alone is the same."""
        arch, rad = federation("IFC4")[0], self.angled("IFC4")
        core.ChangeSet(arch).apply([{"tool": "set_units", "angle": "deg", "convert": True}])
        deg = copy(rad)
        core.ChangeSet(deg).apply([{"tool": "set_units", "angle": "deg", "convert": True}])
        unit = next(u for u in arch.by_type("IfcConversionBasedUnit") if u.UnitType == "PLANEANGLEUNIT")
        unit.ConversionFactor.ValueComponent = arch.create_entity("IfcPlaneAngleMeasure", 0.0174532925)
        self.assertAlmostEqual(self.slope(self.merged(arch, [rad], units="convert")[0]), math.radians(83), 6)
        self.assertAlmostEqual(self.slope(self.merged(arch, [deg])[0]), math.radians(83), 6)

    def without(self, m, kind):
        m = copy(m)
        a = m.by_type("IfcProject")[0].UnitsInContext
        a.Units = [u for u in a.Units if getattr(u, "UnitType", None) != kind]
        return m

    def test_unit_one_model_lacks(self):
        """A model that names no unit of a kind takes the other's when it counts nothing in it or when that is SI's own; else it is
        refused, whichever of the two it is (G703)."""
        import ifcopenshell.util.unit
        arch, struct = federation("IFC4")
        bare = self.without(struct, "AREAUNIT")
        text = bare.to_string()
        for q in bare.by_type("IfcElementQuantity"):
            q.Quantities = [x for x in q.Quantities if not x.is_a("IfcQuantityArea")] or q.Quantities
        for base, other, at in ((arch, bare, "other"), (bare, arch, "base")):
            m, report = self.merged(base, [other])
            told = report["inputs"][0]["units_taken"] if at == "other" else report["units_taken"]
            self.assertEqual(told["area"]["unit"], "m2")
            self.assertEqual(len([u for u in m.by_type("IfcProject")[0].UnitsInContext.Units if getattr(u, "UnitType", None) == "AREAUNIT"]), 1)
        self.assertIsNone(self.merged(arch, [struct])[1]["inputs"][0]["units_taken"])
        mm = copy(arch)
        core.ChangeSet(mm).apply([{"tool": "set_units", "area": "mm2", "convert": True}])
        held = self.without(struct, "AREAUNIT")
        self.assertEqual(held.to_string(), text, "the input is not changed")
        wall = held.by_type("IfcWall")[0]
        import ifcopenshell.api.pset
        ifcopenshell.api.pset.add_pset(held, product=wall, name="X").HasProperties = [held.create_entity("IfcPropertySingleValue", "A", None, held.create_entity("IfcAreaMeasure", 3.0), None)]
        for units in core.MERGE_UNIT_CHOICES:
            for base, other in ((mm, held), (held, mm)):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.merge_models(base, [other], units=units)
                self.assertEqual(caught.exception.code, "units")
                self.assertIn("None", str(caught.exception))
        self.assertTrue(self.merged(arch, [held])[1]["inputs"][0]["units_taken"]["area"]["held"])
        with self.assertRaises(core.ModelOpsError):
            core.convert_units(held, mm)

    def test_command_line(self):
        arch, other, a1 = self.clash()
        with tempfile.TemporaryDirectory() as folder:
            paths = [os.path.join(folder, n) for n in ("arch.ifc", "other.ifc", "out.ifc")]
            arch.write(paths[0])
            other.write(paths[1])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["merge", paths[0], paths[1], "-o", paths[2], "--guid-conflict", "base"])
            self.assertEqual(code, 0, out.getvalue())
            report = json.loads(out.getvalue())
            self.assertTrue(report["ok"])
            self.assertEqual((report["output"], report["guid_conflict"], report["issues"]), (paths[2], "base", []))
            written = ifcopenshell.open(paths[2])  # held: IfcOpenShell 0.9.1 lets the file go while its instances are gone through
            self.assertEqual(sorted(w.Name for w in written.by_type("IfcWall")), ["A1", "S2"])
            old = federation("IFC4")[0]
            old.write(paths[1])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["merge", paths[0], paths[1], "-o", paths[2]]), 1)
            self.assertEqual(json.loads(out.getvalue())["errors"][0]["code"], "model_error")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["merge", paths[0], os.path.join(folder, "none.ifc"), "-o", paths[2]]), 2)


if __name__ == "__main__":
    unittest.main()
