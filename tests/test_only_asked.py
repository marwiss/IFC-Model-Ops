# SPDX-License-Identifier: AGPL-3.0-or-later
"""A change set writes what was asked for (1.171.0): the base quantities follow the form, so a step that leaves the form alone writes none and says
nothing of them, and an element whose shape its type's map shows too gets a shape of its own before it is changed."""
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
import ifcopenshell  # noqa: E402
import ifcopenshell.api.geometry  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.api.type  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_core import base_model  # noqa: E402

SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
CORNERS = [(0, 0), (6, 0), (6, 4), (0, 4)]
HOUSE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None}] + [
    {"tool": "create_wall", "storey": "Plan 1", "start": list(p), "end": list(q), "thickness": 0.2, "height": 2.5, "name": n} for n, p, q in zip("SENW", CORNERS, CORNERS[1:] + CORNERS[:1])] + [
    {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [3, 2], "name": "Room"}], "height": 2.5}]


def named(model, name):
    return next(e for e in model.by_type("IfcProduct") if e.Name == name)


def sets(e):
    return {r.RelatingPropertyDefinition.Name: r.RelatingPropertyDefinition for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties")}


def quantities(e):
    return {q.Name: q[3] for s in sets(e).values() if s.is_a("IfcElementQuantity") for q in s.Quantities}


def drawn(rep):
    """All that a representation is, in text, whatever STEP ids it has."""
    def told(x):
        if isinstance(x, (tuple, list)):
            return [told(y) for y in x]
        if isinstance(x, ifcopenshell.entity_instance):
            return "context" if x.is_a("IfcGeometricRepresentationContext") else [x.is_a()] + [told(y) for y in x]
        return round(x, 6) if isinstance(x, float) else x
    return told(rep)


class QuantitiesFollowTheForm(unittest.TestCase):
    def house(self, schema="IFC4", bare=True):
        """The house as another program would leave it: without the core's quantities and IsExternal, when `bare`."""
        m = base_model(schema)
        core.ChangeSet(m).apply(HOUSE)
        for e in m.by_type("IfcProduct") if bare else ():
            for name, s in sets(e).items():
                if s.is_a("IfcElementQuantity") or name.startswith("Pset_"):
                    for r in [r for r in e.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition == s]:
                        m.remove(r)
                    el.remove_deep2(m, s)
        return m

    ASKED = (
        {"tool": "set_attributes", "items": [{"id": "S", "name": "S", "description": "Told"}]},
        {"tool": "set_properties", "ids": ["S"], "pset": "Own", "properties": {"Colour": "red"}},
        {"tool": "assign", "ids": ["S"], "material": "Brick"},
        {"tool": "set_classification", "ids": ["S"], "system": "Own", "code": "A1", "name": "Wall"},
    )

    def run_on(self, m, step):
        i = named(m, "S").GlobalId
        step = dict(step)
        if "ids" in step:
            step["ids"] = [i]
        if "items" in step:
            step["items"] = [dict(x, id=i) for x in step["items"]]
        cs = core.ChangeSet(m)
        return cs, cs.apply([step])

    def test_no_quantities_for_what_leaves_the_form(self):
        for schema in SCHEMAS:
            for step in self.ASKED:
                if not hasattr(core.ChangeSet(base_model(schema)), "op_" + step["tool"]):
                    continue
                with self.subTest(schema=schema, tool=step["tool"]):
                    m = self.house(schema)
                    before = {n: set(sets(named(m, n))) for n in "SENW"}
                    n_bounds = len(m.by_type("IfcRelSpaceBoundary"))
                    cs, _report = self.run_on(m, step)
                    after = {n: set(sets(named(m, n))) for n in "SENW"}
                    after["S"].discard("Own")
                    self.assertEqual(before, after)
                    self.assertEqual(n_bounds, len(m.by_type("IfcRelSpaceBoundary")))
                    self.assertIn(named(m, "S").id(), cs.changed)
                    last = cs.step_log[-1]
                    self.assertEqual((last["step"], last["instances"], last["changed"]), (0, 0, []))
                    self.assertFalse([n for n in cs.notes if "uantit" in n or "IsExternal" in n], cs.notes)

    def test_the_quantities_there_stay_as_they_are(self):
        for step in self.ASKED:
            with self.subTest(tool=step["tool"]):
                m = self.house(bare=False)
                qto = sets(named(m, "S"))["Qto_WallBaseQuantities"]
                height = next(q for q in qto.Quantities if q.Name == "Height")
                height.LengthValue = 9.0  # the file's own; nobody asked for another
                self.run_on(m, step)
                self.assertEqual(quantities(named(m, "S"))["Height"], 9.0)

    def test_a_new_form_is_measured(self):
        for schema in SCHEMAS:
            for first in (None, 0, 1):
                with self.subTest(schema=schema, first=first):
                    m = self.house(schema)
                    s = named(m, "S")
                    named_first = [{"tool": "set_attributes", "items": [{"id": s.GlobalId, "description": "Told"}]}]
                    higher = [{"tool": "edit_element", "id": s.GlobalId, "height": 3.0}]
                    core.ChangeSet(m).apply(higher if first is None else named_first + higher if first else higher + named_first)
                    self.assertAlmostEqual(quantities(s)["Height"], 3.0)
                    self.assertEqual(quantities(named(m, "N")), {})

    def test_what_the_change_set_makes_is_measured(self):
        m = self.house()
        cs = core.ChangeSet(m)
        cs.apply([{"tool": "create_wall", "storey": "Plan 2", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 2.5, "name": "Up"},
                  {"tool": "set_attributes", "items": [{"id": "new-1", "description": "Told"}]}])
        self.assertAlmostEqual(quantities(named(m, "Up"))["Length"], 5.0)

    def test_measured_and_then_named(self):
        """compute_quantities asks for the quantities; a name after it takes nothing of them away, and a name before it neither."""
        if importlib.util.find_spec("ifc5d") is None:
            self.skipTest("needs ifc5d")
        for order in (0, 1):
            m = self.house()
            s = named(m, "S")
            steps = [{"tool": "compute_quantities", "ids": [s.GlobalId]}, {"tool": "set_attributes", "items": [{"id": s.GlobalId, "description": "Told"}]}]
            cs = core.ChangeSet(m)
            cs.apply(steps[::-1] if order else steps)
            self.assertAlmostEqual(quantities(s)["Height"], 2.5)
            self.assertNotIn("Pset_WallCommon", sets(s))
            self.assertNotIn(s.id(), cs.reshaped())

    def test_an_overall_size_is_a_form(self):
        cs = core.ChangeSet(base_model("IFC4"))
        self.assertTrue(cs.leaves_form("set_entity_attributes", {"attributes": {"Name": "D", "Description": None}}))
        self.assertFalse(cs.leaves_form("set_entity_attributes", {"attributes": {"Name": "D", "OverallWidth": 1.0}}))
        self.assertFalse(cs.leaves_form("edit_element", {}))
        for name in cs.LEAVES_FORM:
            self.assertTrue(hasattr(cs, "op_" + name), name)

    KINDS = {"S": "Pset_WallCommon", "Floor": "Pset_SlabCommon", "Door": "Pset_DoorCommon", "Window": "Pset_WindowCommon", "Room": "Pset_SpaceCommon", "Lid": "Pset_SlabCommon", "Lean": "Pset_RoofCommon"}

    def full_house(self, schema):
        """A house with a door, a window, a slab, a room and roofs, as another program would leave it: nothing in it that the core works out, and door
        symbols and a link of a template that are not as the core would have them."""
        m = base_model(schema)
        i = lambda n: named(m, n).GlobalId  # noqa: E731
        core.ChangeSet(m).apply(HOUSE + [
            {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "Floor"},
            {"tool": "create_slab", "storey": "Plan 2", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "Lid"},
            {"tool": "create_roof", "storey": "Plan 2", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "shape": "gable", "pitch": 30, "overhang": 0.3, "thickness": 0.2, "name": "Lean"}])
        core.ChangeSet(m).apply([
            {"tool": "create_opening", "wall_id": i("S"), "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "Door"},
            {"tool": "create_opening", "wall_id": i("N"), "offset": 1, "width": 0.9, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Window"}])
        core.ChangeSet(m).apply([{"tool": "create_plan_symbols", "ids": [i("Door"), i("Window")]}])
        lid = named(m, "Lid")
        lid.PredefinedType = "ROOF"
        for r in list(m.by_type("IfcRelDefinesByProperties")):
            s = r.RelatingPropertyDefinition
            m.remove(r)
            if not m.get_total_inverses(s):
                el.remove_deep2(m, s)
        for r in list(m.by_type("IfcRelSpaceBoundary")):
            el.remove_deep2(m, r)
        for e in m.by_type("IfcDoor") + m.by_type("IfcWindow"):
            e.OverallWidth = 1.1  # the symbol is drawn for 0.9
        if schema != "IFC2X3":
            template = m.create_entity("IfcPropertySetTemplate", GlobalId=ifcopenshell.guid.new(), Name="Own", ApplicableEntity="IfcWall", HasPropertyTemplates=[
                m.create_entity("IfcSimplePropertyTemplate", GlobalId=ifcopenshell.guid.new(), Name="Colour", TemplateType="P_SINGLEVALUE", PrimaryMeasureType="IfcLabel")])
            m.create_entity("IfcRelDefinesByTemplate", GlobalId=ifcopenshell.guid.new(), RelatedPropertySets=[], RelatingTemplate=template)
        return m.to_string()

    def test_the_work_after_the_steps_writes_nothing(self):
        """One rule for all that is worked out after the steps: when no step changed a form, the file is after it, to the letter, what the steps left."""
        for schema in SCHEMAS:
            text = self.full_house(schema)
            for name, pset in self.KINDS.items():
                for tool in ("set_attributes", "set_properties", "set_properties IsExternal", "assign", "assign storey", "set_classification", "set_status", "set_reference_designation", "create_group", "set_entity_attributes"):
                    m = ifcopenshell.file.from_string(text)
                    e = named(m, name)
                    if name == "Room" and tool in ("assign", "assign storey", "set_status", "set_properties IsExternal", "set_reference_designation") or tool == "set_status" and schema == "IFC2X3":
                        continue
                    step = {"set_attributes": {"items": [{"id": e.GlobalId, "description": "Told"}]},
                            "set_properties": {"ids": [e.GlobalId], "pset": pset, "properties": {"Reference": "A1"}},
                            "set_properties IsExternal": {"ids": [e.GlobalId], "pset": pset, "properties": {"IsExternal": False}},
                            "assign": {"ids": [e.GlobalId], "material": "Brick"},
                            "assign storey": {"ids": [e.GlobalId], "storey": "Plan 2"},
                            "set_classification": {"ids": [e.GlobalId], "system": "Measured", "code": "M1", "name": "Roof"},
                            "set_status": {"ids": [e.GlobalId], "status": "EXISTING"},
                            "set_reference_designation": {"designations": [{"id": e.GlobalId, "designation": "-A1"}]},
                            "create_group": {"ids": [e.GlobalId], "name": "Together"},
                            "set_entity_attributes": {"id": e.GlobalId, "attributes": {"Description": "Told"}}}[tool]
                    with self.subTest(schema=schema, element=name, tool=tool):
                        cs = core.ChangeSet(m)
                        seen = []
                        work = cs.finish
                        cs.finish = lambda: (seen.append(m.to_string()), work(), seen.append(m.to_string()))
                        try:
                            cs.apply([dict(step, tool=tool.split()[0])])
                        except core.ModelOpsError as exc:
                            self.fail(str(exc))
                        rows = [t.split("DATA;", 1)[1].splitlines() for t in seen]
                        self.assertEqual([r for r in rows[1] if r not in rows[0]] + [r for r in rows[0] if r not in rows[1]], [])
                        self.assertEqual(cs.notes, [])
                        if "IsExternal" in tool:
                            self.assertIs(el.get_pset(named(m, name), pset, "IsExternal"), False)


class TheTypeKeepsItsForm(unittest.TestCase):
    def shared(self, schema):
        """A wall whose own representations are those of its type's maps, as ArchiCAD writes them, and another wall drawn by the maps."""
        m = base_model(schema)
        core.ChangeSet(m).apply(HOUSE[:-1])
        s = named(m, "S")
        t = ifcopenshell.api.root.create_entity(m, ifc_class="IfcWallType", name="T")
        if schema == "IFC2X3":
            t.PredefinedType = "STANDARD"
        reps = list(s.Representation.Representations)
        body = next(r for r in reps if r.RepresentationIdentifier == "Body")
        m.create_entity("IfcPresentationLayerAssignment", Name="Walls", AssignedItems=[body])
        style = m.create_entity("IfcSurfaceStyle", Name="Red", Side="BOTH", Styles=[m.create_entity("IfcSurfaceStyleShading", SurfaceColour=m.create_entity("IfcColourRgb", None, 1.0, 0.0, 0.0))])
        if schema == "IFC2X3":
            style = m.create_entity("IfcPresentationStyleAssignment", Styles=[style])
        for old in body.Items[0].StyledByItem:
            m.remove(old)
        m.create_entity("IfcStyledItem", Item=body.Items[0], Styles=[style])
        origin = lambda: m.createIfcAxis2Placement3D(m.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)  # noqa: E731
        maps = [m.createIfcRepresentationMap(origin(), r) for r in reps]
        t.RepresentationMaps = maps
        other = ifcopenshell.api.root.create_entity(m, ifc_class="IfcWall", name="Alike")
        ifcopenshell.api.geometry.edit_object_placement(m, product=other)
        for w in (s, other):
            m.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=s.OwnerHistory, RelatedObjects=[w], RelatingType=t)
        unit = m.createIfcCartesianTransformationOperator3D(None, None, m.createIfcCartesianPoint((0.0, 0.0, 0.0)), 1.0, None)
        other.Representation = m.createIfcProductDefinitionShape(None, None, [
            m.createIfcShapeRepresentation(r.ContextOfItems, r.RepresentationIdentifier, "MappedRepresentation", [m.createIfcMappedItem(k, unit)]) for r, k in zip(reps, maps)])
        return m, s, t, other

    STEPS = {
        "higher": {"tool": "edit_element", "height": 3.0},
        "thicker": {"tool": "edit_element", "thickness": 0.3},
        "moved": {"tool": "transform_elements", "dy": -0.5},
    }

    def test_the_wall_gets_its_own_and_the_type_keeps_its(self):
        for schema in SCHEMAS:
            for label, step in self.STEPS.items():
                with self.subTest(schema=schema, step=label):
                    m, s, t, other = self.shared(schema)
                    ids = [k.MappedRepresentation.id() for k in t.RepresentationMaps]
                    before = [drawn(k.MappedRepresentation) for k in t.RepresentationMaps]
                    given = dict(step, **({"ids": [s.GlobalId]} if step["tool"] == "transform_elements" else {"id": s.GlobalId}))
                    core.ChangeSet(m).apply([given])
                    self.assertEqual(ids, [k.MappedRepresentation.id() for k in t.RepresentationMaps])
                    self.assertEqual(before, [drawn(k.MappedRepresentation) for k in t.RepresentationMaps])
                    self.assertEqual([k.id() for k in t.RepresentationMaps], [r.Items[0].MappingSource.id() for r in other.Representation.Representations])
                    if label == "higher":
                        body = next(r for r in s.Representation.Representations if r.RepresentationIdentifier == "Body")
                        self.assertNotIn(body.id(), ids)
                        self.assertEqual([a.Name for a in body.LayerAssignments], ["Walls"])
                        self.assertEqual(len(body.Items[0].StyledByItem), 1)
                        shown = next(k.MappedRepresentation for k in t.RepresentationMaps if k.MappedRepresentation.RepresentationIdentifier == "Body")
                        self.assertEqual(len(shown.Items[0].StyledByItem), 1)
                        self.assertEqual([a.Name for a in shown.LayerAssignments], ["Walls"])

    def test_a_neighbour_moved_or_the_wall_gone(self):
        for schema in SCHEMAS:
            for step in ({"tool": "transform_elements", "ids": ["E"], "dx": 0.5}, {"tool": "delete_elements", "ids": ["S"], "confirm": True}):
                with self.subTest(schema=schema, tool=step["tool"]):
                    m, _s, t, _other = self.shared(schema)
                    before = [drawn(k.MappedRepresentation) for k in t.RepresentationMaps]
                    core.ChangeSet(m).apply([dict(step, ids=[named(m, n).GlobalId for n in step["ids"]])])
                    self.assertEqual(before, [drawn(k.MappedRepresentation) for k in t.RepresentationMaps])


class IsExternalFollowsThePlan(unittest.TestCase):
    house = QuantitiesFollowTheForm.house

    def told(self, *steps):
        """What the walls say of IsExternal after some steps on S, and how many times the storeys' topology was read."""
        m = self.house()
        read, real = [], core._ifc_topology
        core._ifc_topology = lambda *a, **k: read.append(1) or real(*a, **k)
        try:
            cs = core.ChangeSet(m)
            cs.apply([dict(s, id=named(m, "S").GlobalId) for s in steps])
        finally:
            core._ifc_topology = real
        said = {n: el.get_pset(named(m, n), "Pset_WallCommon", "IsExternal") for n in "SE"}
        return said, len(read), " ".join(cs.notes)

    def test_another_height_says_nothing_of_it(self):
        said, _read, notes = self.told({"tool": "edit_element", "height": 3.0})
        self.assertEqual(said, {"S": None, "E": None})
        self.assertNotIn("IsExternal", notes)

    def test_another_thickness_does_and_so_do_the_two_together(self):
        thick, high = {"tool": "edit_element", "thickness": 0.3}, {"tool": "edit_element", "height": 3.0}
        for steps in ((thick,), (thick, high), (high, thick), (dict(thick, height=3.0),)):
            with self.subTest(steps=steps):
                self.assertIs(self.told(*steps)[0]["S"], True)

    def test_a_wall_made_and_made_higher_is_told(self):
        m = self.house()
        core.ChangeSet(m).apply([{"tool": "create_wall", "storey": "Plan 1", "start": [3, 0], "end": [3, 4], "thickness": 0.1, "height": 2.5, "name": "I"}, {"tool": "edit_element", "id": "new-1", "height": 2.4}])
        self.assertIs(el.get_pset(named(m, "I"), "Pset_WallCommon", "IsExternal"), False)


if __name__ == "__main__":
    unittest.main()
