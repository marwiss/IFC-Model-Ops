# SPDX-License-Identifier: AGPL-3.0-or-later
"""The project's units, contexts and true north (1.58.0, catalogue 1.49.0): set_units with every number recalculated or the units alone,
create_context and set_true_north, and project_facts, which reads them back."""

import importlib.util
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ifc_model_ops as core  # noqa: E402
from test_core import base_model, examples, rule_errors  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")
MM = {"tool": "set_units", "length": "mm", "area": "mm2", "volume": "cm3", "angle": "deg", "convert": True}
BACK = {"tool": "set_units", "length": "m", "area": "m2", "volume": "m3", "angle": "rad", "convert": True}


def boxes(model):
    """Every product's box and volume in the world, in metres, by GlobalId, as the geometry kernel draws them. Where the kernel
    reads no units (a project library in the file, see _kernel_scale) it takes the angle of a revolved solid for radians too, so it is
    given radians while it draws."""
    import ifcopenshell.geom
    import ifcopenshell.util.shape
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out, bent = {}, []
    if core._kernel_scale(model.by_type("IfcProject")[0]) != 1:
        bent = [(x, x.Angle) for x in model.by_type("IfcRevolvedAreaSolid")]
    for x, angle in bent:
        x.Angle = angle * core._read_unit(model, "PLANEANGLEUNIT")
    for p in model.by_type("IfcElement") + model.by_type("IfcSpace"):
        if p.Representation is None or not any(r.RepresentationIdentifier == "Body" for r in p.Representation.Representations):
            continue
        try:
            g = ifcopenshell.geom.create_shape(settings, p).geometry
        except RuntimeError:
            continue
        v, k = g.verts, core._kernel_scale(p)
        out[p.GlobalId] = [k * f(v[i::3]) for i in range(3) for f in (min, max)] + [k ** 3 * ifcopenshell.util.shape.get_volume(g), len(v)]
    for x, angle in bent:
        x.Angle = angle
    return out


