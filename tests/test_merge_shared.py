# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of merge_models with files made from one model, whose objects and relationships have the same GlobalIds (Dataspatium's G348):
an object that gets a new GlobalId keeps its storey, type, material, properties, opening and parts, whichever of the two files it is
from; what cannot come along is named in the report's ``lost``; and what the other file's relationship replaces stays related.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d python -I -m unittest discover -s tests
"""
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
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element as util  # noqa: E402
from test_core import base_model, rule_errors  # noqa: E402
from test_merge import SCHEMAS, SHARED, copy, reopened  # noqa: E402

KINDS = ("IfcElement", "IfcBuildingStorey", "IfcTypeObject", "IfcMaterial", "IfcPropertySet")
LINKS = ("IfcRelContainedInSpatialStructure", "IfcRelDefinesByType", "IfcRelAssociatesMaterial", "IfcRelDefinesByProperties", "IfcRelVoidsElement", "IfcRelAggregates")


def origin(schema, start=0):
    """Three walls of a type with a set of properties each, the first with a window, and a frame of two beams, on two storeys."""
    m = base_model(schema)
    cs = core.ChangeSet(m)
    cs.apply(SHARED)
    wall_type = cs.refs["new-1"].GlobalId
    cs = core.ChangeSet(m)
    cs.apply([{"tool": "create_wall", "storey": storey, "start": [start, y], "end": [start + 5, y], "thickness": 0.2, "height": 3, "name": name, "type": wall_type}
              for storey, y, name in (("Plan 1", 0, "V1"), ("Plan 1", 4, "V2"), ("Plan 2", 0, "V3"))]
             + [{"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "F1"},
                {"tool": "set_properties", "ids": ["new-1", "new-2", "new-3"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}]
             + [{"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": n, "at": [start + 1, y], "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "depth": 3}}
                for n, y in (("B1", 1), ("B2", 2))])
    beams = sorted(m.by_type("IfcBeam"), key=lambda b: b.Name)
    [one] = {r for b in beams for r in b.ContainedInStructure}
    history = beams[0].OwnerHistory
    names = [a.name() for a in core._ifc_schema(m.schema_identifier).declaration_by_name("IfcElementAssembly").all_attributes()]
    frame = m.create_entity("IfcElementAssembly", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="R1",
                            **({"PredefinedType": "NOTDEFINED"} if "PredefinedType" in names else {}))
    m.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatingObject=frame, RelatedObjects=beams)
    one.RelatedElements = tuple(e for e in one.RelatedElements if e not in beams) + (frame,)
    wood = m.create_entity("IfcMaterial", Name="Wood")
    m.create_entity("IfcRelAssociatesMaterial", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=beams, RelatingMaterial=wood)
    return m


def about(e):
    """All that is said of an element: its storey or whole, type, material, properties, and the names of its openings and parts."""
    held, kind, material = util.get_container(e), util.get_type(e), util.get_material(e)
    whole = util.get_aggregate(e)
    psets = {n: {k: v for k, v in p.items() if k != "id"} for n, p in util.get_psets(e, psets_only=True).items()}
    return {"storey": held.Name if held else None, "type": kind.Name if kind else None, "material": material.is_a() if material else None,
            "names": sorted(x.Name for x in util.get_materials(e)), "psets": psets, "whole": whole.Name.split(" ")[0] if whole else None,
            "openings": len(getattr(e, "HasOpenings", ()) or ()), "parts": len(util.get_parts(e))}


def said(m):
    return {e.GlobalId: about(e) for e in m.by_type("IfcElement") if not e.is_a("IfcOpeningElement")}


def counts(m):
    n = {k: len(m.by_type(k)) for k in KINDS}
    for k in LINKS:
        n[k] = sum(len(getattr(r, "RelatedObjects", None) or getattr(r, "RelatedElements", None) or (r,)) for r in m.by_type(k))
    return n


class SharedTest(unittest.TestCase):
    maxDiff = None

    def merged(self, base, other, **kw):
        m, report = core.merge_models(base, [other], **kw)
        self.assertEqual(report["issues"], [])
        guids = [e.GlobalId for e in m.by_type("IfcRoot")]
        self.assertEqual(len(guids), len(set(guids)))
        self.assertEqual(rule_errors(reopened(m)), [])
        return m, report["inputs"][0], report

    def rename(self, m, wanted=None):
        """The elements given other names, but the openings, and the parts of a frame when it is asked for alone."""
        out = [e for e in m.by_type("IfcElement") if not e.is_a("IfcOpeningElement") and (wanted is None or e.Name in wanted)]
        for e in out:
            e.Name = e.Name + " other"
        return [e.GlobalId for e in out]

    def keeps(self, m, report, base, other, changed, more=0):
        """The base's elements are as in the base, and the changed ones' copies as in the other file."""
        after, new = said(m), {c["global_id"]: c["new_global_id"] for c in report["conflicts"] if c["resolution"] == "new"}
        want = said(base)
        for w in want.values():
            w["parts"] += more if w["parts"] else 0  # the frame both have holds both beams
        self.assertEqual({g: after[g] for g in want}, want)
        theirs = said(other)
        self.assertEqual({g: after[new[g]] for g in changed}, {g: theirs[g] for g in changed})

    def test_all_shared_and_all_changed(self):
        for schema in SCHEMAS:
            with self.subTest(schema=schema):
                base = origin(schema)
                other = copy(base)
                changed = self.rename(other)
                m, rep, report = self.merged(base, other)
                self.keeps(m, report, base, other, changed)
                one, two = counts(base), counts(m)
                same = {k: one[k] for k in ("IfcBuildingStorey", "IfcTypeObject", "IfcMaterial", "IfcPropertySet")}
                self.assertEqual({k: two[k] for k in same}, same, "one of what both have")
                # All of the site, building and storeys is one; every relation of an element is there twice.
                spatial = len([1 for r in base.by_type("IfcRelAggregates") for x in r.RelatedObjects if x.is_a("IfcSpatialStructureElement")])
                grids = len(base.by_type("IfcGrid"))
                want = {"IfcElement": 2 * one["IfcElement"], "IfcRelContainedInSpatialStructure": 2 * one["IfcRelContainedInSpatialStructure"] - grids,
                        "IfcRelDefinesByProperties": 2 * one["IfcRelDefinesByProperties"], "IfcRelVoidsElement": 2, "IfcRelAggregates": 2 * one["IfcRelAggregates"] - spatial}
                self.assertEqual({k: two[k] for k in want}, want)
                self.assertEqual(rep["lost"], [])
                self.assertEqual(rep["links_lost"], 0)

    def test_some_changed(self):
        base = origin("IFC4X3_ADD2")
        for names in (("V1",), ("V2",), ("V3", "F1"), ("R1",), ("B1",)):
            with self.subTest(names=names):
                other = copy(base)
                changed = self.rename(other, names)
                m, rep, report = self.merged(base, other)
                self.keeps(m, report, base, other, changed, more=1 if names == ("B1",) else 0)
                # The window both have stands in the base's wall: the changed wall's own opening is left without it, which is told.
                lost = [(x["relationship"], x["ifc_class"], x["to_class"]) for x in rep["lost"]]
                self.assertEqual(lost, [("IfcRelFillsElement", "IfcWindow", "IfcOpeningElement")] if names == ("V1",) else [])

    def test_other_guids_and_other_storey(self):
        """An object both have, in another storey in the other file, stays in the base's and is named."""
        base = origin("IFC4")
        other = copy(base)
        self.move(other, "V2", "Plan 2")
        m, rep, _report = self.merged(base, other)
        self.assertEqual(said(m), said(base))
        [lost] = [x for x in rep["lost"] if x["relationship"] == "IfcRelContainedInSpatialStructure"]
        self.assertEqual((lost["name"], lost["to_name"], lost["kept_name"]), ("V2", "Plan 2", "Plan 1"))
        m, rep, _report = self.merged(base, other, guid_conflict="other")
        self.assertEqual(said(m), said(other), "the other's place when it goes first")
        self.assertEqual(rep["lost"], [])

    @staticmethod
    def move(m, name, storey):
        e = next(x for x in m.by_type("IfcElement") if x.Name == name)
        for r in e.ContainedInStructure:
            r.RelatedElements = tuple(x for x in r.RelatedElements if x != e)
        to = next(s for s in m.by_type("IfcBuildingStorey") if s.Name == storey).ContainsElements[0]
        to.RelatedElements = tuple(to.RelatedElements) + (e,)

    def test_type_and_properties_changed(self):
        """A type or a set of properties with other content is another one, with what relates to it; nothing hangs loose."""
        base = origin("IFC4X3_ADD2")
        other = copy(base)
        other.by_type("IfcWallType")[0].Description = "Changed"
        self.rename(other, ("V1", "F1"))
        m, rep, _report = self.merged(base, other)
        v1 = next(w for w in m.by_type("IfcWall") if w.Name == "V1 other")
        self.assertEqual(util.get_type(v1).Description, "Changed")
        self.assertEqual({g: said(m)[g] for g in said(base)}, said(base))
        self.assertEqual(sorted(x["name"] for x in rep["lost"] if x["relationship"] == "IfcRelDefinesByType"), ["V2", "V3"], "the base's type stays theirs")

    def test_base_and_other(self):
        base = origin("IFC4X3_ADD2")
        other = copy(base)
        gone = next(w for w in other.by_type("IfcWall") if w.Name == "V2")
        core.ChangeSet(other).apply([{"tool": "delete_elements", "ids": [gone.GlobalId], "confirm": True}])
        self.rename(other)
        for choice in ("base", "other"):
            with self.subTest(choice=choice):
                m, rep, _report = self.merged(base, other, guid_conflict=choice)
                self.assertEqual(said(m), said(base), "also the wall only the base has")
                self.assertEqual(rep["lost"], [])

    def test_an_element_has_one_material_type_and_class(self):
        """The same slab in both files with other layers, another type and another code (P-2210): one of each, the chosen side's, and the report
        tells what the other said."""
        def slab(schema, layers, kind, code, base=None):
            m = base_model(schema) if base is None else copy(base)
            cs = core.ChangeSet(m)
            if base is None:
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                          {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [5, 0], [5, 4], [0, 4]], "thickness": 0.2, "name": "S1"}])
            e = m.by_type("IfcSlab")[0]
            for r in list(e.HasAssociations):
                m.remove(r)
            for r in [r for r in m.get_inverse(e) if r.is_a("IfcRelDefinesByType")]:
                m.remove(r)
            history, new = e.OwnerHistory, ifcopenshell.guid.new
            stack = m.create_entity("IfcMaterialLayerSet", MaterialLayers=[m.create_entity("IfcMaterialLayer", Material=m.create_entity("IfcMaterial", Name=n), LayerThickness=t) for n, t in layers], LayerSetName="-".join(n for n, _ in layers))
            m.create_entity("IfcRelAssociatesMaterial", GlobalId=new(), OwnerHistory=history, RelatedObjects=[e],
                            RelatingMaterial=m.create_entity("IfcMaterialLayerSetUsage", ForLayerSet=stack, LayerSetDirection="AXIS3", DirectionSense="POSITIVE", OffsetFromReferenceLine=0.0))
            t = m.create_entity("IfcSlabType", GlobalId=new(), OwnerHistory=history, Name=kind, PredefinedType="FLOOR")
            m.create_entity("IfcRelDefinesByType", GlobalId=new(), OwnerHistory=history, RelatedObjects=[e], RelatingType=t)
            system = m.create_entity("IfcClassification", **({"Source": "X", "Edition": "1"} if schema == "IFC2X3" else {}), Name="Codes")
            other = m.create_entity("IfcClassification", **({"Source": "X", "Edition": "1"} if schema == "IFC2X3" else {}), Name="Own " + code)
            for s in (system, other):
                key = {"ItemReference" if schema == "IFC2X3" else "Identification": code, "ReferencedSource": s}
                m.create_entity("IfcRelAssociatesClassification", GlobalId=new(), OwnerHistory=history, RelatedObjects=[e], RelatingClassification=m.create_entity("IfcClassificationReference", **key))
            return m
        for schema in SCHEMAS:
            base = slab(schema, [("Concrete", 0.2)], "Type A", "A1")
            other = slab(schema, [("Wood", 0.1), ("Wool", 0.1)], "Type B", "B2", base)
            for choice, renamed in (("base", False), ("base", True), ("other", False), ("other", True), ("new", False)):
                with self.subTest(schema=schema, choice=choice, renamed=renamed):
                    mine = copy(other)
                    if renamed:
                        mine.by_type("IfcSlab")[0].Name = "S1 other"
                    m, rep, _report = self.merged(base, mine, guid_conflict=choice)
                    [e] = [x for x in m.by_type("IfcSlab")]
                    rels = [r for r in e.HasAssociations if r.is_a("IfcRelAssociatesMaterial")]
                    self.assertEqual(len(rels), 1)
                    won, gone = (("Wood-Wool", "Type B", "B2"), ("Concrete", "Type A", "A1")) if choice == "other" else (("Concrete", "Type A", "A1"), ("Wood-Wool", "Type B", "B2"))
                    self.assertEqual(rels[0].RelatingMaterial.ForLayerSet.LayerSetName, won[0])
                    self.assertEqual([r.RelatingType.Name for r in m.get_inverse(e) if r.is_a("IfcRelDefinesByType")], [won[1]])
                    codes = [(r.RelatingClassification.ReferencedSource.Name, getattr(r.RelatingClassification, "Identification", None) or getattr(r.RelatingClassification, "ItemReference", None))
                             for r in e.HasAssociations if r.is_a("IfcRelAssociatesClassification")]
                    self.assertEqual(sorted(codes), sorted([("Codes", won[2]), ("Own A1", "A1"), ("Own B2", "B2")]), "a reference in another system stays beside")
                    told, silent = (rep["lost_base"], rep["lost"]) if choice == "other" else (rep["lost"], rep["lost_base"])
                    self.assertEqual(silent, [])
                    self.assertEqual({x["relationship"]: (x["global_id"], x["to_name"], x["kept_name"]) for x in told},
                                     {k: (e.GlobalId, g, w) for k, g, w in zip(("IfcRelAssociatesMaterial", "IfcRelDefinesByType", "IfcRelAssociatesClassification"), gone, won)})
                    self.assertEqual(len(m.by_type("IfcMaterialLayerSetUsage")), 1, "no use of a layer set hangs loose")

    def test_the_same_material_said_twice_is_one(self):
        """Both files relate the element to a material alike by relationships of their own: it has one, and nothing is lost."""
        base = origin("IFC4")
        other = copy(base)
        for r in other.by_type("IfcRelAssociatesMaterial"):
            r.GlobalId = ifcopenshell.guid.new()
        for choice in ("base", "other", "new"):
            with self.subTest(choice=choice):
                m, rep, _report = self.merged(base, other, guid_conflict=choice)
                self.assertEqual((said(m), rep["lost"], rep["lost_base"]), (said(base), [], []))
                for b in m.by_type("IfcBeam"):
                    self.assertEqual(len([r for r in b.HasAssociations if r.is_a("IfcRelAssociatesMaterial")]), 1)

    @staticmethod
    def slabs(schema):
        m = base_model(schema)
        core.ChangeSet(m).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
                                + [{"tool": "create_slab", "storey": "Plan 1", "outline": [[x, 0], [x + 5, 0], [x + 5, 4], [x, 4]], "thickness": 0.2, "name": n} for x, n in ((0, "S1"), (9, "S2"))])
        for r in m.by_type("IfcRelDefinesByProperties"):
            m.remove(r)
        for s in m.by_type("IfcElementQuantity") + m.by_type("IfcPropertySet") + m.by_type("IfcPhysicalQuantity") + m.by_type("IfcProperty"):
            m.remove(s)
        return m

    @staticmethod
    def give(m, names, values, name="Pset_Own", quantities=None, guid=None):
        """A set of texts, or of lengths, on the slabs of the names, or on a type of that name."""
        history = m.by_type("IfcSlab")[0].OwnerHistory
        common = {"GlobalId": guid or ifcopenshell.guid.new(), "OwnerHistory": history, "Name": name}
        if quantities:
            s = m.create_entity("IfcElementQuantity", Quantities=[m.create_entity("IfcQuantityLength", Name=k, LengthValue=v) for k, v in values.items()], **common)
        else:
            s = m.create_entity("IfcPropertySet", HasProperties=[m.create_entity("IfcPropertySingleValue", Name=k, NominalValue=m.create_entity("IfcLabel", v)) for k, v in values.items()], **common)
        on = [e for e in m.by_type("IfcSlab") if e.Name in names]
        if on:
            m.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, RelatedObjects=on, RelatingPropertyDefinition=s)
        for t in m.by_type("IfcSlabType"):
            if t.Name in names:
                t.HasPropertySets = tuple(t.HasPropertySets or ()) + (s,)
        return s

    @staticmethod
    def sets(m, name):
        """[(the set's name, {name: value})] of the slab or the type of the name."""
        [t] = [t for t in m.by_type("IfcSlab") + m.by_type("IfcSlabType") if t.Name == name]
        return sorted(((s.Name, {k: core._merge_said(p) for k, p in core._merge_set_values(s).items()}) for s in core._merge_set_rows(t)), key=str)

    def whole(self, m):
        """No set or property is left that nothing has."""
        for s in m.by_type("IfcPropertySetDefinition") + m.by_type("IfcProperty") + m.by_type("IfcPhysicalQuantity"):
            self.assertGreater(m.get_total_inverses(s), 0, str(s))

    def test_one_set_of_a_name(self):
        """Each file has a set of its own of the name (P-2210): one is left, with the chosen side's values and what only the other has, and one
        that another element has too is not changed for that one."""
        for schema in SCHEMAS:
            origin_ = self.slabs(schema)
            for choice in ("base", "other", "new"):
                for shared in (False, True):
                    with self.subTest(schema=schema, choice=choice, shared=shared):
                        base, other = copy(origin_), copy(origin_)
                        self.give(base, ("S1", "S2") if shared else ("S1",), {"Fire": "60", "Mine": "a"})
                        self.give(base, ("S1",), {"Length": 5.0, "Width": 4.0}, "Qto_Own", True)
                        self.give(other, ("S1",), {"Fire": "90", "Theirs": "b"})
                        self.give(other, ("S1",), {"Length": 6.0, "Depth": 0.2}, "Qto_Own", True)
                        m, rep, _report = self.merged(base, other, guid_conflict=choice)
                        fire, length = ("90", 6.0) if choice == "other" else ("60", 5.0)
                        self.assertEqual(self.sets(m, "S1"), [("Pset_Own", {"Fire": fire, "Mine": "a", "Theirs": "b"}), ("Qto_Own", {"Length": length, "Width": 4.0, "Depth": 0.2})])
                        self.assertEqual(self.sets(m, "S2"), [("Pset_Own", {"Fire": "60", "Mine": "a"})] if shared else [])
                        told, silent = (rep["lost_base"], rep["lost"]) if choice == "other" else (rep["lost"], rep["lost_base"])
                        self.assertEqual(silent, [])
                        gone = ("60", 5.0) if choice == "other" else ("90", 6.0)
                        self.assertEqual(sorted((x["name"], x["to_name"], x["property"], x["value"], x["kept_value"]) for x in told),
                                         [("S1", "Pset_Own", "Fire", gone[0], fire), ("S1", "Qto_Own", "Length", gone[1], length)])
                        self.whole(m)

    def test_one_set_both_have(self):
        """The same set by its GlobalId, with other values in the other file."""
        for schema in SCHEMAS:
            base = self.slabs(schema)
            guid = ifcopenshell.guid.new()
            other = copy(base)
            self.give(base, ("S1", "S2"), {"Fire": "60", "Mine": "a"}, guid=guid)
            self.give(other, ("S1", "S2"), {"Fire": "90", "Theirs": "b"}, guid=guid)
            for choice in ("base", "other", "new"):
                with self.subTest(schema=schema, choice=choice):
                    m, rep, _report = self.merged(base, other, guid_conflict=choice)
                    for n in ("S1", "S2"):
                        self.assertEqual(self.sets(m, n), [("Pset_Own", {"Fire": "90" if choice == "other" else "60", "Mine": "a", "Theirs": "b"})])
                    self.assertEqual([(x["property"], x["value"], x["kept_value"]) for x in rep["lost_base" if choice == "other" else "lost"]],
                                     [("Fire", "60", "90") if choice == "other" else ("Fire", "90", "60")] * (2 if choice == "new" else 1))
                    self.assertEqual(len(m.by_type("IfcPropertySet")), 1)
                    self.whole(m)

    def test_one_set_of_a_name_on_a_type(self):
        for schema in SCHEMAS:
            base = self.slabs(schema)
            base.create_entity("IfcSlabType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=base.by_type("IfcSlab")[0].OwnerHistory, Name="T", PredefinedType="FLOOR")
            other = copy(base)
            self.give(base, ("T",), {"Fire": "60", "Mine": "a"})
            self.give(other, ("T",), {"Fire": "90", "Theirs": "b"})
            self.give(other, ("T",), {"Sound": "x"}, "Pset_More")
            for choice in ("base", "other"):
                with self.subTest(schema=schema, choice=choice):
                    m, rep, _report = self.merged(base, other, guid_conflict=choice)
                    self.assertEqual(self.sets(m, "T"), [("Pset_More", {"Sound": "x"}), ("Pset_Own", {"Fire": "90" if choice == "other" else "60", "Mine": "a", "Theirs": "b"})])
                    self.assertEqual([(x["ifc_class"], x["property"]) for x in rep["lost_base" if choice == "other" else "lost"]], [("IfcSlabType", "Fire")])
                    self.whole(m)

    def test_twin_sets_are_found(self):
        """The merge's own check sees two sets of a name on an element or a type, but not those a file had before."""
        for schema in SCHEMAS:
            base = self.slabs(schema)
            base.create_entity("IfcSlabType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=base.by_type("IfcSlab")[0].OwnerHistory, Name="T", PredefinedType="FLOOR")
            self.give(base, ("S1", "T"), {"Fire": "60"})
            twice = copy(base)
            self.give(twice, ("S1", "T"), {"Fire": "90"})
            self.assertEqual([(x["ifc_class"], x["attribute"], x["count"]) for x in core._merge_twin_sets(twice, [base], {})], [("IfcSlab", "IsDefinedBy", 1), ("IfcSlabType", "HasPropertySets", 1)])
            self.assertEqual((core._merge_twin_sets(twice, [twice], {}), core._merge_twin_sets(base, [base], {})), ([], []))

    def test_nothing_shared(self):
        base, other = origin("IFC4X3_ADD2"), origin("IFC4X3_ADD2", 20)
        for named in (False, True):
            m, rep, _report = self.merged(base, other, named=named)
            self.assertEqual(said(m), {**said(base), **said(other)})
            self.assertEqual(rep["lost"], [])

    def test_named_too(self):
        """With materials and types merged by name, as in the run that found it."""
        base = origin("IFC4")
        other = copy(base)
        changed = self.rename(other)
        m, rep, report = self.merged(base, other, named=True)
        self.keeps(m, report, base, other, changed)
        self.assertEqual(rep["lost"], [])


if __name__ == "__main__":
    unittest.main()
