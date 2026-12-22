# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of merge_models' named (1.56.0, P-13): materials, material layer sets, types and classifications of two files that are the
same by name and whole content become one, in IFC2X3, IFC4 and IFC 4.3, and what has the same name and other content is kept twice
and reported with what differs; without named nothing changes.

Skipped without IfcOpenShell (the EXPRESS rules need pytest too):
    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import contextlib
import importlib.util
import io
import json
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
import ifcopenshell.api.material  # noqa: E402
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifc_model_ops_cli as cli  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")


def model_of(schema, prefix, thickness=0.2, density=2400, code_name="Wall", rgb="#808080"):
    """A file of its own: its own storey, a wall of the type EW1 with a layer of Concrete, a door type's door, a column of Steel, and
    the type classified; everything but the GlobalIds and the numbers given as in the other files."""
    model = base_model(schema)
    cs = core.ChangeSet(model)
    steps = [
        {"tool": "create_storeys_and_grid", "storeys": [{"name": prefix, "elevation": 0}], "grid": None},
        {"tool": "define_type", "kind": "wall", "name": "EW1", "layers": [{"material": "Concrete", "thickness": thickness, "category": "concrete", "role": "load_bearing"}]},
        {"tool": "define_type", "kind": "door", "name": "D1", "width": 0.9, "height": 2.1},
        {"tool": "create_wall", "storey": prefix, "start": [0, 0], "end": [6, 0], "thickness": thickness, "height": 3, "name": prefix + " wall", "type": "new-1"},
        {"tool": "create_opening", "wall_id": "new-3", "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": prefix + " door", "type": "new-2"},
        {"tool": "create_element", "storey": prefix, "ifc_class": "IfcColumn", "name": prefix + " column", "at": [6, 5], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}},
        {"tool": "assign", "ids": ["new-5"], "storey": None, "material": "Steel"},
        {"tool": "set_material", "material": "Concrete", "density": density},
        {"tool": "set_classification", "ids": ["new-1", "new-3"], "system": "Own system", "code": "W1", "name": code_name},
        {"tool": "set_material_style", "material": "Steel", "curve": {"colour": rgb, "width": 0.25}},
    ]
    if schema == "IFC2X3":
        steps = [s for s in steps if s["tool"] != "set_material_style"]
    cs.apply(steps)
    assert not rule_errors(model), rule_errors(model)[:3]
    return model


def names(model, cls):
    return sorted(str(getattr(e, "Name", None) or getattr(e, "LayerSetName", None)) for e in model.by_type(cls))


def occurrences(t):
    return sorted(o.Name for r in (t.ObjectTypeOf if t.file.schema == "IFC2X3" else t.Types) for o in r.RelatedObjects)


