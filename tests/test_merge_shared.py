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