def rounded(x):
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return [rounded(v) for v in x] if isinstance(x, (list, tuple)) else float("%.9g" % x) if isinstance(x, float) else x


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class UnitsTest(unittest.TestCase):
    STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}
    HOUSE = [STOREY] + [{"tool": "create_wall", "storey": "Plan 2", "start": a, "end": b, "thickness": 0.2, "height": 3} for a, b in (([0, 0], [6, 0]), ([6, 0], [6, 4]))] + [
        {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door"},
        {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": None, "name": "C", "at": [3, 2], "z": 0, "rotation": 30, "shape": {"profile": "circle", "radius": 0.2, "depth": 3}}]

    def refused(self, cs, op, words):
        with self.assertRaises(core.ModelOpsError, msg=op) as caught:
            cs.apply([op])
        self.assertIn(words, str(caught.exception))

    def close(self, a, b, where="", places=5):
        self.assertEqual(set(a), set(b), where)
        for k in a:
            same = a[k][-1] == b[k][-1]  # else a round shape, which the kernel divides after the file's unit
            for x, y in zip(a[k][:-1], b[k][:-1]):
                self.assertAlmostEqual(x, y, places if same else 1, "%s %s" % (where, k))

    def test_kernel_scale_with_a_library(self):
        """A project library beside the project, without units and with the project's: _kernel_scale gives metres of what the kernel
        draws in either, whichever version of IfcOpenShell it is (0.9.1 reads past a library without units, 0.9.0 past none)."""
        import ifcopenshell.guid
        model = base_model()
        core.ChangeSet(model).apply(self.HOUSE)
        core.ChangeSet(model).apply([MM])
        plain = boxes(model)
        library = model.create_entity("IfcProjectLibrary", ifcopenshell.guid.new(), Name="L")
        self.close(plain, boxes(model), "a library without units")
        library.UnitsInContext = model.by_type("IfcProject")[0].UnitsInContext
        self.close(plain, boxes(model), "a library with units")

    def test_conversion_keeps_every_size(self):
        """The catalogue's examples, all operations, converted to millimetres and degrees and back: the geometry kernel draws every
        element the same, the facts (in metres) are the same, and no schema rule breaks."""
        model = base_model()
        core.ChangeSet(model).apply([o for o in examples() if o["tool"] != "set_units"])
        facts, shapes, rules = core.facts(model), boxes(model), len(rule_errors(model))
        self.assertGreater(len(shapes), 40)
        for op, unit in ((MM, "mm"), (BACK, "m")):
            cs = core.ChangeSet(model)
            cs.apply([op])
            self.assertEqual(cs.project_facts()["units"]["length"], unit)
            self.close(shapes, boxes(model), unit)
            now = core.facts(model)
            for key in facts:
                if key in (("georeferencing",) if unit == "m" else ("georeferencing", "elements", "types")):  # with properties, in the file's unit
                    continue
                self.assertEqual(rounded(now[key]), rounded(facts[key]), (unit, key))
            self.assertLessEqual(len(rule_errors(model)), rules, unit)
        self.assertEqual({k: v for k, v in now["georeferencing"][0].items()}, facts["georeferencing"][0], "the map conversion's scale too")

    def test_every_schema(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                core.ChangeSet(model).apply(self.HOUSE)
                shapes = boxes(model)
                cs = core.ChangeSet(model)
                cs.apply([{**MM, "length": "ft", "area": "ft2", "volume": "ft3"}, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3}])
                got = boxes(model)
                new = got.pop(cs.refs["new-1"].GlobalId)
                self.close(shapes, got, schema)
                self.assertAlmostEqual(new[1] - new[0], 6, 5, "a step after it still takes metres")
                self.assertAlmostEqual(model.by_type("IfcBuildingStorey")[1].Elevation or cs.storey("Plan 2").ObjectPlacement.RelativePlacement.Location.Coordinates[2], 3 / 0.3048, 6)
                self.assertEqual({k: cs.project_facts()["units"][k] for k in ("length", "area", "volume", "angle")}, {"length": "ft", "area": "ft2", "volume": "ft3", "angle": "deg"})
                self.assertAlmostEqual(cs.project_facts()["contexts"][0]["precision"], 1e-5, 12)
                self.assertEqual(rule_errors(model), [])

    def test_units_of_their_own(self):
        """A property, a quantity or a table column with a unit of its own keeps its number; one without follows."""
        import ifcopenshell.api.pset
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply(self.HOUSE)
        wall = cs.refs["new-1"]
        cm = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE")
        own = model.create_entity("IfcPropertySingleValue", "Own", None, model.create_entity("IfcLengthMeasure", 25.0), cm)
        plain = model.create_entity("IfcPropertySingleValue", "Plain", None, model.create_entity("IfcPositiveLengthMeasure", 0.25), None)
        real = model.create_entity("IfcPropertySingleValue", "Real", None, model.create_entity("IfcReal", 0.25), None)
        bounded = model.create_entity("IfcPropertyBoundedValue", "Bounded", None, model.create_entity("IfcLengthMeasure", 2.0), model.create_entity("IfcLengthMeasure", 1.0), None, None)
        table = model.create_entity("IfcPropertyTableValue", "Table", None, [model.create_entity("IfcLengthMeasure", 1.0)], [model.create_entity("IfcLengthMeasure", 1.0)], None, None, cm, None)
        pset = ifcopenshell.api.pset.add_pset(model, product=wall, name="X")
        pset.HasProperties = [own, plain, real, bounded, table]
        site = model.by_type("IfcSite")[0]
        site.RefLatitude = (59, 20, 0)
        core.ChangeSet(model).apply([MM])
        self.assertEqual([own.NominalValue.wrappedValue, plain.NominalValue.wrappedValue, real.NominalValue.wrappedValue, bounded.UpperBoundValue.wrappedValue, bounded.LowerBoundValue.wrappedValue],
                         [25, 250, 0.25, 2000, 1000])
        self.assertEqual((plain.NominalValue.is_a(), table.DefiningValues[0].wrappedValue, table.DefinedValues[0].wrappedValue), ("IfcPositiveLengthMeasure", 1000, 1))
        self.assertEqual(tuple(site.RefLatitude), (59, 20, 0))
        door = model.by_type("IfcDoor")[0]
        self.assertEqual((door.OverallWidth, door.OverallHeight), (900, 2100))

    def test_parameters(self):
        """The parameters of a circle are angles and those of a line follow its vector; a place in the parameters of a curved surface
        is refused, with nothing changed."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply(self.HOUSE)
        circle = model.createIfcCircle(model.createIfcAxis2Placement2D(model.createIfcCartesianPoint([0.0, 0.0]), None), 1.5)
        arc = model.create_entity("IfcTrimmedCurve", circle, [model.create_entity("IfcParameterValue", 0.0)], [model.create_entity("IfcParameterValue", math.pi / 2)], True, "PARAMETER")
        line = model.createIfcLine(model.createIfcCartesianPoint([0.0, 0.0]), model.createIfcVector(model.createIfcDirection([1.0, 0.0]), 1.0))
        cut = model.create_entity("IfcTrimmedCurve", line, [model.create_entity("IfcParameterValue", 0.0)], [model.create_entity("IfcParameterValue", 2.5)], True, "PARAMETER")
        core.ChangeSet(model).apply([MM])
        self.assertEqual((circle.Radius, arc.Trim2[0].wrappedValue, cut.Trim2[0].wrappedValue, line.Dir.Magnitude), (1500, 90, 2.5, 1000))
        cylinder = model.createIfcCylindricalSurface(model.createIfcAxis2Placement3D(model.createIfcCartesianPoint([0.0, 0.0, 0.0]), None, None), 100.0)
        model.createIfcPcurve(cylinder, model.createIfcPolyline([model.createIfcCartesianPoint([0.0, 0.0]), model.createIfcCartesianPoint([1.0, 0.0])]))
        self.refused(core.ChangeSet(model), BACK, "a curve in the parameters of an IfcCylindricalSurface; nothing is changed")
        self.assertEqual((circle.Radius, core.ChangeSet(model).project_facts()["units"]["length"]), (1500, "mm"))

    def test_without_conversion(self):
        """A choice is asked for when there are numbers; false changes the unit alone, and a model without any takes the unit."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "set_units", "length": "mm", "currency": "SEK"}])
        self.assertEqual((cs.project_facts()["units"]["length"], cs.project_facts()["currency"], cs.scale), ("mm", "SEK", 0.001))
        self.assertAlmostEqual(cs.project_facts()["contexts"][0]["precision"], 1e-5, 12)
        cs.apply(self.HOUSE)
        self.refused(cs, {"tool": "set_units", "length": "m"}, "convert true recalculates them")
        self.refused(cs, {"tool": "set_units", "length": "m", "convert": True}, "goes first in a change set")
        self.refused(cs, {"tool": "set_units", "length": "yd"}, "length must be one of m, dm")
        self.refused(cs, {"tool": "set_units"}, "give length")
        wide = boxes(model)
        other = core.ChangeSet(model)
        other.apply([{"tool": "set_units", "length": "cm", "convert": False}])
        self.close({k: [10 * x for x in v[:6]] + v[7:] for k, v in wide.items()}, {k: v[:6] + v[7:] for k, v in boxes(model).items()}, places=1)
        self.assertTrue(any("the unit alone is changed" in n for n in other.notes))
        self.assertEqual(rule_errors(model), [])

    def test_costs_keep_their_sense(self):
        """A price per square metre is one after a conversion, too, and amounts are never recalculated."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply(self.HOUSE + [{"tool": "create_cost_schedule", "name": "E", "currency": "SEK"}, {"tool": "create_cost_item", "name": "Walls", "values": [{"amount": 100}]},
                               {"tool": "assign_cost", "item": "Walls", "ids": ["new-1"], "quantity_name": "NetSideArea"},
                               {"tool": "create_cost_item", "name": "Paint", "values": [{"amount": 5}], "quantities": [{"name": "A", "value": 7, "unit": "m2"}]}])
        before = cs.cost_facts()["items"]
        after = core.ChangeSet(model)
        after.apply([MM])
        now = after.cost_facts()["items"]
        self.assertAlmostEqual(now[0]["quantities"][0]["value"], before[0]["quantities"][0]["value"], 6)
        self.assertEqual((now[0]["values"][0]["amount"], now[0]["values"][0]["unit_basis"]), (100, {"value": 1, "unit": "m2"}))
        self.assertEqual((now[1]["quantities"][0]["value"], now[1]["values"][0]["unit_basis"], after.m.by_guid(now[1]["id"]).CostQuantities[0].AreaValue), (7, None, 7))
        self.assertEqual(rule_errors(model), [])
        self.refused(after, {"tool": "set_units", "currency": "EUR"}, "2 amounts in SEK, and IFC knows no exchange rate")
        after.apply([{"tool": "set_units", "currency": "EUR", "convert": False}])
        self.assertEqual(after.project_facts()["currency"], "EUR")

    def test_contexts_and_north(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_context", "type": "Plan"}, {"tool": "create_context", "type": "Plan", "identifier": "FootPrint", "target_view": "PLAN_VIEW", "parent": "new-1"},
                          {"tool": "create_context", "type": "Model", "identifier": "Box", "target_view": "MODEL_VIEW"}, {"tool": "set_true_north", "angle": 30}])
                rows = {(c["type"], c["identifier"]): c for c in cs.project_facts()["contexts"]}
                self.assertEqual((rows["Plan", None]["dimension"], rows["Plan", None]["precision"], rows["Plan", "FootPrint"]["precision"], rows["Plan", "FootPrint"]["target_view"]), (2, 1e-5, 1e-5, "PLAN_VIEW"))
                self.assertEqual(rows["Model", "Box"]["parent"], rows["Model", None]["id"])
                self.assertTrue(all(abs(c["true_north"] - 30) < 1e-9 for c in rows.values()))
                x, y = model.by_type("IfcGeometricRepresentationContext")[0].TrueNorth.DirectionRatios
                self.assertTrue(math.isclose(x, 0.5) and math.isclose(y, math.sqrt(3) / 2), "clockwise from +y")
                self.assertEqual(rule_errors(model), [])
                self.refused(cs, {"tool": "create_context", "type": "Plan"}, "has a Plan context already")
                self.refused(cs, {"tool": "create_context", "type": "Model", "identifier": "Body", "target_view": "MODEL_VIEW"}, "has the sub-context Model/Body/MODEL_VIEW already")
                self.refused(cs, {"tool": "create_context", "type": "Model", "identifier": "Body"}, "needs both an identifier")
                self.refused(cs, {"tool": "create_context", "type": "Model", "identifier": "X", "target_view": "PLAN_VIEW", "precision": 0.1}, "its parent's precision")
                self.refused(core.ChangeSet(base_model(schema)), {"tool": "create_context", "type": "Plan", "precision": 0.01}, "IFC wants one precision in all of them")
                self.refused(cs, {"tool": "create_context", "type": "Section"}, "type must be Model or Plan")
                cs.apply([{"tool": "set_true_north", "angle": None}])
                self.assertIsNone(cs.project_facts()["contexts"][0]["true_north"])
        cs.apply([])
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "set_site", "latitude": 59.5, "longitude": 15, "elevation": None, "crs": "EPSG:3006", "eastings": 500000, "northings": 6600000, "rotation": 12}])
        self.refused(cs, {"tool": "set_true_north", "angle": 40}, "map conversion turns it 12.0000 degrees")
        cs.apply([{"tool": "set_true_north", "angle": 12}])


if __name__ == "__main__":
    unittest.main()