class NamedTest(unittest.TestCase):
    def merged(self, base, others, **kw):
        before = [m.to_string() for m in [base] + others]
        result, report = core.merge_models(base, others, **kw)
        self.assertEqual([m.to_string() for m in [base] + others], before, "the inputs stay as they were")
        self.assertEqual(report["issues"], [])
        self.assertEqual(rule_errors(ifcopenshell.file.from_string(result.to_string())), [])
        return result, report

    def test_the_same_is_one(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                a, b = model_of(schema, "A"), model_of(schema, "B")
                m, report = self.merged(a, [b], named=True)
                self.assertEqual((names(m, "IfcMaterial"), names(m, "IfcMaterialLayerSet"), names(m, "IfcWallType"), names(m, "IfcClassification")),
                                 (["Concrete", "Steel"], ["EW1"], ["EW1"], ["Own system"]))
                doors = "IfcDoorStyle" if schema == "IFC2X3" else "IfcDoorType"
                self.assertEqual((len(m.by_type(doors)), len(m.by_type("IfcClassificationReference"))), (1, 1))
                self.assertEqual((occurrences(m.by_type("IfcWallType")[0]), occurrences(m.by_type(doors)[0])), (["A wall", "B wall"], ["A door", "B door"]))
                self.assertEqual(report["named_conflicts"], [])
                self.assertEqual({k: report["inputs"][0][k + "_merged"] for k in core.MERGE_NAMED}, {"materials": 2, "material_sets": 1, "types": 2, "classifications": 2})
                self.assertEqual(report["named"], list(core.MERGE_NAMED))
                # what is said of a thing is said once, as in the base
                for cls in ("IfcMaterialProperties", "IfcMaterialDefinitionRepresentation", "IfcExternalReferenceRelationship", "IfcSurfaceStyle", "IfcMaterialLayer"):
                    if cls != "IfcExternalReferenceRelationship" or schema != "IFC2X3":
                        self.assertEqual(len(m.by_type(cls)), len(a.by_type(cls)), cls)
                sets = [p.id() for t in m.by_type("IfcTypeObject") for p in t.HasPropertySets or ()]
                self.assertEqual([p for p in m.by_type("IfcPropertySet") if not m.get_total_inverses(p)], [])
                self.assertEqual(len(sets), len(set(sets)))
                for w in m.by_type("IfcWall"):  # the occurrences' usage is of the type's own layer set
                    self.assertEqual(el.get_material(w).ForLayerSet, m.by_type("IfcMaterialLayerSet")[0])
                    self.assertEqual(len([r for r in w.HasAssociations if r.is_a("IfcRelAssociatesMaterial")]), 1)
                [t] = m.by_type("IfcWallType")
                self.assertEqual(sorted(r.is_a() for r in t.HasAssociations), sorted(r.is_a() for r in a.by_type("IfcWallType")[0].HasAssociations))

    def test_off_unless_asked_for(self):
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B")
        m, report = self.merged(a, [b])
        self.assertEqual((names(m, "IfcMaterial"), names(m, "IfcWallType")), (["Concrete", "Concrete", "Steel", "Steel"], ["EW1", "EW1"]))
        self.assertEqual((report["named"], report["named_conflicts"], "types_merged" in report["inputs"][0]), ([], [], False))

    def test_kinds(self):
        """Only the kinds asked for: a material alone, its layer set still each file's own, with the one material in both."""
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B")
        m, _ = self.merged(a, [b], named=["materials"])
        self.assertEqual((names(m, "IfcMaterial"), names(m, "IfcMaterialLayerSet"), names(m, "IfcWallType")), (["Concrete", "Steel"], ["EW1", "EW1"], ["EW1", "EW1"]))
        self.assertEqual({s.MaterialLayers[0].Material.id() for s in m.by_type("IfcMaterialLayerSet")}, {next(x.id() for x in m.by_type("IfcMaterial") if x.Name == "Concrete")})
        m, _ = self.merged(a, [b], named="classifications")
        self.assertEqual((len(m.by_type("IfcClassification")), len(m.by_type("IfcClassificationReference")), len(m.by_type("IfcMaterial"))), (1, 1, 4))
        with self.assertRaisesRegex(core.ModelOpsError, "named is True, False or some of materials"):
            core.merge_models(a, [b], named=["walls"])

    def test_same_name_other_content(self):
        """Never merged silently: both are kept, and the report says what differs."""
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                a, b = model_of(schema, "A"), model_of(schema, "B", density=2300)
                m, report = self.merged(a, [b], named=True)
                self.assertEqual((names(m, "IfcMaterial"), names(m, "IfcMaterialLayerSet"), names(m, "IfcWallType")), (["Concrete", "Concrete", "Steel"], ["EW1", "EW1"], ["EW1", "EW1"]))
                self.assertEqual(occurrences(m.by_type("IfcWallType")[0]), ["A wall"])
                found = {(c["kind"], c["name"]): c for c in report["named_conflicts"]}
                self.assertEqual(set(found), {("materials", "Concrete"), ("material_sets", "EW1"), ("types", "EW1")})
                self.assertEqual(found["materials", "Concrete"]["differs"], ["IfcExtendedMaterialProperties" if schema == "IFC2X3" else "IfcMaterialProperties"])
                self.assertEqual(found["material_sets", "EW1"]["differs"], ["MaterialLayers"])
                self.assertEqual((found["types", "EW1"]["differs"], found["types", "EW1"]["resolution"]), (["IfcRelAssociatesMaterial"], "both"))
                self.assertEqual(found["types", "EW1"]["global_id"], b.by_type("IfcWallType")[0].GlobalId)
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B", code_name="Another wall", rgb="#ff0000")
        _, report = self.merged(a, [b], named=True)
        found = {(c["kind"], c["name"]): c for c in report["named_conflicts"]}
        self.assertEqual(found["classifications", "W1"]["differs"], ["Name"])
        self.assertEqual(found["classifications", "W1"]["system"], "Own system")
        self.assertEqual(found["materials", "Steel"]["differs"], ["IfcMaterialDefinitionRepresentation"])
        self.assertEqual(found["types", "EW1"]["differs"], ["IfcRelAssociatesClassification"])

    def test_a_code_of_another_system(self):
        """The same code in another system is another class, not a conflict."""
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B")
        b.by_type("IfcClassification")[0].Name = "Another system"
        m, report = self.merged(a, [b], named=["classifications"])
        self.assertEqual((names(m, "IfcClassification"), len(m.by_type("IfcClassificationReference"))), (["Another system", "Own system"], 2))
        self.assertEqual(report["named_conflicts"], [])

    def test_style_and_units(self):
        """A type whose shape has another colour, and a density in another unit of mass density, are other content."""
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B")
        solid = next(x for r in b.by_type("IfcDoorType")[0].RepresentationMaps for x in b.traverse(r.MappedRepresentation) if x.is_a("IfcSolidModel") or x.is_a("IfcTessellatedItem"))
        b.create_entity("IfcStyledItem", Item=solid, Styles=[b.create_entity("IfcSurfaceStyle", Name="Red", Side="BOTH", Styles=[b.create_entity(
            "IfcSurfaceStyleShading", SurfaceColour=b.create_entity("IfcColourRgb", Red=1.0, Green=0.0, Blue=0.0))])])
        gram = b.create_entity("IfcDerivedUnit", UnitType="MASSDENSITYUNIT", Elements=[
            b.create_entity("IfcDerivedUnitElement", b.create_entity("IfcSIUnit", UnitType="MASSUNIT", Name="GRAM"), 1),
            b.create_entity("IfcDerivedUnitElement", b.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE"), -3)])
        assignment = b.by_type("IfcUnitAssignment")[0]
        assignment.Units = [u for u in assignment.Units if getattr(u, "UnitType", None) != "MASSDENSITYUNIT"] + [gram]
        m, report = self.merged(a, [b], named=True)
        found = {(c["kind"], c["name"]): c["differs"] for c in report["named_conflicts"]}
        self.assertEqual(found["types", "D1"], ["RepresentationMaps"])
        self.assertEqual(found["materials", "Concrete"], ["IfcMaterialProperties"])

    def test_one_global_id_and_other_ids_within(self):
        """A type both files have by GlobalId, whose property sets have GlobalIds of their own in each: one type with named, a
        conflict without."""
        a, b = model_of("IFC4", "A"), model_of("IFC4", "B")
        for cls in ("IfcWallType", "IfcDoorType"):
            b.by_type(cls)[0].GlobalId = a.by_type(cls)[0].GlobalId
        ta, tb = a.by_type("IfcWallType")[0], b.by_type("IfcWallType")[0]
        for m, t in ((a, ta), (b, tb)):
            if not t.HasPropertySets:
                pset = ifcopenshell.api.pset.add_pset(m, product=t, name="Pset_WallCommon")
                ifcopenshell.api.pset.edit_pset(m, pset=pset, properties={"FireRating": "EI 60"})
        _, report = self.merged(a, [b])
        self.assertIn("IfcWallType", [c["ifc_class"] for c in report["conflicts"]])
        m, report = self.merged(a, [b], named=True)
        self.assertNotIn("IfcWallType", [c["ifc_class"] for c in report["conflicts"]])
        self.assertEqual((names(m, "IfcWallType"), report["named_conflicts"]), (["EW1"], []))

    def test_three_files(self):
        a, b, c = (model_of("IFC4", p) for p in "ABC")
        a = base_model("IFC4")
        m, report = self.merged(a, [b, c], named=True)
        self.assertEqual((names(m, "IfcMaterial"), occurrences(m.by_type("IfcWallType")[0])), (["Concrete", "Steel"], ["B wall", "C wall"]))
        self.assertEqual([i["types_merged"] for i in report["inputs"]], [0, 2])

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [os.path.join(folder, n) for n in ("a.ifc", "b.ifc", "out.ifc")]
            model_of("IFC4", "A").write(paths[0])
            model_of("IFC4", "B").write(paths[1])
            for given, kinds in (("all", list(core.MERGE_NAMED)), ("types,materials", ["materials", "types"])):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(cli.main(["merge", paths[0], paths[1], "-o", paths[2], "--merge-named", given]), 0, out.getvalue())
                self.assertEqual(json.loads(out.getvalue())["named"], kinds)
            merged = ifcopenshell.open(paths[2])
            self.assertEqual(names(merged, "IfcWallType"), ["EW1"])


if __name__ == "__main__":
    unittest.main()
