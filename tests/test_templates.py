# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every property and quantity set template of IfcOpenShell's library, per schema, through set_properties (1.48.0, catalogue 1.41.0):
each Pset_ set's properties written with one valid value of their kind on an object of a class the template applies to (a material
or a profile where it applies to those), read back with read_properties and, with pytest installed, checked with the schema's
EXPRESS rules; each Qto_ set's quantities written as base quantities. All the templates of the three schemas take some 40 seconds."""

import importlib.util
import math
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
# The classes whose instances set_properties writes, which the EXPRESS rules are checked on.
WRITTEN = re.compile(r"=(IfcProperty|IfcComplexProperty|IfcMaterialProperties|IfcExtendedMaterialProperties|IfcProfileProperties|IfcElementQuantity|IfcQuantity)")


def declaration(schema, name):
    try:
        return schema.declaration_by_name(name)
    except Exception:
        return None


def concrete(schema, name):
    """The class of a name, or its first concrete subclass by name when it is abstract; None when the schema lacks it."""
    d = declaration(schema, name)
    if d is None:
        return None
    if not d.is_abstract():
        return d.name()
    for sub in sorted(d.subtypes(), key=lambda s: s.name()):
        found = concrete(schema, sub.name())
        if found:
            return found
    return None


class Sweep:
    """One model of a schema, with the objects, materials, profiles and referenced entities the templates need."""

    def __init__(self, schema_name):
        import ifcopenshell
        from test_core import base_model
        self.model = base_model(schema_name)
        self.schema = ifcopenshell.schema_by_name(schema_name)
        self.cs = core.ChangeSet(self.model)
        self.objects, self.refs = {}, {}
        self.material = self.model.create_entity("IfcMaterial", Name="Sweep material")

    def target(self, template):
        """(entity, field) to write the template on: an object of the first concrete class of its ApplicableEntity (its ids), a material
        (materials) or a profile (profiles)."""
        cls = core.ChangeSet.template_classes(template)[0]
        if cls == "IfcMaterialDefinition" and declaration(self.schema, cls) is None:
            cls = "IfcMaterial"
        cls = concrete(self.schema, cls)
        if cls is None:
            return None, None
        if cls == "IfcMaterial" or declaration(self.schema, cls)._is("IfcMaterialDefinition"):
            return self.material, "materials"
        if cls not in self.objects:
            self.objects[cls] = self.make(cls)
        return self.objects[cls], "profiles" if self.objects[cls].is_a("IfcProfileDef") else "ids"

    def make(self, cls):
        import ifcopenshell.api.root
        m = self.model
        if declaration(self.schema, cls)._is("IfcProfileDef"):
            curve = m.create_entity("IfcPolyline", [m.create_entity("IfcCartesianPoint", p) for p in ((0., 0.), (1., 0.), (1., 1.), (0., 0.))])
            extra = {}
            if cls != "IfcProfileDef":
                extra["OuterCurve"] = curve
            if cls == "IfcArbitraryProfileDefWithVoids":
                extra["InnerCurves"] = [curve]
            return m.create_entity(cls, ProfileType="AREA", ProfileName="Sweep %s" % cls, **extra)
        return ifcopenshell.api.root.create_entity(m, ifc_class=cls, name="Sweep %s" % cls)

    def referenced(self, cls):
        """An entity of the class (its first concrete subclass) for a reference value to name, made once."""
        m, x2 = self.model, self.model.schema == "IFC2X3"
        if cls in ("IfcMaterial", "IfcMaterialDefinition"):
            return self.material
        if cls == "IfcExternalReference":
            cls = "IfcLibraryReference"
        elif cls == "IfcTimeSeries":
            cls = "IfcIrregularTimeSeries"
        elif cls == "IfcAppliedValue":
            cls = "IfcCostValue"
        cls = concrete(self.schema, cls)
        if cls in self.refs:
            return self.refs[cls]
        if cls == "IfcPerson":
            x = m.create_entity(cls, FamilyName="Example")
        elif cls == "IfcOrganization":
            x = m.create_entity(cls, Name="Example")
        elif cls in ("IfcLibraryReference", "IfcDocumentReference", "IfcClassificationReference"):
            x = m.create_entity(cls, Location="https://example.org/sweep", Name="Sweep")
        elif cls == "IfcCalendarDate":
            x = m.create_entity(cls, 22, 12, 2026)
        elif cls == "IfcLocalTime":
            x = m.create_entity(cls, HourComponent=10)
        elif cls == "IfcDateAndTime":
            x = m.create_entity(cls, self.referenced("IfcCalendarDate"), self.referenced("IfcLocalTime"))
        elif cls == "IfcIrregularTimeSeries":
            at = self.referenced("IfcDateAndTime") if x2 else "2026-12-22T10:00:00"
            value = m.create_entity("IfcIrregularTimeSeriesValue", at, [m.create_entity("IfcReal", 1.0)])
            x = m.create_entity(cls, Name="Sweep", StartTime=at, EndTime=at, TimeSeriesDataType="DISCRETE", DataOrigin="MEASURED", Values=[value])
        elif cls == "IfcCostValue":
            x = m.create_entity(cls, Name="Sweep", **({"CostType": "Sweep"} if x2 else {}))
        else:
            x = m.create_entity(cls)
        self.refs[cls] = x
        return x

    def base(self, measure):
        """The simple type under a measure in the model's schema; for a measure it lacks, the core's fallback (measure_value)."""
        d = declaration(self.schema, measure)
        if d is None:
            return "BOOL" if measure in ("IfcBoolean", "IfcLogical") else "STRING" if measure in ("IfcDate", "IfcDateTime", "IfcTime", "IfcDuration", "IfcURIReference") else "DOUBLE"
        if d.as_select_type() is not None:
            return "STRING"
        try:
            return self.model.create_entity(measure).attribute_type(0)
        except Exception:
            return None

    TEXTS = {"IfcDate": ("2026-12-22", "2026-12-23"), "IfcDateTime": ("2026-12-22T10:00:00", "2026-12-23T10:00:00"), "IfcTime": ("10:00:00", "11:00:00"),
             "IfcDuration": ("P1D", "P2D"), "IfcURIReference": ("https://example.org/a", "https://example.org/b")}

    def single(self, measure, second=False):
        """(given, read back) of one valid value of the measure, another one with second."""
        if measure == "IfcComplexNumber":
            return ([1.0, 3.0], [1.0, 3.0]) if second else ([1.0, 2.0], [1.0, 2.0])
        base = self.base(measure or "IfcLabel")
        if base in ("BOOL", "LOGICAL"):
            return (False, False) if second else (True, True)
        if base == "INT" or (base == "DOUBLE" and "Count" in (measure or "")):
            return (3, 3) if second else (2, 2)
        if base == "DOUBLE":
            return (0.75, 0.75) if second else (0.5, 0.5)
        text = self.TEXTS.get(measure, ("A1", "B2"))[1 if second else 0]
        return text, text

    def value(self, prop):
        """(given, read back) of a valid value of a property template of any kind, or (None, why) when the test has none to give."""
        if prop.is_a("IfcComplexPropertyTemplate"):
            inner = {str(q.Name): self.value(q) for q in prop.HasPropertyTemplates or ()}
            return {"properties": {k: v[0] for k, v in inner.items()}}, {"properties": {k: v[1] for k, v in inner.items()}}
        kind = str(prop.TemplateType or "P_SINGLEVALUE").strip()
        measure = str(prop.PrimaryMeasureType or "").strip() or None
        if kind.startswith("Ifc"):
            kind, measure = "P_SINGLEVALUE", measure or kind
        if kind == "P_SINGLEVALUE":
            return self.single(measure)
        if kind == "P_ENUMERATEDVALUE":
            items = [str(v.wrappedValue) for v in ((prop.Enumerators.EnumerationValues or ()) if prop.Enumerators else ())]
            return (items[0], items[0]) if items else (None, "an enumeration without values")
        if kind == "P_LISTVALUE":
            a, b = self.single(measure), self.single(measure, True)
            return {"list": [a[0], b[0]]}, {"list": [a[1], b[1]]}
        if kind == "P_BOUNDEDVALUE":
            a, b = self.single(measure), self.single(measure, True)
            if self.base(measure or "IfcLabel") in ("BOOL", "LOGICAL"):
                a, b = b, a  # false below true
            given = {"lower": a[0], "upper": b[0]}
            if self.model.schema != "IFC2X3":
                given["set_point"] = a[0]
            return given, {k: v for k, v in given.items()}
        if kind == "P_TABLEVALUE":
            a, b = self.single(measure), self.single(measure, True)
            secondary = str(prop.SecondaryMeasureType or "").strip() or None
            c, d = self.single(secondary), self.single(secondary, True)
            return {"defining": [a[0], b[0]], "defined": [c[0], d[0]]}, {"defining": [a[1], b[1]], "defined": [c[1], d[1]]}
        if kind == "P_REFERENCEVALUE":
            cls = (measure or "IfcMaterial").strip()
            target = self.referenced(cls)
            if target.is_a("IfcMaterial"):
                return {"material": target.Name}, {"material": target.Name}
            return {"reference": target.id()}, {"reference": target.id(), "ifc_class": target.is_a()}
        return None, "kind %s" % kind


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def templates(schema_name):
    """The library's templates of a schema, by name."""
    return sorted(core._cs_pset_templates(schema_name).values(), key=lambda t: str(t.Name))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class TemplateSweepTest(unittest.TestCase):
    def sweep(self, schema_name):
        """({(set, property): refusal} of the templates' properties the core refuses, the counts, the model); every other property
        written and read back."""
        s = Sweep(schema_name)
        refused, counts = {}, {"psets": 0, "qtos": 0, "properties": 0, "quantities": 0}
        for t in templates(schema_name):
            name = str(t.Name)
            x, field = s.target(t)
            self.assertIsNotNone(x, "%s: no class of %s in %s" % (name, t.ApplicableEntity, schema_name))
            if name.startswith("Qto_"):
                counts["qtos"] += 1
                self.quantities(s, t, x)
                counts["quantities"] += len(t.HasPropertyTemplates or ())
                continue
            counts["psets"] += 1
            given, expected = {}, {}
            for q in t.HasPropertyTemplates or ():
                g, e = s.value(q)
                if g is None:
                    refused[(name, str(q.Name))] = "test: " + e
                    continue
                given[str(q.Name)], expected[str(q.Name)] = g, e
            key = x.GlobalId if field == "ids" else x.id()
            step = {"tool": "set_properties", field: [key], "pset": name, "properties": given}
            try:
                s.cs.apply([step])
            except core.ModelOpsError:
                for prop in list(given):  # one by one, to name what is refused and write the rest
                    try:
                        s.cs.apply([dict(step, properties={prop: given[prop]})])
                    except core.ModelOpsError as exc:
                        refused[(name, prop)] = str(exc).split(": ", 1)[-1]
                        expected.pop(prop)
            got = core.read_properties(s.model, x).get(name, {})
            for prop, value in expected.items():
                counts["properties"] += 1
                self.assertIn(prop, got, "%s %s.%s not written" % (schema_name, name, prop))
                self.assertTrue(same(got[prop], value), "%s %s.%s: wrote %r, read %r" % (schema_name, name, prop, value, got[prop]))
        return refused, counts, s.model

    def quantities(self, s, t, x):
        """A Qto_ set's quantities written through set_properties as base quantities (an IfcElementQuantity of no method or of
        BaseQuantities, which compute_quantities measures over), read back, and refused by set_quantities, whose sets are the
        person's own."""
        name = str(t.Name)
        values = {}
        for q in t.HasPropertyTemplates or ():
            kind = str(q.TemplateType or "")
            if kind == "Q_NUMBER" and s.model.schema != "IFC4X3":
                continue
            values[str(q.Name)] = 2 if kind == "Q_COUNT" else 1.5
        s.cs.apply([{"tool": "set_properties", "ids": [x.GlobalId], "pset": name, "properties": values}])
        got = core.read_properties(s.model, x, quantities=True)[name]
        for key, value in values.items():
            self.assertTrue(same(got[key], value), "%s.%s: wrote %r, read %r" % (name, key, value, got[key]))
        qto = next(r.RelatingPropertyDefinition for r in x.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.Name == name)
        self.assertTrue(qto.is_a("IfcElementQuantity"))
        self.assertIn(qto.MethodOfMeasurement, (None, "BaseQuantities"), "a base quantity set")
        with self.assertRaises(core.ModelOpsError) as caught:
            s.cs.apply([{"tool": "set_quantities", "ids": [x.GlobalId], "qto": name, "method": "SS 21054:2020", "quantities": {"Q": {"kind": "area", "value": 1}}}])
        self.assertIn("buildingSMART's sets", str(caught.exception))

    def test_every_template(self):
        from test_core import rule_errors
        for schema_name in SCHEMAS:
            with self.subTest(schema_name):
                refused, counts, model = self.sweep(schema_name)
                self.assertEqual(refused, {}, "every property of every template is written")
                self.assertGreater(counts["properties"], 1800)
                self.assertEqual(counts["qtos"] > 0, schema_name != "IFC2X3", "IFC2X3's library has no quantity sets")
                if importlib.util.find_spec("_pytest") is not None:
                    errors = [str(x.get("instance")) + ": " + str(x.get("message"))[:300] for x in rule_errors(model) if WRITTEN.search(str(x.get("instance") or ""))]
                    self.assertEqual(errors, [], "the properties written keep the schema's rules")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class PropertyKindsTest(unittest.TestCase):
    """set_properties' kinds (1.48.0): bounded, list, table, reference and complex values, by a template's kind or in a set of the
    model's own, on objects, materials and profiles, read back with read_properties and facts."""

    def model(self, schema="IFC4X3_ADD2"):
        import ifcopenshell.api.root
        from test_core import base_model
        m = base_model(schema)
        made = {c: ifcopenshell.api.root.create_entity(m, ifc_class=c, name=c[3:]) for c in ("IfcWall", "IfcBuilding", "IfcDistributionChamberElement")}
        for name in ("Concrete", "Oak"):
            m.create_entity("IfcMaterial", Name=name)
        return m, core.ChangeSet(m), made

    def refused(self, cs, step, words):
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([step])
        self.assertIn(words, str(caught.exception))
        return str(caught.exception)

    def own(self, m, x, name):
        return next(r.RelatingPropertyDefinition for r in x.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.Name == name)

    def test_the_kinds_by_their_templates(self):
        m, cs, x = self.model()
        wall, building, chamber = x["IfcWall"].GlobalId, x["IfcBuilding"].GlobalId, x["IfcDistributionChamberElement"].GlobalId
        cs.apply([{"tool": "set_properties", "ids": [wall], "pset": "Pset_EnvironmentalCondition",
                   "properties": {"ReferenceAirRelativeHumidity": {"lower": 0.3, "upper": 0.6, "set_point": 0.45}}},
                  {"tool": "set_properties", "ids": [building], "pset": "Pset_Address", "properties": {"AddressLines": {"list": ["Storgatan 1", "Byn"]}}},
                  {"tool": "set_properties", "ids": [chamber], "pset": "Pset_DistributionChamberElementTypeManhole", "properties": {"WallMaterial": {"material": "Concrete"}}},
                  {"tool": "set_properties", "materials": ["Oak"], "pset": "Pset_MechanicalBeamInPlane",
                   "properties": {"BendingStrength": 24000000, "InstabilityFactors": {"defining": [1, 2, 4], "defined": [1.0, 0.85, 0.6]}}}])
        bounded = self.own(m, x["IfcWall"], "Pset_EnvironmentalCondition").HasProperties[0]
        self.assertEqual((bounded.is_a(), bounded.LowerBoundValue.is_a(), bounded.SetPointValue.wrappedValue), ("IfcPropertyBoundedValue", "IfcNormalisedRatioMeasure", 0.45))
        listed = self.own(m, x["IfcBuilding"], "Pset_Address").HasProperties[0]
        self.assertEqual((listed.is_a(), [v.is_a() for v in listed.ListValues]), ("IfcPropertyListValue", ["IfcLabel", "IfcLabel"]))
        oak = next(y for y in m.by_type("IfcMaterial") if y.Name == "Oak")
        table = next(p for p in oak.HasProperties[0].Properties if p.Name == "InstabilityFactors")
        self.assertEqual((oak.HasProperties[0].is_a(), table.is_a(), table.DefinedValues[2].is_a()), ("IfcMaterialProperties", "IfcPropertyTableValue", "IfcPositiveRatioMeasure"))
        self.assertEqual(core.read_properties(m, x["IfcWall"]), {"Pset_EnvironmentalCondition": {"ReferenceAirRelativeHumidity": {"lower": 0.3, "upper": 0.6, "set_point": 0.45}}})
        self.assertEqual(core.read_properties(m, x["IfcBuilding"])["Pset_Address"], {"AddressLines": {"list": ["Storgatan 1", "Byn"]}})
        self.assertEqual(core.read_properties(m, x["IfcDistributionChamberElement"])["Pset_DistributionChamberElementTypeManhole"], {"WallMaterial": {"material": "Concrete"}})
        self.assertEqual(core.read_properties(m, oak), {"Pset_MechanicalBeamInPlane": {"BendingStrength": 24000000, "InstabilityFactors": {"defining": [1, 2, 4], "defined": [1.0, 0.85, 0.6]}}})
        facts = core.facts(m)
        self.assertEqual(next(r for r in facts["materials"] if r["material"] == "Oak")["properties"]["Pset_MechanicalBeamInPlane.InstabilityFactors"],
                         {"defining": [1, 2, 4], "defined": [1.0, 0.85, 0.6]})
        # A value of another kind than the template's is refused, naming the template and the form to give.
        said = self.refused(cs, {"tool": "set_properties", "ids": [wall], "pset": "Pset_EnvironmentalCondition", "properties": {"ReferenceAirRelativeHumidity": 0.5}},
                            "is a bounded value (a range) in the template Pset_EnvironmentalCondition, not a single value")
        self.assertIn('{"lower": ..., "upper": ..., "set_point": ...}', said)
        self.refused(cs, {"tool": "set_properties", "ids": [wall], "pset": "Pset_WallCommon", "properties": {"FireRating": {"list": ["EI 60"]}}},
                     "is a single value in the template Pset_WallCommon, not a list of values")
        self.refused(cs, {"tool": "set_properties", "ids": [chamber], "pset": "Pset_DistributionChamberElementTypeManhole", "properties": {"WallMaterial": {"reference": m.by_type("IfcPerson")[0].id() if m.by_type("IfcPerson") else m.create_entity("IfcPerson", FamilyName="Example").id()}}},
                     "names an IfcMaterialDefinition in its template, not an IfcPerson")
        for props, words in (({"lower": 0.7, "upper": 0.2}, "the lower bound 0.7 is above the upper 0.2"), ({"lower": None}, "needs a lower bound, an upper bound or a set point"),
                             ({"lower": 0.2, "upper": 2}, "0 to 1 (IfcNormalisedRatioMeasure)"), ({"lower": 0.2, "list": [1]}, "a value given as an object is one of")):
            with self.subTest(words):
                self.refused(cs, {"tool": "set_properties", "ids": [wall], "pset": "Pset_EnvironmentalCondition", "properties": {"ReferenceAirRelativeHumidity": props}}, words)
        cs.apply([{"tool": "set_properties", "ids": [wall], "pset": "Pset_EnvironmentalCondition", "properties": {"ReferenceAirRelativeHumidity": {"set_point": 0.4}}}])
        self.assertEqual(core.read_properties(m, x["IfcWall"]), {"Pset_EnvironmentalCondition": {"ReferenceAirRelativeHumidity": {"set_point": 0.4}}}, "a set point alone (1.87.0)")
        for props, words in (({"defining": [1, 2], "defined": [1.0]}, "two lists of equal length"), ({"defining": [1, 1], "defined": [1.0, 0.9]}, "each defining value is given once"),
                             ({"defining": [1, 2], "defined": [1.0, 0]}, "above zero")):
            with self.subTest(words):
                self.refused(cs, {"tool": "set_properties", "materials": ["Oak"], "pset": "Pset_MechanicalBeamInPlane", "properties": {"InstabilityFactors": props}}, words)
        self.refused(cs, {"tool": "set_properties", "ids": [chamber], "pset": "Pset_DistributionChamberElementTypeManhole", "properties": {"WallMaterial": {"material": "Steel"}}},
                     "the model has no material named 'Steel'; its materials are Concrete, Oak")
        m.create_entity("IfcMaterial", Name="Oak")
        self.refused(cs, {"tool": "set_properties", "ids": [chamber], "pset": "Pset_DistributionChamberElementTypeManhole", "properties": {"WallMaterial": {"material": "Oak"}}},
                     "2 materials are named 'Oak'; give one by its id")

    def test_sets_of_ones_own_and_kinds_written_anew(self):
        m, cs, x = self.model()
        wall = x["IfcWall"]
        concrete = next(y for y in m.by_type("IfcMaterial") if y.Name == "Concrete")
        cs.apply([{"tool": "set_properties", "ids": [wall.GlobalId], "pset": "SE-ACME-42_Kinds",
                   "properties": {"Range": {"lower": 1, "upper": 5.5}, "Names": {"list": ["a", "b"]}, "Curve": {"defining": [1, 2], "defined": [0.5, 0.7]},
                                  "Grout": {"material": concrete.id()}, "Colour": {"properties": {"Red": 200, "Green": 120, "Blue": 40, "Name": "Ochre"}}, "Note": "kept"}}])
        pset = self.own(m, wall, "SE-ACME-42_Kinds")
        held = {p.Name: p for p in pset.HasProperties}
        self.assertEqual({k: p.is_a() for k, p in held.items()}, {"Range": "IfcPropertyBoundedValue", "Names": "IfcPropertyListValue", "Curve": "IfcPropertyTableValue",
                                                                   "Grout": "IfcPropertyReferenceValue", "Colour": "IfcComplexProperty", "Note": "IfcPropertySingleValue"})
        self.assertEqual((held["Range"].LowerBoundValue.is_a(), held["Curve"].DefiningValues[0].is_a(), held["Colour"].UsageName), ("IfcReal", "IfcInteger", "Colour"))
        read = core.read_properties(m, wall)["SE-ACME-42_Kinds"]
        self.assertEqual(read["Colour"], {"properties": {"Red": 200, "Green": 120, "Blue": 40, "Name": "Ochre"}})
        self.assertEqual(read["Grout"], {"material": "Concrete"})
        # Read back and written again, every kind stays as it was; a kind written over another replaces its property.
        cs.apply([{"tool": "set_properties", "ids": [wall.GlobalId], "pset": "SE-ACME-42_Kinds", "properties": read}])
        self.assertEqual(core.read_properties(m, wall)["SE-ACME-42_Kinds"], read)
        lists = len(m.by_type("IfcPropertyListValue"))
        cs.apply([{"tool": "set_properties", "ids": [wall.GlobalId], "pset": "SE-ACME-42_Kinds", "properties": {"Names": "one", "Note": {"list": [1, 2.5]}, "Colour": "red"}}])
        self.assertEqual(len(m.by_type("IfcPropertyListValue")), lists, "the list became a single value and the single value a list")
        self.assertEqual(len(m.by_type("IfcComplexProperty")), 0, "the complex property and the properties in it removed")
        self.assertEqual(core.read_properties(m, wall)["SE-ACME-42_Kinds"]["Note"], {"list": [1.0, 2.5]})
        self.assertIn(concrete, m.by_type("IfcMaterial"), "what a reference named stays")
        facts = core.facts(m)
        self.assertEqual(next(r for r in facts["elements"] if r["element"] == "IfcWall Wall")["properties"]["SE-ACME-42_Kinds.Range"], {"lower": 1.0, "upper": 5.5})
        for props, words in (({"L": ["a", "b"]}, 'a list of values is given as {"list": [...]}'), ({"L": {"list": ["a", 1]}}, "of one kind, texts, numbers or true/false, not a mix"),
                             ({"L": {"list": ["40 dB"]}}, "without its unit"), ({"C": {"properties": {"Inner": {"properties": {"A": 1}}}}}, "inside a complex property"),
                             ({"R": {"reference": 999999}}, "the model has no entity #999999"), ({"R": {"reference": wall.id()}}, "a reference names one of"),
                             ({"R": {"material": "Concrete", "reference": concrete.id()}}, "a value given as an object is one of")):
            with self.subTest(words):
                self.refused(cs, {"tool": "set_properties", "ids": [wall.GlobalId], "pset": "SE-ACME-42_Kinds", "properties": props}, words)

    def test_materials_and_profiles(self):
        m, cs, x = self.model()
        profile = m.create_entity("IfcIShapeProfileDef", ProfileType="AREA", ProfileName="IPE 300", OverallWidth=0.15, OverallDepth=0.3, WebThickness=0.0071, FlangeThickness=0.0107)
        cs.apply([{"tool": "set_properties", "materials": ["Concrete"], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 2400}},
                  {"tool": "set_properties", "profiles": ["IPE 300"], "pset": "Pset_ProfileMechanical", "properties": {"MassPerLength": 42.2, "CrossSectionArea": 0.005381}}])
        self.assertEqual(core.read_properties(m, profile), {"Pset_ProfileMechanical": {"MassPerLength": 42.2, "CrossSectionArea": 0.005381}})
        self.assertEqual(profile.HasProperties[0].is_a(), "IfcProfileProperties")
        self.assertEqual(core.facts(m)["profiles"], {"IfcIShapeProfileDef IPE 300": {"Pset_ProfileMechanical.CrossSectionArea": 0.005, "Pset_ProfileMechanical.MassPerLength": 42.2}})
        log = cs.step_log[-2]  # the last step; step 0, the work after the steps, comes last
        self.assertIn(profile.id(), log["changed"], "the profile is what the step changed")
        # A material or a profile by its STEP id, in materials, profiles or (as before) ids.
        concrete = next(y for y in m.by_type("IfcMaterial") if y.Name == "Concrete")
        cs.apply([{"tool": "set_properties", "ids": [concrete.id()], "pset": "Pset_MaterialThermal", "properties": {"ThermalConductivity": 1.7}},
                  {"tool": "set_properties", "profiles": [profile.id()], "pset": "SE-ACME-42_Profile", "properties": {"Series": "IPE"}}])
        self.assertEqual(core.read_properties(m, concrete)["Pset_MaterialThermal"], {"ThermalConductivity": 1.7})
        self.assertEqual(core.read_properties(m, profile)["SE-ACME-42_Profile"], {"Series": "IPE"})
        wall = x["IfcWall"].GlobalId
        for step, words in (({"materials": ["Concrete"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}, "Pset_WallCommon is a set of IfcWall,IfcWallType, not of an IfcMaterial"),
                            ({"ids": [wall], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 2400}}, "is a set of IfcMaterial, not of an IfcWall: give the material in materials"),
                            ({"materials": ["Concrete"], "pset": "Qto_WallBaseQuantities", "properties": {"Length": 1}}, "a quantity set goes on objects and types, not on a material"),
                            ({"profiles": ["IPE 300"], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 1}}, "is a set of IfcMaterial, not of an IfcIShapeProfileDef"),
                            ({"profiles": ["HEA 200"], "pset": "Pset_ProfileMechanical", "properties": {"MassPerLength": 1}}, "the model has no profile named 'HEA 200'; its profiles are IPE 300"),
                            ({"materials": [x["IfcWall"].id()], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 1}}, "is an IfcWall, not a material"),
                            ({"pset": "Pset_MaterialCommon", "properties": {"MassDensity": 1}}, "give ids (elements, types or the spatial structure), materials")):
            with self.subTest(words):
                self.refused(cs, dict(step, tool="set_properties"), words)

    def test_ifc2x3(self):
        m, cs, x = self.model("IFC2X3")
        profile = m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName="R1", XDim=0.1, YDim=0.2)
        cs.apply([{"tool": "set_properties", "materials": ["Concrete"], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 2400}},
                  {"tool": "set_properties", "ids": [x["IfcWall"].GlobalId], "pset": "SE-ACME-42_Kinds", "properties": {"Range": {"lower": 1, "upper": 2}}}])
        concrete = next(y for y in m.by_type("IfcMaterial") if y.Name == "Concrete")
        self.assertEqual([d.is_a() for d in m.by_type("IfcMaterialProperties")], ["IfcExtendedMaterialProperties"])
        self.assertEqual(core.read_properties(m, concrete), {"Pset_MaterialCommon": {"MassDensity": 2400.0}})
        self.assertIn("Pset_MaterialCommon is not a set of IFC2X3", " ".join(cs.notes))
        self.refused(cs, {"tool": "set_properties", "ids": [x["IfcWall"].GlobalId], "pset": "SE-ACME-42_Kinds", "properties": {"Range": {"lower": 1, "set_point": 2}}},
                     "IFC2X3's bounded value has no set point")
        self.refused(cs, {"tool": "set_properties", "profiles": [profile.id()], "pset": "SE-ACME-42_Profile", "properties": {"A": 1}}, "IFC2X3 has no property sets on profiles")

    def sets_on_resources(self, schema):
        """Concrete and Oak with Pset_MaterialCommon, Oak with a set of its own holding a list, IPE 300 (and a copy of the same
        name without sets, as a copied element's profile is) with Pset_ProfileMechanical except in IFC2X3, and the wall with a set
        holding a list."""
        m, cs, x = self.model(schema)
        steps = [{"tool": "set_properties", "materials": ["Concrete", "Oak"], "pset": "Pset_MaterialCommon", "properties": {"MassDensity": 2400, "Porosity": 0.1}},
                 {"tool": "set_properties", "materials": ["Oak"], "pset": "SE-ACME-42_Wood", "properties": {"Grade": "C24", "Kinds": {"list": ["a", "b"]}}},
                 {"tool": "set_properties", "ids": [x["IfcWall"].GlobalId], "pset": "SE-ACME-42_Kinds", "properties": {"L": {"list": [1, 2]}, "T": "x"}}]
        profiles = []
        if schema != "IFC2X3":
            profiles = [m.create_entity("IfcIShapeProfileDef", ProfileType="AREA", ProfileName="IPE 300", OverallWidth=0.15, OverallDepth=0.3, WebThickness=0.0071,
                                        FlangeThickness=0.0107) for _ in range(2)]
            steps.append({"tool": "set_properties", "profiles": [profiles[0].id()], "pset": "Pset_ProfileMechanical", "properties": {"MassPerLength": 42.2, "CrossSectionArea": 0.005381}})
        cs.apply(steps)
        materials = {y.Name: y for y in m.by_type("IfcMaterial")}
        return m, cs, x["IfcWall"], materials["Concrete"], materials["Oak"], profiles

    def test_remove_from_materials_and_profiles(self):
        """remove_psets and remove_properties on materials and profiles (1.50.0, PLAN 19 d), named as set_properties names them: a
        material's or a profile's set is its own, the other materials keep theirs, a set left empty goes with what only it held, a
        same-named profile without the set is passed over, and a list goes out of an object's set too."""
        from test_core import rule_errors
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                m, cs, wall, concrete, oak, (ipe, copy) = self.sets_on_resources(schema)
                for step, words in (({"tool": "remove_properties", "materials": ["Concrete"], "pset": "SE-ACME-42_Wood", "properties": ["Grade"], "confirm": True},
                                     "#%d IfcMaterial has no set of its own named SE-ACME-42_Wood" % concrete.id()),
                                    ({"tool": "remove_properties", "materials": ["Oak"], "pset": "SE-ACME-42_Wood", "properties": ["Colour"], "confirm": True}, "holds no Colour"),
                                    ({"tool": "remove_properties", "pset": "SE-ACME-42_Wood", "properties": ["Grade"], "confirm": True},
                                     "name the objects and types in ids, the materials in materials or the profiles in profiles"),
                                    ({"tool": "remove_properties", "profiles": [copy.id()], "pset": "Pset_ProfileMechanical", "properties": ["MassPerLength"], "confirm": True},
                                     "#%d IfcIShapeProfileDef has no set of its own named Pset_ProfileMechanical" % copy.id()),
                                    ({"tool": "remove_properties", "materials": ["Oak"], "pset": "SE-ACME-42_Wood", "properties": ["Grade"]}, "confirm"),
                                    ({"tool": "remove_psets", "materials": ["Steel"], "psets": ["Pset_MaterialCommon"], "confirm": True}, "the model has no material named 'Steel'"),
                                    ({"tool": "remove_psets", "materials": [wall.id()], "psets": ["Pset_MaterialCommon"], "confirm": True}, "is an IfcWall, not a material"),
                                    ({"tool": "remove_psets", "materials": ["Concrete"], "psets": ["SE-ACME-42_Wood"], "confirm": True},
                                     "no material of materials has a property set named SE-ACME-42_Wood"),
                                    ({"tool": "remove_psets", "profiles": ["IPE 300"], "psets": ["Pset_ProfileMechanical"]}, "confirm")):
                    with self.subTest(words):
                        self.refused(cs, step, words)
                lists = len(m.by_type("IfcPropertyListValue"))
                cs.apply([{"tool": "remove_properties", "materials": ["Oak"], "pset": "SE-ACME-42_Wood", "properties": ["Kinds"], "confirm": True},
                          {"tool": "remove_properties", "profiles": ["IPE 300"], "pset": "Pset_ProfileMechanical", "properties": ["CrossSectionArea"], "confirm": True},
                          {"tool": "remove_psets", "materials": ["Concrete"], "psets": ["Pset_MaterialCommon"], "confirm": True},
                          {"tool": "remove_properties", "ids": [wall.GlobalId], "pset": "SE-ACME-42_Kinds", "properties": ["L"], "confirm": True}])
                self.assertEqual(core.read_properties(m, oak), {"Pset_MaterialCommon": {"MassDensity": 2400.0, "Porosity": 0.1}, "SE-ACME-42_Wood": {"Grade": "C24"}},
                                 "Oak keeps its Pset_MaterialCommon")
                self.assertEqual(core.read_properties(m, concrete), {})
                self.assertEqual((core.read_properties(m, ipe), core.read_properties(m, copy)), ({"Pset_ProfileMechanical": {"MassPerLength": 42.2}}, {}))
                self.assertEqual(core.read_properties(m, wall), {"SE-ACME-42_Kinds": {"T": "x"}}, "a list goes out of an object's set")
                self.assertEqual(len(m.by_type("IfcPropertyListValue")), lists - 2)
                self.assertIn(concrete.id(), cs.step_log[-3]["changed"], "the material is what the step changed")
                self.assertTrue(any("remove_psets took Pset_MaterialCommon off 1 materials and removed 1 sets that nothing else had" in n for n in cs.notes), cs.notes)
                self.assertTrue(any("remove_properties took CrossSectionArea out of Pset_ProfileMechanical of 1 profiles and removed 0 sets left empty" in n for n in cs.notes), cs.notes)
                # A material or a profile by its STEP id, also among ids; a set left empty goes.
                cs.apply([{"tool": "remove_properties", "ids": [oak.id()], "pset": "SE-ACME-42_Wood", "properties": ["Grade"], "confirm": True},
                          {"tool": "remove_psets", "profiles": [ipe.id()], "psets": ["Pset_ProfileMechanical"], "confirm": True}])
                self.assertEqual(sorted(core.read_properties(m, oak)), ["Pset_MaterialCommon"])
                self.assertEqual((m.by_type("IfcProfileProperties"), len(m.by_type("IfcMaterialProperties"))), ((), 1))
                self.assertEqual([y.is_a() for y in m if (y.is_a("IfcProperty") or y.is_a("IfcPropertyEnumeration")) and not m.get_total_inverses(y)], [], "no property left behind")
                self.assertEqual((len(m.by_type("IfcMaterial")), len(m.by_type("IfcProfileDef"))), (2, 2), "the materials and profiles stay")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual([x for x in rule_errors(m) if WRITTEN.search(str(x.get("instance") or ""))], [], "the sets and properties left keep the rules")

    def test_remove_from_materials_ifc2x3(self):
        """IFC2X3's material sets (IfcExtendedMaterialProperties) are taken off as IFC4's are; profiles have none there."""
        from test_core import rule_errors
        m, cs, wall, concrete, oak, _ = self.sets_on_resources("IFC2X3")
        cs.apply([{"tool": "remove_properties", "materials": ["Oak"], "pset": "SE-ACME-42_Wood", "properties": ["Kinds"], "confirm": True},
                  {"tool": "remove_psets", "materials": [concrete.id()], "psets": ["Pset_MaterialCommon"], "confirm": True}])
        self.assertEqual(core.read_properties(m, oak), {"Pset_MaterialCommon": {"MassDensity": 2400.0, "Porosity": 0.1}, "SE-ACME-42_Wood": {"Grade": "C24"}})
        self.assertEqual(core.read_properties(m, concrete), {})
        self.assertEqual(len(m.by_type("IfcExtendedMaterialProperties")), 2)
        self.assertEqual([y.is_a() for y in m if y.is_a("IfcProperty") and not m.get_total_inverses(y)], [])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual([x for x in rule_errors(m) if WRITTEN.search(str(x.get("instance") or ""))], [])
        profile = m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName="R1", XDim=0.1, YDim=0.2)
        self.refused(cs, {"tool": "remove_psets", "profiles": [profile.id()], "psets": ["Pset_ProfileMechanical"], "confirm": True}, "IFC2X3 has no property sets on profiles")

    def test_what_a_property_names_stays_when_it_goes(self):
        import ifcopenshell.api.root
        from test_core import base_model
        for schema in SCHEMAS:
            for way in ("set", "one by one", "element"):
                with self.subTest("%s, %s" % (schema, way)):
                    m = base_model(schema)
                    pump = ifcopenshell.api.root.create_entity(m, ifc_class="IfcBuildingElementProxy", name="P")
                    at = m.create_entity("IfcLocalTime", HourComponent=10) if schema == "IFC2X3" else "2026-12-22T10:00:00"
                    at = m.create_entity("IfcDateAndTime", m.create_entity("IfcCalendarDate", 22, 12, 2026), at) if schema == "IFC2X3" else at
                    named = [m.create_entity("IfcMaterial", Name="Oak"), m.create_entity("IfcClassificationReference", Name="Named"),
                             m.create_entity("IfcIrregularTimeSeries", Name="Named", StartTime=at, EndTime=at, TimeSeriesDataType="DISCRETE", DataOrigin="MEASURED",
                                             Values=[m.create_entity("IfcIrregularTimeSeriesValue", at, [m.create_entity("IfcReal", 1.0)])])]
                    ids = [x.id() for x in named]
                    cs = core.ChangeSet(m)
                    cs.apply([{"tool": "set_properties", "ids": [pump.GlobalId], "pset": "SE-ACME-42_Refs",
                               "properties": {"Material": {"material": "Oak"}, "Class": {"reference": ids[1]}, "Inner": {"properties": {"Series": {"reference": ids[2]}}}}}])
                    before = len(m.by_type("IfcIrregularTimeSeriesValue"))
                    if way == "set":
                        cs.apply([{"tool": "remove_psets", "ids": [pump.GlobalId], "psets": ["SE-ACME-42_Refs"], "confirm": True}])
                    elif way == "one by one":
                        for name in ("Class", "Inner", "Material"):  # the last takes the set with it
                            cs.apply([{"tool": "remove_properties", "ids": [pump.GlobalId], "pset": "SE-ACME-42_Refs", "properties": [name], "confirm": True}])
                    else:
                        cs.apply([{"tool": "delete_elements", "ids": [pump.GlobalId], "confirm": True}])
                    self.assertEqual([m.by_id(i).is_a() for i in ids], ["IfcMaterial", "IfcClassificationReference", "IfcIrregularTimeSeries"], "what the properties named")
                    self.assertEqual(len(m.by_type("IfcIrregularTimeSeriesValue")), before, "whole")
                    self.assertEqual(len(m.by_type("IfcPropertySet")), 0, "the set is gone")
                    self.assertEqual(len(m.by_type("IfcProperty")), 0, "and its properties")

    def test_an_enumeration_with_space_around_its_values(self):
        found = {}
        for schema in SCHEMAS:
            s = Sweep(schema)
            for t in templates(schema):
                for q in t.HasPropertyTemplates or ():
                    held = [str(v.wrappedValue) for v in ((q.Enumerators.EnumerationValues or ()) if getattr(q, "Enumerators", None) else ())]
                    odd = [v for v in held if v != v.strip()]
                    if not odd:
                        continue
                    found[schema] = found.get(schema, 0) + 1
                    x, field = s.target(t)
                    step = {"tool": "set_properties", field: [x.GlobalId if field == "ids" else x.id()], "pset": str(t.Name)}
                    for given in (odd[0].strip(), odd[0]):  # as a person chooses it, and as the library has it
                        s.cs.apply([dict(step, properties={str(q.Name): given})])
                        self.assertEqual(core.read_properties(s.model, x)[str(t.Name)][str(q.Name)], odd[0].strip(), "%s.%s" % (t.Name, q.Name))
            for e in s.model.by_type("IfcPropertyEnumeration"):
                self.assertEqual([v.wrappedValue for v in e.EnumerationValues if v.wrappedValue != v.wrappedValue.strip()], [], "none in the file")
        self.assertGreaterEqual(found.get("IFC2X3", 0), 1, "IfcOpenShell's IFC2X3 library has some")


if __name__ == "__main__":
    unittest.main()
