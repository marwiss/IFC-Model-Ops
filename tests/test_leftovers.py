# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests that a removal leaves nothing behind (1.64.0): what only the removed had, however deep (the properties in a complex property,
the quantities in a complex quantity, their units and enumerations, a connection's geometry, a support's coordinate system), goes with
it, and what others have or what a reference only names stays, in IFC2X3, IFC4 and IFC 4.3.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import importlib.util
import sys
import unittest
from pathlib import Path

import ifcopenshell.api.root
import ifcopenshell.guid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_core import base_model, core  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
SET, QTO = "SE-ACME-42_Deep", "Qto_ACME"


def loose(m):
    """What nothing has: {id: class} of the resources without an inverse, the sets no object has and the relationships without an end."""
    out, schema = {}, ifcopenshell.schema_by_name(m.schema_identifier)
    for e in m:
        if e.is_a("IfcRelationship"):
            declared = schema.declaration_by_name(e.is_a()).as_entity().all_attributes()
            if any(not a.optional() and getattr(e, a.name()) in (None, ()) for a in declared if a.name() != "OwnerHistory"):
                out[e.id()] = e.is_a() + " without an end"
        elif e.is_a("IfcPropertySetDefinition") or not e.is_a("IfcRoot"):
            if not m.get_total_inverses(e) and not any(e.is_a(c) for c in ("IfcStyledItem", "IfcMaterialProperties", "IfcPresentationLayerAssignment")):
                out[e.id()] = e.is_a()
    return out


def deep_sets(m, e):
    """A property set and a quantity set of the element (or type) with complex ones two deep. Returns what a reference in them names."""
    unit = lambda: m.create_entity("IfcSIUnit", UnitType="PRESSUREUNIT", Prefix="KILO", Name="PASCAL")  # noqa: E731
    c = m.create_entity
    oak = c("IfcMaterial", Name="Named")
    inner = c("IfcComplexProperty", Name="Inner", UsageName="u", HasProperties=[
        c("IfcPropertySingleValue", Name="Pressure", NominalValue=c("IfcPressureMeasure", 3.0), Unit=unit()),
        c("IfcPropertyEnumeratedValue", Name="Choice", EnumerationValues=[c("IfcLabel", "A")], EnumerationReference=c("IfcPropertyEnumeration", Name="Own " + e.GlobalId, EnumerationValues=[c("IfcLabel", "A"), c("IfcLabel", "B")])),
        c("IfcPropertyReferenceValue", Name="Refers", PropertyReference=oak)])
    outer = c("IfcComplexProperty", Name="Outer", UsageName="u", HasProperties=[inner, c("IfcPropertyBoundedValue", Name="Bounds", UpperBoundValue=c("IfcPressureMeasure", 3.0), Unit=unit())])
    plain = c("IfcPropertySingleValue", Name="Plain", NominalValue=c("IfcPressureMeasure", 3.0), Unit=unit())
    pset = c("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name=SET, HasProperties=[outer, plain])
    small = c("IfcPhysicalComplexQuantity", Name="Small", Discrimination="d", HasQuantities=[c("IfcQuantityLength", Name="Length", Unit=c("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE"), LengthValue=2.0)])
    great = c("IfcPhysicalComplexQuantity", Name="Great", Discrimination="d", HasQuantities=[small, c("IfcQuantityArea", Name="Area", AreaValue=2.0)])
    qto = c("IfcElementQuantity", GlobalId=ifcopenshell.guid.new(), Name=QTO, Quantities=[great, c("IfcQuantityCount", Name="Count", CountValue=2)])
    if e.is_a("IfcTypeObject"):
        e.HasPropertySets = [pset, qto] if m.schema != "IFC2X3" else [pset]
        if m.schema == "IFC2X3":
            for i in [q.id() for q in m.traverse(qto) if q.id()]:
                m.remove(m.by_id(i))
    else:
        for s in (pset, qto):
            c("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[e], RelatingPropertyDefinition=s)
    return oak


class LeftoversTest(unittest.TestCase):
    def nothing_left(self, m, before, named=()):
        self.assertEqual({k: v for k, v in loose(m).items() if k not in before and k not in {x.id() for x in named}}, {})

    def new(self, schema, cls="IfcBuildingElementProxy", name="P"):
        m = base_model(schema)
        return m, ifcopenshell.api.root.create_entity(m, ifc_class=cls, name=name)

    def test_the_sets_of_what_goes(self):
        for schema in SCHEMAS:
            for way in ("element", "sets", "properties", "type", "unused", "task", "group"):
                if way == "task" and schema == "IFC2X3":
                    continue  # phases are written from IFC4
                with self.subTest("%s, %s" % (schema, way)):
                    cls = {"type": "IfcBuildingElementProxyType", "unused": "IfcBuildingElementProxyType", "task": "IfcTask", "group": "IfcGroup"}.get(way, "IfcBuildingElementProxy")
                    m, e = self.new(schema, cls)
                    if way == "task":
                        m.remove(e)
                        cs = core.ChangeSet(m)
                        cs.apply([{"tool": "create_phase", "name": "Raise", "predefined_type": "CONSTRUCTION", "start": "2026-01-01", "finish": "2026-02-01"}])
                        e = m.by_type("IfcTask")[0]
                    before = loose(m)
                    oak = deep_sets(m, e)
                    mine = {x.id() for x in m.by_type("IfcProperty")}
                    self.assertTrue(mine)
                    cs = core.ChangeSet(m)
                    both = [SET] + ([QTO] if m.by_type("IfcElementQuantity") else [])
                    if way in ("element", "type", "group"):
                        cs.apply([{"tool": "delete_elements", "ids": [e.GlobalId], "confirm": True}])
                    elif way == "sets":
                        cs.apply([{"tool": "remove_psets", "ids": [e.GlobalId], "psets": both, "confirm": True}])
                    elif way == "properties":
                        for s, names in ((SET, ("Outer", "Plain")), (QTO, ("Great", "Count"))):
                            for n in names:
                                cs.apply([{"tool": "remove_properties", "ids": [e.GlobalId], "pset": s, "properties": [n], "confirm": True}])
                                self.nothing_left(m, before, [oak])
                    elif way == "task":
                        cs.apply([{"tool": "remove_phase", "id": e.GlobalId, "confirm": True}])
                    else:
                        cs.apply([{"tool": "purge_unused", "confirm": True}])
                    if way != "unused":
                        self.assertEqual(m.by_id(oak.id()).is_a(), "IfcMaterial", "what a reference names stays")
                    self.nothing_left(m, before, [oak] if way != "unused" else [])
                    self.assertEqual(tuple(tuple(m.by_type(c)) for c in ("IfcProperty", "IfcPhysicalQuantity", "IfcPropertyEnumeration")), ((), (), ()))

    def test_quantities_in_a_set_of_any_name(self):
        """remove_properties finds quantities whatever the set is named (1.65.0), and with a set of each kind of one name the name tells."""
        import ifcopenshell.api.pset
        import ifcopenshell.util.element as el
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, e = self.new(schema)
                for name in ("BaseQuantities", "Mått"):
                    qto = ifcopenshell.api.pset.add_qto(m, product=e, name=name)
                    ifcopenshell.api.pset.edit_qto(m, qto=qto, properties={"Length": 2.0, "Height": 3.0})
                    pset = ifcopenshell.api.pset.add_pset(m, product=e, name=name + " p")  # the api makes no second set of a name
                    ifcopenshell.api.pset.edit_pset(m, pset=pset, properties={"Length": "a", "Height": "b"})
                    pset.Name = name
                take = lambda name, *names: core.ChangeSet(m).apply([{"tool": "remove_properties", "ids": [e.GlobalId], "pset": name, "properties": list(names), "confirm": True}])
                held = lambda: {(n, k): sorted(set(v) - {"id"}) for k in ("p", "q") for n, v in el.get_psets(e, psets_only=k == "p", qtos_only=k == "q").items()}
                take("BaseQuantities", "Length")
                take("Mått", "Length")
                self.assertEqual(held(), {("BaseQuantities", "p"): ["Height", "Length"], ("BaseQuantities", "q"): ["Height"], ("Mått", "p"): ["Height"], ("Mått", "q"): ["Height", "Length"]})
                take("Mått", "Height")
                take("Mått", "Height", "Length")
                take("BaseQuantities", "Height")
                self.assertEqual(held(), {("BaseQuantities", "p"): ["Height", "Length"]})
                self.assertEqual(len(m.by_type("IfcElementQuantity")) + len(m.by_type("IfcPhysicalQuantity")), 0)

    def test_what_others_have_stays(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, e = self.new(schema)
                other = ifcopenshell.api.root.create_entity(m, ifc_class="IfcBuildingElementProxy", name="Q")
                before = loose(m)
                deep_sets(m, e)
                pset, qto = m.by_type("IfcPropertySet")[0], m.by_type("IfcElementQuantity")[0]
                inner = next(p for p in m.by_type("IfcComplexProperty") if p.Name == "Inner")  # the other's set holds what is in Outer
                small = next(q for q in m.by_type("IfcPhysicalComplexQuantity") if q.Name == "Small")
                c = m.create_entity
                for cls, field, held in (("IfcPropertySet", "HasProperties", inner), ("IfcElementQuantity", "Quantities", small)):
                    s = c(cls, GlobalId=ifcopenshell.guid.new(), Name="Other", **{field: [held]})
                    c("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[other], RelatingPropertyDefinition=s)
                core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [e.GlobalId], "confirm": True}])
                self.assertEqual(sorted(p.Name for p in m.by_type("IfcProperty")), ["Choice", "Inner", "Pressure", "Refers"])
                self.assertEqual(sorted(q.Name for q in m.by_type("IfcPhysicalQuantity")), ["Length", "Small"])
                self.assertEqual(len(m.by_type("IfcPropertyEnumeration")), 1)
                self.nothing_left(m, before)

    def test_what_is_said_of_a_property_goes_with_it(self):
        for schema in SCHEMAS:
            for way in ("delete_elements", "remove_psets"):
                with self.subTest("%s, %s" % (schema, way)):
                    m, e = self.new(schema)
                    before, c = loose(m), m.create_entity
                    deep_sets(m, e)
                    prop = {p.Name: p for p in m.by_type("IfcProperty")}
                    kept = c("IfcPropertySingleValue", Name="Kept", NominalValue=c("IfcLabel", "x"))
                    other = ifcopenshell.api.root.create_entity(m, ifc_class="IfcBuildingElementProxy", name="Q")
                    c("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[other],
                      RelatingPropertyDefinition=c("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name="Other", HasProperties=[kept]))
                    c("IfcPropertyDependencyRelationship", prop["Plain"], prop["Bounds"]) if schema == "IFC2X3" else c("IfcPropertyDependencyRelationship", None, None, prop["Plain"], prop["Bounds"])
                    named = []
                    if schema != "IFC2X3":
                        named = [c("IfcClassificationReference", Name="Named")]
                        c("IfcExternalReferenceRelationship", None, None, named[0], [prop["Pressure"], kept])
                        c("IfcExternalReferenceRelationship", None, None, named[0], [prop["Plain"]])
                    core.ChangeSet(m).apply([{"tool": way, "ids": [e.GlobalId], "confirm": True, **({"psets": [SET, QTO]} if way == "remove_psets" else {})}])
                    self.assertEqual([p.Name for p in m.by_type("IfcProperty")], ["Kept"])
                    self.assertEqual(len(m.by_type("IfcPropertyDependencyRelationship")), 0)
                    if named:
                        self.assertEqual([list(r.RelatedResourceObjects) for r in m.by_type("IfcExternalReferenceRelationship")], [[kept]])
                    self.nothing_left(m, before, [x for x in m if x.is_a() in ("IfcExternalReferenceRelationship", "IfcMaterial")])

    def test_what_a_relationship_has_of_its_own(self):
        for schema in SCHEMAS:
            for way in ("path", "elements", "interferes", "boundary"):
                if way == "interferes" and schema == "IFC2X3":
                    continue  # it has none
                for end in (0, 1):
                    with self.subTest("%s, %s, %d" % (schema, way, end)):
                        m, e = self.new(schema, "IfcSpace" if way == "boundary" else "IfcWall")
                        other = ifcopenshell.api.root.create_entity(m, ifc_class="IfcWall", name="Q")
                        before, c = loose(m), m.create_entity
                        point = lambda: c("IfcCartesianPoint", [1.0, 2.0, 3.0])  # noqa: E731
                        geometry = c("IfcConnectionPointGeometry", point(), point())
                        head, ends = {"GlobalId": ifcopenshell.guid.new()}, {"ConnectionGeometry": geometry, "RelatingElement": e, "RelatedElement": other}
                        if way == "path":
                            c("IfcRelConnectsPathElements", **head, **ends, RelatingPriorities=[], RelatedPriorities=[], RelatingConnectionType="ATSTART", RelatedConnectionType="ATEND")
                        elif way == "elements":
                            c("IfcRelConnectsElements", **head, **ends)
                        elif way == "interferes":
                            c("IfcRelInterferesElements", **head, RelatingElement=e, RelatedElement=other, InterferenceGeometry=geometry, ImpliedOrder=False)
                        else:
                            c("IfcRelSpaceBoundary", **head, RelatingSpace=e, RelatedBuildingElement=other, ConnectionGeometry=geometry, PhysicalOrVirtualBoundary="PHYSICAL", InternalOrExternalBoundary="INTERNAL")
                        core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [(e, other)[end].GlobalId], "confirm": True}])
                        self.nothing_left(m, before)
                        self.assertEqual(len(m.by_type("IfcConnectionGeometry")), 0)

    def test_a_support_and_its_conditions(self):
        for schema in SCHEMAS:
            for what in ("IfcStructuralPointConnection", "IfcStructuralCurveMember", "IfcStructuralPointAction"):
                with self.subTest("%s, %s" % (schema, what)):
                    m, node = self.new(schema, "IfcStructuralPointConnection")
                    c = m.create_entity
                    model = c("IfcStructuralAnalysisModel", GlobalId=ifcopenshell.guid.new(), Name="M", PredefinedType="LOADING_3D")
                    member = c("IfcStructuralCurveMember", GlobalId=ifcopenshell.guid.new(), Name="B", PredefinedType="RIGID_JOINED_MEMBER")
                    if schema != "IFC2X3":
                        member.Axis = c("IfcDirection", [0.0, 0.0, 1.0])
                    c("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[node, member], RelatingGroup=model)
                    axes = lambda: c("IfcAxis2Placement3D", c("IfcCartesianPoint", [0.0, 0.0, 0.0]))  # noqa: E731
                    node.AppliedCondition = c("IfcBoundaryNodeCondition", Name="Held")
                    c("IfcRelConnectsWithEccentricity", GlobalId=ifcopenshell.guid.new(), RelatingStructuralMember=member, RelatedStructuralConnection=node, AppliedCondition=c("IfcBoundaryNodeCondition", Name="Free"),
                      AdditionalConditions=c("IfcFailureConnectionCondition", Name="Slip"), SupportedLength=1.0, ConditionCoordinateSystem=axes(),
                      ConnectionConstraint=c("IfcConnectionPointEccentricity", c("IfcCartesianPoint", [0.0, 0.0, 0.0]), None, 1.0, 0.0, 0.0))
                    load = c("IfcStructuralLoadSingleForce", Name="F", ForceZ=-1.0)
                    action = c("IfcStructuralPointAction", GlobalId=ifcopenshell.guid.new(), Name="A", AppliedLoad=load, GlobalOrLocal="GLOBAL_COORDS", DestabilizingLoad=False)
                    c("IfcRelConnectsStructuralActivity", GlobalId=ifcopenshell.guid.new(), RelatingElement=node, RelatedStructuralActivity=action)
                    case = c("IfcStructuralLoadGroup", GlobalId=ifcopenshell.guid.new(), Name="Case", PredefinedType="LOAD_CASE", ActionType="PERMANENT_G", ActionSource="DEAD_LOAD_G")
                    c("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[action], RelatingGroup=case)
                    model.LoadedBy = [case]
                    before = loose(m)
                    core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [m.by_type(what)[0].GlobalId] + ([member.GlobalId] if what == "IfcStructuralPointConnection" else []), "confirm": True}])
                    self.nothing_left(m, before)
                    if what != "IfcStructuralPointAction":
                        self.assertEqual(len(m.by_type("IfcConnectionGeometry")) + len(m.by_type("IfcStructuralConnectionCondition" if schema != "IFC2X3" else "IfcFailureConnectionCondition")), 0)

    def test_a_projection_goes_with_its_wall(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, wall = self.new(schema, "IfcWall")
                before = loose(m)
                out = ifcopenshell.api.root.create_entity(m, ifc_class="IfcProjectionElement", name="Pilaster")
                deep_sets(m, out)
                m.create_entity("IfcRelProjectsElement", GlobalId=ifcopenshell.guid.new(), RelatingElement=wall, RelatedFeatureElement=out)
                core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [wall.GlobalId], "confirm": True}])
                self.assertEqual(len(m.by_type("IfcFeatureElement")), 0)
                self.nothing_left(m, before, m.by_type("IfcMaterial"))

    def test_the_sets_of_what_goes_along(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, wall = self.new(schema, "IfcWall")
                before, c = loose(m), m.create_entity
                hole = ifcopenshell.api.root.create_entity(m, ifc_class="IfcOpeningElement", name="Hole")
                door = ifcopenshell.api.root.create_entity(m, ifc_class="IfcDoor", name="Door")
                port = ifcopenshell.api.root.create_entity(m, ifc_class="IfcDistributionPort", name="Port")
                kind = ifcopenshell.api.root.create_entity(m, ifc_class="IfcWallType", name="Kind")
                for x in (hole, door, port, wall):
                    deep_sets(m, x)
                c("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(), RelatingBuildingElement=wall, RelatedOpeningElement=hole)
                c("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), RelatingOpeningElement=hole, RelatedBuildingElement=door)
                if schema == "IFC2X3":
                    c("IfcRelConnectsPortToElement", GlobalId=ifcopenshell.guid.new(), RelatingPort=port, RelatedElement=wall)
                else:
                    c("IfcRelNests", GlobalId=ifcopenshell.guid.new(), RelatingObject=wall, RelatedObjects=[port])
                c("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[wall], RelatingType=kind)
                core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [wall.GlobalId], "confirm": True}])
                self.assertEqual((len(m.by_type("IfcElement")), len(m.by_type("IfcPort")), len(m.by_type("IfcProperty")), len(m.by_type("IfcPhysicalQuantity"))), (0, 0, 0, 0))
                self.nothing_left(m, before, m.by_type("IfcMaterial"))

    def test_resources_and_costs(self):
        for schema in SCHEMAS:
            for cls in ("IfcCostItem", "IfcLaborResource", "IfcCrewResource"):
                with self.subTest("%s, %s" % (schema, cls)):
                    m, top = self.new(schema, cls)
                    before, c = loose(m), m.create_entity
                    under = ifcopenshell.api.root.create_entity(m, ifc_class="IfcCostItem" if cls == "IfcCostItem" else "IfcLaborResource", name="Under")
                    unit = lambda: c("IfcSIUnit", UnitType="TIMEUNIT", Name="SECOND")  # noqa: E731
                    for x in (top, under):
                        deep_sets(m, x)
                        if schema == "IFC2X3":
                            if cls != "IfcCostItem":
                                x.BaseQuantity = c("IfcMeasureWithUnit", c("IfcTimeMeasure", 8.0), unit())
                            continue
                        small = c("IfcPhysicalComplexQuantity", Name="S", Discrimination="d", HasQuantities=[c("IfcQuantityTime", Name="T", Unit=unit(), TimeValue=2.0)])
                        cost = c("IfcCostValue", Name="C", AppliedValue=c("IfcMonetaryMeasure", 5.0), Components=[c("IfcCostValue", Name="D", UnitBasis=c("IfcMeasureWithUnit", c("IfcTimeMeasure", 1.0), unit()))])
                        if cls == "IfcCostItem":
                            x.CostValues, x.CostQuantities = [cost], [small]
                        else:
                            x.BaseCosts, x.BaseQuantity, x.Usage = [cost], small, c("IfcResourceTime", ScheduleWork="PT8H")
                    c("IfcRelNests", GlobalId=ifcopenshell.guid.new(), RelatingObject=top, RelatedObjects=[under])
                    core.ChangeSet(m).apply([{"tool": "delete_elements", "ids": [top.GlobalId], "confirm": True}])
                    self.nothing_left(m, before, m.by_type("IfcMaterial"))
                    self.assertEqual((len(m.by_type("IfcPhysicalQuantity")), len(m.by_type("IfcMeasureWithUnit"))), (0, 0))

    def test_what_nothing_uses(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                m, kind = self.new(schema, "IfcDoorStyle" if schema == "IFC2X3" else "IfcDoorType")
                before, c = loose(m), m.create_entity
                deep_sets(m, kind)
                lining = c("IfcDoorLiningProperties", GlobalId=ifcopenshell.guid.new(), Name="Lining", LiningDepth=0.1)
                kind.HasPropertySets = list(kind.HasPropertySets) + [lining]
                c("IfcRelAssociatesClassification", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[kind], RelatingClassification=c("IfcClassificationReference", Name="Named"))
                line = c("IfcPolyline", [c("IfcCartesianPoint", p) for p in ([0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.0, 0.0])])
                one = c("IfcArbitraryClosedProfileDef", "AREA", "One", line)
                two = c("IfcRectangleProfileDef", "AREA", "Two", c("IfcAxis2Placement2D", c("IfcCartesianPoint", [0.0, 0.0])), 1.0, 1.0)
                c("IfcCompositeProfileDef", "AREA", "Both", [one, two])
                steel, inner = c("IfcMaterial", Name="Steel"), c("IfcComplexProperty", Name="Inner", UsageName="u", HasProperties=[c("IfcPropertySingleValue", Name="A")])
                outer = c("IfcComplexProperty", Name="Outer", UsageName="u", HasProperties=[inner])
                c("IfcExtendedMaterialProperties", steel, [outer], None, "S") if schema == "IFC2X3" else c("IfcMaterialProperties", "S", None, [outer], steel)
                core.ChangeSet(m).apply([{"tool": "purge_unused", "confirm": True}])
                self.nothing_left(m, before, m.by_type("IfcClassificationReference"))
                self.assertEqual([len(m.by_type(k)) for k in ("IfcProfileDef", "IfcMaterial", "IfcProperty", "IfcTypeObject", "IfcPropertySetDefinition")], [0] * 5)

    def test_what_a_merge_leaves(self):
        """A profile and an owner history that nothing has, such as merging two versions leaves: purge_unused takes the profile with its
        curve, but not a point another curve has, and tidy_owner_history the history, but not the user and the program the others name."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                m = base_model(schema)
                cs = core.ChangeSet(m)
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                          {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [4, 0], [4, 3], [1, 4]], "thickness": 0.2}])
                before, c, used = loose(m), m.create_entity, [p.id() for p in m.by_type("IfcProfileDef")]
                self.assertTrue(used)
                shared = next(e for p in m.by_type("IfcProfileDef") for e in m.traverse(p) if e.is_a("IfcCartesianPoint") and len(e.Coordinates) == 2)
                who = c("IfcPersonAndOrganization", c("IfcPerson", FamilyName="User"), c("IfcOrganization", Name="Example"))
                app = c("IfcApplication", who.TheOrganization, "1", "Example", "example")
                kept = c("IfcOwnerHistory", who, app, None, "ADDED", 1, None, None, 1)
                m.by_type("IfcBuildingStorey")[0].OwnerHistory = kept
                for size in (1.0, 2.0):
                    c("IfcArbitraryClosedProfileDef", "AREA", None, c("IfcPolyline", [shared, c("IfcCartesianPoint", [size, 0.5]), c("IfcCartesianPoint", [0.5, size]), shared]))
                gone = c("IfcOwnerHistory", who, app, None, "ADDED", 2, None, None, 2).id()
                self.assertEqual(sorted(k for i, k in loose(m).items() if i not in before), ["IfcArbitraryClosedProfileDef"] * 2 + ["IfcOwnerHistory"])
                core.ChangeSet(m).apply([{"tool": "purge_unused", "confirm": True}, {"tool": "tidy_owner_history", "confirm": True}])
                self.assertEqual([i for i in loose(m) if i not in before], [])
                self.assertEqual([p.id() for p in m.by_type("IfcProfileDef")], used)
                self.assertTrue(m.by_id(shared.id()).is_a("IfcCartesianPoint"))
                self.assertNotIn(gone, [h.id() for h in m.by_type("IfcOwnerHistory")])
                self.assertEqual(m.by_type("IfcBuildingStorey")[0].OwnerHistory.OwningApplication.ApplicationIdentifier, "example")


if __name__ == "__main__":
    unittest.main()
