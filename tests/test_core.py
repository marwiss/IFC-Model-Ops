# SPDX-License-Identifier: AGPL-3.0-or-later
"""The core against the catalogue: the same operations, limits and value lists, and the catalogue's examples applied by the core.

The first tests need the standard library alone. Those that apply operations need IfcOpenShell and are skipped without it:

    python -I -m unittest discover -s tests
"""

import contextlib
import importlib.util
import json
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import ifc_model_ops as core  # noqa: E402

with open(os.path.join(ROOT, "model-ops.json"), encoding="utf-8") as fh:
    CATALOGUE = json.load(fh)
HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
HAS_IFC5D = importlib.util.find_spec("ifc5d") is not None
CS = core._ChangeSet
_spec = importlib.util.spec_from_file_location("check_catalogue", os.path.join(ROOT, "tools", "check_catalogue.py"))
check_catalogue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_catalogue)

# The limits the core holds with a constant of its own, by the catalogue's name.
CONSTANTS = {"max_ids": CS.MAX_IDS, "max_parents": CS.MAX_PARENTS, "max_rooms": CS.MAX_ROOMS, "max_outline": CS.MAX_OUTLINE, "max_depth": CS.MAX_DEPTH,
             "curtain_max_height": CS.MAX_DEPTH, "max_layers_thickness": CS.MAX_LAYERS_THICKNESS, "min_wall_length": CS.MIN_WALL, "wall_max_slant": CS.MAX_WALL_SLANT, "wall_max_arc_radius": CS.MAX_ARC_RADIUS, "roof_max_sides": CS.MAX_ROOF_SIDES, "slab_max_drains": CS.MAX_DRAINS, "terrain_max_heights": CS.MAX_HEIGHTS, "path_max_points": CS.MAX_PATH_POINTS,
             "max_days": CS.MAX_DAYS, "max_work_times": CS.MAX_WORK_TIMES, "max_day_periods": CS.MAX_PERIODS, "max_cost_values": CS.MAX_COST_VALUES, "max_constituents": CS.MAX_CONSTITUENTS, "max_layers": CS.MAX_LAYERS, "max_risers": CS.MAX_RISERS, "max_flights": CS.MAX_FLIGHTS, "max_spiral": CS.MAX_SPIRAL, "max_winders": CS.MAX_WINDERS, "max_faces": CS.MAX_FACES, "max_alignment_segments": CS.MAX_ALIGNMENT_SEGMENTS, "max_alignment_length": CS.MAX_ALIGNMENT_LENGTH, "min_alignment_radius": CS.MIN_ALIGNMENT_RADIUS, "max_referents": CS.MAX_REFERENTS, "max_metrics": CS.MAX_METRICS, "max_leader": CS.MAX_LEADER, "max_ramp_length": CS.MAX_RAMP_LENGTH, "max_railing_height": CS.MAX_RAILING_HEIGHT, "curtain_max_bays": CS.MAX_BAYS,
             "curtain_max_rows": CS.MAX_ROWS, "curtain_max_panels": CS.MAX_PANELS, "attribute_length": CS.IFC_TEXT,
             "template_properties": CS.MAX_TEMPLATE_PROPERTIES, "max_array": CS.MAX_ARRAY, "max_frame_parts": CS.MAX_FRAME_PARTS, "max_bars": CS.MAX_BARS,
             "max_terrain_points": CS.MAX_TERRAIN_POINTS, "max_terrain_triangles": CS.MAX_TERRAIN_TRIANGLES, "max_psets": CS.MAX_PSETS, "max_properties": CS.MAX_PROPERTIES, "max_quantities": CS.MAX_QUANTITIES,
             "max_drawing_scale": CS.MAX_DRAWING_SCALE, "max_drawing_extent": CS.MAX_DRAWING_EXTENT, "max_labels": CS.MAX_LABELS, "max_drawing_axes": CS.MAX_DRAWING_AXES, "max_revisions": CS.MAX_REVISIONS,
             "slab_max_slope": CS.MAX_SLAB_SLOPE, "grid_max_bays": CS.MAX_GRID_BAYS, "max_grid_axes": CS.MAX_GRID_AXES,
             "max_dimension_points": CS.MAX_DIMENSION_POINTS, "max_property_values": CS.MAX_PROPERTY_VALUES,
             "entity_text_length": core.ENTITY_TEXT, "max_entity_values": core.ENTITY_VALUES, "rule_instances": core.RULE_INSTANCES}
# The value lists the core keeps, by the catalogue's name.
VALUE_LISTS = {"roof_shapes": list(CS.ROOF_TYPES), "material_categories": list(CS.MATERIAL_CATEGORIES),
               "layer_roles": list(CS.LAYER_ROLES), "statuses": list(CS.STATUSES), "door_operations": list(CS.DOOR_OPERATIONS),
               "window_partitions": list(CS.WINDOW_PARTITIONS), "element_classes": list(CS.ELEMENT_CLASSES),
               "drawing_views": list(CS.DRAWING_VIEWS), "document_statuses": list(CS.DOCUMENT_STATUSES), "drawing_annotations": list(CS.SIGNS),
               "element_statuses": list(CS.ELEMENT_STATUSES), "task_types": list(CS.TASK_TYPES),
               "spatial_classes": list(CS.SPATIAL_CLASSES), "group_classes": list(CS.GROUP_CLASSES), "flow_directions": list(CS.FLOW_DIRECTIONS),
               "schedule_types": list(CS.SCHEDULE_TYPES), "calendar_types": list(CS.CALENDAR_TYPES), "sequence_types": list(CS.SEQUENCE_TYPES),
               "cost_schedule_types": list(CS.COST_SCHEDULE_TYPES), "cost_units": list(CS.COST_UNITS), "fill_flips": list(CS.FLIPS), "run_flows": list(CS.RUN_FLOWS), "fitting_kinds": list(CS.FITTING_KINDS), "bar_surfaces": [x.lower() for x in CS.BAR_SURFACES], "stringer_sides": list(CS.STRINGER_SIDES), "stringer_sides_edited": list(CS.STRINGER_SIDES) + ["none"],
               "context_types": list(CS.CONTEXT_TYPES), "target_views": list(CS.TARGET_VIEWS), **{k + "_units": list(v[2]) for k, v in CS.UNIT_KINDS.items()}}


class CatalogueTest(unittest.TestCase):
    def test_form_and_operations(self):
        self.assertEqual(core.FORM, CATALOGUE["form"])
        names = [op["name"] for op in CATALOGUE["operations"]]
        methods = sorted(m[3:] for m in dir(CS) if m.startswith("op_"))
        self.assertEqual(sorted(names), methods, "one method op_<name> per operation of the catalogue, and no other")
        created = [op["name"] for op in CATALOGUE["operations"] if op["ref"] != "none"]
        self.assertEqual(sorted(created), sorted(CS.CREATES), "the operations that give a ref")

    def test_limits(self):
        for name, value in CONSTANTS.items():
            limit = CATALOGUE["limits"][name]
            self.assertEqual(limit["value"], value, name)
            self.assertIn(limit["applies"], ("core", "both"), name + ": the core checks it, so the catalogue says so")

    def test_value_lists(self):
        for name, values in VALUE_LISTS.items():
            self.assertEqual(CATALOGUE["enums"][name]["values"], values, name)
        kinds = sorted(set(CS.TYPE_KINDS) | set(CS.ELEMENT_TYPE_KINDS) | {"door", "window", "curtain_wall"})
        self.assertEqual(sorted(CATALOGUE["enums"]["type_kinds"]["values"]), kinds, "type_kinds")

    def test_public_names(self):
        self.assertIs(core.ChangeSet, core._ChangeSet)
        self.assertIs(core.topology, core._ifc_topology)
        self.assertIs(core.DataspatiumError, core.ModelOpsError)
        self.assertFalse(hasattr(CS, "proposal"), "the change proposal is the host's")


def base_model(schema="IFC4X3_ADD2"):
    """A new model as a client makes one: metres, the Model context with Body and Axis, a site and a building, no storey."""
    import ifcopenshell.api.owner.settings as owner
    import ifcopenshell.api.project

    model = ifcopenshell.api.project.create_file(version=schema)
    if schema == "IFC2X3":  # every IfcRoot has an owner history there, which names a made-up user and application
        org = model.create_entity("IfcOrganization", Name="Example")
        user = model.create_entity("IfcPersonAndOrganization", ThePerson=model.create_entity("IfcPerson", FamilyName="Example"), TheOrganization=org)
        app = model.create_entity("IfcApplication", ApplicationDeveloper=org, Version="1", ApplicationFullName="Tests", ApplicationIdentifier="tests")
        was = owner.get_user, owner.get_application
        owner.get_user, owner.get_application = (lambda f: user), (lambda f: app)
        try:
            return _base_parts(model, schema)
        finally:
            owner.get_user, owner.get_application = was
    return _base_parts(model, schema)


def _base_parts(model, schema):
    """base_model's project, units, contexts, site and building in a new file."""
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.context
    import ifcopenshell.api.root
    import ifcopenshell.api.unit

    project = ifcopenshell.api.root.create_entity(model, ifc_class="IfcProject", name="Project")
    units = [ifcopenshell.api.unit.add_si_unit(model, unit_type=kind) for kind in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT", "PLANEANGLEUNIT")]
    ifcopenshell.api.unit.assign_unit(model, units=units)
    context = ifcopenshell.api.context.add_context(model, context_type="Model")
    ifcopenshell.api.context.add_context(model, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=context)
    ifcopenshell.api.context.add_context(model, context_type="Model", context_identifier="Axis", target_view="GRAPH_VIEW", parent=context)
    site = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSite", name="Site")
    ifcopenshell.api.aggregate.assign_object(model, products=[site], relating_object=project)
    building = ifcopenshell.api.root.create_entity(model, ifc_class="IfcBuilding", name="Building")
    ifcopenshell.api.aggregate.assign_object(model, products=[building], relating_object=site)
    return model


def examples():
    """The catalogue's examples in its order, without those a new model cannot take: the ones that name an element by a GlobalId
    or a STEP id of another model, the rooms, which need walls that close (test_spaces), and those that take a type from a library,
    which the host opens (LibraryTest). No later example names a room or a type from a library. compute_quantities' examples need
    ifc5d, which the host installs beside IfcOpenShell (test_compute_quantities); without it they are left out."""
    return [ex["operation"] for op in CATALOGUE["operations"] for ex in op["examples"] if check_catalogue.in_change_set(ex["operation"])
            and (HAS_IFC5D or ex["operation"]["tool"] != "compute_quantities")]


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class PlaceholderTest(unittest.TestCase):
    def test_facts_leave_out_the_parts_of_a_type(self):
        """An occurrence that is only a part of a type, with no shape, is not among what is built (P-2634, 1.132.0)."""
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.root
        import ifcopenshell.api.type
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model = base_model(schema)
                was = core.facts(model)
                make = lambda cls, name: ifcopenshell.api.root.create_entity(model, ifc_class=cls, name=name)  # noqa: B023, E731
                whole, inner, plate, bolt = make("IfcElementAssemblyType" if schema != "IFC2X3" else "IfcBuildingElementProxyType", "Sign"), make("IfcElementAssembly", "Head"), make("IfcPlate", "Plate"), make("IfcMember", "Bolt")
                ifcopenshell.api.aggregate.assign_object(model, products=[inner], relating_object=whole)
                ifcopenshell.api.aggregate.assign_object(model, products=[plate, bolt], relating_object=inner)
                kind = make("IfcPlateType", "P1")
                ifcopenshell.api.type.assign_type(model, related_objects=[plate], relating_type=kind)
                now = core.facts(model)
                self.assertEqual(now["elements"], was["elements"])
                self.assertFalse({"IfcPlate", "IfcMember", "IfcElementAssembly"} & set(now["counts"]))
                self.assertEqual(now["counts"]["IfcPlateType"], 1)
                loose = make("IfcPlate", "Loose")  # no shape either, but a part of nothing
                self.assertEqual([e["element"] for e in core.facts(model)["elements"] if e not in was["elements"]], ["IfcPlate Loose"])
                self.assertIsNotNone(loose)


class CoreTest(unittest.TestCase):
    def test_examples(self):
        """The catalogue's examples, one change set in its order, make a model without schema errors."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(examples())
        self.assertTrue(cs.created, "elements made")
        findings, errors = cs.findings()
        self.assertEqual(errors, 0, findings[:5])
        kinds = {o["name"]: o["ref"] for o in CATALOGUE["operations"]}
        made = [(o["tool"], check_catalogue.refs_made(o, kinds[o["tool"]])) for o in examples()]
        # a run's last two refs are the ports at its ends
        counted = [(t, "port" if t == "create_run" and i >= n - 2 else check_catalogue.MAKES.get(t, "element")) for t, n in made for i in range(n)]
        self.assertEqual(len(cs.refs), len(counted), "the refs check_catalogue counts are the ones the core gives")
        what = {"type": "IfcTypeObject", "building": "IfcBuilding", "terrain": "IfcGeographicElement", "annotation": "IfcAnnotation", "phase": "IfcTask", "element": "IfcElement",
                "site": "IfcSite", "grid": "IfcGrid", "spatial": "IfcSpatialElement", "group": "IfcGroup", "port": "IfcDistributionPort", "schedule": "IfcWorkSchedule",
                "cost_schedule": "IfcCostSchedule", "cost_item": "IfcCostItem", "calendar": "IfcWorkCalendar", "context": "IfcRepresentationContext", "alignment": "IfcAlignment",
                "structural_model": "IfcStructuralAnalysisModel", "node": "IfcStructuralPointConnection", "member": "IfcStructuralMember", "load_group": "IfcStructuralLoadGroup",
                "load": "IfcStructuralAction", "resource": "IfcConstructionResource", "objective": "IfcObjective", "classification": "IfcClassification",
                "request": "IfcActionRequest", "order": "IfcProjectOrder"}
        held = {r["ref"]: r["id"] for r in cs.created if r.get("ref")}
        # add_classification's ref for a system the model has already is that one, which was not made and so is not among the created
        held.update({ref: cs.refs[ref].id() for (t, k), ref in zip(counted, ("new-%d" % (i + 1) for i in range(len(counted)))) if k == "classification"})

        def kept(ref):  # what a later example deleted or merged away is not read again
            try:
                return model.by_id(held[ref])
            except RuntimeError:
                return None
        self.assertEqual([t for i, (t, k) in enumerate(counted) if kept("new-%d" % (i + 1)) is not None and not kept("new-%d" % (i + 1)).is_a(what[k])], [],
                         "and of the kinds it counts")
        first = model.by_type("IfcBuilding")[0]
        self.assertEqual(len(cs.storeys_of(first)), 3, "two, and create_spatial's part storey in the first")
        self.assertEqual(len(model.by_type("IfcBuildingStorey")), 7, "and copy_building's two copies of the two")

        def home(e):  # the building an element stands in, through the wholes it is a part of
            while not e.ContainedInStructure and e.Decomposes:
                e = e.Decomposes[0].RelatingObject
            return cs.building_of(cs.container(e))
        walls = [w for w in model.by_type("IfcWall") if home(w) == first]
        self.assertEqual(len([w for w in walls if w.ContainedInStructure]), 6, "the storeys' walls, three of them made in one step, and the piece of wall put in an opening")
        self.assertEqual(len([w for w in walls if cs.dormer_of(w) is not None]), 6, "and the two dormers' front and cheek walls, their parts")
        self.assertEqual(len(model.by_type("IfcWall")), 3 * 8 + 4, "the copies of all but the last four in the two copies of the building")
        named = {r for o in examples() if o["tool"] == "delete_elements" for r in o["ids"]}
        gone = [c["id"] for c in cs.created if c.get("ref") in named]
        self.assertTrue(gone, "the delete example names an element the examples made")
        self.assertFalse({e.id() for e in model.by_type("IfcProduct")} & set(gone), "the element the delete example names is gone")

    def test_spaces(self):
        """The first example of create_spaces on a storey of two rooms: the room at a point and the one by its index."""
        model = base_model()
        corners = [[0, 0], [12, 0], [12, 10], [0, 10], [0, 0]]
        ops = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        ops += [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 3} for a, b in zip(corners, corners[1:])]
        ops.append({"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 10], "thickness": 0.1, "height": 3})
        spaces = next(op for op in CATALOGUE["operations"] if op["name"] == "create_spaces")["examples"][0]["operation"]
        cs = core.ChangeSet(model)
        cs.apply(ops + [spaces])
        rooms = sorted(s.Name for s in model.by_type("IfcSpace"))
        self.assertEqual(len(rooms), 2, rooms)
        self.assertEqual(cs.findings()[1], 0)

    def test_limits_without_the_validator(self):
        """What only the validator refused before, the core refuses too, with the step and the tool."""
        wall = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}
        storey = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}
        cases = {
            "at least 0.01 m apart": [dict(wall, end=[0.005, 0])],
            "whole numbers": [{"tool": "create_storeys_and_grid", "storeys": [], "grid": {"x_spacing": 6, "x_count": 2.5, "y_spacing": 5, "y_count": 1}}],
            "nothing would move": [wall, {"tool": "transform_elements", "ids": ["new-1"], "dx": 0, "dy": 0, "dz": 0}],
            "at most 500 ids": [{"tool": "delete_elements", "ids": list(range(1, 502)), "confirm": True}],
            "more than 5 m": [{"tool": "define_type", "kind": "wall", "name": "T", "predefined_type": None,
                               "layers": [{"material": "Concrete", "thickness": 3, "category": None, "role": None},
                                          {"material": "Concrete", "thickness": 2.5, "category": None, "role": None}]}],
        }
        for words, ops in cases.items():
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(base_model()).apply([storey] + ops)
                self.assertIn(words, str(caught.exception))
                self.assertRegex(str(caught.exception), r"^step \d+ \(\w+\): ")

    def test_topology(self):
        """An open box: two walls with an open end, by GlobalId, and none it could not read."""
        model = base_model()
        corners = [[0, 0], [12, 0], [12, 8], [0, 8]]
        ops = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        ops += [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 3} for a, b in zip(corners, corners[1:])]
        cs = core.ChangeSet(model)
        cs.apply(ops)
        [storey] = core.topology(model)
        self.assertEqual(len(storey["dangling"]), 2)
        self.assertTrue(all(len(g) == 22 for g in storey["dangling"]))
        self.assertEqual(storey["unread_walls"], [])
        self.assertFalse(storey["closed"])


class _Profile:
    """A stand-in for an IFC profile entity: its class and attributes."""

    def __init__(self, cls, **attrs):
        self.cls, self.Position = cls, None
        self.__dict__.update(attrs)

    def is_a(self, name=None):
        parents = {"IfcRectangleHollowProfileDef": "IfcRectangleProfileDef", "IfcCircleHollowProfileDef": "IfcCircleProfileDef"}
        return self.cls if name is None else name in (self.cls, parents.get(self.cls))


class RoofTiersTest(unittest.TestCase):
    """create_roof's gambrel and mansard (1.18.0): two tiers of faces that together cover the roof's plan."""

    @staticmethod
    def area(corners):
        return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]))) / 2.0

    def test_cover(self):
        for shape, ridge, n in (("gambrel", None, 4), ("gambrel", "y", 4), ("mansard", None, 8), ("gable", None, 2)):
            faces = core._cs_roof_tiers(shape, 12.0, 8.0, 0.4, ridge, 1.2)
            self.assertEqual(len(faces), n, shape)
            self.assertAlmostEqual(sum(self.area(c) for _, c, _ in faces), 12.8 * 8.8, msg=(shape, ridge))
            self.assertEqual(sorted({t for _, _, t in faces}), [0] if shape == "gable" else [0, 1], shape)
        upper = [c for _, c, t in core._cs_roof_tiers("gambrel", 12.0, 8.0, 0.4, None, 1.2) if t == 1]
        self.assertEqual(sorted({round(y, 6) for c in upper for _, y in c}), [1.2, 4.0, 6.8], "the break 1.2 m in from both eaves, the ridge in the middle")
        mansard = [c for _, c, t in core._cs_roof_tiers("mansard", 12.0, 8.0, 0.4, None, 1.2) if t == 1]
        self.assertAlmostEqual(min(x for c in mansard for x, _ in c), 1.2)
        self.assertAlmostEqual(sum(self.area(c) for c in mansard), 9.6 * 5.6, msg="the upper hip roof covers the rectangle inside the break")


class RailingTest(unittest.TestCase):
    """create_element's railing along an edge (1.16.0): its run checked, and its posts and length."""

    def railing(self, **rl):
        return CS.element_railing(CS.__new__(CS), rl)

    def test_run(self):
        out = self.railing(path=[[0, 0], [4, 0], [4, 1.5]], height=None, rail=None, spacing=None, panel=0.01)
        self.assertEqual(out, {"path": [(0.0, 0.0), (4.0, 0.0), (4.0, 1.5)], "height": 1.1, "rail": 0.05, "spacing": 1.2, "panel": 0.01, "sides": None, "inset": None})
        along = self.railing(path=None, height=0.9, rail=0.04, spacing=None, panel=None, sides=None, inset=None)
        self.assertEqual((along["path"], along["sides"], along["inset"]), (None, "both", 0.05), "along a stair (catalogue 1.34.0)")
        for rl, words in ((dict(path=[[0, 0]]), "two to"), (dict(path=[[0, 0], [0, 0.001]]), "are the same"),
                          (dict(path=[[0, 0], [1, 0], [0, 0]]), "at least three corners"), (dict(path=[[0, 0], [1, 0]], height=3.5), "at most 3"),
                          (dict(path=[[0, 0], [1, 0]], height=0.1, rail=0.05), "less than half"),
                          (dict(path=[[0, 0], [1, 0]], spacing=0.01), "at least the rail"),
                          (dict(path=[[0, 0], [1, 0]], panel=0.06), "at most the rail"), (dict(path="0 0 1 0"), "two to"),
                          (dict(path=[[0, 0], [1, 0]], sides="both"), "with path null"), (dict(path=None, sides="up"), "left, right or both"),
                          (dict(path=None, inset=-0.1), "zero or more")):
            with self.assertRaises(core.DataspatiumError, msg=rl) as ctx:
                self.railing(**rl)
            self.assertIn(words, str(ctx.exception))

    def test_posts(self):
        posts, length = core._cs_railing_posts([(0, 0), (2.5, 0), (2.5, 1)], 1.2)
        self.assertAlmostEqual(length, 3.5)
        # 2.5 m in three bays and 1 m in one: posts at 0, 0.833, 1.667 and 2.5 along x, then at the end, each turned along its segment.
        self.assertEqual([(round(x, 3), round(y, 3)) for x, y, _, _ in posts], [(0, 0), (0.833, 0), (1.667, 0), (2.5, 0), (2.5, 1)])
        self.assertEqual([(dx, dy) for _, _, dx, dy in posts], [(1, 0)] * 3 + [(0, 1)] * 2)
        square = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
        posts, length = core._cs_railing_posts(square, 1.2)
        self.assertEqual((len(posts), length), (4, 4.0), "a closed path: no second post where it began")


class SectionTest(unittest.TestCase):
    """create_element's sections (1.14.0): their sizes checked, and the areas and outlines of IFC's parameterized profiles."""

    def section(self, profile, **shape):
        return CS.element_section(CS.__new__(CS), dict(shape, profile=profile), profile)

    def test_sizes(self):
        ipe = self.section("i", x=0.15, y=0.3, wall=0.0071, flange=0.0107, fillet=0.015, section=" IPE 300 ")
        self.assertEqual(ipe, {"x": 0.15, "y": 0.3, "wall": 0.0071, "flange": 0.0107, "fillet": 0.015, "section": "IPE 300"})
        self.assertEqual(self.section("circle_hollow", radius=0.05, wall=0.004)["radius"], 0.05)
        self.assertIsNone(self.section("l", x=0.1, y=0.1, wall=0.01)["flange"])
        for profile, shape, words in (("i", dict(x=0.15, y=0.3, flange=0.01), "wall is required"),
                                      ("i", dict(x=0.15, y=0.3, wall=0.007), "flange is required"),
                                      ("i", dict(x=0.15, y=0.02, wall=0.007, flange=0.01), "too thick"),
                                      ("u", dict(x=0.05, y=0.1, wall=0.06, flange=0.008), "less than the width"),
                                      ("i", dict(x=0.15, y=0.3, wall=0.007, flange=0.01, fillet=0.08), "does not fit"),
                                      ("l", dict(x=0.1, y=0.1, wall=0.01, flange=0.01), "one thickness"),
                                      ("l", dict(x=0.1, y=0.05, wall=0.05), "both legs"),
                                      ("rectangle_hollow", dict(x=0.1, y=0.1, wall=0.05), "no hollow"),
                                      ("circle_hollow", dict(radius=0.05, wall=0.05), "less than the radius"),
                                      ("circle_hollow", dict(radius=0.05, wall=0.004, fillet=0.001), "no fillet")):
            with self.assertRaises(core.DataspatiumError, msg=(profile, shape)) as ctx:
                self.section(profile, **shape)
            self.assertIn(words, str(ctx.exception))

    def test_faces(self):
        import math
        face = core._cs_param_face
        # An I shape without fillets: two flanges and the web between them; its outline 4b + 2h - 2w.
        a, p = face(_Profile("IfcIShapeProfileDef", OverallWidth=0.2, OverallDepth=0.3, WebThickness=0.01, FlangeThickness=0.02, FilletRadius=None))
        self.assertAlmostEqual(a, 2 * 0.2 * 0.02 + 0.26 * 0.01)
        self.assertAlmostEqual(p, 4 * 0.2 + 2 * 0.3 - 2 * 0.01)
        # Its four fillets add (4 - pi) r^2 and take 8r - 2 pi r off the outline.
        a2, p2 = face(_Profile("IfcIShapeProfileDef", OverallWidth=0.2, OverallDepth=0.3, WebThickness=0.01, FlangeThickness=0.02, FilletRadius=0.01))
        self.assertAlmostEqual(a2 - a, (4 - math.pi) * 1e-4)
        self.assertAlmostEqual(p - p2, (8 - 2 * math.pi) * 0.01)
        self.assertAlmostEqual(face(_Profile("IfcLShapeProfileDef", Depth=0.1, Width=0.08, Thickness=0.01, FilletRadius=None))[0], 0.01 * (0.18 - 0.01))
        self.assertAlmostEqual(face(_Profile("IfcTShapeProfileDef", Depth=0.1, FlangeWidth=0.1, WebThickness=0.01, FlangeThickness=0.01, FilletRadius=None))[1], 0.4)
        a, p = face(_Profile("IfcRectangleHollowProfileDef", XDim=0.1, YDim=0.2, WallThickness=0.005, InnerFilletRadius=None))
        self.assertAlmostEqual(a, 0.02 - 0.09 * 0.19)
        self.assertAlmostEqual(p, 0.6, msg="a tube's outside")
        a, p = face(_Profile("IfcCircleHollowProfileDef", Radius=0.05, WallThickness=0.005))
        self.assertAlmostEqual(a, math.pi * (0.0025 - 0.045 ** 2))
        self.assertIsNone(face(_Profile("IfcRectangleProfileDef", XDim=1, YDim=1)), "a solid rectangle is read as before")


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class DerivedGlobalIdTest(unittest.TestCase):
    OPS = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}] + [
        {"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 3}
        for a, b in (([0, 0], [6, 0]), ([6, 0], [6, 4]), ([6, 4], [0, 4]), ([0, 4], [0, 0]))]

    def made(self, changeset_id=None, model=None):
        model = model or base_model()
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply(self.OPS)
        return model, cs

    def test_formula(self):
        """SHA-256 of '<id>:<step>:<n>', its first 128 bits with the bits of a UUID version 8, compressed."""
        import hashlib
        import uuid
        import ifcopenshell.guid
        g = core.derived_global_id("cs-1", 2, 3)
        u = uuid.UUID(ifcopenshell.guid.expand(g))
        self.assertEqual((u.version, u.variant), (8, uuid.RFC_4122))
        digest = hashlib.sha256(b"cs-1:2:3").digest()[:16]
        self.assertEqual(u.bytes[:6] + u.bytes[7:8] + u.bytes[9:], digest[:6] + digest[7:8] + digest[9:])
        self.assertEqual((u.bytes[6] & 0x0F, u.bytes[8] & 0x3F), (digest[6] & 0x0F, digest[8] & 0x3F))
        self.assertNotEqual(g, core.derived_global_id("cs-1", 2, 4))
        self.assertNotEqual(g, core.derived_global_id("cs-2", 2, 3))

    def test_same_steps_same_global_ids(self):
        """The same steps on two bases give the same GlobalIds, all of them derived; without an id they are random."""
        a, b = self.made("cs-1")[1], self.made("cs-1")[1]
        self.assertTrue(a.global_ids())
        self.assertEqual(a.global_ids(), b.global_ids())
        self.assertEqual([x[:2] for x in a.global_ids()][:2], [[1, 1], [1, 2]], "counted from 1")
        self.assertTrue(any(x[0] == 0 for x in a.global_ids()), "the work after the steps is step 0")
        model, c = self.made(None)
        self.assertEqual(c.derived, [])
        self.assertFalse({x[3] for x in a.global_ids()} & {e.GlobalId for e in model.by_type("IfcRoot")})

    def test_refused_when_the_model_has_it(self):
        """The same change set applied again to its own result is refused at its first GlobalId, which the error names, also
        when the GlobalId is made by the work after the steps."""
        model, cs = self.made("cs-1")
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(model, changeset_id="cs-1").apply(self.OPS)
        self.assertEqual(caught.exception.global_id, next(x[3] for x in cs.global_ids() if x[0] == 2))
        self.assertRegex(str(caught.exception), r"^step 2 \(create_wall\): the GlobalId ")
        import ifcopenshell.guid
        again = core.ChangeSet(model, changeset_id="cs-1")
        again.join_walls = lambda: ifcopenshell.guid.new()  # a join made after the steps, as cs-1 made its first
        with self.assertRaises(core.ModelOpsError) as caught:
            again.apply([])
        self.assertEqual(caught.exception.global_id, next(x[3] for x in cs.global_ids() if x[0] == 0))
        self.assertEqual(again.notes, [], "refused, not noted")
        self.made("cs-2", model)

    @unittest.skipIf(sys.platform == "emscripten", "Pyodide starts no threads")
    def test_only_the_applying_thread(self):
        """Outside the steps, and in another thread during a step, ifcopenshell.guid.new gives random GlobalIds."""
        import threading
        import ifcopenshell.guid
        seen = []
        original = core._ChangeSet.op_create_wall

        def wall(cs, op):
            t = threading.Thread(target=lambda: seen.append(ifcopenshell.guid.new()))
            t.start()
            t.join()
            return original(cs, op)

        core._ChangeSet.op_create_wall = wall
        try:
            cs = self.made("cs-1")[1]
        finally:
            core._ChangeSet.op_create_wall = original
        self.assertEqual(len(seen), 4)
        self.assertFalse(set(seen) & {x[3] for x in cs.global_ids()})
        self.assertEqual(cs.global_ids(), self.made("cs-1")[1].global_ids())
        self.assertNotEqual(ifcopenshell.guid.new(), ifcopenshell.guid.new())

    def test_id_checked(self):
        for bad in ("", " ", "x" * 201, 7):
            with self.subTest(repr(bad)[:12]):
                with self.assertRaises(core.ModelOpsError):
                    core.ChangeSet(base_model(), changeset_id=bad)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class StepLogTest(unittest.TestCase):
    OPS = DerivedGlobalIdTest.OPS + [
        {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}},
        {"tool": "delete_elements", "ids": ["new-4"], "confirm": True}]

    def test_what_each_step_did(self):
        """One record per step and one for the work after the steps (step 0): the rooted classes and the resources it made, and
        the elements it created, changed and deleted by STEP id."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.OPS[:-1])
        wall_4 = cs.refs["new-4"].id()
        cs.apply(self.OPS[-1:])
        log = cs.step_log
        self.assertEqual([(r["step"], r["tool"]) for r in log],
                         [(1, "create_storeys_and_grid"), (2, "create_wall"), (3, "create_wall"), (4, "create_wall"), (5, "create_wall"),
                          (6, "set_properties"), (0, None), (7, "delete_elements"), (0, None)])
        wall = log[1]
        made = dict(wall["made"])
        self.assertEqual(made.get("IfcWall"), 1)
        self.assertIn("IfcRelContainedInSpatialStructure", made, "the storey's first element")
        self.assertIn("IfcExtrudedAreaSolid", dict(wall["resources"]))
        self.assertNotIn("IfcCartesianPoint", made, "resources apart from the rooted")
        self.assertEqual(wall["instances"], sum(made.values()) + sum(n for _, n in wall["resources"]))
        self.assertEqual(wall["created"], [cs.refs["new-1"].id()])
        self.assertEqual(wall["resources"], sorted(wall["resources"], key=lambda x: (-x[1], x[0])), "the most made first")
        self.assertNotIn("IfcRelContainedInSpatialStructure", dict(log[2]["made"]), "the second wall goes into the same one")
        props = log[5]
        self.assertEqual(props["created"], [])
        self.assertEqual(props["changed"], [cs.refs["new-1"].id()], "a wall the change set created, changed by a later step")
        self.assertIn("IfcPropertySet", dict(props["made"]))
        self.assertIn("IfcPropertySingleValue", dict(props["resources"]))
        self.assertIn("IfcRelConnectsPathElements", dict(log[6]["made"]), "the joins are made after the steps")
        gone = log[7]
        self.assertEqual(gone["deleted"], [wall_4])
        self.assertEqual(gone["made"], [])
        self.assertFalse(any(_is_guard(e) for e in model), "no guard in a model that was not held")

    def test_guard_not_counted(self):
        """A guard made while the steps run is not among what a step made."""
        model = base_model()
        core._ifc_hold_ids(model, known=int(model.get_max_id()) + 50)
        cs = core.ChangeSet(model)
        cs.apply(self.OPS[:2])
        self.assertTrue(all(c != "IfcDocumentReference" for r in cs.step_log for c, _ in r["made"]))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class HistoryTest(unittest.TestCase):
    APP = {"identifier": "Prov", "name": "Provprogrammet", "version": "1.0", "developer": "Provbolaget"}

    def test_owner_history_per_change_set(self):
        """What a change set made shares one history ADDED, a changed element gets a MODIFIED copy of the one it had with its
        creation date kept, the owner names no person, and the application and the user are made once."""
        model = base_model()
        cs = core.ChangeSet(model, history={"application": self.APP, "time": 1000})
        cs.apply(DerivedGlobalIdTest.OPS)
        walls = model.by_type("IfcWall")
        added = {w.OwnerHistory for w in walls}
        self.assertEqual(len(added), 1)
        h = added.pop()
        self.assertEqual((h.ChangeAction, h.CreationDate, h.LastModifiedDate, h.State), ("ADDED", 1000, 1000, "READWRITE"))
        self.assertEqual((h.OwningApplication.ApplicationIdentifier, h.OwningApplication.Version), ("Prov", "1.0"))
        person = h.OwningUser.ThePerson
        self.assertEqual((person[0], person.FamilyName, person.GivenName), ("user", "User", None), "a neutral user, no person's name")
        self.assertEqual(h.OwningUser.TheOrganization.Name, "Provbolaget")
        rels = [r for r in model.by_type("IfcRelContainedInSpatialStructure") if r.id() > 0]
        self.assertTrue(all(r.OwnerHistory == h for r in rels), "the relationships it made too")
        self.assertIsNone(model.by_type("IfcProject")[0].OwnerHistory, "what was there before is not touched")
        wall = walls[0]
        cs2 = core.ChangeSet(model, history={"application": self.APP, "time": 2000})
        cs2.apply([{"tool": "set_properties", "ids": [wall.GlobalId], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}}])
        m = wall.OwnerHistory
        self.assertEqual((m.ChangeAction, m.CreationDate, m.LastModifiedDate), ("MODIFIED", 1000, 2000), "the creation date kept")
        self.assertEqual(m.OwningUser, h.OwningUser)
        self.assertEqual(sum(1 for w in walls if w.OwnerHistory == h), len(walls) - 1, "the other walls as they were")
        self.assertEqual(len(model.by_type("IfcApplication")), 1)
        self.assertEqual(len(model.by_type("IfcPerson")), 1)
        pset = [r.RelatingPropertyDefinition for r in wall.IsDefinedBy if r.RelatingPropertyDefinition.Name == "Pset_WallCommon"][0]
        self.assertEqual(pset.OwnerHistory, h, "the common set the first change set made keeps its history; the element tells the change")
        self.assertTrue(all(model.get_total_inverses(x) for x in model.by_type("IfcOwnerHistory")), "no history left unused")
        for x in model.by_type("IfcOwnerHistory"):
            self.assertTrue(x.LastModifiedDate is not None or x.ChangeAction in (None, "NOTDEFINED", "NOCHANGE"), "IFC4's CorrectChangeAction")
        import ifcopenshell.validate
        logger = ifcopenshell.validate.json_logger()
        # IfcOpenShell runs the schema's EXPRESS rules with pytest's assertion rewriting; without pytest the schema is checked.
        ifcopenshell.validate.validate(model, logger, express_rules=importlib.util.find_spec("_pytest") is not None)
        about = [x for x in logger.statements if isinstance(x, dict) and x.get("instance") is not None and x["instance"].is_a() in ("IfcOwnerHistory", "IfcPerson", "IfcApplication")]
        self.assertEqual(about, [], "the histories hold IFC's rules")

    def test_application_of_another_version(self):
        """A file with the application in another version keeps both: the new one is identified with its version too, since IFC
        makes the identifier unique (UR1) and the full name with the version (UR2); the same version again reuses it."""
        model = base_model()
        old = model.create_entity("IfcApplication", model.create_entity("IfcOrganization", "Provbolaget", "Provbolaget"), "0.9", "Provprogrammet", "Prov")
        model.create_entity("IfcOwnerHistory", model.create_entity("IfcPersonAndOrganization", model.create_entity("IfcPerson", "user", "User"), old.ApplicationDeveloper),
                            old, ChangeAction="NOCHANGE", CreationDate=1)
        for when in (1000, 2000):
            core.ChangeSet(model, history={"application": self.APP, "time": when}).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan %d" % when, "elevation": when / 1000.0}]}])
        apps = sorted((x.ApplicationIdentifier, x.Version) for x in model.by_type("IfcApplication"))
        self.assertEqual(apps, [("Prov", "0.9"), ("Prov 1.0", "1.0")])
        import ifcopenshell.validate
        logger = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, logger)
        self.assertEqual([x for x in logger.statements if "IfcApplication" in str(x.get("message", "")) or (x.get("instance") is not None and x["instance"].is_a("IfcApplication"))], [])

    def test_without_history_as_before(self):
        model = base_model()
        core.ChangeSet(model).apply(DerivedGlobalIdTest.OPS)
        self.assertEqual(len(model.by_type("IfcOwnerHistory")), 0)

    def test_history_checked(self):
        for bad in ({"application": {}}, {"application": dict(self.APP, version="")}, {"application": self.APP, "time": -1},
                    {"application": self.APP, "time": 1.5}, "x"):
            with self.subTest(bad=bad):
                with self.assertRaises(core.ModelOpsError):
                    core.ChangeSet(base_model(), history=bad)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class OwnerCopyTest(unittest.TestCase):
    """Copies in a model with owner histories, as a client's new building model has them (new_model and a change set with its
    history): copy_class and copy_deep copy an element's quantity sets with their owner history, its user and its application, and
    owner_copies gives what they own the change set's history and removes them, so the file keeps one IfcApplication (UR1, UR2)."""
    BUILD = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
             {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [8, 0], "thickness": 0.2, "height": 3},
             {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "thickness": 0.25},
             {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "name": "C1", "at": [4, 3],
              "z": 0, "rotation": 0, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}},
             {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "name": "C2", "at": [6, 3],
              "z": 0, "rotation": 0, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}]

    def steps(self, model):
        wall, slab = model.by_type("IfcWall")[0].GlobalId, model.by_type("IfcSlab")[0].GlobalId
        c1, c2 = sorted((c for c in model.by_type("IfcColumn")), key=lambda c: c.Name)
        return {"copy": [{"tool": "copy_elements", "ids": [wall, slab, c1.GlobalId], "dx": 0, "dy": 10, "dz": 0}],
                "copy turned": [{"tool": "copy_elements", "ids": [wall], "dx": 0, "dy": 0, "dz": 0, "angle": 90, "about": [0, 0]}],
                "array": [{"tool": "array_elements", "ids": [c1.GlobalId, slab], "count": 3, "dx": 0, "dy": 7, "dz": 0, "assembly": None}],
                "type": [{"tool": "define_type_from_element", "id": c1.GlobalId, "name": "C 300x300"}],
                "assembly": [{"tool": "create_assembly", "ids": [c1.GlobalId, c2.GlobalId], "name": "Frame", "predefined_type": "BRACED_FRAME",
                              "object_type": None, "type_name": "Frame type"}],
                "split": [{"tool": "split_wall", "id": wall, "at": 3}]}

    def test_one_application(self):
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for stamped in (True, False):
                for name in ("copy", "copy turned", "array", "type", "assembly", "split"):
                    with self.subTest(schema=schema, name=name, history=stamped):
                        model = core.new_model(schema)
                        core.ChangeSet(model, history={"application": HistoryTest.APP, "time": 1000}).apply(self.BUILD)
                        self.assertTrue(model.by_type("IfcElementQuantity"), "the elements have quantity sets to copy")
                        top = int(model.get_max_id())
                        cs = core.ChangeSet(model, history={"application": HistoryTest.APP, "time": 2000} if stamped else None)
                        cs.apply(self.steps(model)[name])
                        self.assertEqual(len(model.by_type("IfcApplication")), 1)
                        self.assertEqual(len(model.by_type("IfcPerson")), 1)
                        for cls in core._ChangeSet.OWNER_CLASSES:
                            self.assertEqual([x.id() for x in model.by_type(cls) if not model.get_total_inverses(x)], [], cls + " left unused")
                        made = [e for e in model.by_type("IfcRoot") if e.id() > top]
                        self.assertTrue(made)
                        self.assertEqual([e.id() for e in made if e.OwnerHistory is None], [], "what the copies made has a history")
                        self.assertEqual({e.OwnerHistory.OwningApplication.id() for e in made}, {model.by_type("IfcApplication")[0].id()})
                        findings, errors = cs.findings()
                        self.assertEqual(errors, 0, findings[:5])
                        self.assertEqual(rule_errors(model), [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class MaterialTest(unittest.TestCase):
    """set_material (1.5.0): a material's category, density and library resource on IFC's own places."""
    TYPE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
            {"tool": "define_type", "kind": "slab", "name": "BJ1", "predefined_type": "FLOOR",
             "layers": [{"material": "Concrete", "thickness": 0.25, "category": None, "role": "load_bearing"}]}]
    DB = {"library": "Example climate database", "version": "2.0", "date": "2026-01-15", "library_uri": "https://example.org/climate/2.0",
          "code": "R-042", "name": "Concrete, building", "uri": None}

    def step(self, **kw):
        return dict({"tool": "set_material", "material": "Concrete", "category": None, "density": None, "resource": None}, **kw)

    def applied(self, steps, schema="IFC4X3_ADD2"):
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply(self.TYPE + steps)
        return model, cs

    def test_category_density_and_resource(self):
        """IFC 4.3: the category, MassDensity in the material's Pset_MaterialCommon, and the resource as an IfcLibraryReference whose
        address names the version, so without an IfcLibraryInformation, related to the material by an IfcExternalReferenceRelationship."""
        model, cs = self.applied([self.step(category="concrete", density=2400, resource=self.DB)])
        mat = next(m for m in model.by_type("IfcMaterial") if m.Name == "Concrete")
        self.assertEqual(mat.Category, "concrete")
        ref = model.by_type("IfcLibraryReference")
        self.assertEqual([(r.Identification, r.Name, r.Location, r.Description, r.ReferencedLibrary) for r in ref],
                         [("R-042", "Concrete, building", "https://example.org/climate/2.0", "Example climate database", None)])
        self.assertEqual(list(model.by_type("IfcLibraryInformation")), [], "IFC 4.3 discourages it, and the address names the version")
        rel = model.by_type("IfcExternalReferenceRelationship")
        self.assertEqual([(r.RelatingReference, list(r.RelatedResourceObjects)) for r in rel], [(ref[0], [mat])])
        facts = core.facts(model)
        concrete = next(m for m in facts["materials"] if m["material"] == "Concrete")
        self.assertEqual(concrete, {"material": "Concrete", "category": "concrete", "properties": {"Pset_MaterialCommon.MassDensity": 2400.0},
                                    "references": [{"library": "Example climate database", "version": None, "code": "R-042",
                                                    "name": "Concrete, building", "uri": "https://example.org/climate/2.0"}]})
        self.assertEqual(cs.step_log[2]["changed"], [mat.id()], "the material is what the step changed")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_resource_replaced_within_its_library(self):
        """Another resource of the same library replaces the first, which goes when nothing else uses it; one of another library
        is kept beside it; the same resource twice is one reference."""
        other = dict(self.DB, library="Another database", code="X-1", library_uri="https://example.org/other/7", version="7")
        model, _ = self.applied([self.step(resource=self.DB), self.step(resource=dict(self.DB, code="R-043", name="Concrete, low carbon")),
                                 self.step(resource=other), self.step(resource=other)])
        refs = sorted((r.Description, r.Identification) for r in model.by_type("IfcLibraryReference"))
        self.assertEqual(refs, [("Another database", "X-1"), ("Example climate database", "R-043")])
        self.assertEqual(len(model.by_type("IfcExternalReferenceRelationship")), 2)

    def test_library_information_where_needed(self):
        """IFC 4.3 writes the IfcLibraryInformation when the address does not name the version; IFC4 always does, with the date."""
        bare = dict(self.DB, library_uri="https://example.org/climate")
        model, _ = self.applied([self.step(resource=bare)])
        info = model.by_type("IfcLibraryInformation")
        self.assertEqual([(i.Name, i.Version, i.VersionDate, i.Location) for i in info],
                         [("Example climate database", "2.0", "2026-01-15T00:00:00", "https://example.org/climate")])
        self.assertEqual(model.by_type("IfcLibraryReference")[0].Description, None, "the library names itself")
        model, cs = self.applied([self.step(density=2400, resource=self.DB)], schema="IFC4")
        info = model.by_type("IfcLibraryInformation")
        self.assertEqual([(i.Name, i.Version, i.VersionDate) for i in info], [("Example climate database", "2.0", "2026-01-15T00:00:00")])
        concrete = next(m for m in core.facts(model)["materials"] if m["material"] == "Concrete")
        self.assertEqual([(r["library"], r["version"], r["code"]) for r in concrete["references"]], [("Example climate database", "2.0", "R-042")])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_density_in_the_file_unit(self):
        """A project whose unit of mass density is g/cm³ takes 2400 kg/m³ as 2.4."""
        import ifcopenshell.api.unit
        model = base_model()
        gram = model.create_entity("IfcSIUnit", UnitType="MASSUNIT", Name="GRAM")
        cm = model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="CENTI", Name="METRE")
        unit = model.create_entity("IfcDerivedUnit", UnitType="MASSDENSITYUNIT", Elements=[
            model.create_entity("IfcDerivedUnitElement", Unit=gram, Exponent=1), model.create_entity("IfcDerivedUnitElement", Unit=cm, Exponent=-3)])
        ifcopenshell.api.unit.assign_unit(model, units=[unit])
        core.ChangeSet(model).apply(self.TYPE + [self.step(density=2400)])
        concrete = next(m for m in core.facts(model)["materials"] if m["material"] == "Concrete")
        self.assertEqual(concrete["properties"], {"Pset_MaterialCommon.MassDensity": 2.4})

    def test_ifc2x3(self):
        """IFC2X3 takes the density in IfcExtendedMaterialProperties and has no place for the category or the resource: a note."""
        import ifcopenshell
        import ifcopenshell.api.material
        import ifcopenshell.guid
        model = ifcopenshell.file(schema="IFC2X3")
        units = model.create_entity("IfcUnitAssignment", Units=[model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
        history = model.create_entity("IfcOwnerHistory", ChangeAction="ADDED", CreationDate=0)
        model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="P", UnitsInContext=units)
        ifcopenshell.api.material.add_material(model, name="Concrete")
        cs = core.ChangeSet(model)
        cs.apply([self.step(category="concrete", density=2400, resource=self.DB)])
        self.assertEqual(core.facts(model)["materials"], [{"material": "Concrete", "category": None,
                                                           "properties": {"Pset_MaterialCommon.MassDensity": 2400.0}, "references": []}])
        self.assertTrue(any("the category and the resource of Concrete were left out" in n for n in cs.notes), cs.notes)

    def test_refused(self):
        for bad, words in ((self.step(material="Clay", density=1800), "no material named 'Clay'"),
                           (self.step(), "give a category, a density, a resource"),
                           (self.step(category="mud"), "category must be"),
                           (self.step(density=0), "above 0"),
                           (self.step(density=40000), "at most"),
                           (self.step(resource=dict(self.DB, name=" ")), "its own name"),
                           (self.step(resource=dict(self.DB, date="15/1/2026")), "YYYY-MM-DD"),
                           (self.step(resource=dict(self.DB, publisher="X")), "no field publisher")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    self.applied([bad])
                self.assertIn(words, str(caught.exception))
                self.assertIn("(set_material)", str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class RemoveClassificationTest(unittest.TestCase):
    """remove_classification (1.6.0): a class off elements or types, by code, by name or every class of a system."""
    BASE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
            {"tool": "define_type", "kind": "wall", "name": "YV1", "layers": [{"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]},
            {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": None, "height": 3, "type": "new-1"},
            {"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 4], "thickness": 0.2, "height": 3}]

    @staticmethod
    def cls(ids, system, code, name):
        return {"tool": "set_classification", "ids": ids, "system": system, "code": code, "name": name, "uri": None}

    @staticmethod
    def rm(ids, system, code=None, name=None):
        return {"tool": "remove_classification", "ids": ids, "system": system, "code": code, "name": name}

    def classes(self, model, cs, ref):
        e = cs.refs[ref]
        out = []
        for rel in getattr(e, "HasAssociations", None) or ():
            if rel.is_a("IfcRelAssociatesClassification"):
                r = rel.RelatingClassification
                out.append((r.ReferencedSource.Name, r.Identification, r.Name))
        return sorted(out, key=lambda c: tuple(x or "" for x in c))

    def test_by_code_name_and_system(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.cls(["new-2", "new-3"], "System A", "21", "Outer walls"), self.cls(["new-2"], "System B", "31", "Walls"),
                              self.cls(["new-2"], "System B", None, "Bearing")])
        cs.apply([self.rm(["new-2"], "System A", code="21")])
        self.assertEqual(self.classes(model, cs, "new-2"), [("System B", None, "Bearing"), ("System B", "31", "Walls")])
        self.assertEqual(self.classes(model, cs, "new-3"), [("System A", "21", "Outer walls")], "the other wall keeps it")
        cs.apply([self.rm(["new-3"], "System A", code="21")])
        self.assertEqual([r.Identification for r in model.by_type("IfcClassificationReference") if r.ReferencedSource.Name == "System A"], [],
                         "a class nothing has any more goes")
        self.assertIn("System A", [c.Name for c in model.by_type("IfcClassification")], "the system stays")
        cs.apply([self.rm(["new-2"], "System B", name="Bearing")])
        self.assertEqual(self.classes(model, cs, "new-2"), [("System B", "31", "Walls")])
        cs.apply([self.rm(["new-2"], "System B")])
        self.assertEqual(self.classes(model, cs, "new-2"), [], "every class of the system")
        self.assertEqual([r for r in cs.step_log if r["tool"]][-1]["changed"], [cs.refs["new-2"].id()])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_type_keeps_its_class(self):
        """A class the type gives is the type's: taking it off the occurrence names the type in a note, and off the type it goes."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.cls(["new-1"], "System A", "21", "Outer walls")])
        cs.apply([self.rm(["new-2"], "System A", code="21")])
        self.assertTrue(any("through its type 'YV1'" in n for n in cs.notes), cs.notes)
        self.assertEqual(self.classes(model, cs, "new-1"), [("System A", "21", "Outer walls")])
        cs.apply([self.rm(["new-1"], "System A", code="21")])
        self.assertEqual(self.classes(model, cs, "new-1"), [])

    def test_hierarchy(self):
        """parents (1.7.0) hang a class in its system's hierarchy, a parent found by its code or made, and one found under the
        system is hung where the call says; taking the class off takes the classes above it that nothing else uses."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.cls(["new-3"], "System A", "21", "Walls")])
        top, walls = {"code": "2", "name": "Building elements", "uri": None}, {"code": "21", "name": "Walls", "uri": None}
        step = dict(self.cls(["new-2"], "System A", "21.11", "Bearing outer walls"), parents=[top, walls])
        cs.apply([step, dict(self.cls(["new-3"], "System A", "21.12", "Other outer walls"), parents=[top, walls])])
        refs = {r.Identification: r for r in model.by_type("IfcClassificationReference")}
        self.assertEqual(sorted(refs), ["2", "21", "21.11", "21.12"], "the class 21 found, not made again")
        self.assertEqual(refs["21.11"].ReferencedSource, refs["21"])
        self.assertEqual(refs["21.12"].ReferencedSource, refs["21"])
        self.assertEqual(refs["21"].ReferencedSource, refs["2"], "the class found under the system is hung under its parent")
        self.assertTrue(refs["2"].ReferencedSource.is_a("IfcClassification"))
        self.assertEqual(refs["2"].Name, "Building elements")
        self.assertEqual(core.facts(model)["class_parents"],
                         {"System A 21": "2", "System A 21.11": "21", "System A 21.12": "21"})
        cs.apply([self.rm(["new-2"], "System A", code="21.11")])
        self.assertEqual(sorted(r.Identification for r in model.by_type("IfcClassificationReference")), ["2", "21", "21.12"], "21 still holds 21.12")
        cs.apply([self.rm(["new-3"], "System A", code="21.12"), self.rm(["new-3"], "System A", code="21")])
        self.assertEqual([r.Identification for r in model.by_type("IfcClassificationReference")], [], "the classes above went with the last")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        for bad, words in ((dict(step, parents=[top, top]), "none may repeat"), (dict(step, parents=[{"code": "21.11", "name": None, "uri": None}]), "none may repeat"),
                           (dict(step, parents=[{"code": None, "name": None, "uri": None}]), "parent 1 needs a code or a name"),
                           (dict(step, parents="2"), "parents is a list"), (dict(step, parents=[top] * 17), "at most 16 parents"),
                           (dict(step, parents=[{"code": "2", "label": "x"}]), "parents[0] takes no field label; its fields are code, name, uri")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))

    def test_spatial_structure(self):
        """The site, the building and a storey take classes, as Praxi wants; a material does not, and neither does assign put the
        spatial structure in a storey or give it a material (1.6.1)."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE)
        site, building = model.by_type("IfcSite")[0], model.by_type("IfcBuilding")[0]
        storey = model.by_type("IfcBuildingStorey")[0]
        cs.apply([self.cls([site.id(), building.id(), storey.id()], "System C", "B1", "Residential building")])
        cs.refs["site"], cs.refs["storey"] = site, storey
        for ref in ("site", "storey"):
            self.assertEqual(self.classes(model, cs, ref), [("System C", "B1", "Residential building")])
        cs.apply([self.rm([storey.id()], "System C", code="B1")])
        self.assertEqual(self.classes(model, cs, "storey"), [])
        concrete = next(m for m in model.by_type("IfcMaterial") if m.Name == "Concrete")
        for bad, words in ((self.cls([concrete.id()], "System C", "M1", "Concrete"), "is an IfcMaterial: a class goes on elements, types and the spatial structure"),
                           ({"tool": "assign", "ids": [storey.id()], "storey": "Plan 1", "material": None}, "is part of the spatial structure"),
                           ({"tool": "assign", "ids": [site.id()], "storey": None, "material": "Gravel"}, "is part of the spatial structure"),
                           ({"tool": "assign", "ids": ["new-1"], "storey": "Plan 1", "material": None}, "only an occurrence is contained in a storey")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))
        cs.apply([{"tool": "assign", "ids": ["new-1"], "storey": None, "material": "Concrete"}])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.cls(["new-2"], "System A", "21", "Outer walls")])
        for bad, words in ((self.rm(["new-2"], "System B"), "none of the elements has a class of System B"),
                           (self.rm(["new-2"], "System A", code="22"), "none of the elements has the class 22 of System A"),
                           (self.rm(["new-2"], " "), "system is required")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class MaterialClassificationTest(unittest.TestCase):
    """materials (1.8.0) in set_classification and remove_classification: a class on the model's materials by name, written as an
    IfcExternalReferenceRelationship from the IfcClassificationReference, as IfcRelAssociatesClassification relates no resource."""
    BASE = RemoveClassificationTest.BASE

    @staticmethod
    def cls(system, code, name, materials, ids=None):
        return {"tool": "set_classification", "ids": ids, "materials": materials, "system": system, "code": code, "name": name, "uri": None}

    @staticmethod
    def rm(system, materials, code=None, ids=None):
        return {"tool": "remove_classification", "ids": ids, "materials": materials, "system": system, "code": code, "name": None}

    @staticmethod
    def material_classes(model, name):
        out = []
        for m in model.by_type("IfcMaterial"):
            if m.Name != name:
                continue
            for rel in m.HasExternalReferences or ():
                r = rel.RelatingReference
                if r.is_a("IfcClassificationReference"):
                    out.append((r.ReferencedSource.Name, r.Identification, r.Name))
        return sorted(out)

    def test_set_and_remove(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [{"tool": "assign", "ids": ["new-3"], "storey": None, "material": "Gravel"}])
        cs.apply([self.cls("System M", "M.21", "Concrete", ["Concrete"]), self.cls("System M", "M.21", "Concrete", ["Gravel"], ids=["new-2"])])
        self.assertEqual(self.material_classes(model, "Concrete"), [("System M", "M.21", "Concrete")])
        self.assertEqual(self.material_classes(model, "Gravel"), [("System M", "M.21", "Concrete")])
        refs = [r for r in model.by_type("IfcClassificationReference") if r.Identification == "M.21"]
        self.assertEqual(len(refs), 1, "one class for both materials and the wall")
        rels = model.by_type("IfcExternalReferenceRelationship")
        self.assertEqual(len(rels), 1, "the second material joins the class's relationship")
        self.assertEqual(sorted(m.Name for m in rels[0].RelatedResourceObjects), ["Concrete", "Gravel"])
        self.assertEqual([o.id() for r in model.by_type("IfcRelAssociatesClassification") if r.RelatingClassification == refs[0] for o in r.RelatedObjects], [cs.refs["new-2"].id()],
                         "the wall by its id, the materials not through IfcRelAssociatesClassification")
        wall = cs.refs["new-2"]
        self.assertEqual(core.facts(model)["classification"]["System M M.21"], sorted(["IfcMaterial Concrete", "IfcMaterial Gravel", "%s %s" % (wall.is_a(), wall.Name)]))
        changed = [r for r in cs.step_log if r["tool"]][-2]["changed"]
        self.assertEqual(changed, [m.id() for m in model.by_type("IfcMaterial") if m.Name == "Concrete"], "the step changed the material")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([self.rm("System M", ["Concrete"], code="M.21")])
        self.assertEqual(self.material_classes(model, "Concrete"), [])
        self.assertEqual(self.material_classes(model, "Gravel"), [("System M", "M.21", "Concrete")], "the other material keeps it")
        cs.apply([self.rm("System M", ["Gravel"], ids=["new-2"])])
        self.assertEqual(list(model.by_type("IfcExternalReferenceRelationship")), [], "a relationship without materials goes")
        self.assertEqual(list(model.by_type("IfcClassificationReference")), [], "a class nothing has any more goes")
        self.assertIn("System M", [c.Name for c in model.by_type("IfcClassification")], "the system stays")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_ifc2x3(self):
        """IFC2X3 has no place for a material's class: a note, and the elements of the step still get theirs."""
        import ifcopenshell
        import ifcopenshell.api.material
        import ifcopenshell.guid
        model = ifcopenshell.file(schema="IFC2X3")
        units = model.create_entity("IfcUnitAssignment", Units=[model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
        history = model.create_entity("IfcOwnerHistory", ChangeAction="ADDED", CreationDate=0)
        model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="P", UnitsInContext=units)
        ifcopenshell.api.material.add_material(model, name="Concrete")
        cs = core.ChangeSet(model)
        cs.apply([self.cls("System M", "M.21", "Concrete", ["Concrete"])])
        self.assertTrue(any("IFC2X3 has no place for a material's class" in n for n in cs.notes), cs.notes)
        self.assertEqual(list(model.by_type("IfcClassificationReference")), [])

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE)
        for bad, words in ((self.cls("System M", "M.21", "Concrete", None), "give ids (elements, types or the spatial structure), materials"),
                           (self.cls("System M", "M.21", "Clay", ["Clay"]), "the model has no material named 'Clay'; its materials are Concrete"),
                           (self.cls("System M", "M.21", "Concrete", []), "materials must be a list"),
                           (self.cls("System M", "M.21", "Concrete", "Concrete"), "materials must be a list"),
                           (self.rm("System M", ["Concrete"]), "none of the elements or materials has a class of System M"),
                           (self.rm("System M", None), "give ids (elements, types or the spatial structure), materials")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))

@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ProfileClassificationTest(unittest.TestCase):
    """profiles (1.22.0) in set_classification and remove_classification: a class on the model's profiles by ProfileName, through
    the same IfcExternalReferenceRelationship as a material's, read back by the profile's HasExternalReference."""
    BASE = RemoveClassificationTest.BASE

    @staticmethod
    def cls(system, code, name, profiles, materials=None, ids=None):
        return {"tool": "set_classification", "ids": ids, "materials": materials, "profiles": profiles, "system": system, "code": code, "name": name, "uri": None}

    @staticmethod
    def rm(system, profiles, code=None, ids=None, materials=None):
        return {"tool": "remove_classification", "ids": ids, "materials": materials, "profiles": profiles, "system": system, "code": code, "name": None}

    @staticmethod
    def profile_classes(model, name):
        out = []
        for p in model.by_type("IfcProfileDef"):
            if p.ProfileName != name:
                continue
            for rel in p.HasExternalReference or ():
                r = rel.RelatingReference
                if r.is_a("IfcClassificationReference"):
                    out.append((r.ReferencedSource.Name, r.Identification, r.Name))
        return sorted(out)

    def model(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE)
        for name, x, y in (("L40 90x225", 0.09, 0.225), ("C24 45x95", 0.045, 0.095)):
            model.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName=name, XDim=x, YDim=y)
        return model, core.ChangeSet(model)

    def test_set_and_remove(self):
        model, cs = self.model()
        cs.apply([self.cls("System P", "P.1", "Glulam beam", ["L40 90x225"], materials=["Concrete"]), self.cls("System P", "P.1", "Glulam beam", ["C24 45x95"])])
        self.assertEqual(self.profile_classes(model, "L40 90x225"), [("System P", "P.1", "Glulam beam")])
        self.assertEqual(self.profile_classes(model, "C24 45x95"), [("System P", "P.1", "Glulam beam")])
        rels = model.by_type("IfcExternalReferenceRelationship")
        self.assertEqual(len(rels), 1, "the material and both profiles share the class's relationship")
        self.assertEqual(sorted(x.is_a() for x in rels[0].RelatedResourceObjects), ["IfcMaterial", "IfcRectangleProfileDef", "IfcRectangleProfileDef"])
        self.assertEqual(core.facts(model)["classification"]["System P P.1"], ["IfcMaterial Concrete", "IfcRectangleProfileDef C24 45x95", "IfcRectangleProfileDef L40 90x225"])
        changed = [r for r in cs.step_log if r["tool"]][-1]["changed"]
        self.assertEqual(changed, [p.id() for p in model.by_type("IfcProfileDef") if p.ProfileName == "C24 45x95"], "the step changed the profile")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([self.rm("System P", ["L40 90x225"], code="P.1")])
        self.assertEqual(self.profile_classes(model, "L40 90x225"), [])
        self.assertEqual(self.profile_classes(model, "C24 45x95"), [("System P", "P.1", "Glulam beam")], "the other profile keeps it")
        cs.apply([self.rm("System P", ["C24 45x95"], materials=["Concrete"])])
        self.assertEqual(list(model.by_type("IfcExternalReferenceRelationship")), [], "a relationship without resources goes")
        self.assertEqual(list(model.by_type("IfcClassificationReference")), [], "a class nothing has any more goes")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_ifc2x3(self):
        """IFC2X3 has no place for a profile's class: a note, and nothing is written."""
        import ifcopenshell
        import ifcopenshell.guid
        model = ifcopenshell.file(schema="IFC2X3")
        units = model.create_entity("IfcUnitAssignment", Units=[model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
        history = model.create_entity("IfcOwnerHistory", ChangeAction="ADDED", CreationDate=0)
        model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="P", UnitsInContext=units)
        model.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName="R1", XDim=0.1, YDim=0.2)
        cs = core.ChangeSet(model)
        cs.apply([self.cls("System P", "P.1", "Beam", ["R1"])])
        self.assertTrue(any("IFC2X3 has no place for a profile's class" in n for n in cs.notes), cs.notes)
        self.assertEqual(list(model.by_type("IfcClassificationReference")), [])

    def test_refused(self):
        model, cs = self.model()
        for bad, words in ((self.cls("System P", "P.1", "Beam", ["HEA 200"]), "the model has no profile named 'HEA 200'; its profiles are C24 45x95, L40 90x225"),
                           (self.cls("System P", "P.1", "Beam", []), "profiles must be a list"),
                           (self.rm("System P", ["C24 45x95"]), "none of the elements or profiles has a class of System P"),
                           (self.cls("System P", "P.1", "Beam", None), "give ids (elements, types or the spatial structure), materials")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))

@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class GroupTest(unittest.TestCase):
    """set_group (1.19.0): a zone of spaces and systems of elements, grouped by an IfcRelAssignsToGroup, a system serving its
    building, changed in place by name and taken apart again."""
    CORNERS = [[0, 0], [8, 0], [8, 6], [0, 6]]
    BASE = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}] + [
        {"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 3}
        for a, b in zip(CORNERS, CORNERS[1:] + CORNERS[:1])] + [
        {"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 6], "thickness": 0.1, "height": 3},
        {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [2, 3], "index": None, "name": "Kök", "long_name": None, "number": "101"},
                                                               {"at": [6, 3], "index": None, "name": "Rum", "long_name": None, "number": "102"}]},
        {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcSanitaryTerminal", "predefined_type": "SINK", "object_type": None,
         "type": None, "name": "Diskho", "at": [1, 1], "z": 0.9, "rotation": None, "shape": {"profile": "rectangle", "x": 0.6, "y": 0.5,
         "radius": None, "outline": None, "depth": 0.2, "along": None}, "stair": None, "part_of": None, "host": None}]

    @staticmethod
    def group(kind, name, ids, predefined=None, long_name=None, remove=False):
        op = {"tool": "set_group", "kind": kind, "name": name, "ids": ids, "predefined_type": predefined, "long_name": long_name}
        if remove:
            op["remove"] = True
        return op

    def test_zone_and_systems(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.group("zone", "Lgh 1101", ["new-6", "new-7"], long_name="Lägenhet 1101"),
                              self.group("system", "Spillvatten", ["new-8"], "DRAINAGE"),
                              self.group("system", "Stomme", ["new-1", "new-2"], "LOADBEARING"),
                              self.group("system", "Övrigt", ["new-5"])])
        zone = model.by_type("IfcZone")[0]
        self.assertEqual((zone.Name, zone.LongName), ("Lgh 1101", "Lägenhet 1101"))
        self.assertEqual(sorted(s.Name for r in zone.IsGroupedBy for s in r.RelatedObjects), ["101", "102"])
        self.assertFalse(getattr(zone, "ServicesBuildings", None), "a zone serves nothing")
        systems = {s.Name: s for s in model.by_type("IfcSystem") if not s.is_a("IfcZone")}
        self.assertEqual({k: (v.is_a(), getattr(v, "PredefinedType", None)) for k, v in systems.items()},
                         {"Spillvatten": ("IfcDistributionSystem", "DRAINAGE"), "Stomme": ("IfcBuiltSystem", "LOADBEARING"), "Övrigt": ("IfcSystem", None)},
                         "IFC 4.3 deprecates IfcBuildingSystem for IfcBuiltSystem (1.52.0)")
        building = model.by_type("IfcBuilding")[0]
        for s in systems.values():
            self.assertEqual([r.RelatingStructure for r in s.ServicesFacilities], [building], s.Name)
            self.assertFalse(s.ServicesBuildings, "IFC 4.3 deprecates IfcRelServicesBuildings (1.52.0)")
        # The same zone again: one more member, the same group and relation.
        before = zone.IsGroupedBy[0].GlobalId
        cs.apply([self.group("system", "Stomme", ["new-3"])])
        self.assertEqual(len(systems["Stomme"].IsGroupedBy[0].RelatedObjects), 3)
        self.assertEqual(zone.IsGroupedBy[0].GlobalId, before)
        # Taken apart: one member leaves, then the last, and the group goes with its relations.
        cs.apply([self.group("zone", "Lgh 1101", ["new-6"], remove=True)])
        self.assertEqual([s.Name for s in zone.IsGroupedBy[0].RelatedObjects], ["102"])
        cs.apply([self.group("system", "Spillvatten", ["new-8"], remove=True)])
        self.assertEqual([s.Name for s in model.by_type("IfcDistributionSystem")], [])
        self.assertEqual(len(model.by_type("IfcRelReferencedInSpatialStructure")), 2)
        self.assertEqual(rule_errors(model), [])
        for bad, words in ((self.group("zone", "Z", ["new-1"]), "is not a space"),
                           (self.group("zone", "Z", ["new-6"], "HEATING"), "takes no predefined_type"),
                           (self.group("system", "V", ["new-1"], "HEATING"), "not a distribution element"),
                           (self.group("system", "V", ["new-8"], "TEAPOT"), "the type of no system"),
                           (self.group("system", "Stomme", ["new-1"], "HEATING"), "cannot take HEATING"),
                           (self.group("system", "V", ["new-6"]), "not an element"),
                           (self.group("zone", "Okänd", ["new-6"], remove=True), "no zone named")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ReferenceDesignationTest(unittest.TestCase):
    """set_reference_designation (1.25.0): IEC 81346 reference designations in the Tag of elements and types, checked for their
    form, cleared with null, refused for objects without a Tag, and noted when one names two objects."""
    BASE = GroupTest.BASE

    @staticmethod
    def designate(*pairs):
        return {"tool": "set_reference_designation", "designations": [{"id": i, "designation": d} for i, d in pairs]}

    def test_designations(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [{"tool": "define_type", "kind": "wall", "name": "YV1", "layers": [{"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]}])
        walls = sorted(model.by_type("IfcWall"), key=lambda w: w.id())
        cs.apply([self.designate(("new-1", "=A1-UAA001"), ("new-8", " +B1 =VS01 -RB001 "), ("new-9", "%UAA"))])
        self.assertEqual(walls[0].Tag, "=A1-UAA001")
        sink = model.by_type("IfcSanitaryTerminal")[0]
        self.assertEqual(sink.Tag, "+B1=VS01-RB001", "spaces taken out")
        self.assertEqual(model.by_type("IfcWallType")[0].Tag, "%UAA", "a type's Tag")
        self.assertEqual(cs.notes, [])
        # A designation another object has already is written and noted; null clears.
        cs.apply([self.designate(("new-2", "=A1-UAA001"))])
        self.assertEqual(walls[1].Tag, "=A1-UAA001")
        self.assertTrue(any("=A1-UAA001 is given to more than one object" in n for n in cs.notes), cs.notes)
        cs.apply([self.designate(("new-2", None))])
        self.assertIsNone(walls[1].Tag)
        self.assertFalse(model.by_type("IfcPropertySet") and any(p.Name.startswith("SE-") for p in model.by_type("IfcPropertySet")), "no property of its own")
        for bad, words in ((self.designate(("new-1", "UAA001")), "not a reference designation"),
                           (self.designate(("new-1", "=A1/UAA")), "not a reference designation"),
                           (self.designate(("new-6", "=A1")), "has no Tag"),
                           ({"tool": "set_reference_designation", "designations": []}, "designations must be a list")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ApprovalTest(unittest.TestCase):
    """set_approval (1.21.0): an IfcApproval related to the objects it approves by an IfcRelAssociatesApproval, such as a control
    area (a zone) released for construction; changed in place by its identifier or name, taken apart again, and in IFC2X3 with
    that schema's attributes and date."""
    BASE = GroupTest.BASE

    @staticmethod
    def approval(name, ids, identifier=None, status=None, level=None, date=None, description=None, remove=False):
        op = {"tool": "set_approval", "name": name, "identifier": identifier, "status": status, "level": level,
              "description": description, "date": date, "ids": ids}
        if remove:
            op["remove"] = True
        return op

    def test_release_a_control_area(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [GroupTest.group("zone", "KO B2", ["new-6", "new-7"])])
        zone = model.by_type("IfcZone")[0]
        cs.apply([self.approval("Frisläppning KO B2", [zone.GlobalId, "new-1"], "KO-B2", "Granskad", "MMI 350", "2026-12-07")])
        approval = model.by_type("IfcApproval")[0]
        self.assertEqual((approval.Identifier, approval.Name, approval.Status, approval.Level, approval.TimeOfApproval),
                         ("KO-B2", "Frisläppning KO B2", "Granskad", "MMI 350", "2026-12-07T00:00:00"))
        rel = approval.ApprovedObjects[0]
        self.assertTrue(rel.is_a("IfcRelAssociatesApproval"))
        self.assertEqual(sorted(o.is_a() for o in rel.RelatedObjects), ["IfcWall", "IfcZone"])
        self.assertFalse(model.by_type("IfcPerson"), "no person is written")
        # The same identifier again: the status, level and date change in place, and one more object joins the same relation.
        cs.apply([self.approval("Frisläppning KO B2", ["new-2"], "KO-B2", "Frisläppt", "MMI 400", "2026-12-08")])
        self.assertEqual(len(model.by_type("IfcApproval")), 1)
        self.assertEqual((approval.Status, approval.Level, approval.TimeOfApproval), ("Frisläppt", "MMI 400", "2026-12-08T00:00:00"))
        self.assertEqual(len(model.by_type("IfcRelAssociatesApproval")), 1)
        self.assertEqual(len(rel.RelatedObjects), 3)
        # Taken apart: two objects leave, then the last, and the approval goes with its relation.
        cs.apply([self.approval("Frisläppning KO B2", ["new-1", "new-2"], "KO-B2", remove=True)])
        self.assertEqual([o.is_a() for o in rel.RelatedObjects], ["IfcZone"])
        cs.apply([self.approval("Frisläppning KO B2", [zone.GlobalId], "KO-B2", remove=True)])
        self.assertEqual((len(model.by_type("IfcApproval")), len(model.by_type("IfcRelAssociatesApproval"))), (0, 0))
        self.assertEqual(len(model.by_type("IfcZone")), 1, "the zone stays")
        for bad, words in ((self.approval(" ", ["new-1"]), "name is required"),
                           (self.approval("A", ["new-1"], date="7 dec"), "YYYY-MM-DD"),
                           (self.approval("Okänd", ["new-1"], remove=True), "no approval named")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))

    def test_ifc2x3(self):
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model)
        cs.apply(self.BASE[:2])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([self.approval("Bygghandling", ["new-1"])])
        self.assertIn("IFC2X3 needs the approval's date", str(caught.exception))
        cs.apply([self.approval("Bygghandling", ["new-1"], status="Godkänd", level="Bygghandling", date="2026-12-07")])
        approval = model.by_type("IfcApproval")[0]
        self.assertEqual((approval.Identifier, approval.ApprovalStatus, approval.ApprovalLevel), ("Bygghandling", "Godkänd", "Bygghandling"))
        when = approval.ApprovalDateTime
        self.assertEqual((when.YearComponent, when.MonthComponent, when.DayComponent), (2026, 12, 7))
        cs.apply([self.approval("Bygghandling", ["new-1"], date="2026-12-09")])
        self.assertEqual([d.DayComponent for d in model.by_type("IfcCalendarDate")], [9], "the old date goes")
        cs.apply([self.approval("Bygghandling", ["new-1"], remove=True)])
        self.assertEqual((len(model.by_type("IfcApproval")), len(model.by_type("IfcCalendarDate"))), (0, 0))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class DocumentTest(unittest.TestCase):
    """set_document (1.9.0): a reference to a document outside the model, such as the detailed plan on the IfcSite, written as an
    IfcDocumentReference related by an IfcRelAssociatesDocument, reused by its identification and taken off again."""
    BASE = RemoveClassificationTest.BASE
    PLAN = {"name": "Detaljplan for Provby", "identification": "1280-P2020/1", "location": "https://example.org/plans/1280-P2020-1",
            "description": "Detailed plan"}

    @staticmethod
    def doc(ids, remove=False, **fields):
        op = {"tool": "set_document", "ids": ids, "name": None, "identification": None, "location": None, "description": None}
        op.update(fields)
        if remove:
            op["remove"] = True
        return op

    @staticmethod
    def on(model, e):
        return sorted((r.RelatingDocument.Identification or "", r.RelatingDocument.Name or "") for r in e.HasAssociations or ()
                      if r.is_a("IfcRelAssociatesDocument"))

    def test_set_reuse_and_remove(self):
        model = base_model()
        site = model.by_type("IfcSite")[0]
        guard = model.create_entity("IfcDocumentReference", Identification="7", Name=core.STEP_ID_GUARD)
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.doc([site.GlobalId], **self.PLAN)])
        refs = [r for r in model.by_type("IfcDocumentReference") if r != guard]
        self.assertEqual(len(refs), 1)
        ref = refs[0]
        self.assertEqual((ref.Location, ref.Identification, ref.Name, ref.Description),
                         (self.PLAN["location"], self.PLAN["identification"], self.PLAN["name"], "Detailed plan"))
        self.assertEqual(self.on(model, site), [("1280-P2020/1", "Detaljplan for Provby")])
        rel = model.by_type("IfcRelAssociatesDocument")[0]
        self.assertEqual(len(rel.GlobalId), 22)
        self.assertEqual(core.facts(model)["documents"], {"1280-P2020/1 | Detaljplan for Provby | %s" % self.PLAN["location"]: ["IfcSite %s" % site.Name]})
        # The same identification again: the reference is changed in place, and the wall joins the same relation.
        cs.apply([self.doc(["new-2"], identification="1280-P2020/1", name="Detaljplan for Provby, laga kraft", location=self.PLAN["location"])])
        self.assertEqual([r for r in model.by_type("IfcDocumentReference") if r != guard], [ref], "one reference")
        self.assertEqual(ref.Name, "Detaljplan for Provby, laga kraft")
        self.assertEqual(ref.Description, "Detailed plan", "what is null is kept (1.85.0)")
        self.assertEqual(len(model.by_type("IfcRelAssociatesDocument")), 1, "one relation")
        self.assertEqual(sorted(o.id() for o in rel.RelatedObjects), sorted([site.id(), cs.refs["new-2"].id()]))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([self.doc([site.GlobalId], remove=True, identification="1280-P2020/1")])
        self.assertEqual(self.on(model, site), [], "off the site")
        self.assertEqual([o.id() for o in rel.RelatedObjects], [cs.refs["new-2"].id()], "the wall keeps it")
        cs.apply([self.doc(["new-2"], remove=True, identification="1280-P2020/1")])
        self.assertEqual(list(model.by_type("IfcRelAssociatesDocument")), [], "a relation without elements goes")
        self.assertEqual(list(model.by_type("IfcDocumentReference")), [guard], "a reference on nothing goes; the guard stays")
        self.assertNotIn("documents", core.facts(model), "no documents, no key")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_by_location_and_name(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE + [self.doc(["new-2"], location="https://example.org/a"), self.doc(["new-3"], location="https://example.org/a"),
                              self.doc(["new-2"], name="Drawing A"), self.doc(["new-3"], name="Drawing A")])
        self.assertEqual(sorted((r.Location or "", r.Name or "") for r in model.by_type("IfcDocumentReference")),
                         [("", "Drawing A"), ("https://example.org/a", "")], "one reference by location, one by name")
        self.assertEqual(len(model.by_type("IfcRelAssociatesDocument")), 2)

    def test_ifc2x3(self):
        import ifcopenshell
        import ifcopenshell.guid
        model = ifcopenshell.file(schema="IFC2X3")
        units = model.create_entity("IfcUnitAssignment", Units=[model.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
        history = model.create_entity("IfcOwnerHistory", ChangeAction="ADDED", CreationDate=0)
        project = model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="P", UnitsInContext=units)
        cs = core.ChangeSet(model)
        cs.apply([self.doc([project.id()], **self.PLAN)])
        ref = model.by_type("IfcDocumentReference")[0]
        self.assertEqual((ref.ItemReference, ref.Name, ref.Location), ("1280-P2020/1", self.PLAN["name"], self.PLAN["location"]))

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.BASE)
        for bad, words in ((self.doc(["new-2"]), "name, identification or location is required"),
                           (self.doc(["new-2"], location="not an address"), "location must be an address"),
                           (self.doc(["new-2"], remove=True, identification="X-1"), "the model has no reference to that document"),
                           (self.doc([], name="A"), "ids must be a list")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([bad])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class LibraryTest(unittest.TestCase):
    """append_type, update_type, change_type and purge_unused (1.10.0): a type taken from a library keeps its GlobalId and its
    origin, is updated from a newer version of the library in place, occurrences change type, and what nothing uses is removed."""
    LAYERS = [{"material": "Gypsum", "thickness": 0.013, "category": None, "role": None},
              {"material": "Mineral wool", "thickness": 0.095, "category": None, "role": "insulation"}]
    URI = "https://example.org/libraries/walls"

    def library(self, insulation=0.095, schema="IFC4X3_ADD2", guid=None):
        """A library as the host opens it: a model of types made by the core, with the insulation as thick as given (and the type's
        GlobalId, for a later version of the library)."""
        lib = base_model(schema)
        layers = [dict(x) for x in self.LAYERS]
        layers[1]["thickness"] = insulation
        core.ChangeSet(lib).apply([{"tool": "define_type", "kind": "wall", "name": "YV-01", "layers": layers, "predefined_type": None}])
        if guid:
            lib.by_type("IfcWallType")[0].GlobalId = guid
        return lib

    @staticmethod
    def thickness(t):
        import ifcopenshell.util.element as el
        return round(sum(x.LayerThickness for x in el.get_material(t).MaterialLayers), 6)

    def test_append_update_change_and_purge(self):
        import ifcopenshell.util.element as el
        lib = self.library()
        held = lib.by_type("IfcWallType")[0]
        model = base_model()
        cs = core.ChangeSet(model, libraries={"Walls": {"file": lib, "uri": self.URI, "name": "Walls", "version": "2026-11", "date": "2026-11-30"}})
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "append_type", "library": "Walls", "type": "YV-01"},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [5, 0], "thickness": 0.108, "height": 2.7,
                   "name": "W1", "type": "new-1", "load_bearing": False, "status": "NEW"}])
        t = cs.refs["new-1"]
        wall = cs.refs["new-2"]
        self.assertEqual((t.is_a(), t.GlobalId, t.Name), ("IfcWallType", held.GlobalId, "YV-01"), "the library's GlobalId kept")
        self.assertEqual(self.thickness(t), 0.108)
        refs = [r.RelatingLibrary for r in t.HasAssociations if r.is_a("IfcRelAssociatesLibrary")]
        self.assertEqual([(r.Location, r.Identification, r.Name) for r in refs], [(self.URI, held.GlobalId, "YV-01")], "its origin")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "append_type", "library": "Walls", "type": held.GlobalId}])
        self.assertIn("update_type takes", str(caught.exception))
        # A newer version of the library: the insulation thicker; the type and its wall follow, keeping their GlobalIds.
        guid, wall_guid = t.GlobalId, wall.GlobalId
        cs.libraries = {"Walls": {"file": self.library(0.145, guid=guid), "uri": self.URI, "name": "Walls", "version": "2026-12"}}
        cs.apply([{"tool": "update_type", "id": guid, "library": "Walls"}])
        self.assertEqual((t.GlobalId, self.thickness(t)), (guid, 0.158), "the type as the library's")
        usage = next(r.RelatingMaterial for r in wall.HasAssociations if r.is_a("IfcRelAssociatesMaterial"))
        self.assertEqual((wall.GlobalId, usage.ForLayerSet), (wall_guid, el.get_material(t)), "the wall on the new layers")
        self.assertAlmostEqual(usage.OffsetFromReferenceLine, -0.079, 6, msg="still centred on its axis")
        quantities = next(x["quantities"] for x in core.facts(model)["elements"] if x["element"] == "IfcWall W1")
        self.assertAlmostEqual(quantities["Qto_WallBaseQuantities.GrossFootPrintArea"], 5 * 0.158, 4, msg="its body as thick as the layers")
        self.assertEqual(len(model.by_type("IfcMaterialLayerSet")), 1, "the old layers gone")
        self.assertEqual(len([r for r in t.HasAssociations if r.is_a("IfcRelAssociatesLibrary")]), 1, "one origin")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # Another type for the wall, and then the first, unused, purged.
        cs.apply([{"tool": "define_type", "kind": "wall", "name": "YV-02", "predefined_type": None,
                   "layers": [{"material": "Concrete", "thickness": 0.2, "category": "concrete", "role": None}]}])
        other = cs.refs["new-3"]
        cs.apply([{"tool": "change_type", "ids": [wall_guid], "type": other.GlobalId}])
        self.assertEqual(el.get_type(wall).Name, "YV-02")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "purge_unused"}])
        self.assertIn("confirm", str(caught.exception))
        cs.apply([{"tool": "purge_unused", "confirm": True}])
        self.assertEqual([x.Name for x in model.by_type("IfcWallType")], ["YV-02"], "the unused type purged")
        self.assertEqual(len(model.by_type("IfcLibraryReference")), 0, "its origin with it")
        self.assertEqual(len(model.by_type("IfcMaterialLayerSet")), 1, "its layers with it")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_ifc2x3(self):
        """IFC2X3's IfcLibraryReference has only Location, ItemReference and Name, and its IfcLibraryInformation lists the reference
        (1.12.1): the origin written so, updated to a newer version with the old information and its date gone, and purged."""
        lib = self.library(schema="IFC2X3")
        held = lib.by_type("IfcWallType")[0]
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model, libraries={"Walls": {"file": lib, "uri": self.URI, "name": "Walls", "version": "2026-11", "date": "2026-11-30"}})
        cs.apply([{"tool": "append_type", "library": "Walls", "type": "YV-01"}])
        t = cs.refs["new-1"]
        ref = next(r.RelatingLibrary for r in t.HasAssociations if r.is_a("IfcRelAssociatesLibrary"))
        self.assertEqual((ref.Location, ref.ItemReference, ref.Name), (self.URI, held.GlobalId, "YV-01"), "its origin")
        info = ref.ReferenceIntoLibrary[0]
        date = info.VersionDate
        self.assertEqual((info.Name, info.Version, list(info.LibraryReference)), ("Walls", "2026-11", [ref]), "the library listing it")
        self.assertEqual((date.YearComponent, date.MonthComponent, date.DayComponent), (2026, 11, 30), "its date")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.libraries = {"Walls": {"file": self.library(0.145, schema="IFC2X3", guid=t.GlobalId), "uri": self.URI, "name": "Walls", "version": "2026-12"}}
        cs.apply([{"tool": "update_type", "id": t.GlobalId, "library": "Walls"}])
        self.assertEqual([(x.Name, x.Version) for x in model.by_type("IfcLibraryInformation")], [("Walls", "2026-12")], "the newer version only")
        self.assertEqual((len(model.by_type("IfcLibraryReference")), len(model.by_type("IfcCalendarDate"))), (1, 0), "the old reference and date gone")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "purge_unused", "confirm": True}])
        self.assertEqual([len(model.by_type(c)) for c in ("IfcWallType", "IfcLibraryReference", "IfcLibraryInformation")], [0, 0, 0], "purged")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        model = base_model()
        for libraries, step, words in (
                (None, {"tool": "append_type", "library": "Walls", "type": "YV-01"}, "no library is open"),
                ({"Walls": {"file": self.library()}}, {"tool": "append_type", "library": "Other", "type": "YV-01"}, "no library named"),
                ({"Walls": {"file": self.library()}}, {"tool": "append_type", "library": "Walls", "type": "YV-09"}, "has no type"),
                ({"Walls": {"file": self.library(schema="IFC4")}}, {"tool": "append_type", "library": "Walls", "type": "YV-01"},
                 "a type is taken from a library of the model's schema")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(model, libraries=libraries).apply([step])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class DormerTest(unittest.TestCase):
    """create_dormer (1.23.0): a dormer is an IfcRoof aggregated into the roof, with its slabs and walls as its parts, a hole in the
    roof's face and a window in its front wall."""

    ROOF = {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [10, 0], [10, 8], [0, 8]], "pitch": 40,
            "overhang": 0.4, "thickness": 0.25, "ridge": "x", "base": 3, "name": "Roof"}

    @staticmethod
    def dormer(**kw):
        op = {"tool": "create_dormer", "roof_id": "new-1", "side": "-y", "center": 4, "shape": "gable", "width": 2, "height": 1.4,
              "setback": 0.6, "pitch": 35, "overhang": 0.2, "thickness": None, "wall_thickness": 0.15, "window_width": None,
              "window_height": None, "sill": None, "name": "Dormer"}
        op.update(kw)
        return op

    def test_the_parts_names(self):
        """part_names (P-1988, 1.102.0): the words follow the dormer's name, and one with a comma without a space; what is left out is the core's."""
        def names(**fields):
            model, cs = self.house(self.dormer(window_width=1.0, **fields))
            dormer = cs.refs["new-2"]
            self.assertEqual(rule_errors(model), [])
            return sorted(e.Name for e in self.parts(dormer)) + sorted(e.Name for c in ("IfcOpeningElement", "IfcWindow") for e in model.by_type(c))
        own = ["Dormer 1", "Dormer 2", "Dormer cheek wall 1", "Dormer cheek wall 2", "Dormer front wall", "Dormer opening"]
        self.assertEqual(names()[:6], own)
        self.assertEqual(names(part_names=None), names(part_names={"front": None, "window": " "}))
        got = names(name="Kupa", part_names={"front": ", front", "cheek": ", sidovägg", "opening": ", öppning", "window": "fönster"})
        self.assertEqual(got[:5], ["Kupa 1", "Kupa 2", "Kupa, front", "Kupa, sidovägg 1", "Kupa, sidovägg 2"])
        self.assertTrue({"Kupa fönster", "Kupa, öppning"} <= set(got), got)
        self.assertLessEqual(max(len(n) for n in names(name="K" * 200, part_names={"cheek": "s" * 60})), 255)

    def test_the_largest_that_fits(self):
        """The refusal of a dormer that does not fit says how high or how wide it may be, and such a one does fit (P-1988, 1.102.0)."""
        import re
        for fields in ({"height": 3.5}, {"height": 2.9, "width": 3}, {"center": 0.6}, {"width": 12, "height": 1.0}, {"center": -5}):
            with self.subTest(fields):
                with self.assertRaises(core.ModelOpsError) as caught:
                    self.house(self.dormer(**fields))
                said = str(caught.exception)
                self.assertIn("does not fit on the roof's face toward -y", said)
                found = re.findall(r"at most ([\d.]+) m (high|wide)", said)
                self.assertEqual("; it fits at most" in said, bool(found), said)
                self.assertEqual(bool(found), fields.get("center") != -5, said)
                for value, which in found:
                    key = {"high": "height", "wide": "width"}[which]
                    self.house(self.dormer(**dict(fields, **{key: float(value)})))
                    with self.assertRaises(core.ModelOpsError):
                        self.house(self.dormer(**dict(fields, **{key: float(value) + 0.05})))

    def house(self, *ops):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, self.ROOF] + list(ops))
        return model, cs

    @staticmethod
    def parts(e):
        return [o for rel in (e.IsDecomposedBy or ()) for o in rel.RelatedObjects]

    def test_gable(self):
        model, cs = self.house(self.dormer(window_width=1.0))
        roof, dormer = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual(sorted(cs.refs), ["new-1", "new-2"], "one ref for the step: the dormer's")
        self.assertEqual(dormer.PredefinedType, "GABLE_ROOF")
        self.assertIn(dormer, self.parts(roof), "aggregated into the roof")
        self.assertEqual(dormer.ObjectPlacement.PlacementRelTo, roof.ObjectPlacement)
        parts = self.parts(dormer)
        self.assertEqual(sorted(p.is_a() for p in parts), ["IfcSlab", "IfcSlab", "IfcWall", "IfcWall", "IfcWall"])
        self.assertTrue(all(p.ObjectPlacement.PlacementRelTo == dormer.ObjectPlacement for p in parts), "placed in the dormer")
        self.assertTrue(all(not p.ContainedInStructure for p in parts), "not contained in the storey")
        self.assertEqual(cs.wall_extent(cs.storey("Plan 1")), (None, None), "the storey's walls are still none")
        south = next(s for s in self.parts(roof) if s.is_a("IfcSlab") and s.HasOpenings)
        self.assertEqual(len([s for s in self.parts(roof) if s.is_a("IfcSlab") and s.HasOpenings]), 1, "one face holed")
        self.assertEqual(south.HasOpenings[0].RelatedOpeningElement.PredefinedType, "OPENING")
        [window] = model.by_type("IfcWindow")
        self.assertEqual(cs.container(window).Name, "Plan 1", "the window in the storey")
        front = window.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement
        self.assertEqual(front.Name, "Dormer front wall")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertIsNone(cs.edit_kind(dormer), "edit_element only renames a dormer")
        self.assertIsNone(cs.edit_kind(front))

    def test_geometry(self):
        """Each part a solid of some volume, the dormer's faces meeting the roof's surface below its ridge."""
        import ifcopenshell.geom
        model, cs = self.house(self.dormer(), self.dormer(side="+y", shape="shed", center=None, width=3, height=1.2, pitch=12))
        settings = ifcopenshell.geom.settings()
        for d in (cs.refs["new-2"], cs.refs["new-3"]):
            for p in self.parts(d):
                shape = ifcopenshell.geom.create_shape(settings, p)
                verts = shape.geometry.verts
                self.assertGreater(len(verts), 9, p.Name)
                zs = verts[2::3]
                self.assertLess(max(zs), 4 * math.tan(math.radians(40)) + 0.5, "below the ridge (%s)" % p.Name)

    def test_refusals(self):
        cases = {"no face that falls toward +x": self.dormer(side="+x"),
                 "does not fit on the roof's face": self.dormer(height=3.5),
                 "at least 2 degrees gentler": self.dormer(shape="shed", pitch=39),
                 "between the cheek walls": self.dormer(width=0.5),
                 "must fit in the front wall": self.dormer(window_width=1.9),
                 "must name a roof": self.dormer(roof_id="new-2")}
        for words, op in cases.items():
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    extra = [] if op["roof_id"] == "new-1" else [{"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}]
                    self.house(*extra, op)
                self.assertIn(words, str(caught.exception))

    def test_edit_roof(self):
        model, cs = self.house(self.dormer())
        roof = cs.refs["new-1"]
        cs.apply([{"tool": "edit_element", "id": "new-1", "pitch": 38}])
        self.assertAlmostEqual(cs.roof_frame(roof)["pitch"], 38)
        cs.apply([{"tool": "edit_element", "id": "new-1", "base": 3.5}])
        self.assertAlmostEqual(cs.roof_frame(roof)["base"], 3.5)
        self.assertEqual(cs.refs["new-2"].ObjectPlacement.PlacementRelTo, roof.ObjectPlacement, "the dormer follows")
        cs.apply([{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
        self.assertEqual(len(model.by_type("IfcRoof")), 0, "the roof's dormer goes with it")
        self.assertEqual(len(model.by_type("IfcWall")), 0)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class CopyTurnMirrorTest(unittest.TestCase):
    """copy_elements, rotate_elements, mirror_elements and lift_type (1.11.0)."""

    @staticmethod
    def house(schema="IFC4X3_ADD2", changeset_id=None):
        """A wall W1 from (0, 0) to (6, 0) with a door 1 m wide 1 m from its start (refs new-1 and new-2) and a slab S1 (new-3)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W1"},
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D1"},
                  {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.25, "name": "S1"}])
        return model, cs

    @staticmethod
    def axis(cs, wall):
        return [tuple(round(v, 6) for v in p) for p in core._topo_axis(wall, cs.scale)]

    @staticmethod
    def door_box(cs, wall):
        """The door's opening along the wall, from the wall's start, in metres."""
        o = wall.HasOpenings[0].RelatedOpeningElement
        box = cs.opening_box(o, wall)
        return round(box[0] * cs.scale, 6), round(box[1] * cs.scale, 6)

    def test_copy(self):
        model, cs = self.house()
        wall = cs.refs["new-1"]
        cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 5, "dz": None}])
        copy = cs.refs["new-4"]
        self.assertEqual(len(model.by_type("IfcWall")), 2)
        self.assertNotEqual(copy.GlobalId, wall.GlobalId)
        self.assertEqual(self.axis(cs, copy), [(0.0, 5.0), (6.0, 5.0)], "moved by dy")
        self.assertEqual(self.axis(cs, wall), [(0.0, 0.0), (6.0, 0.0)], "the original stays")
        self.assertEqual(len(model.by_type("IfcDoor")), 2, "its door with it")
        self.assertEqual(self.door_box(cs, copy), (1.0, 2.0))
        self.assertEqual(len(copy.HasOpenings[0].RelatedOpeningElement.HasFillings), 1)
        self.assertEqual(cs.container(copy).Name, "Plan 1")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # A door copied alone stays in its wall, and must fit there.
        door = wall.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement
        cs.apply([{"tool": "copy_elements", "ids": [door.GlobalId], "dx": 3, "dy": 0, "dz": 0}])
        self.assertEqual(len(wall.HasOpenings), 2, "a second door in the same wall")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "copy_elements", "ids": [door.GlobalId], "dx": 9, "dy": 0, "dz": 0}])
        self.assertIn("within the wall", str(caught.exception))

    def test_copy_turned(self):
        """copy_elements with angle and about (1.33.0): the copy of the wall with its door is turned about the point, then moved; the
        original stays, a whole turn turns nothing, a turn without about is refused before anything is copied, and the GlobalIds are
        the same wherever the change set runs, in IFC 4.3 and IFC2X3."""
        import ifcopenshell.util.placement as up
        made = []
        for schema in ("IFC4X3_ADD2", "IFC2X3", "IFC4X3_ADD2"):
            model, cs = self.house(schema, "k5")
            wall = cs.refs["new-1"]
            cs.apply([{"tool": "copy_elements", "ids": ["new-1", "new-3"], "dx": 1, "dy": 0, "dz": None, "angle": 90, "about": [6, 0]}])
            copy, slab = cs.refs["new-4"], cs.refs["new-5"]
            self.assertEqual(self.axis(cs, copy), [(7.0, -6.0), (7.0, 0.0)], "turned a quarter about (6, 0), then 1 m along x")
            self.assertEqual(self.axis(cs, wall), [(0.0, 0.0), (6.0, 0.0)], "the original stays")
            self.assertEqual(self.door_box(cs, copy), (1.0, 2.0), "the door with its wall")
            door = copy.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement
            x_axis = [round(float(v), 6) + 0.0 for v in (getattr(up, "get_local_placement", None) or up.get_placement)(door.ObjectPlacement)[:3, 0]]
            self.assertEqual(x_axis, [0.0, 1.0, 0.0], "the door turned with it")
            corners = sorted(tuple(round(v, 6) + 0.0 for v in p) for p in cs.slab_frame(slab)["outline"])
            self.assertEqual(corners, [(3.0, -6.0), (3.0, 0.0), (7.0, -6.0), (7.0, 0.0)])
            self.assertEqual(cs.container(copy).Name, "Plan 1")
            self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
            made.append((schema, cs.global_ids()))
            # A whole turn is no turn: the copy lies as dx alone puts it.
            cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 5, "dz": 0, "angle": 360, "about": [6, 0]}])
            self.assertEqual(self.axis(cs, cs.refs["new-6"]), [(0.0, 5.0), (6.0, 5.0)])
            # A turn needs its point, and nothing is copied when it is missing.
            walls = len(model.by_type("IfcWall"))
            for bad, why in (({"angle": 90}, "about is missing"), ({"angle": 90, "about": [1]}, "about"), ({"angle": "x", "about": [0, 0]}, "angle")):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 0, "dz": 0}, **bad)])
                self.assertIn(why, str(caught.exception))
            self.assertEqual(len(model.by_type("IfcWall")), walls)
        self.assertEqual(made[0][1], made[2][1], "the same GlobalIds wherever the change set is applied")

    def test_rotate(self):
        model, cs = self.house()
        wall, slab = cs.refs["new-1"], cs.refs["new-3"]
        cs.apply([{"tool": "rotate_elements", "ids": ["new-1", "new-3"], "angle": 90, "about": [0, 0]}])
        self.assertEqual(self.axis(cs, wall), [(0.0, 0.0), (0.0, 6.0)])
        self.assertEqual(self.door_box(cs, wall), (1.0, 2.0), "the door along with its wall")
        corners = sorted(tuple(round(v, 6) + 0.0 for v in p) for p in cs.slab_frame(slab)["outline"])
        self.assertEqual(corners, [(-4.0, 0.0), (-4.0, 6.0), (0.0, 0.0), (0.0, 6.0)])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError):
            cs.apply([{"tool": "rotate_elements", "ids": ["new-1"], "angle": 360, "about": [0, 0]}])

    def test_mirror(self):
        model, cs = self.house()
        wall, slab = cs.refs["new-1"], cs.refs["new-3"]
        guid = wall.GlobalId
        # Across a line through the wall's middle at right angles: the wall stays, its door goes to the other end.
        cs.apply([{"tool": "mirror_elements", "ids": ["new-1"], "start": [3, -1], "end": [3, 5]}])
        self.assertEqual((wall.GlobalId, self.axis(cs, wall)), (guid, [(0.0, 0.0), (6.0, 0.0)]))
        self.assertEqual(self.door_box(cs, wall), (4.0, 5.0))
        # Across a line along it: it runs back from (6, 4) to (0, 4), its door 1 to 2 m from (0, 4) as before, 4 to 5 m from its start.
        cs.apply([{"tool": "mirror_elements", "ids": ["new-1", "new-3"], "start": [0, 2], "end": [6, 2]}])
        self.assertEqual(self.axis(cs, wall), [(6.0, 4.0), (0.0, 4.0)])
        self.assertEqual(self.door_box(cs, wall), (1.0, 2.0))
        corners = sorted(tuple(round(v, 6) + 0.0 for v in p) for p in cs.slab_frame(slab)["outline"])
        self.assertEqual(corners, [(0.0, 0.0), (0.0, 4.0), (6.0, 0.0), (6.0, 4.0)], "the slab onto itself")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        door = wall.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "mirror_elements", "ids": [door.GlobalId], "start": [0, 2], "end": [6, 2]}])
        self.assertIn("with its wall", str(caught.exception))

    def test_lift_type(self):
        project = base_model()
        core.ChangeSet(project).apply([{"tool": "define_type", "kind": "wall", "name": "YV-02", "predefined_type": None,
                                        "layers": [{"material": "Concrete", "thickness": 0.2, "category": "concrete", "role": None}]}])
        held = project.by_type("IfcWallType")[0]
        library = base_model()
        cs = core.ChangeSet(library, libraries={"Huset": {"file": project, "name": "Huset"}})
        cs.apply([{"tool": "lift_type", "library": "Huset", "type": "YV-02"}])
        t = cs.refs["new-1"]
        self.assertEqual((t.GlobalId, t.Name), (held.GlobalId, "YV-02"))
        plib = library.by_type("IfcProjectLibrary")
        self.assertEqual(len(plib), 1, "a project library made")
        self.assertEqual([r.RelatingContext for r in t.HasContext], list(plib), "the type declared to it")
        self.assertEqual([r.RelatingContext for r in plib[0].HasContext], list(library.by_type("IfcProject")))
        self.assertEqual(list(library.by_type("IfcLibraryReference")), [], "no origin")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "lift_type", "library": "Huset", "type": "YV-02"}])
        self.assertIn("holds", str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SplitMergeTest(unittest.TestCase):
    """split_wall and merge_walls (1.26.0, catalogue 1.22.0)."""

    house, axis = staticmethod(CopyTurnMirrorTest.house), staticmethod(CopyTurnMirrorTest.axis)

    @staticmethod
    def doors(cs, wall):
        """Each door's opening along the wall, from its start, in metres, with the door's GlobalId."""
        out = []
        for rel in getattr(wall, "HasOpenings", None) or ():
            o = rel.RelatedOpeningElement
            box = cs.opening_box(o, wall)
            out.append((round(box[0] * cs.scale, 6), round(box[1] * cs.scale, 6), o.HasFillings[0].RelatedBuildingElement.GlobalId))
        return sorted(out)

    def test_split(self):
        model, cs = self.house()
        wall = cs.refs["new-1"]
        guid, door = wall.GlobalId, wall.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement.GlobalId
        cs.apply([{"tool": "split_wall", "id": "new-1", "at": 3}])
        new = cs.refs["new-4"]
        self.assertEqual((wall.GlobalId, self.axis(cs, wall)), (guid, [(0.0, 0.0), (3.0, 0.0)]), "the wall keeps its GlobalId and its start")
        self.assertEqual(self.axis(cs, new), [(3.0, 0.0), (6.0, 0.0)])
        self.assertEqual((new.Name, cs.container(new).Name), ("W1", "Plan 1"))
        self.assertEqual(self.doors(cs, wall), [(1.0, 2.0, door)], "the door before the split stays")
        self.assertEqual(self.doors(cs, new), [], "the copy's openings are not kept")
        self.assertEqual((len(model.by_type("IfcDoor")), len(model.by_type("IfcOpeningElement"))), (1, 1))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # Split again before the door: the door moves to the new wall with its GlobalId, where it lay.
        cs.apply([{"tool": "split_wall", "id": guid, "at": 0.5}])
        newer = cs.refs["new-5"]
        self.assertEqual(self.doors(cs, newer), [(0.5, 1.5, door)])
        self.assertEqual(self.doors(cs, wall), [])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        for at, words in ((1.0, "reaches across"), (0.005, "at least"), (2.999, "at least")):
            with self.subTest(at=at):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "split_wall", "id": "new-5" if at == 1.0 else guid, "at": at}])
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "split_wall", "id": "new-3", "at": 1}])
        self.assertIn("not a wall", str(caught.exception))

    def test_merge(self):
        model, cs = self.house()
        wall = cs.refs["new-1"]
        guid, door = wall.GlobalId, wall.HasOpenings[0].RelatedOpeningElement.HasFillings[0].RelatedBuildingElement.GlobalId
        cs.apply([{"tool": "split_wall", "id": "new-1", "at": 0.5}])
        cs.apply([{"tool": "merge_walls", "ids": ["new-1", "new-4"]}])
        self.assertEqual((wall.GlobalId, self.axis(cs, wall)), (guid, [(0.0, 0.0), (6.0, 0.0)]), "one wall again, with its GlobalId")
        self.assertEqual(len(model.by_type("IfcWall")), 1)
        self.assertEqual(self.doors(cs, wall), [(1.0, 2.0, door)], "the door back in it, where it lay")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # The later wall given first: it reaches back over the earlier one.
        cs.apply([{"tool": "split_wall", "id": "new-1", "at": 4}])
        later = cs.refs["new-5"]
        cs.apply([{"tool": "merge_walls", "ids": ["new-5", "new-1"]}])
        self.assertEqual(self.axis(cs, later), [(0.0, 0.0), (6.0, 0.0)])
        self.assertEqual(self.doors(cs, later), [(1.0, 2.0, door)])
        self.assertEqual(len(model.by_type("IfcWall")), 1)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [6, 1], "end": [9, 1], "thickness": 0.2, "height": 3},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [9, 0], "end": [6, 0], "thickness": 0.2, "height": 3},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [7, 0], "end": [9, 0], "thickness": 0.2, "height": 3},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [9, 0], "thickness": 0.3, "height": 3}])
        for other, words in (("new-6", "one line"), ("new-7", "other way"), ("new-8", "end to end"), ("new-9", "thickness"), ("new-5", "two different")):
            with self.subTest(other=other):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "merge_walls", "ids": ["new-5", other]}])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class AlignExtendFootingTest(unittest.TestCase):
    """align_walls, extend_walls and create_footings (1.27.0, catalogue 1.23.0)."""

    axis = staticmethod(CopyTurnMirrorTest.axis)

    @staticmethod
    def house(*ops):
        """Plan 1 at 0 m and Plan 2 at 3 m; W1 from (0, 0) to (6, 0), 0.2 m thick and 2.5 m high with a door 1 m from its start (new-1,
        new-2), W2 from (8, 3) to (12, 3), 0.3 m thick (new-3), and W3 from (18, 5) back to (14, 5), 0.1 m thick (new-4)."""
        model = base_model()
        cs = core.ChangeSet(model)
        wall = lambda name, a, b, t: {"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": t, "height": 2.5, "name": name}
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
                  wall("W1", [0, 0], [6, 0], 0.2),
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D1"},
                  wall("W2", [8, 3], [12, 3], 0.3), wall("W3", [18, 5], [14, 5], 0.1)] + list(ops))
        return model, cs

    def test_align(self):
        model, cs = self.house()
        w2, w3 = cs.refs["new-3"], cs.refs["new-4"]
        guid = w2.GlobalId
        cs.apply([{"tool": "align_walls", "ids": ["new-3", "new-4"], "to": "new-1", "side": "left"}])
        self.assertEqual(self.axis(cs, w2), [(8.0, -0.05), (12.0, -0.05)], "W2's left face on W1's, at 0.1 m")
        self.assertEqual(self.axis(cs, w3), [(18.0, 0.05), (14.0, 0.05)], "W3 runs the other way: its face toward +y on W1's")
        self.assertEqual(w2.GlobalId, guid)
        cs.apply([{"tool": "align_walls", "ids": ["new-3"], "to": "new-1", "side": "centre"}])
        self.assertEqual(self.axis(cs, w2), [(8.0, 0.0), (12.0, 0.0)])
        cs.apply([{"tool": "align_walls", "ids": ["new-3", "new-4"], "to": "new-1", "side": "right"}])
        self.assertEqual(self.axis(cs, w2), [(8.0, 0.05), (12.0, 0.05)], "W2's right face on W1's, at -0.1 m")
        self.assertEqual(self.axis(cs, w3), [(18.0, -0.05), (14.0, -0.05)])
        # W1 with its door, aligned with W2: the door keeps its place along it.
        cs.apply([{"tool": "align_walls", "ids": ["new-1"], "to": "new-3", "side": "centre"}])
        w1 = cs.refs["new-1"]
        self.assertEqual(self.axis(cs, w1), [(0.0, 0.05), (6.0, 0.05)])
        self.assertEqual(CopyTurnMirrorTest.door_box(cs, w1), (1.0, 2.0))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [20, 0], "end": [20, 4], "thickness": 0.2, "height": 2.5, "name": "W4"},
                  {"tool": "create_wall", "storey": "Plan 2", "start": [0, 6], "end": [6, 6], "thickness": 0.2, "height": 2.5, "name": "W5"}])
        for ids, to, side, words in ((["new-5"], "new-1", "left", "not parallel"), (["new-6"], "new-1", "left", "another storey"),
                                     (["new-1", "new-3"], "new-1", "left", "must not hold"), (["new-3"], "new-1", "outside", "side must be"),
                                     (["new-3", "new-3"], "new-1", "left", "twice"), (["new-2"], "new-1", "left", "not a wall")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "align_walls", "ids": ids, "to": to, "side": side}])
                self.assertIn(words, str(caught.exception))

    @staticmethod
    def connected(wall):
        return [(r.is_a(), r.RelatedElement.Name) for r in (wall.ConnectedTo or ()) if r.is_a() == "IfcRelConnectsElements"]

    def test_extend(self):
        floor = lambda name, storey: {"tool": "create_slab", "storey": storey, "outline": [[-1, -1], [7, -1], [7, 4], [-1, 4]], "thickness": 0.25, "name": name}
        model, cs = self.house(floor("S2", "Plan 2"), floor("S1", "Plan 1"))
        w1 = cs.refs["new-1"]
        cs.apply([{"tool": "extend_walls", "ids": ["new-1"], "to": "new-5"}])
        self.assertAlmostEqual(cs.wall_frame(w1)["height"], 2.75, 9, "up to the underside of S2, 3 m less its 0.25 m")
        self.assertEqual(self.connected(w1), [("IfcRelConnectsElements", "S2")])
        self.assertEqual(CopyTurnMirrorTest.door_box(cs, w1), (1.0, 2.0), "the door stays")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 3", "elevation": 6}], "grid": None}, floor("S3", "Plan 3"),
                  {"tool": "extend_walls", "ids": ["new-1"], "to": "new-7"}])
        self.assertAlmostEqual(cs.wall_frame(w1)["height"], 5.75, 9)
        self.assertEqual(self.connected(w1), [("IfcRelConnectsElements", "S3")], "the connection to S2 is replaced")
        cs.apply([{"tool": "create_roof", "storey": "Plan 2", "shape": "flat", "outline": [[-1, -1], [7, -1], [7, 4], [-1, 4]], "pitch": None,
                   "overhang": None, "thickness": None, "ridge": None, "base": None, "name": "R"}])
        for ids, to, words in ((["new-1"], "new-6", "does not lie above"), (["new-3"], "new-5", "does not stand under"),
                               (["new-5"], "new-5", "not a wall"), (["new-1"], "new-2", "not a slab")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "extend_walls", "ids": ids, "to": to}])
                self.assertIn(words, str(caught.exception))
        # A slab whose underside lies below the door's top: the door would reach beyond the wall.
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Mezzanine", "elevation": 2}], "grid": None}, floor("M", "Mezzanine")])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "extend_walls", "ids": ["new-1"], "to": "new-9"}])
        self.assertIn("reach beyond", str(caught.exception))

    def test_extend_to_roof(self):
        """extend_walls to a roof (1.29.0, catalogue 1.25.0): a gable roof over four walls; each wall reaches the roof's underside and is
        clipped along the faces that come below its top, and follows the roof when it is split, merged, mirrored or moved."""
        import ifcopenshell.geom
        model = base_model()
        cs = core.ChangeSet(model)
        wall = lambda a, b, name, storey="Plan 1", height=2.5: {"tool": "create_wall", "storey": storey, "start": a, "end": b, "thickness": 0.2, "height": height, "name": name}
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  wall([0, 0], [6, 0], "S"), wall([6, 0], [6, 4], "E"), wall([6, 4], [0, 4], "N"), wall([0, 4], [0, 0], "W"),
                  {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": None, "pitch": 30, "overhang": 0.4, "thickness": 0.2,
                   "ridge": "x", "base": None, "name": "R"}])
        south, east, west, roof = (cs.refs[r] for r in ("new-1", "new-2", "new-4", "new-5"))
        face = roof.IsDecomposedBy[0].RelatedObjects[0]
        cs.apply([{"tool": "extend_walls", "ids": ["new-1", "new-2", "new-3", "new-4"], "to": face.GlobalId}])  # a roof slab stands for its roof
        ridge = 2.5 + 2.1 * math.tan(math.radians(30))  # the walls' outer faces span 4.2 m, the ridge in the middle
        for w, height, cuts in ((south, 2.5 + 0.2 * math.tan(math.radians(30)), 1), (east, ridge, 2), (west, ridge, 2)):
            with self.subTest(wall=w.Name):
                rep, item = cs.body_item(w)
                self.assertEqual((rep.RepresentationType, item.is_a(), len(cs.wall_clips(w))), ("Clipping", "IfcBooleanClippingResult", cuts))
                self.assertAlmostEqual(cs.wall_frame(w)["height"], height, 6, "up to the highest point of the underside over the wall")
                self.assertEqual(self.connected(w), [("IfcRelConnectsElements", "R")])
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        v = ifcopenshell.geom.create_shape(settings, east).geometry.verts
        self.assertAlmostEqual(max(v[2::3]), ridge, 4, "the gable wall reaches the ridge")
        self.assertEqual(sorted({round(z, 4) for z in v[2::3]}), [0.0, round(2.5 + 0.2 * math.tan(math.radians(30)), 4), round(ridge, 4)], "its top follows both faces")
        quantities = cs.qto_wall(east)
        self.assertAlmostEqual(quantities["Height"][1], ridge, 6)
        self.assertAlmostEqual(quantities["GrossSideArea"][1], 3.8 * (2.5 + 0.2 * math.tan(math.radians(30))) + 3.8 * 1.9 * math.tan(math.radians(30)) / 2.0, 6, "a rectangle and the gable's triangle")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # Split under the roof: both parts are fitted under it; merged again: one wall under both faces.
        guid = east.GlobalId
        cs.apply([{"tool": "split_wall", "id": guid, "at": 2}])
        part = cs.refs["new-6"]
        for w in (east, part):
            self.assertEqual((len(cs.wall_clips(w)), self.connected(w)), (1, [("IfcRelConnectsElements", "R")]), w.Name)
            self.assertAlmostEqual(cs.wall_frame(w)["height"], ridge, 6)
        cs.apply([{"tool": "merge_walls", "ids": [guid, "new-6"]}])
        self.assertEqual((len(cs.wall_clips(east)), self.connected(east)), (2, [("IfcRelConnectsElements", "R")]))
        self.assertAlmostEqual(cs.wall_frame(east)["height"], ridge, 6)
        # Mirrored on its own axis and moved half a metre in: fitted under the roof again.
        cs.apply([{"tool": "mirror_elements", "ids": [guid], "start": [6, 0], "end": [6, 4]}])
        self.assertEqual(len(cs.wall_clips(east)), 2)
        cs.apply([{"tool": "edit_element", "id": guid, "start": [5.5, 0], "end": [5.5, 4]}])
        self.assertEqual((len(cs.wall_clips(east)), self.connected(east)), (2, [("IfcRelConnectsElements", "R")]))
        v = ifcopenshell.geom.create_shape(settings, east).geometry.verts
        self.assertAlmostEqual(max(v[2::3]), ridge, 4)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # A height of its own keeps the cut (1.118.0, tests/test_cut_walls.py); with uncut the cut and the connection go, and a note says so.
        cs.apply([{"tool": "edit_element", "id": guid, "height": 3.0}])
        self.assertEqual((len(cs.wall_clips(east)), self.connected(east), cs.wall_frame(east)["height"]), (2, [("IfcRelConnectsElements", "R")], 3.0))
        cs.apply([{"tool": "edit_element", "id": guid, "uncut": True}])
        rep, item = cs.body_item(east)
        self.assertEqual((rep.RepresentationType, item.is_a(), self.connected(east)), ("SweptSolid", "IfcExtrudedAreaSolid", []))
        self.assertTrue(any("no longer follows roof" in n for n in cs.notes), cs.notes)
        # Refused: a wall beside the roof, one the roof comes down to, and one whose window would reach above the underside.
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Vind", "elevation": 2.6}], "grid": None},
                  wall([10, 0], [12, 0], "X1"), wall([1, 0], [3, 0], "X2", "Vind"), wall([3, 0.5], [3, 3.5], "X3", height=3.6),
                  {"tool": "create_opening", "wall_id": "new-9", "offset": 0.1, "width": 0.4, "height": 0.9, "sill": 2.5, "fill": "window", "name": "F1"}])
        for ref, words in (("new-7", "does not stand under"), ("new-8", "comes down"), ("new-9", "reach above")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "extend_walls", "ids": [ref], "to": "new-5"}])
                self.assertIn(words, str(caught.exception))

    def test_wall_base(self):
        """create_wall's base (1.29.0, catalogue 1.25.0): a basement wall that stands on the underside of the slab whose top is the
        storey, with a footing under it there; a base beyond 20 m is refused."""
        import ifcopenshell.geom
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Källare", "elevation": -2.6}], "grid": None},
                  {"tool": "create_wall", "storey": "Källare", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "K1", "base": -0.1},
                  {"tool": "create_footings", "ids": ["new-1"], "width": 0.6, "depth": 0.2, "name": None}])
        w = cs.refs["new-1"]
        f = cs.wall_frame(w)
        self.assertAlmostEqual(f["base"], -0.1, 9)
        self.assertAlmostEqual(f["height"], 2.7, 9)
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        zs = ifcopenshell.geom.create_shape(settings, w).geometry.verts[2::3]
        self.assertEqual((round(min(zs), 6), round(max(zs), 6)), (-2.7, 0.0), "from the slab's underside up 2.7 m")
        zs = ifcopenshell.geom.create_shape(settings, cs.refs["new-2"]).geometry.verts[2::3]
        self.assertEqual((round(min(zs), 6), round(max(zs), 6)), (-2.9, -2.7), "the footing under the wall's base")
        self.assertAlmostEqual(cs.qto_wall(w)["Height"][1], 2.7, 9)
        cs.apply([{"tool": "edit_element", "id": "new-1", "end": [8, 0]}])
        self.assertAlmostEqual(cs.wall_frame(w)["base"], -0.1, 9, "an edit keeps the base")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_wall", "storey": "Källare", "start": [0, 2], "end": [6, 2], "thickness": 0.2, "height": 2.7, "name": None, "base": 25}])
        self.assertIn("base must be", str(caught.exception))

    def test_footings(self):
        import ifcopenshell.geom
        model, cs = self.house({"tool": "create_footings", "ids": ["new-1", "new-4"], "width": 0.6, "depth": 0.4, "name": "Grund"})
        footings = [cs.refs["new-5"], cs.refs["new-6"]]
        self.assertEqual([(f.is_a(), f.PredefinedType, f.Name, cs.container(f).Name) for f in footings], [("IfcFooting", "STRIP_FOOTING", "Grund", "Plan 1")] * 2)
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        boxes = []
        for f in footings:
            v = ifcopenshell.geom.create_shape(settings, f).geometry.verts
            xs, ys, zs = v[0::3], v[1::3], v[2::3]
            boxes.append([round(x, 6) for x in (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))])
        self.assertEqual(boxes, [[0.0, 6.0, -0.3, 0.3, -0.4, 0.0], [14.0, 18.0, 4.7, 5.3, -0.4, 0.0]], "under each wall, centred, its top at the wall's base")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        for ids, words in ((["new-2"], "not a wall"), (["new-1", "new-1"], "twice")):
            with self.subTest(words=words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "create_footings", "ids": ids, "width": 0.6, "depth": 0.4, "name": None}])
                self.assertIn(words, str(caught.exception))

    def test_typed_footings_joined(self):
        """A footing type with a rectangular profile under a rectangle of walls with a wall across it (1.28.0, catalogue 1.24.0)."""
        import ifcopenshell.geom
        model = base_model()
        cs = core.ChangeSet(model)
        wall = lambda a, b: {"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.5, "name": None}
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  wall([0, 0], [6, 0]), wall([6, 0], [6, 4]), wall([6, 4], [0, 4]), wall([0, 4], [0, 0]), wall([3, 0], [3, 4]),
                  {"tool": "define_type", "kind": "footing", "name": "F60", "layers": None, "predefined_type": None, "material": "Betong",
                   "material_category": "concrete", "profile": {"profile": "rectangle", "x": 0.6, "y": 0.4}},
                  {"tool": "create_footings", "ids": ["new-1", "new-2", "new-3", "new-4", "new-5"], "width": None, "depth": None, "name": "Grund", "type": "new-6"}])
        footings = [cs.refs["new-%d" % i] for i in range(7, 12)]
        typ = cs.refs["new-6"]
        self.assertTrue(all(f.IsTypedBy[0].RelatingType == typ and f.PredefinedType == "STRIP_FOOTING" for f in footings))
        usages = [a.RelatingMaterial for f in footings for a in f.HasAssociations if a.is_a("IfcRelAssociatesMaterial")]
        self.assertEqual([u.is_a() for u in usages], ["IfcMaterialProfileSetUsage"] * 5)
        self.assertTrue(all(any(r.RepresentationIdentifier == "Axis" for r in f.Representation.Representations) for f in footings))
        settings = ifcopenshell.geom.settings()
        settings.set("use-world-coords", True)
        boxes = []
        for f in footings:
            v = ifcopenshell.geom.create_shape(settings, f).geometry.verts
            xs, ys, zs = v[0::3], v[1::3], v[2::3]
            boxes.append([round(x, 6) for x in (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))])
        self.assertEqual(boxes, [[-0.3, 6.3, -0.3, 0.3, -0.4, 0.0], [5.7, 6.3, 0.3, 3.7, -0.4, 0.0], [-0.3, 6.3, 3.7, 4.3, -0.4, 0.0],
                                 [-0.3, 0.3, 0.3, 3.7, -0.4, 0.0], [2.7, 3.3, 0.3, 3.7, -0.4, 0.0]],
                         "the longer footings reach past the corners, the others and the one across stop at their sides")
        joints = sorted((r.RelatingElement.id(), r.RelatedElement.id(), r.RelatingConnectionType, r.RelatedConnectionType)
                        for r in model.by_type("IfcRelConnectsPathElements") if r.RelatingElement.is_a("IfcFooting"))
        ids = [f.id() for f in footings]
        self.assertEqual(len(joints), 6, joints)
        self.assertEqual(sum(1 for j in joints if j[3] == "ATPATH"), 2, "the one across abuts at both ends")
        self.assertIn((ids[0], ids[1], "ATEND", "ATSTART"), joints)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_footings", "ids": ["new-1"], "width": 0.5, "depth": None, "name": None, "type": "new-6"}])
        self.assertIn("differs", str(caught.exception))
        cs.apply([{"tool": "define_type", "kind": "footing", "name": "F0", "layers": None, "predefined_type": None, "material": None, "material_category": None}])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_footings", "ids": ["new-1"], "width": None, "depth": None, "name": None, "type": "new-12"}])
        self.assertIn("no rectangular profile", str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class FillTypeTest(unittest.TestCase):
    """edit_fill_type (1.12.0): a door's and a window's lining and panels."""

    @staticmethod
    def house(schema="IFC4X3_ADD2"):
        """A wall 0.3 m thick (new-2) with a door type D1 (new-1), one door at the wall's left face and one at its right, and a window
        type F1 (new-5) with one window."""
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "define_type", "kind": "door", "name": "D1", "layers": None, "operation": "SINGLE_SWING_LEFT", "width": 1, "height": 2.1, "lining_depth": 0.08},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [8, 0], "thickness": 0.3, "height": 3, "name": "W1"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "type": "new-1", "name": "Left"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 3, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "type": "new-1", "side": "right", "name": "Right"},
                  {"tool": "define_type", "kind": "window", "name": "F1", "layers": None, "partitioning": "SINGLE_PANEL", "width": 1.2, "height": 1.2, "lining_depth": 0.1},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 5, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "type": "new-5", "name": "Window"}])
        return model, cs

    @staticmethod
    def y_of(cs, e):
        """The door's or window's y in its opening's placement, in metres."""
        return round(float(e.ObjectPlacement.RelativePlacement.Location.Coordinates[1]) * cs.scale, 6)

    def test_door(self):
        import ifcopenshell.util.element as el
        model, cs = self.house()
        t = model.by_type("IfcDoorType")[0]
        guid, body = t.GlobalId, [r for r in t.RepresentationMaps if r.MappedRepresentation.RepresentationIdentifier == "Body"][0]
        doors = {d.Name: d for d in model.by_type("IfcDoor")}
        self.assertEqual((self.y_of(cs, doors["Left"]), self.y_of(cs, doors["Right"])), (0.07, -0.07), "flush with the faces: 0.15 - 0.08")
        facts = cs.fill_type_facts(t)
        self.assertEqual((facts["kind"], facts["operation"], facts["occurrences"]), ("door", "SINGLE_SWING_LEFT", 2))
        self.assertAlmostEqual(facts["lining_depth"], 0.08)
        self.assertAlmostEqual(facts["lining_thickness"], CS.LINING)
        self.assertAlmostEqual(facts["frame_depth"], CS.PANEL)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_fill_type", "type": guid, "operation": "DOUBLE_DOOR_SINGLE_SWING", "lining_depth": 0.12, "lining_thickness": 0.06, "frame_depth": 0.05}])
        t = model.by_guid(guid)
        self.assertEqual(t.OperationType, "DOUBLE_DOOR_SINGLE_SWING")
        maps = [r for r in t.RepresentationMaps if r.MappedRepresentation.RepresentationIdentifier == "Body"]
        self.assertEqual(maps, [body], "the same Body map, which the doors map")
        lining = el.get_pset(t, "Pset_DoorLiningProperties")
        self.assertAlmostEqual(lining["LiningDepth"], 0.12)
        self.assertAlmostEqual(lining["LiningThickness"], 0.06)
        self.assertEqual(len([p for p in (t.HasPropertySets or ()) if p.Name == "Pset_DoorLiningProperties"]), 1, "one lining set, not two")
        facts = cs.fill_type_facts(t)
        self.assertAlmostEqual(facts["frame_depth"], 0.05)
        self.assertEqual((facts["width"], facts["height"]), (1.0, 2.1))
        doors = {d.Name: d for d in model.by_type("IfcDoor")}
        self.assertEqual((self.y_of(cs, doors["Left"]), self.y_of(cs, doors["Right"])), (0.03, -0.03), "still flush with the faces: 0.15 - 0.12")
        self.assertEqual(len(doors), 2)
        self.assertTrue(any("follow" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # Only what is given changes.
        cs.apply([{"tool": "edit_fill_type", "type": guid, "lining_thickness": 0.04}])
        facts = cs.fill_type_facts(model.by_guid(guid))
        self.assertEqual(facts["operation"], "DOUBLE_DOOR_SINGLE_SWING")
        self.assertAlmostEqual(facts["lining_depth"], 0.12)
        self.assertAlmostEqual(facts["lining_thickness"], 0.04)

    def test_window_ifc4(self):
        model, cs = self.house("IFC4")
        t = model.by_type("IfcWindowType")[0]
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_fill_type", "type": t.GlobalId, "partitioning": "DOUBLE_PANEL_VERTICAL", "lining_depth": 0.15}])
        self.assertEqual(t.PartitioningType, "DOUBLE_PANEL_VERTICAL")
        linings = [p for p in t.HasPropertySets if p.is_a("IfcWindowLiningProperties")]
        self.assertEqual(len(linings), 1, "the definition written anew")
        self.assertEqual(len(model.by_type("IfcWindowLiningProperties")), 1, "the old one removed")
        self.assertAlmostEqual(float(linings[0].LiningDepth), 0.15)
        self.assertAlmostEqual(float(linings[0].FirstMullionOffset), 0.5, msg="the mullion in the middle")
        self.assertEqual(self.y_of(cs, model.by_type("IfcWindow")[0]), 0.0, "flush: 0.15 - 0.15")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        model, cs = self.house()
        door, window = model.by_type("IfcDoorType")[0], model.by_type("IfcWindowType")[0]
        cases = [({"type": door.GlobalId, "partitioning": "SINGLE_PANEL"}, "takes operation"),
                 ({"type": window.GlobalId, "operation": "SINGLE_SWING_LEFT"}, "takes partitioning"),
                 ({"type": door.GlobalId}, "nothing to change"),
                 ({"type": door.GlobalId, "lining_depth": 0.1, "width": 1.2, "height": 2.1}, "its size from"),
                 ({"type": door.GlobalId, "frame_depth": 0.2, "lining_depth": 0.1}, "frame_depth"),
                 ({"type": door.GlobalId, "lining_thickness": 0.6}, "lining_thickness"),
                 ({"type": model.by_type("IfcWall")[0].GlobalId, "lining_depth": 0.1}, "door or window type")]
        for args, words in cases:
            with self.assertRaises(core.ModelOpsError, msg=str(args)) as caught:
                core.ChangeSet(model).apply([dict(args, tool="edit_fill_type")])
            self.assertIn(words, str(caught.exception))

    def test_type_without_doors(self):
        """A type defined in another change set without occurrences takes its size from width and height."""
        model, cs = self.house()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "define_type", "kind": "door", "name": "D2", "layers": None, "operation": "SINGLE_SWING_RIGHT", "width": 0.9, "height": 2.1}])
        guid = cs.refs["new-1"].GlobalId
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(model).apply([{"tool": "edit_fill_type", "type": guid, "lining_depth": 0.1}])
        self.assertIn("give width and height", str(caught.exception))
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_fill_type", "type": guid, "lining_depth": 0.1, "width": 0.9, "height": 2.1}])
        self.assertAlmostEqual(cs.fill_type_facts(model.by_guid(guid))["lining_depth"], 0.1)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class CurtainTransomTest(unittest.TestCase):
    """define_type curtain_wall with transom_width and transom_depth (1.24.0): a second IfcMemberType MULLION of the name, with
    ElementType TRANSOM and its own profile, types the transoms, which are as wide and deep as it says."""

    TYPE = {"tool": "define_type", "kind": "curtain_wall", "name": "CW1", "layers": None, "predefined_type": None, "member_width": 0.06,
            "member_depth": 0.15, "transom_width": 0.1, "transom_depth": 0.12, "panel_thickness": 0.03}

    @staticmethod
    def wall(type_ref, name="Facade 1"):
        return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcCurtainWall", "predefined_type": None, "object_type": None,
                "name": name, "type": type_ref, "curtain": {"start": [0, 0], "end": [6, 0], "height": 3, "base": 0, "bays": 3,
                                                           "bay_width": None, "rows": 2, "row_height": None}}

    def build(self, type_op, *more):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}, type_op,
                  self.wall("new-1")] + list(more))
        return model, cs

    @staticmethod
    def parts(e):
        return [o for rel in (e.IsDecomposedBy or ()) for o in rel.RelatedObjects]

    @staticmethod
    def type_of(e):
        import ifcopenshell.util.element
        return ifcopenshell.util.element.get_type(e)

    def test_own_type_and_sizes(self):
        import ifcopenshell.util.element
        model, cs = self.build(dict(self.TYPE))
        members = sorted(model.by_type("IfcMemberType"), key=lambda t: str(t.ElementType or ""))
        self.assertEqual([(t.Name, t.PredefinedType, t.ElementType) for t in members], [("CW1", "MULLION", None), ("CW1", "MULLION", "TRANSOM")])
        mullion_type, transom_type = members
        profile = ifcopenshell.util.element.get_material(transom_type).MaterialProfiles[0].Profile
        self.assertEqual((round(profile.XDim, 6), round(profile.YDim, 6)), (0.1, 0.12))
        parts = self.parts(cs.refs["new-2"])
        mullions = [p for p in parts if p.is_a("IfcMember") and "Mullion" in p.Name]
        transoms = [p for p in parts if p.is_a("IfcMember") and "Transom" in p.Name]
        self.assertEqual((len(mullions), len(transoms)), (4, 9))
        self.assertTrue(all(self.type_of(m) == mullion_type for m in mullions))
        self.assertTrue(all(self.type_of(t) == transom_type for t in transoms))
        usage = ifcopenshell.util.element.get_material(transoms[0], should_skip_usage=False)
        self.assertEqual(usage.ForProfileSet, ifcopenshell.util.element.get_material(transom_type))
        # The rows are spaced by the transoms' width: (3 - 0.1) / 2 between their centre lines, a panel 1.35 high between them.
        panels = [p for p in parts if p.is_a("IfcPlate")]
        self.assertEqual(len(panels), 6)
        zs = sorted({round(t.ObjectPlacement.RelativePlacement.Location.Coordinates[2], 6) for t in transoms})
        self.assertEqual(zs, [0.05, 1.5, 2.95])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_same_sizes_one_member_type(self):
        op = dict(self.TYPE, transom_width=None, transom_depth=None)
        model, cs = self.build(op)
        [member] = model.by_type("IfcMemberType")
        self.assertIsNone(member.ElementType)
        self.assertTrue(all(self.type_of(p) == member for p in self.parts(cs.refs["new-2"]) if p.is_a("IfcMember")))

    def test_read_back_from_the_file(self):
        """A later change set finds the transom type by its ElementType and its sizes by its profile."""
        model, cs = self.build(dict(self.TYPE))
        cw_type = cs.refs["new-1"]
        cs2 = core.ChangeSet(model)
        cs2.apply([self.wall(cw_type.GlobalId, "Facade 2")])
        transom_type = next(t for t in model.by_type("IfcMemberType") if t.ElementType == "TRANSOM")
        transoms = [p for p in self.parts(cs2.refs["new-1"]) if p.is_a("IfcMember") and "Transom" in p.Name]
        self.assertTrue(transoms and all(self.type_of(t) == transom_type for t in transoms))
        zs = sorted({round(t.ObjectPlacement.RelativePlacement.Location.Coordinates[2], 6) for t in transoms})
        self.assertEqual(zs, [0.05, 1.5, 2.95])

    def test_refused(self):
        cases = {"transom_width must be 0.02 to 0.5 m": dict(self.TYPE, transom_width=0.6),
                 "less than member_depth and transom_depth": dict(self.TYPE, transom_depth=0.03)}
        for words, op in cases.items():
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    self.build(op)
                self.assertIn(words, str(caught.exception))


@contextlib.contextmanager
def removed_instances_refused():
    """IfcOpenShell 0.9.1 refuses to read an instance once it is removed ("Trying to access deleted instance reference"), where
    0.9.0 still answers: while this lasts, its id() and is_a() refuse as well, so that a step that reads what it removed fails."""
    import ifcopenshell
    cls, gone = ifcopenshell.entity_instance, set()
    ident, kind, remove = cls.id, cls.is_a, ifcopenshell.file.remove
    saved = {name: cls.__dict__[name] for name in ("id", "is_a")}  # SWIG's method descriptors, put back as they were

    def check(inst):
        if inst.identity() in gone:
            raise RuntimeError("Trying to access deleted instance reference")

    def strict_id(inst):
        check(inst)
        return ident(inst)

    def strict_is_a(inst, *args):
        check(inst)
        return kind(inst, *args)

    def strict_remove(model, inst):
        key = inst.identity()
        out = remove(model, inst)
        gone.add(key)
        return out
    cls.id, cls.is_a, ifcopenshell.file.remove = strict_id, strict_is_a, strict_remove
    try:
        yield
    finally:
        for name, method in saved.items():
            setattr(cls, name, method)
        ifcopenshell.file.remove = remove


def rule_errors(model):
    """The findings of IfcOpenShell's check of the model with the schema's EXPRESS rules, which IfcOpenShell runs with pytest's
    assertion rewriting (without pytest the schema alone is checked)."""
    import ifcopenshell.validate
    import warnings
    logger = ifcopenshell.validate.json_logger()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ResourceWarning)
        ifcopenshell.validate.validate(model, logger, express_rules=importlib.util.find_spec("_pytest") is not None)
    return [x for x in logger.statements if isinstance(x, dict) and x.get("level", "error") == "error"]


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ChangeClassTest(unittest.TestCase):
    """change_class (1.30.0, catalogue 1.26.0): an element gets another class in place, keeping its STEP id, GlobalId and
    relationships; its type follows as IFC 4.3 requires; the standard sets of the old class move to the new one's or are noted."""
    STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}

    @staticmethod
    def column(name, at, type_ref=None):
        shape = {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 2.5} if type_ref is None else {"profile": "type", "depth": 2.5}
        return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": name, "at": at, "type": type_ref, "shape": shape}

    def test_proxy_made_a_door(self):
        """The phase's own case: a proxy is made a door, user-defined TRANSOM, keeping its ids, place and storey; its proxy set's
        Reference and Status go to Pset_DoorCommon and LoadBearing, which a door has no place for, is noted."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY, self.column("Testy", [1, 1])])
        e = cs.refs["new-1"]
        guid, step_id, shape, placement = e.GlobalId, e.id(), e.Representation.id(), e.ObjectPlacement.id()
        cs.apply([{"tool": "change_class", "ids": ["new-1"], "ifc_class": "IfcBuildingElementProxy"},
                  {"tool": "set_properties", "ids": [guid], "pset": "Pset_BuildingElementProxyCommon",
                   "properties": {"Reference": "R1", "LoadBearing": False, "Status": "EXISTING"}},
                  {"tool": "set_properties", "ids": [guid], "pset": "SE-ACME-42_Notes", "properties": {"Note": "kept"}}])
        self.assertTrue(any("Qto_ColumnBaseQuantities is not a quantity set of IfcBuildingElementProxy" in n for n in cs.notes), cs.notes)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "change_class", "ids": [guid], "ifc_class": "IfcDoor", "object_type": "TRANSOM"}])
        door = model.by_guid(guid)
        self.assertEqual((door.is_a(), door.id(), door.GlobalId), ("IfcDoor", step_id, guid), "the STEP id and the GlobalId kept")
        self.assertEqual(model.by_id(step_id), door)
        self.assertEqual((door.PredefinedType, door.ObjectType), ("USERDEFINED", "TRANSOM"))
        self.assertEqual((door.Representation.id(), door.ObjectPlacement.id(), el.get_container(door).Name), (shape, placement, "Plan 1"))
        psets = el.get_psets(door)
        self.assertNotIn("Pset_BuildingElementProxyCommon", psets)
        self.assertEqual((psets["Pset_DoorCommon"]["Reference"], psets["Pset_DoorCommon"]["Status"]), ("R1", ["EXISTING"]))
        self.assertEqual(psets["SE-ACME-42_Notes"]["Note"], "kept", "a set of the model's own stays")
        self.assertTrue(any("Reference, Status moved to Pset_DoorCommon" in n and "LoadBearing=False left out" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.changed[step_id]["ifc_class"], "IfcDoor")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_type_follows_or_detaches(self):
        """A type changes its class with its occurrences when the step names them all, keeping its ids and taking the
        predefined_type; with one of them only the step is refused, and detach takes that one off its type."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY, {"tool": "define_type", "kind": "column", "name": "K1", "layers": None, "material": "Steel", "profile": {"profile": "rectangle", "x": 0.3, "y": 0.3}},
                  self.column("A", [0, 0], "new-1"), self.column("B", [3, 0], "new-1"),
                  {"tool": "define_type", "kind": "column", "name": "K2", "layers": None, "material": "Timber", "profile": {"profile": "rectangle", "x": 0.2, "y": 0.2}},
                  self.column("C", [6, 0], "new-4"), self.column("D", [9, 0], "new-4")])
        t, a, b = cs.refs["new-1"], cs.refs["new-2"], cs.refs["new-3"]
        tid, tguid = t.id(), t.GlobalId
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "change_class", "ids": [a.GlobalId], "ifc_class": "IfcMember"}])
        self.assertIn("types 1 more elements that the step does not name (#%d)" % b.id(), str(caught.exception))
        cs.apply([{"tool": "change_class", "ids": ["new-2", "new-3"], "ifc_class": "IfcMember", "predefined_type": "BRACE"}])
        t = model.by_id(tid)
        self.assertEqual((t.is_a(), t.GlobalId, t.PredefinedType), ("IfcMemberType", tguid, "BRACE"), "the type changed with them, its ids kept")
        for e in (cs.refs["new-2"], cs.refs["new-3"]):
            self.assertEqual((e.is_a(), el.get_type(e), e.PredefinedType), ("IfcMember", t, None), "the type gives the PredefinedType")
        self.assertEqual(el.get_material(cs.refs["new-1"]).is_a(), "IfcMaterialProfileSet", "the type's profile set stays")
        # One of two: detached, keeping its material, and the other stays a column of K2.
        c, d = cs.refs["new-5"], cs.refs["new-6"]
        first, second = c.GlobalId, d.GlobalId
        cs.apply([{"tool": "change_class", "ids": [first], "ifc_class": "IfcBeam", "detach": True}])
        c = model.by_guid(first)
        self.assertEqual((c.is_a(), el.get_type(c)), ("IfcBeam", None))
        self.assertEqual([m.Material.Name for m in el.get_material(c).ForProfileSet.MaterialProfiles], ["Timber"], "its usage of the profile set stays")
        self.assertEqual((d.is_a(), el.get_type(d).Name), ("IfcColumn", "K2"))
        # The last one of the type too: the type stays a column type, with nothing of it.
        k2 = el.get_type(d)
        cs.apply([{"tool": "change_class", "ids": [second], "ifc_class": "IfcBeam", "detach": True}])
        d = model.by_guid(second)
        self.assertEqual((d.is_a(), el.get_type(d), k2.is_a(), k2.Name, len(el.get_types(k2))), ("IfcBeam", None, "IfcColumnType", "K2", 0))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_doors_made_windows(self):
        """Doors whose shape is their type's: one alone cannot leave the type, both make the door type a window type, which keeps
        its maps; what a window type has no place for is noted, and the windows still fill their openings."""
        import ifcopenshell.util.element as el
        model, cs = FillTypeTest.house()
        left, right = sorted(model.by_type("IfcDoor"), key=lambda d: d.Name)
        doors = [left.id(), right.id()]  # read before the change: reclass removes the instances
        for detach, words in ((None, "name them all"), (True, "has its shape from its type")):
            with self.subTest(detach=detach):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "change_class", "ids": [left.GlobalId], "ifc_class": "IfcWindow", "detach": detach}])
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "change_class", "ids": [left.GlobalId, right.GlobalId], "ifc_class": "IfcWindow", "detach": True}])
        self.assertIn("leave detach out", str(caught.exception))
        t = model.by_type("IfcDoorType")[0]
        tid, maps = t.id(), [m.id() for m in t.RepresentationMaps]
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "change_class", "ids": [left.GlobalId, right.GlobalId], "ifc_class": "IfcWindow"}])
        t = model.by_id(tid)
        self.assertEqual((t.is_a(), [m.id() for m in t.RepresentationMaps], t.PartitioningType), ("IfcWindowType", maps, "NOTDEFINED"))
        windows = [model.by_id(i) for i in doors]
        self.assertTrue(all(w.is_a("IfcWindow") and w.FillsVoids and el.get_type(w) == t for w in windows))
        self.assertFalse([p for p in t.HasPropertySets if p.Name.startswith("Pset_Door")], "no door sets on a window type")
        self.assertTrue(any("Pset_DoorLiningProperties is not a set of IfcWindowType: LiningDepth" in n and "moved to Pset_WindowLiningProperties" in n
                            and "ThresholdDepth=0.08" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_wall_made_a_slab(self):
        """A wall made a slab keeps its joins and layers; Pset_WallCommon's properties go to Pset_SlabCommon."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY, {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 2.5},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 3], "thickness": 0.2, "height": 2.5},
                  {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60", "ExtendToStructure": True}}])
        wall = cs.refs["new-1"]
        wid = wall.id()
        joins = [r.id() for r in model.by_type("IfcRelConnectsPathElements")]
        cs.apply([{"tool": "change_class", "ids": [wall.GlobalId], "ifc_class": "IfcSlab", "predefined_type": "FLOOR"}])
        slab = model.by_id(wid)
        self.assertEqual((slab.is_a(), slab.PredefinedType), ("IfcSlab", "FLOOR"))
        self.assertEqual([r.id() for r in model.by_type("IfcRelConnectsPathElements")], joins)
        self.assertTrue(all(r.RelatingElement.id() == wid or r.RelatedElement.id() == wid for r in model.by_type("IfcRelConnectsPathElements")))
        self.assertEqual(el.get_psets(slab)["Pset_SlabCommon"]["FireRating"], "EI 60")
        self.assertTrue(any("ExtendToStructure=True left out" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY, self.column("A", [0, 0])])
        storey = model.by_type("IfcBuildingStorey")[0].GlobalId
        for op, words in (({"ifc_class": "IfcElement"}, "abstract"),
                          ({"ifc_class": "IfcOpeningElement"}, "not a building element"),
                          ({"ifc_class": "IfcSpace"}, "not a building element"),
                          ({"ifc_class": "IfcDoorType"}, "not a building element"),
                          ({"ifc_class": "IfcDor"}, "near: IfcDoor"),
                          ({"ifc_class": "IfcDoor", "predefined_type": "WINDOW"}, "is not a PredefinedType of IfcDoor"),
                          ({"ifc_class": "IfcDoor", "predefined_type": "DOOR", "object_type": "X"}, "goes with predefined_type USERDEFINED"),
                          ({"ifc_class": "IfcDoor", "predefined_type": "USERDEFINED"}, "needs object_type"),
                          ({"ifc_class": "IfcDoor", "ids": [storey]}, "is not a building element")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "change_class", "ids": ["new-1"]}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(cs.refs["new-1"].is_a(), "IfcColumn", "nothing changed")

    def test_ifc2x3(self):
        """IFC2X3's door has no PredefinedType: the user-defined name goes to ObjectType alone, with a note."""
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY, self.column("A", [0, 0]),
                  {"tool": "change_class", "ids": ["new-1"], "ifc_class": "IfcDoor", "object_type": "TRANSOM"}])
        door = cs.refs["new-1"]
        self.assertEqual((door.is_a(), door.ObjectType), ("IfcDoor", "TRANSOM"))
        self.assertTrue(any("IfcDoor has no PredefinedType in IFC2X3" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class PsetTemplateTest(unittest.TestCase):
    """define_pset_template (1.30.0, catalogue 1.26.0): a property set template of the project's own in its project library, which
    set_properties checks the set against and relates it to; changed in place by its name."""
    ROOM = {"tool": "define_pset_template", "name": "SE-ACME-42_Cleaning", "applicable_entity": ["IfcSpace"], "description": "Cleaning",
            "properties": [{"name": "CleaningClass", "values": ["A", "B", "C"]},
                           {"name": "VisitsPerWeek", "measure": "IfcCountMeasure", "description": "How often"},
                           {"name": "CeilingHeight", "measure": "IfcPositiveLengthMeasure"},
                           {"name": "Wet", "measure": "IfcBoolean"}]}

    def test_a_template_fills_a_property(self):
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(GroupTest.BASE + [self.ROOM])
        t = model.by_type("IfcPropertySetTemplate")[0]
        self.assertEqual((t.Name, t.TemplateType, t.ApplicableEntity), ("SE-ACME-42_Cleaning", "PSET_TYPEDRIVENOVERRIDE", "IfcSpace"))
        q = {x.Name: x for x in t.HasPropertyTemplates}
        self.assertEqual([(x.TemplateType, x.PrimaryMeasureType) for x in q.values()],
                         [("P_ENUMERATEDVALUE", "IfcLabel"), ("P_SINGLEVALUE", "IfcCountMeasure"), ("P_SINGLEVALUE", "IfcPositiveLengthMeasure"), ("P_SINGLEVALUE", "IfcBoolean")])
        enumeration = q["CleaningClass"].Enumerators
        self.assertEqual([v.wrappedValue for v in enumeration.EnumerationValues], ["A", "B", "C"])
        library = [r.RelatingContext for r in t.HasContext]
        self.assertEqual([x.is_a() for x in library], ["IfcProjectLibrary"])
        self.assertEqual([r.RelatingContext.is_a() for r in library[0].HasContext], ["IfcProject"], "the library declared to the project")
        self.assertIn(["IfcPropertySetTemplate", 1], cs.step_log[-2]["made"])
        kitchen = next(s for s in model.by_type("IfcSpace") if s.LongName == "Kök")
        cs.apply([{"tool": "set_properties", "ids": [kitchen.GlobalId], "pset": "se-acme-42_cleaning",
                   "properties": {"cleaningclass": "b", "VisitsPerWeek": 5, "CeilingHeight": "2,4", "Wet": "true"}}])
        pset = next(r.RelatingPropertyDefinition for r in kitchen.IsDefinedBy if r.RelatingPropertyDefinition.Name == "SE-ACME-42_Cleaning")
        values = {p.Name: p for p in pset.HasProperties}
        self.assertEqual(values["CleaningClass"].EnumerationReference, enumeration, "the template's own enumeration")
        self.assertEqual([v.wrappedValue for v in values["CleaningClass"].EnumerationValues], ["B"])
        self.assertEqual({k: v.NominalValue.is_a() for k, v in values.items() if k != "CleaningClass"},
                         {"VisitsPerWeek": "IfcCountMeasure", "CeilingHeight": "IfcPositiveLengthMeasure", "Wet": "IfcBoolean"}, "typed by the template")
        self.assertAlmostEqual(values["CeilingHeight"].NominalValue.wrappedValue, 2.4)
        self.assertEqual([(r.RelatingTemplate, list(r.RelatedPropertySets)) for r in pset.IsDefinedBy], [(t, [pset])], "IfcRelDefinesByTemplate")
        for props, words in (({"CeilingHeight": "2.4 m"}, "without its unit"), ({"CleaningClass": "D"}, "takes one of A, B, C"),
                             ({"VisitsPerWeek": 2.5}, "a whole number"), ({"CeilingHeight": 0}, "above zero"),
                             ({"Colour": "red"}, "add it to the template with define_pset_template")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "set_properties", "ids": [kitchen.GlobalId], "pset": "SE-ACME-42_Cleaning", "properties": props}])
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "set_properties", "ids": ["new-1"], "pset": "SE-ACME-42_Cleaning", "properties": {"Wet": False}}])
        self.assertIn("applies to IfcSpace", str(caught.exception))
        # In place: a property and a value added, the GlobalId kept; a measure that sets hold, and a value they may hold, stay.
        guid = t.GlobalId
        cs.apply([{"tool": "define_pset_template", "name": "SE-ACME-42_Cleaning", "applicable_entity": ["IfcSpace"],
                   "properties": [{"name": "CleaningClass", "values": ["A", "B", "C", "D"]}, {"name": "Remark", "measure": "IfcText"}]}])
        self.assertEqual((len(model.by_type("IfcPropertySetTemplate")), t.GlobalId, len(t.HasPropertyTemplates)), (1, guid, 5))
        self.assertEqual([v.wrappedValue for v in enumeration.EnumerationValues], ["A", "B", "C", "D"])
        for prop, words in (({"name": "VisitsPerWeek", "measure": "IfcReal"}, "keeps its measure"), ({"name": "CleaningClass", "values": ["A"]}, "values B, C, D stay")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "define_pset_template", "name": "SE-ACME-42_Cleaning", "properties": [prop]}])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        # The room deleted: the IfcRelDefinesByTemplate left without sets goes, the template stays in the library.
        cs.apply([{"tool": "delete_elements", "ids": [kitchen.GlobalId], "confirm": True}])
        self.assertEqual((model.by_type("IfcRelDefinesByTemplate"), len(model.by_type("IfcPropertySetTemplate"))), ((), 1))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_on_a_type_by_its_occurrences(self):
        """A template for IfcWall fits an IfcWallType, whether IfcOpenShell names the classes of a type's occurrences (0.9.0) or gives each
        with a predefined type (0.9.1)."""
        import collections
        import unittest.mock as mock
        model = base_model()
        wall_type = model.create_entity("IfcWallType", "0123456789abcdefghijkl", Name="W", PredefinedType="STANDARD")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "define_pset_template", "name": "SE-ACME-42_Paint", "applicable_entity": ["IfcWall"], "properties": [{"name": "Coats", "measure": "IfcInteger"}]}])
        template = model.by_type("IfcPropertySetTemplate")[0]
        row = collections.namedtuple("ApplicableOccurrence", "ifc_class predefined_type")
        for found in (["IfcWall"], [row("IfcWall", "")]):
            with self.subTest(found), mock.patch("ifcopenshell.util.type.get_applicable_entities", return_value=found):
                self.assertTrue(core._ChangeSet(model).template_fits(template, wall_type))

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        for op, words in ((dict(self.ROOM, name="Pset_Cleaning"), "buildingSMART's own"),
                          (dict(self.ROOM, applicable_entity=["IfcRoom"]), "not an object or type class"),
                          (dict(self.ROOM, applicable_entity=["IfcDoor/WINDOW"]), "not a PredefinedType of IfcDoor"),
                          (dict(self.ROOM, template_type="QTO_OCCURRENCEDRIVEN"), "template_type must be one of"),
                          (dict(self.ROOM, properties=[{"name": "A", "measure": "IfcLenghtMeasure"}]), "near: IfcLengthMeasure"),
                          (dict(self.ROOM, properties=[{"name": "A", "measure": "IfcReal", "values": ["1"]}]), "a list of values is of IfcLabel"),
                          (dict(self.ROOM, properties=[{"name": "A"}, {"name": "a"}]), "that no other property of the set has")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([op])
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(base_model("IFC2X3")).apply([self.ROOM])
        self.assertIn("IFC2X3 has no property set templates", str(caught.exception))
        self.assertEqual(model.by_type("IfcPropertySetTemplate"), ())

    def test_named_library(self):
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([dict(self.ROOM, library="ACME templates", template_type="PSET_OCCURRENCEDRIVEN", applicable_entity=None)])
        t = model.by_type("IfcPropertySetTemplate")[0]
        self.assertEqual(([r.RelatingContext.Name for r in t.HasContext], t.ApplicableEntity), (["ACME templates"], "IfcObject"))
        self.assertEqual(rule_errors(model), [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class AttributesTest(unittest.TestCase):
    """set_attributes (1.30.0, catalogue 1.26.0): Name, Description, LongName, ObjectType and Tag, each item its own, as a table
    brought back by GlobalId; "" clears, null keeps, and what an object does not have is refused."""

    def test_rows(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(GroupTest.BASE)
        wall, sink = cs.refs["new-1"], model.by_type("IfcSanitaryTerminal")[0]
        kitchen = next(s for s in model.by_type("IfcSpace") if s.LongName == "Kök")
        cs.apply([{"tool": "set_attributes", "items": [
            {"id": wall.GlobalId, "name": "YV1", "description": "Yttervägg", "object_type": "Bärande", "tag": "W-01"},
            {"id": kitchen.GlobalId, "name": "101", "long_name": "Kök och matplats", "description": None},
            {"id": sink.GlobalId, "description": "Diskho", "tag": ""}]}])
        self.assertEqual((wall.Name, wall.Description, wall.ObjectType, wall.Tag), ("YV1", "Yttervägg", "Bärande", "W-01"))
        self.assertEqual((kitchen.Name, kitchen.LongName), ("101", "Kök och matplats"))
        self.assertEqual((sink.Description, sink.Tag), ("Diskho", None), "\"\" clears")
        self.assertEqual(cs.step_log[-2]["changed"], sorted([wall.id(), kitchen.id(), sink.id()]))
        cs.apply([{"tool": "set_attributes", "items": [{"id": wall.GlobalId, "description": ""}]}])
        self.assertEqual((wall.Description, wall.Name), (None, "YV1"), "a field left out kept")
        cs.apply([{"tool": "change_class", "ids": [sink.GlobalId], "ifc_class": "IfcSanitaryTerminal", "object_type": "TROUGH"}])
        for item, words in (({"id": wall.GlobalId, "long_name": "x"}, "has no LongName"),
                            ({"id": kitchen.GlobalId, "tag": "x"}, "has no Tag; give it a property"),
                            ({"id": wall.GlobalId, "global_id": "x"}, "items[0] takes no field global_id; its fields are id, name"),
                            ({"id": wall.GlobalId, "name": "x" * 256}, "at most 255 characters"),
                            ({"id": wall.GlobalId}, "gives no attribute"),
                            ({"id": sink.GlobalId, "object_type": ""}, "cannot be cleared")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "set_attributes", "items": [item]}])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class AssemblyArrayRecessTest(unittest.TestCase):
    """create_assembly, remove_assembly, array_elements and create_opening's depth (1.31.0, catalogue 1.27.0; phase K3)."""
    STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}, {"name": "Plan 1", "elevation": 2.7}], "grid": None}
    INCH = 0.0254

    def floor(self, changeset_id=None):
        """The course's floor (section 083, which Bonsai makes with BBIM_Array): a joist of a typed 9 1/2" profile, the sheathing as a
        slab, the two an assembly, and the joist repeated ten times 16" apart (refs: type new-1, joist new-2, slab new-3, assembly
        new-4, copies new-5 to new-13)."""
        i = self.INCH
        model = base_model()
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([self.STOREY,
                  {"tool": "define_type", "kind": "beam", "name": "TJI 9 1/2", "predefined_type": "JOIST", "layers": None, "material": "Wood",
                   "profile": {"profile": "i", "x": 1.75 * i, "y": 9.5 * i, "wall": 0.375 * i, "flange": 1.375 * i, "fillet": None, "section": "TJI 9 1/2"}},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "Joist", "type": "new-1", "at": [0, 0.1], "z": -9.5 * i,
                   "shape": {"profile": "type", "depth": 4.4, "along": "x"}},
                  {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [4.4, 0], [4.4, 3.8], [0, 3.8]], "thickness": 0.75 * i, "name": "Sheathing"},
                  {"tool": "create_assembly", "ids": ["new-2", "new-3"], "name": "Floor assembly", "predefined_type": "BEAM_GRID", "type_name": "Floor 1"},
                  {"tool": "array_elements", "ids": ["new-2"], "count": 10, "dx": 0, "dy": 16 * i, "dz": 0}])
        return model, cs

    @staticmethod
    def world(e):
        return [round(c, 6) for c in core._cs_placement(e.ObjectPlacement)[3]]

    def test_floor(self):
        import ifcopenshell.util.element as el
        model, cs = self.floor("k3")
        self.assertEqual(cs.global_ids(), self.floor("k3")[1].global_ids(), "the same GlobalIds wherever the change set is applied")
        a, slab = cs.refs["new-4"], cs.refs["new-3"]
        joists = [cs.refs["new-2"]] + [cs.refs["new-%d" % n] for n in range(5, 14)]
        self.assertEqual((a.is_a(), a.PredefinedType, a.IsTypedBy[0].RelatingType.PredefinedType), ("IfcElementAssembly", None, "BEAM_GRID"), "the type's kind")
        self.assertEqual(cs.container(a).Name, "Plan 1")
        [rel] = a.IsDecomposedBy
        self.assertEqual([p.id() for p in rel.RelatedObjects], [x.id() for x in [joists[0], slab] + joists[1:]])
        for p in rel.RelatedObjects:
            self.assertEqual((p.ContainedInStructure, p.ObjectPlacement.PlacementRelTo), ((), a.ObjectPlacement), "a part stands in the storey through its whole")
        self.assertEqual([self.world(j)[1] for j in joists], [round(0.1 + k * 16 * self.INCH, 6) for k in range(10)], "16 inches apart")
        self.assertEqual({self.world(j)[2] for j in joists}, {round(2.7 - 9.5 * self.INCH, 6)})
        self.assertEqual(self.world(slab), [0.0, 0.0, 2.7], "the slab lies where it lay")
        self.assertEqual(len({j.GlobalId for j in joists}), 10)
        profile = joists[0].IsTypedBy[0].RelatingType.HasAssociations[0].RelatingMaterial.MaterialProfiles[0].Profile
        for j in joists:
            usage = el.get_material(j, should_skip_usage=False)
            self.assertEqual((j.IsTypedBy[0].RelatingType.Name, usage.is_a(), usage.ForProfileSet.MaterialProfiles[0].Profile), ("TJI 9 1/2", "IfcMaterialProfileSetUsage", profile))
            body = next(r for r in j.Representation.Representations if r.RepresentationIdentifier == "Body")
            self.assertEqual(body.Items[0].SweptArea, profile, "swept from the type's profile, not a copy of it")
        names = {p.Name for p in model.by_type("IfcPropertySet")} | {q.Name for q in model.by_type("IfcElementQuantity")}
        self.assertTrue(all(n.startswith(("Pset_", "Qto_")) for n in names), "nothing outside IFC: %s" % sorted(names))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # The course's other floor assemblies are copies; in IFC they share the assembly's type.
        cs.apply([{"tool": "copy_elements", "ids": ["new-4"], "dx": 4.4, "dy": 0, "dz": 0}])
        b = cs.refs["new-14"]
        self.assertEqual((b.IsTypedBy[0].RelatingType, len(b.IsDecomposedBy[0].RelatedObjects), cs.container(b).Name), (a.IsTypedBy[0].RelatingType, 11, "Plan 1"))
        self.assertEqual(sorted(self.world(p)[0] for p in b.IsDecomposedBy[0].RelatedObjects)[0], 4.4)
        self.assertEqual(len(model.by_type("IfcBeam")), 20)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # Dissolved, the parts are contained again where they lie; the type stays.
        cs.apply([{"tool": "remove_assembly", "ids": [a.GlobalId]}])
        self.assertEqual(len(model.by_type("IfcElementAssembly")), 1)
        self.assertEqual([(cs.container(j).Name, self.world(j)[1], j.Decomposes) for j in joists[:2]],
                         [("Plan 1", 0.1, ()), ("Plan 1", round(0.1 + 16 * self.INCH, 6), ())])
        self.assertEqual(joists[0].ObjectPlacement.PlacementRelTo, cs.storey("Plan 1").ObjectPlacement)
        self.assertEqual(len(model.by_type("IfcElementAssemblyType")), 1)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_array_refs_and_assembly(self):
        model = base_model()
        cs = core.ChangeSet(model)
        col = lambda name, at: {"tool": "create_element", "storey": "Plan 0", "ifc_class": "IfcColumn", "name": name, "at": at,  # noqa: E731
                                "shape": {"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 2.5}}
        cs.apply([self.STOREY, col("A", [0, 0]), col("B", [0, 3]), col("C", [9, 9]),
                  {"tool": "create_assembly", "ids": ["new-3"], "name": "Frame", "predefined_type": "RIGID_FRAME"},
                  {"tool": "array_elements", "ids": ["new-1", "new-2"], "count": 3, "dx": 2, "dy": 0, "dz": None, "assembly": "new-4"}])
        a = cs.refs["new-4"]
        self.assertEqual((a.PredefinedType, a.IsTypedBy), ("RIGID_FRAME", ()))
        made = [(cs.refs["new-%d" % n].Name, self.world(cs.refs["new-%d" % n])[:2]) for n in range(5, 9)]
        self.assertEqual(made, [("A", [2.0, 0.0]), ("B", [2.0, 3.0]), ("A", [4.0, 0.0]), ("B", [4.0, 3.0])], "the first copies first")
        self.assertEqual(len(a.IsDecomposedBy[0].RelatedObjects), 7, "C, the originals and their copies")
        self.assertEqual(self.world(cs.refs["new-1"])[:2], [0.0, 0.0])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        for op, words in (({"count": 1}, "from 2 to 200"), ({"count": 201}, "from 2 to 200"), ({"count": 2.5}, "whole number"),
                          ({"dx": 0}, "the step dx, dy, dz is 0"), ({"assembly": "new-1"}, "not an assembly"),
                          ({"count": 200, "ids": ["new-1", "new-2", "new-3"]}, "at most 500 copies")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "array_elements", "ids": ["new-1"], "count": 3, "dx": 1, "dy": 0, "dz": 0}, **op)])
                self.assertIn(words, str(caught.exception))

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY,
                  {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "C", "at": [0, 0], "shape": {"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 2.5}},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "name": "D", "at": [1, 0], "shape": {"profile": "rectangle", "x": 0.2, "y": 0.2, "depth": 2.5}},
                  {"tool": "create_assembly", "ids": ["new-3"], "name": "One"}])
        door = cs.refs["new-2"]
        opening = door.FillsVoids[0].RelatingOpeningElement
        for op, words in (({"ids": [door.id()]}, "doors and windows"),
                          ({"ids": [opening.id()]}, "not openings"), ({"ids": ["new-4", "new-3"]}, "remove_from_assembly first"),
                          ({"ids": ["new-1"], "predefined_type": "WALL"}, "not a PredefinedType"),
                          ({"ids": ["new-1"], "predefined_type": "USERDEFINED"}, "needs ObjectType")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_assembly"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcElementAssembly")), 1, "a refused step leaves no assembly behind")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "remove_assembly", "ids": ["new-1"]}])
        self.assertIn("not an assembly", str(caught.exception))
        # An assembly may be a part of another; dissolved, the outer one gives its parts back to the storey.
        cs.apply([{"tool": "create_assembly", "ids": ["new-5"], "name": "Outer"}])
        cs.apply([{"tool": "remove_assembly", "ids": ["new-6"]}])
        self.assertEqual((cs.refs["new-5"].ContainedInStructure[0].RelatingStructure.Name, cs.refs["new-3"].Decomposes[0].RelatingObject.Name), ("Plan 1", "One"))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_recess(self):
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY,
                  {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W"},
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 2, "height": 0.3, "sill": 2.4, "fill": None, "name": "Ledger", "depth": 0.05},
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 4, "width": 1, "height": 1, "sill": 1, "fill": None, "name": "Niche", "depth": 0.08, "side": "right"}])
        wall, left, right = cs.refs["new-1"], cs.refs["new-2"], cs.refs["new-3"]

        def across(o):  # the recess's extent across the wall, from its right face (y -0.1) to its left (0.1), in metres
            p = o.Representation.Representations[0].Items[0].SweptArea
            c = float(p.Position.Location.Coordinates[1])
            return round(c - p.YDim / 2, 6), round(c + p.YDim / 2, 6)
        self.assertEqual([(o.PredefinedType, o.VoidsElements[0].RelatingBuildingElement) for o in (left, right)], [("RECESS", wall)] * 2)
        self.assertEqual((across(left), across(right)), ((0.05, 0.12), (-0.12, -0.02)), "from the left face and the right one, past it as an opening is")
        q = el.get_psets(wall)["Qto_WallBaseQuantities"]
        self.assertEqual((q["NetSideArea"], round(q["NetVolume"], 6)), (18.0, round(3.6 - 2 * 0.3 * 0.05 - 1 * 1 * 0.08, 6)), "the side stays whole")
        cs.apply([{"tool": "edit_element", "id": "new-1", "thickness": 0.3}])
        self.assertEqual((across(left), across(right)), ((0.1, 0.17), (-0.17, -0.07)), "as deep as before, from the face it was cut from")
        cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 5, "dz": 0}])
        self.assertEqual(sorted(o.RelatedOpeningElement.PredefinedType for o in cs.refs["new-4"].HasOpenings), ["RECESS", "RECESS"])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        for op, words in (({"depth": 0.3}, "does not stop inside"), ({"depth": 0.05, "fill": "window"}, "holds no door or window"),
                          ({"depth": 0.05, "side": "up"}, "side is left or right")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 1, "sill": 0, "fill": None, "name": None}, **op)])
                self.assertIn(words, str(caught.exception))

    def test_ifc2x3(self):
        """IFC2X3 has IfcElementAssembly (PredefinedType required) but no IfcElementAssemblyType, and names a recess in ObjectType."""
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY,
                  {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W"},
                  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 2, "height": 0.3, "sill": 2.4, "fill": None, "name": None, "depth": 0.05},
                  {"tool": "create_element", "storey": "Plan 0", "ifc_class": "IfcBeam", "name": "B", "at": [0, 1], "z": 2.5, "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "depth": 4, "along": "x"}},
                  {"tool": "create_assembly", "ids": ["new-3"], "name": "Grid"},
                  {"tool": "array_elements", "ids": ["new-3"], "count": 2, "dx": 0, "dy": 0.6, "dz": 0}])
        self.assertEqual((cs.refs["new-2"].ObjectType, cs.refs["new-4"].PredefinedType, len(cs.refs["new-4"].IsDecomposedBy[0].RelatedObjects)), ("Recess", "NOTDEFINED", 2))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_assembly", "ids": ["new-1"], "type_name": "T"}])
        self.assertIn("IFC2X3 has no IfcElementAssemblyType", str(caught.exception))

    def test_walls_in_an_assembly_stay_the_storeys(self):
        """Four walls of a closed outline made parts of an assembly (a wall with its ledger) are still the storey's walls: the topology
        finds them closed, IsExternal is written on them as before, and create_spaces finds the room they enclose (1.32.0)."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        corners = [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]]
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Basement", "elevation": 0}], "grid": None}]
                 + [{"tool": "create_wall", "storey": "Basement", "start": a, "end": b, "thickness": 0.2, "height": 2.4, "name": "B%d" % i}
                    for i, (a, b) in enumerate(zip(corners, corners[1:]))]
                 + [{"tool": "create_opening", "wall_id": "new-1", "offset": 0.5, "width": 5, "height": 0.24, "sill": 2.1, "fill": None, "name": "Ledger", "depth": 0.05},
                    {"tool": "create_assembly", "ids": ["new-1", "new-2", "new-3", "new-4"], "name": "Wall with ledger"}])
        walls = [cs.refs["new-%d" % n] for n in range(1, 5)]
        self.assertEqual([w.ContainedInStructure for w in walls], [()] * 4, "parts of the assembly")
        [storey] = core.topology(model)
        self.assertEqual((storey["walls"], storey["dangles"], storey["closed"], len(storey["rooms"])), (4, [], True, 1))
        self.assertEqual([el.get_pset(w, "Pset_WallCommon", "IsExternal") for w in walls], [True] * 4)
        self.assertFalse([n for n in cs.notes if "IsExternal was left out" in n], cs.notes)
        cs.apply([{"tool": "edit_element", "id": "new-2", "height": 2.5},
                  {"tool": "create_spaces", "storey": "Basement", "rooms": [{"at": [3, 2], "name": "Store"}]}])
        self.assertFalse([n for n in cs.notes if "IsExternal was left out" in n], cs.notes)
        space = next(s for s in model.by_type("IfcSpace"))
        self.assertEqual(sorted(b.RelatedBuildingElement.id() for b in space.BoundedBy if b.RelatedBuildingElement.is_a("IfcWall")), sorted(w.id() for w in walls))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class CoveringTest(unittest.TestCase):
    """create_coverings (1.32.0, catalogue 1.28.0; phase K4): a room's flooring and ceiling, and cladding on outer walls."""
    STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}, {"name": "Plan 1", "elevation": 2.7}], "grid": None}
    CORNERS = [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]]
    EDGE = [[-0.1, -0.1], [6.1, -0.1], [6.1, 4.1], [-0.1, 4.1]]

    def house(self, schema="IFC4X3_ADD2", changeset_id=None):
        """A room of four walls drawn counter-clockwise (refs new-1 to new-4), 0.2 m thick, on a slab under Plan 1's slab (new-5,
        new-6, 0.25 m thick), a window in the first wall (new-7), the room's space (new-8) and a flooring type of two layers (new-9)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([self.STOREYS]
                 + [{"tool": "create_wall", "storey": "Plan 0", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W%d" % i}
                    for i, (a, b) in enumerate(zip(self.CORNERS, self.CORNERS[1:]))]
                 + [{"tool": "create_slab", "storey": "Plan 0", "outline": self.EDGE, "thickness": 0.25, "name": "Floor"},
                    {"tool": "create_slab", "storey": "Plan 1", "outline": self.EDGE, "thickness": 0.25, "name": "Ceiling slab"},
                    {"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Win"},
                    {"tool": "create_spaces", "storey": "Plan 0", "rooms": [{"at": [3, 2], "name": "Room"}]},
                    {"tool": "define_type", "kind": "covering", "name": "Oak 22", "predefined_type": "FLOORING",
                     "layers": [{"material": "Oak", "thickness": 0.014, "category": "wood", "role": "outer_finish"},
                                {"material": "Underlay", "thickness": 0.008, "category": "plastic", "role": None}]}])
        return model, cs

    def extent(self, cs, e):
        """The world's bounding box of a covering's body, rounded to millimetres: ((x0, y0, z0), (x1, y1, z1))."""
        pts = cs.world_points(e)
        return tuple(tuple(round(f(p[i] for p in pts), 3) + 0.0 for i in range(3)) for f in (min, max))

    def test_floor_and_ceiling(self):
        import ifcopenshell.util.element as el
        model, cs = self.house(changeset_id="k4")
        cs.apply([{"tool": "create_coverings", "ids": ["new-8"], "predefined_type": None, "type": "new-9", "thickness": None, "height": None, "side": None, "name": None},
                  {"tool": "create_coverings", "ids": ["new-8"], "predefined_type": "CEILING", "thickness": 0.013},
                  {"tool": "create_coverings", "ids": ["new-8"], "predefined_type": "CEILING", "thickness": 0.013, "height": 2.4, "name": "Lowered"}])
        space, floor, ceiling, lowered = cs.refs["new-8"], cs.refs["new-10"], cs.refs["new-11"], cs.refs["new-12"]
        self.assertEqual([(c.is_a(), el.get_predefined_type(c), c.Name) for c in (floor, ceiling, lowered)],
                         [("IfcCovering", "FLOORING", "Oak 22"), ("IfcCovering", "CEILING", "Ceiling"), ("IfcCovering", "CEILING", "Lowered")])
        self.assertEqual((floor.PredefinedType, floor.IsTypedBy[0].RelatingType), (None, cs.refs["new-9"]), "the type carries the kind (OJT001)")
        for c in (floor, ceiling, lowered):
            self.assertEqual(c.ContainedInStructure[0].RelatingStructure, space, "IFC4 and later: contained in the space it covers")
            self.assertEqual(c.ObjectPlacement.PlacementRelTo, space.ObjectPlacement)
        self.assertEqual((len(model.by_type("IfcRelCoversSpaces")), len(model.by_type("IfcRelCoversBldgElements"))), (0, 0), "deprecated (IFC102)")
        self.assertEqual(self.extent(cs, floor), ((0.1, 0.1, 0.0), (5.9, 3.9, 0.022)), "inside the walls' faces, on the floor")
        self.assertEqual(self.extent(cs, ceiling), ((0.1, 0.1, 2.437), (5.9, 3.9, 2.45)), "under the slab above")
        self.assertEqual(self.extent(cs, lowered)[0][2], 2.4)
        usage = el.get_material(floor, should_skip_usage=False)
        self.assertEqual((usage.is_a(), usage.LayerSetDirection, usage.DirectionSense, round(usage.OffsetFromReferenceLine, 6), usage.ForLayerSet.MaterialLayers[0].Material.Name),
                         ("IfcMaterialLayerSetUsage", "AXIS3", "NEGATIVE", 0.022, "Oak"), "the oak at the top")
        q = el.get_psets(floor)["Qto_CoveringBaseQuantities"]
        self.assertEqual((q["Width"], round(q["NetArea"], 6), round(q["GrossArea"], 6)), (0.022, 22.04, 22.04), "5.8 by 3.8 m inside the faces")
        self.assertEqual(el.get_psets(ceiling)["Qto_CoveringBaseQuantities"]["Width"], 0.013)
        self.assertFalse([n for n in cs.notes if "past" in n], "the lowered ceiling stays under the slab")
        cs.apply([{"tool": "create_coverings", "ids": ["new-8"], "predefined_type": "CEILING", "thickness": 0.013, "height": 2.6}])
        self.assertIn("past the slab above at 2.45 m", cs.notes[-1])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # A space goes with its coverings.
        cs.apply([{"tool": "delete_elements", "ids": ["new-8"], "confirm": True}])
        self.assertEqual((len(model.by_type("IfcCovering")), len(model.by_type("IfcSpace"))), (0, 0))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_global_ids(self):
        ops = [{"tool": "create_coverings", "ids": ["new-8"], "predefined_type": "FLOORING", "type": "new-9"},
               {"tool": "create_coverings", "ids": ["new-1", "new-2"], "predefined_type": "CLADDING", "thickness": 0.022}]
        made = []
        for _ in range(2):
            model, cs = self.house(changeset_id="k4")
            cs.apply(ops)
            made.append(cs.global_ids())
        self.assertEqual(made[0], made[1], "the same GlobalIds wherever the change set is applied")

    def test_cladding(self):
        import ifcopenshell.util.element as el
        model, cs = self.house()
        cs.apply([{"tool": "create_coverings", "ids": ["new-1", "new-2", "new-3", "new-4"], "predefined_type": "CLADDING", "thickness": 0.022, "name": "Panel"}])
        walls = [cs.refs["new-%d" % n] for n in range(1, 5)]
        clad = [cs.refs["new-%d" % n] for n in range(10, 14)]
        for w, c in zip(walls, clad):
            self.assertEqual((el.get_predefined_type(c), c.Decomposes[0].RelatingObject, c.ContainedInStructure), ("CLADDING", w, ()), "a part of the wall it clads")
            self.assertEqual(c.ObjectPlacement.PlacementRelTo, w.ObjectPlacement)
            self.assertEqual(el.get_pset(c, "Pset_CoveringCommon", "IsExternal"), True)
        # On the outer faces, round the corners once: each covers the end faces of the walls joined to it and the corner at its end.
        self.assertEqual([self.extent(cs, c) for c in clad],
                         [((-0.1, -0.122, 0.0), (6.122, -0.1, 2.7)), ((6.1, -0.1, 0.0), (6.122, 4.122, 2.7)),
                          ((-0.122, 4.1, 0.0), (6.1, 4.122, 2.7)), ((-0.122, -0.122, 0.0), (-0.1, 4.1, 2.7))])
        q = el.get_psets(clad[0])["Qto_CoveringBaseQuantities"]
        self.assertEqual((q["Width"], round(q["GrossArea"], 4), round(q["NetArea"], 4)), (0.022, round(6.222 * 2.7, 4), round(6.222 * 2.7 - 1.44, 4)), "less the window")
        body = clad[0].Representation.Representations[0].Items[0].SweptArea
        self.assertEqual((body.is_a(), len(body.InnerCurves)), ("IfcArbitraryProfileDefWithVoids", 1), "a hole where the window goes through")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        # A wall goes with its cladding, its part.
        cs.apply([{"tool": "delete_elements", "ids": ["new-2"], "confirm": True}])
        self.assertEqual(len(model.by_type("IfcCovering")), 3)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_gable_cladding(self):
        """A gable wall that extend_walls fitted under a roof gets a cladding of its gable's outline, up to the wall's top."""
        model, cs = self.house()
        cs.apply([{"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": self.EDGE, "pitch": 30, "overhang": 0.3, "thickness": 0.2,
                   "ridge": "x", "base": None, "name": "Roof", "status": None},
                  {"tool": "extend_walls", "ids": ["new-2"], "to": "new-10"},
                  {"tool": "create_coverings", "ids": ["new-2"], "predefined_type": "CLADDING", "thickness": 0.022}])
        clad, wall = cs.refs["new-11"], cs.refs["new-2"]
        self.assertEqual(self.extent(cs, clad)[1][2], self.extent(cs, wall)[1][2], "as high as the gable")
        curve = clad.Representation.Representations[0].Items[0].SweptArea.OuterCurve
        self.assertEqual(len(curve.Points), 6, "five corners, closed on the first")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    @staticmethod
    def walls(points, closed=True, extra=()):
        """create_wall steps on Plan 0 along the points (closed back to the first), 0.2 m thick, and the extra (start, end) pairs."""
        ring = list(points) + ([points[0]] if closed else [])
        return [{"tool": "create_wall", "storey": "Plan 0", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W%d" % i}
                for i, (a, b) in enumerate(list(zip(ring, ring[1:])) + list(extra))]

    def test_cladding_set_back(self):
        """1.33.0: what stands in front of a face is compared on the face's own line, so that the cladding of a wall set back in a
        recess stops at the faces of the walls beside it, not inside their bodies, and the cladding of a wall that runs on in line
        with an inner wall stops where the outer wall that turns away stands in front."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREYS] + self.walls([[0, 0], [4, 0], [4, 1], [6, 1], [6, 0], [10, 0], [10, 6], [0, 6]]))
        cs.apply([{"tool": "create_coverings", "ids": ["new-%d" % i for i in range(1, 9)], "predefined_type": "CLADDING", "thickness": 0.022}])
        self.assertEqual([self.extent(cs, cs.refs["new-%d" % i]) for i in range(9, 13)],
                         [((-0.1, -0.122, 0.0), (4.122, -0.1, 2.7)), ((4.1, -0.1, 0.0), (4.122, 0.9, 2.7)),
                          ((4.1, 0.878, 0.0), (5.9, 0.9, 2.7)), ((5.878, -0.122, 0.0), (5.9, 0.9, 2.7))],
                         "round the recess's outer corners once, and stopping at its inner corners")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREYS] + self.walls([[0, 0], [6, 0], [6, -3], [10, -3], [10, 6], [0, 6]], extra=[([6, 0], [10, 0])]))
        cs.apply([{"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.022}])
        self.assertEqual(self.extent(cs, cs.refs["new-8"]), ((-0.1, -0.122, 0.0), (5.9, -0.1, 2.7)), "not on along the inner wall's face")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_cladding_in_the_walls_change_set(self):
        """1.33.0: walls drawn in the same change set as their cladding are joined before it is read (join_now), so the cladding goes
        round the outer corners as it does on walls joined before, and the walls are not joined twice."""
        model = base_model()
        cs = core.ChangeSet(model, changeset_id="k5")
        cs.apply([self.STOREYS] + self.walls(self.CORNERS[:-1])
                 + [{"tool": "create_coverings", "ids": ["new-1", "new-2", "new-3", "new-4"], "predefined_type": "CLADDING", "thickness": 0.022}])
        self.assertEqual([self.extent(cs, cs.refs["new-%d" % n]) for n in range(5, 9)],
                         [((-0.1, -0.122, 0.0), (6.122, -0.1, 2.7)), ((6.1, -0.1, 0.0), (6.122, 4.122, 2.7)),
                          ((-0.122, 4.1, 0.0), (6.1, 4.122, 2.7)), ((-0.122, -0.122, 0.0), (-0.1, 4.1, 2.7))])
        self.assertEqual(len(model.by_type("IfcRelConnectsPathElements")), 4, "four corners, each joined once")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_cladding_levels(self):
        """1.33.0: a cladding between the levels base and top (metres above the wall's storey), such as a metal band at a basement
        wall's top: a covering with its quantities, IsExternal and its type's layers like any other; refused off the wall's body."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        cs.apply([{"tool": "define_type", "kind": "covering", "name": "Sheet metal", "predefined_type": "CLADDING",
                   "layers": [{"material": "Steel sheet", "thickness": 0.002, "category": "steel", "role": "outer_finish"}]},
                  {"tool": "create_coverings", "ids": ["new-1"], "type": "new-10", "base": 2.4, "top": 2.7, "name": "Band"},
                  {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.022, "base": 0.5, "top": None},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.5, "name": "Upper"},
                  {"tool": "create_coverings", "ids": ["new-13"], "predefined_type": "CLADDING", "thickness": 0.022, "side": "right", "base": 0.2, "height": 1}])
        band, lower, upper = cs.refs["new-11"], cs.refs["new-12"], cs.refs["new-14"]
        self.assertEqual(self.extent(cs, band), ((-0.1, -0.102, 2.4), (6.102, -0.1, 2.7)))
        q = el.get_psets(band)["Qto_CoveringBaseQuantities"]
        self.assertEqual((q["Width"], round(q["GrossArea"], 4), round(q["NetArea"], 4)), (0.002, round(6.202 * 0.3, 4), round(6.202 * 0.3, 4)), "above the window")
        self.assertEqual(el.get_pset(band, "Pset_CoveringCommon", "IsExternal"), True)
        usage = el.get_material(band, should_skip_usage=False)
        self.assertEqual((usage.is_a(), usage.ForLayerSet.MaterialLayers[0].Material.Name), ("IfcMaterialLayerSetUsage", "Steel sheet"))
        self.assertEqual(self.extent(cs, lower)[0][2], 0.5, "from base up to the wall's top")
        self.assertEqual(self.extent(cs, lower)[1][2], 2.7)
        q = el.get_psets(lower)["Qto_CoveringBaseQuantities"]
        self.assertEqual(round(q["NetArea"], 4), round(q["GrossArea"] - 1.44, 4), "less the window")
        self.assertEqual((self.extent(cs, upper)[0][2], self.extent(cs, upper)[1][2]), (2.9, 3.9), "above Plan 1, from base up height")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        before = len(model.by_type("IfcCovering"))
        for op, words in (({"top": 2.7, "height": 1}, "not both"), ({"base": 2.5, "top": 2.5}, "at least 0.01 m above"),
                          ({"base": 2.4, "top": 3.0}, "would not lie on the wall, whose body goes from 0 to 2.7 m"),
                          ({"base": -0.5}, "would not lie on the wall"), ({"base": 1, "predefined_type": "CEILING", "ids": ["new-8"]}, "CLADDING only")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.02}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcCovering")), before, "a refused step leaves nothing behind")

    def test_insulation_and_membrane(self):
        """1.33.0: INSULATION and MEMBRANE on a slab's top or underside, a roof's sloped slab too, at right angles to it, with holes
        where its openings go through; a part of the slab (IFC4 and later) or contained in its storey with IfcRelCoversBldgElements
        (IFC2X3), with its quantities and its type's layers."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.house(schema, changeset_id="k5")
                cs.apply([{"tool": "create_slab_opening", "slab_id": "new-6", "outline": [[1, 1], [2, 1], [2, 2], [1, 2]], "name": "Hatch"},
                          {"tool": "define_type", "kind": "covering", "name": "Wool 200", "predefined_type": "INSULATION",
                           "layers": [{"material": "Mineral wool", "thickness": 0.2, "category": None, "role": None}]},
                          {"tool": "create_coverings", "ids": ["new-6"], "type": "new-11"},
                          {"tool": "create_coverings", "ids": ["new-5"], "predefined_type": "MEMBRANE", "thickness": 0.002, "side": "bottom"},
                          {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": self.EDGE, "pitch": 30, "overhang": 0.3, "thickness": 0.2,
                           "ridge": "x", "base": None, "name": "Roof", "status": None}])
                slab, wool, membrane, roof = cs.refs["new-6"], cs.refs["new-12"], cs.refs["new-13"], cs.refs["new-14"]
                face = next(p for p in cs.parts_of(roof) if p.Name == "Roof 1")
                cs.apply([{"tool": "create_coverings", "ids": [face.GlobalId], "predefined_type": "MEMBRANE", "thickness": 0.01, "side": "top", "name": "Underlay"},
                          {"tool": "create_coverings", "ids": [face.GlobalId], "predefined_type": "INSULATION", "thickness": 0.1, "side": "bottom"}])
                underlay, under = cs.refs["new-15"], cs.refs["new-16"]
                self.assertEqual([(el.get_predefined_type(c), c.Name) for c in (wool, membrane, underlay, under)],
                                 [("INSULATION", "Wool 200"), ("MEMBRANE", "Membrane"), ("MEMBRANE", "Underlay"), ("INSULATION", "Insulation")])
                self.assertEqual(self.extent(cs, wool), ((-0.1, -0.1, 2.7), (6.1, 4.1, 2.9)), "on the slab's top")
                self.assertEqual(self.extent(cs, membrane), ((-0.1, -0.1, -0.252), (6.1, 4.1, -0.25)), "under the base slab")
                q = el.get_psets(wool)["Qto_CoveringBaseQuantities"]
                self.assertEqual((q["Width"], round(q["GrossArea"], 4), round(q["NetArea"], 4)), (0.2, 26.04, 25.04), "less the hatch")
                usage = el.get_material(wool, should_skip_usage=False)
                self.assertEqual((usage.LayerSetDirection, usage.DirectionSense, round(usage.OffsetFromReferenceLine, 6)), ("AXIS3", "NEGATIVE", 0.2))
                if schema == "IFC2X3":
                    rel = next(r for r in model.by_type("IfcRelCoversBldgElements") if r.RelatingBuildingElement == slab)
                    self.assertEqual(rel.RelatedCoverings, (wool,))
                    self.assertEqual(wool.ContainedInStructure[0].RelatingStructure.Name, "Plan 1")
                else:
                    self.assertEqual((wool.Decomposes[0].RelatingObject, under.Decomposes[0].RelatingObject), (slab, face), "a part of its slab")
                # On the roof's slab, at right angles to its slope: as wide as the slab, the underlay over it and the insulation under it.
                normal = [round(v, 6) for v in core._cs_placement(underlay.ObjectPlacement)[2]]
                slope = core._cs_compose(core._cs_placement(face.ObjectPlacement), core._cs_axes(face.Representation.Representations[0].Items[0].Position))
                self.assertEqual(normal, [round(abs(v) if i == 2 else v * (1 if slope[2][2] > 0 else -1), 6) for i, v in enumerate(slope[2])])
                self.assertAlmostEqual(abs(normal[2]), round(math.cos(math.radians(30)), 6), 5)
                top = el.get_psets(face)["Qto_SlabBaseQuantities"]
                for c in (underlay, under):
                    self.assertAlmostEqual(el.get_psets(c)["Qto_CoveringBaseQuantities"]["GrossArea"], top["GrossArea"], 4)
                self.assertGreater(self.extent(cs, underlay)[1][2], self.extent(cs, face)[1][2])
                self.assertLess(self.extent(cs, under)[0][2], self.extent(cs, face)[0][2])
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                for op, words in (({"ids": ["new-1"], "predefined_type": "INSULATION"}, "is not a slab"),
                                  ({"ids": ["new-6"], "predefined_type": "MEMBRANE", "side": "left"}, "side is top or bottom"),
                                  ({"ids": ["new-6"], "predefined_type": "INSULATION", "height": 1}, "height is for CEILING"),
                                  ({"ids": ["new-6"], "predefined_type": "CLADDING", "side": "top"}, "for CLADDING only"),
                                  ({"ids": ["new-6"], "predefined_type": "INSULATION", "base": 1}, "for CLADDING only")):
                    with self.assertRaises(core.ModelOpsError) as caught:
                        cs.apply([dict({"tool": "create_coverings", "thickness": 0.05}, **op)])
                    self.assertIn(words, str(caught.exception))
                # A slab goes with its coverings.
                cs.apply([{"tool": "delete_elements", "ids": ["new-6"], "confirm": True}])
                self.assertEqual(len([c for c in model.by_type("IfcCovering") if el.get_predefined_type(c) == "INSULATION"]), 1)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_typed_cladding_and_side(self):
        import ifcopenshell.util.element as el
        model, cs = self.house()
        cs.apply([{"tool": "define_type", "kind": "covering", "name": "Board", "predefined_type": "CLADDING",
                   "layers": [{"material": "Spruce", "thickness": 0.022, "category": "wood", "role": "outer_finish"},
                              {"material": "Battens", "thickness": 0.028, "category": "wood", "role": None}]},
                  {"tool": "create_coverings", "ids": ["new-3"], "type": "new-10"},
                  {"tool": "create_coverings", "ids": ["new-3"], "predefined_type": "CLADDING", "thickness": 0.013, "side": "left", "name": "Gypsum"}])
        outside, inside = cs.refs["new-11"], cs.refs["new-12"]
        self.assertEqual(self.extent(cs, outside), ((-0.15, 4.1, 0.0), (6.1, 4.15, 2.7)), "the third wall from the second's end face, and the corner at its end")
        usage = el.get_material(outside, should_skip_usage=False)
        self.assertEqual((usage.LayerSetDirection, usage.DirectionSense, round(usage.OffsetFromReferenceLine, 6)), ("AXIS2", "POSITIVE", -0.15), "the spruce outermost, on the wall's right")
        self.assertEqual(self.extent(cs, inside)[0][1:], (3.887, 0.0), "side left: the room's face")
        self.assertIsNone(el.get_pset(inside, "Pset_CoveringCommon", "IsExternal"), "the side was given, so the core does not say")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        import ifcopenshell.api.aggregate
        import ifcopenshell.api.root
        model, cs = self.house()
        cs.apply([{"tool": "create_wall", "storey": "Plan 0", "start": [8, 0], "end": [10, 0], "thickness": 0.2, "height": 2.7, "name": "Alone"},
                  {"tool": "define_type", "kind": "covering", "name": "Tiles", "predefined_type": "CLADDING",
                   "layers": [{"material": "Tile", "thickness": 0.01, "category": None, "role": None}]}])
        bare = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSpace", name="Bare")
        ifcopenshell.api.aggregate.assign_object(model, products=[bare], relating_object=cs.storey("Plan 0"))
        before = len(model.by_type("IfcCovering"))
        for op, words in (({"ids": ["new-1"], "predefined_type": "FLOORING"}, "is not a space"),
                          ({"ids": ["new-8"], "predefined_type": "CLADDING", "side": "left"}, "leave side null"),
                          ({"ids": ["new-8"], "predefined_type": "ROOFING"}, "FLOORING, CEILING or CLADDING"),
                          ({"ids": ["new-8"], "thickness": None, "predefined_type": "FLOORING"}, "thickness is required"),
                          ({"ids": ["new-8"], "type": "new-11", "predefined_type": "CEILING"}, "not CEILING"),
                          ({"ids": ["new-8"], "type": "new-9", "thickness": 0.03}, "differs from the 0.022 m"),
                          ({"ids": ["new-8"], "type": "new-1"}, "IfcCoveringType"),
                          ({"ids": ["new-8"], "predefined_type": "FLOORING", "height": 1}, "lies on the space's floor"),
                          ({"ids": ["new-8"], "predefined_type": "CEILING", "side": "left"}, "for CLADDING only"),
                          ({"ids": ["new-8", "new-8"], "predefined_type": "FLOORING"}, "twice"),
                          ({"ids": [bare.GlobalId], "predefined_type": "FLOORING"}, "no body"),
                          ({"ids": ["new-10"], "predefined_type": "CLADDING"}, "not an outer wall"),
                          ({"ids": ["new-1", "new-10"], "predefined_type": "CLADDING"}, "give side"),
                          ({"ids": ["new-1"], "predefined_type": "CLADDING", "side": "up"}, "side is left or right")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_coverings", "thickness": 0.02}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcCovering")), before, "a refused step leaves nothing behind")
        cs.apply([{"tool": "create_coverings", "ids": ["new-10"], "predefined_type": "CLADDING", "thickness": 0.02, "side": "right"}])
        self.assertEqual(len(model.by_type("IfcCovering")), before + 1, "a wall of no room takes the side given")

    def test_ifc2x3(self):
        """IFC2X3 relates the coverings by IfcRelCoversSpaces (RelatedSpace) and IfcRelCoversBldgElements, and contains them in the
        storey."""
        model, cs = self.house("IFC2X3")
        cs.apply([{"tool": "create_coverings", "ids": ["new-8"], "predefined_type": "FLOORING", "type": "new-9"},
                  {"tool": "create_coverings", "ids": ["new-1"], "predefined_type": "CLADDING", "thickness": 0.022}])
        floor, clad = cs.refs["new-10"], cs.refs["new-11"]
        [spaces] = model.by_type("IfcRelCoversSpaces")
        [walls] = model.by_type("IfcRelCoversBldgElements")
        self.assertEqual((spaces.RelatedSpace, spaces.RelatedCoverings), (cs.refs["new-8"], (floor,)))
        self.assertEqual((walls.RelatingBuildingElement, walls.RelatedCoverings), (cs.refs["new-1"], (clad,)))
        self.assertEqual([c.ContainedInStructure[0].RelatingStructure.Name for c in (floor, clad)], ["Plan 0", "Plan 0"])
        self.assertEqual(self.extent(cs, floor), ((0.1, 0.1, 0.0), (5.9, 3.9, 0.022)))
        self.assertEqual(self.extent(cs, clad), ((-0.1, -0.122, 0.0), (6.122, -0.1, 2.7)))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "delete_elements", "ids": ["new-8", "new-1"], "confirm": True}])
        self.assertEqual(len(model.by_type("IfcCovering")), 0)
        self.assertEqual(cs.findings()[1], 0, "no relationship or placement left behind (1.33.0)")

    def test_space_properties(self):
        """A room's properties of the standard's own sets, as the course gives them, go on through set_properties."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        cs.apply([{"tool": "set_properties", "ids": ["new-8"], "pset": "Pset_SpaceCoveringRequirements",
                   "properties": {"FloorCovering": "Oak 22", "CeilingCovering": "Gypsum", "SkirtingBoard": "Oak"}},
                  {"tool": "set_properties", "ids": ["new-8"], "pset": "Pset_SpaceOccupancyRequirements", "properties": {"OccupancyType": "Habitable"}}])
        psets = el.get_psets(cs.refs["new-8"])
        self.assertEqual((psets["Pset_SpaceCoveringRequirements"]["FloorCovering"], psets["Pset_SpaceOccupancyRequirements"]["OccupancyType"]), ("Oak 22", "Habitable"))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SlabOpeningTest(unittest.TestCase):
    """create_slab_opening (1.33.0, catalogue 1.29.0; phase K5): a stairwell and recesses in a floor, and a hole square through a
    roof's slope."""
    STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}, {"name": "Plan 1", "elevation": 2.7}], "grid": None}
    OUTLINE = [[0, 0], [6, 0], [6, 4], [0, 4]]

    def floor(self, schema="IFC4X3_ADD2", changeset_id=None):
        """A slab on Plan 1 (new-1, 0.25 m thick) with a stairwell (new-2), a recess from the top (new-3) and a triangular one from the
        underside (new-4)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([self.STOREYS,
                  {"tool": "create_slab", "storey": "Plan 1", "outline": self.OUTLINE, "thickness": 0.25, "name": "Floor"},
                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": None, "at": [1, 1], "width": 1, "length": 2.5, "depth": None, "side": None, "name": "Stairwell"},
                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": [[4, 1], [5, 1], [5, 2], [4, 2]], "depth": 0.05, "name": "Pocket"},
                  {"tool": "create_slab_opening", "slab_id": "new-1", "outline": [[4, 3], [5, 3], [5, 3.5], [4, 3]], "depth": 0.05, "side": "bottom"}])
        return model, cs

    @staticmethod
    def extent(cs, e):
        pts = cs.world_points(e)
        return tuple(tuple(round(f(p[i] for p in pts), 3) + 0.0 for i in range(3)) for f in (min, max))

    def test_floor(self):
        import ifcopenshell.util.element as el
        model, cs = self.floor()
        slab, well, pocket, under = (cs.refs["new-%d" % n] for n in range(1, 5))
        self.assertEqual([(o.is_a(), o.PredefinedType, o.Name, o.VoidsElements[0].RelatingBuildingElement) for o in (well, pocket, under)],
                         [("IfcOpeningElement", "OPENING", "Stairwell", slab), ("IfcOpeningElement", "RECESS", "Pocket", slab), ("IfcOpeningElement", "RECESS", "Recess", slab)])
        for o in (well, pocket, under):
            self.assertEqual((o.ObjectPlacement.PlacementRelTo, o.ContainedInStructure), (slab.ObjectPlacement, ()), "placed in the slab it voids")
        self.assertEqual(self.extent(cs, well), ((1.0, 1.0, 2.43), (2.0, 3.5, 2.72)), "through the slab and 0.02 m past both faces")
        self.assertEqual(self.extent(cs, pocket), ((4.0, 1.0, 2.65), (5.0, 2.0, 2.72)), "0.05 m down from the top")
        self.assertEqual(self.extent(cs, under), ((4.0, 3.0, 2.43), (5.0, 3.5, 2.5)), "0.05 m up from the underside")
        q = el.get_psets(slab)["Qto_SlabBaseQuantities"]
        self.assertEqual((q["GrossArea"], q["NetArea"], round(q["NetVolume"], 6)), (24.0, 21.5, round(21.5 * 0.25 - 0.05 - 0.0125, 6)),
                         "the stairwell off the area, the recesses off the volume only")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        # Thicker, its top where it was: the stairwell still goes through and the recesses are as deep from their faces.
        cs.apply([{"tool": "edit_element", "id": "new-1", "thickness": 0.3}])
        self.assertEqual((self.extent(cs, well)[0][2], self.extent(cs, pocket)[0][2], self.extent(cs, under)[1][2]), (2.38, 2.65, 2.45))
        self.assertEqual(round(el.get_psets(slab)["Qto_SlabBaseQuantities"]["NetVolume"], 6), round(21.5 * 0.3 - 0.0625, 6))
        # Mirrored with the slab, copied with it, and gone with it.
        cs.apply([{"tool": "mirror_elements", "ids": ["new-1"], "start": [3, 0], "end": [3, 4]}])
        self.assertEqual(self.extent(cs, well)[0][:2], (4.0, 1.0))
        self.assertEqual(self.extent(cs, pocket)[1][:2], (2.0, 2.0))
        cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 10, "dz": 0}])
        copy = cs.refs["new-5"]
        held = [r.RelatedOpeningElement for r in copy.HasOpenings]
        self.assertEqual(sorted(o.Name for o in held), ["Pocket", "Recess", "Stairwell"])
        self.assertTrue(all(o.ObjectPlacement.PlacementRelTo == copy.ObjectPlacement and o.Representation != well.Representation for o in held))
        self.assertEqual(self.extent(cs, next(o for o in held if o.Name == "Stairwell"))[0][:2], (4.0, 11.0))
        self.assertEqual(el.get_psets(copy)["Qto_SlabBaseQuantities"]["NetArea"], 21.5)
        cs.apply([{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
        self.assertEqual(len(model.by_type("IfcOpeningElement")), 3, "the copy's")
        # An opening deleted on its own gives its area back to the slab.
        cs.apply([{"tool": "delete_elements", "ids": [next(o for o in held if o.Name == "Stairwell").id()], "confirm": True}])
        self.assertEqual(el.get_psets(copy)["Qto_SlabBaseQuantities"]["NetArea"], 24.0)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_global_ids(self):
        self.assertEqual(self.floor(changeset_id="k5")[1].global_ids(), self.floor(changeset_id="k5")[1].global_ids(),
                         "the same GlobalIds wherever the change set is applied")

    def test_roof(self):
        """A hole for a roof window in a gable roof's slab: square through the slope, where the plan says, and still there when the
        roof gets another pitch."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREYS, {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": self.OUTLINE, "pitch": 30, "overhang": 0.3,
                                 "thickness": 0.2, "ridge": "x", "base": None, "name": "Roof", "status": None}])
        roof = cs.refs["new-1"]
        face = next(p for p in cs.parts_of(roof) if p.Name == "Roof 1")
        cs.apply([{"tool": "create_slab_opening", "slab_id": face.GlobalId, "at": [2, 0.5], "width": 0.8, "length": 1, "name": "Roof window"}])
        hole = cs.refs["new-2"]
        item = hole.Representation.Representations[0].Items[0]
        f = cs.slab_plane(face)
        normal = [round(c, 6) + 0.0 for c in _world_axis(hole, item)]
        self.assertEqual(normal, [round(c, 6) + 0.0 for c in f["world"][2]], "extruded along the slab's normal")
        self.assertAlmostEqual(abs(normal[1]), math.sin(math.radians(30)), 6)
        self.assertEqual(sorted({(round(x, 3), round(y, 3)) for x, y in (cs.slab_hole(hole, face, f)[0].exterior.coords)}),
                         sorted({tuple(round(c, 3) for c in cs.plane_point(f, p)) for p in [(2, 0.5), (2.8, 0.5), (2.8, 1.5), (2, 1.5)]}), "the plan's rectangle on the slab")
        q = el.get_psets(face)["Qto_SlabBaseQuantities"]
        self.assertAlmostEqual(q["GrossArea"] - q["NetArea"], 0.8 / math.cos(math.radians(30)), 6, "the hole's area in the slope")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "edit_element", "id": "new-1", "pitch": 40}])
        f = cs.slab_plane(face)
        corners = [cs.plane_point(f, p) for p in [(2, 0.5), (2.8, 0.5), (2.8, 1.5), (2, 1.5)]]
        got = cs.slab_hole(hole, face, f)
        self.assertEqual(sorted((round(x, 6), round(y, 6)) for x, y in list(got[0].exterior.coords)[:-1]), sorted((round(x, 6), round(y, 6)) for x, y in corners))
        self.assertAlmostEqual(el.get_psets(face)["Qto_SlabBaseQuantities"]["Width"], 0.2, 6)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        import ifcopenshell.api.root
        model, cs = self.floor()
        cs.apply([{"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                  {"tool": "create_roof", "storey": "Plan 1", "shape": "flat", "outline": self.OUTLINE, "thickness": 0.2, "base": 3, "name": "Flat", "status": None}])
        before = len(model.by_type("IfcOpeningElement"))
        at = {"at": [1, 1], "width": 1, "length": 1}
        for op, words in (({"slab_id": "new-6"}, "name the roof slab"), ({"slab_id": "new-5"}, "not IfcWall"),
                          (dict(at, outline=[[0, 0], [1, 0], [1, 1]]), "not both"), ({"at": None}, "give outline"),
                          ({"at": [1, 1], "width": 1}, "length is required"), ({"outline": [[0, 0], [1, 1]]}, "at least three"),
                          ({"outline": [[0, 0], [1, 1], [1, 0], [0, 1]]}, "crosses itself"), (dict(at, at=[10, 10]), "lies outside"),
                          (dict(at, depth=0.25), "does not stop inside"), (dict(at, side="top"), "give depth too"),
                          (dict(at, depth=0.05, side="up"), "top or bottom"), (dict(at, outline=None, at=[1]), "at must be [x, y]")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_slab_opening", "slab_id": "new-1"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcOpeningElement")), before, "a refused step leaves nothing behind")
        proxy = ifcopenshell.api.root.create_entity(model, ifc_class="IfcSlab", name="Bare")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_slab_opening", "slab_id": proxy.GlobalId, **at}])
        self.assertIn("cannot take an opening", str(caught.exception))

    def test_ifc2x3(self):
        """IFC2X3 has no PredefinedType on IfcOpeningElement: a recess is named in ObjectType."""
        model, cs = self.floor("IFC2X3")
        self.assertEqual([cs.refs["new-%d" % n].ObjectType for n in (2, 3, 4)], [None, "Recess", "Recess"])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])


def _world_axis(e, item):
    """The extrusion direction of an element's body item in the world."""
    m = core._cs_compose(core._cs_placement(e.ObjectPlacement), core._cs_axes(item.Position))
    return core._cs_unit(core._cs_turn(m, [float(c) for c in item.ExtrudedDirection.DirectionRatios]))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class TypeFromElementTest(unittest.TestCase):
    """define_type_from_element (1.33.0, catalogue 1.29.0; phase K5, the course's section 058): an element made a type, its shape the
    type's representation maps and its material the type's."""
    STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}], "grid": None}

    def counter(self, schema="IFC4X3_ADD2", changeset_id=None):
        """A kitchen counter (new-1), an IfcFurniture of oak turned 30 degrees, made a type (new-2)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([self.STOREY,
                  {"tool": "create_element", "storey": "Plan 0", "ifc_class": "IfcFurniture", "predefined_type": None if schema == "IFC2X3" else "TABLE",
                   "name": "Counter", "at": [1, 1], "z": 0, "rotation": 30, "shape": {"profile": "rectangle", "x": 2.4, "y": 0.6, "depth": 0.9, "along": "z"}},
                  {"tool": "assign", "ids": ["new-1"], "storey": None, "material": "Oak", "category": None}])
        return model, cs

    def test_furniture(self):
        import ifcopenshell.util.element as el
        model, cs = self.counter()
        e = cs.refs["new-1"]
        guid, step, body, before = e.GlobalId, e.id(), e.Representation.Representations[0], sorted(map(tuple, cs.world_points(e)))
        cs.apply([{"tool": "define_type_from_element", "id": "new-1", "name": "Kitchen counter"}])
        t = cs.refs["new-2"]
        self.assertEqual((t.is_a(), t.Name, t.PredefinedType, e.PredefinedType), ("IfcFurnitureType", "Kitchen counter", "TABLE", None), "the type carries the kind")
        self.assertEqual((e.GlobalId, e.id(), e.IsTypedBy[0].RelatingType), (guid, step, t))
        [m] = t.RepresentationMaps
        self.assertEqual((m.MappedRepresentation, m.MappingOrigin.Location.Coordinates), (body, (0.0, 0.0, 0.0)), "the element's body, in its own coordinates")
        [rep] = e.Representation.Representations
        self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, rep.ContextOfItems), ("Body", "MappedRepresentation", body.ContextOfItems))
        [item] = rep.Items
        self.assertEqual((item.is_a(), item.MappingSource, item.MappingTarget.LocalOrigin.Coordinates), ("IfcMappedItem", m, (0.0, 0.0, 0.0)))
        self.assertEqual(sorted(map(tuple, cs.world_points(e))), before, "it lies where it lay")
        self.assertEqual((e.HasAssociations, el.get_material(t).Name, el.get_material(e).Name), ((), "Oak", "Oak"), "the material is the type's")
        [declares] = model.by_type("IfcRelDeclares")
        self.assertEqual((declares.RelatingContext, declares.RelatedDefinitions), (model.by_type("IfcProject")[0], (t,)))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        # A copy is another occurrence of the type, mapping the same shape.
        cs.apply([{"tool": "array_elements", "ids": ["new-1"], "count": 3, "dx": 3, "dy": 0, "dz": 0}])
        for c in (cs.refs["new-3"], cs.refs["new-4"]):
            self.assertEqual((el.get_type(c), c.Representation.Representations[0].Items[0].MappingSource), (t, m))
        self.assertEqual(len(t.Types[0].RelatedObjects), 3)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_global_ids(self):
        made = []
        for _ in range(2):
            model, cs = self.counter(changeset_id="k5")
            cs.apply([{"tool": "define_type_from_element", "id": "new-1", "name": None}])
            made.append(cs.global_ids())
        self.assertEqual(made[0], made[1], "the same GlobalIds wherever the change set is applied")
        self.assertEqual(cs.refs["new-2"].Name, "Counter", "null: the element's name")

    def test_proxy_userdefined(self):
        """A proxy of a kind of its own gives a type USERDEFINED whose ElementType is the proxy's ObjectType."""
        model, cs = self.counter()
        cs.apply([{"tool": "change_class", "ids": ["new-1"], "ifc_class": "IfcBuildingElementProxy", "predefined_type": "USERDEFINED", "object_type": "Fireplace"},
                  {"tool": "define_type_from_element", "id": "new-1", "name": "Fireplace 1"}])
        e, t = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual((t.is_a(), t.PredefinedType, t.ElementType, e.PredefinedType, e.ObjectType), ("IfcBuildingElementProxyType", "USERDEFINED", "Fireplace", None, None))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_door_and_ifc2x3(self):
        """An untyped door gives an IfcDoorType (IfcDoorStyle in IFC2X3) whose required attributes are filled; the element keeps its
        place in its opening."""
        for schema, cls in (("IFC4X3_ADD2", "IfcDoorType"), ("IFC4", "IfcDoorType"), ("IFC2X3", "IfcDoorStyle")):
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.STOREY, {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                          {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D"},
                          {"tool": "define_type_from_element", "id": "new-2", "name": "D9x21"}])
                door, t = cs.refs["new-2"], cs.refs["new-3"]
                self.assertEqual((t.is_a(), t.OperationType, door.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement), (cls, "NOTDEFINED", cs.refs["new-1"]))
                if schema != "IFC2X3":  # which has no IfcRelDeclares
                    self.assertEqual(len(model.by_type("IfcRelDeclares")), 1)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_profile_usage(self):
        """A column whose material is a profile set usage keeps its usage and its own shape; the type gets the profile set."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY,
                  {"tool": "define_type", "kind": "column", "name": "KVH", "predefined_type": None, "layers": None, "material": "Spruce",
                   "profile": {"profile": "rectangle", "x": 0.12, "y": 0.12, "section": None}},
                  {"tool": "create_element", "storey": "Plan 0", "ifc_class": "IfcColumn", "name": "Post", "type": "new-1", "at": [0, 0], "shape": {"profile": "type", "depth": 2.5}}])
        post = cs.refs["new-2"]
        usage = el.get_material(post, should_skip_usage=False)
        rel = post.IsTypedBy[0]
        model.remove(rel)  # a column whose type another program left out
        cs.apply([{"tool": "define_type_from_element", "id": "new-2", "name": "Post 120"}])
        t = cs.refs["new-3"]
        self.assertEqual((el.get_material(post, should_skip_usage=False), el.get_material(t), t.RepresentationMaps), (usage, usage.ForProfileSet, None))
        self.assertEqual(post.Representation.Representations[0].RepresentationType, "SweptSolid", "its own shape")
        self.assertTrue(any("keeps its own shape" in n for n in cs.notes))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        import ifcopenshell.api.root
        model, cs = self.counter()
        cs.apply([{"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [5, 0], "thickness": 0.2, "height": 2.7, "name": "W"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1, "height": 1, "sill": 1, "fill": None, "name": "O"},
                  {"tool": "create_slab", "storey": "Plan 0", "outline": [[0, 0], [5, 0], [5, 4]], "thickness": 0.2, "name": "S"},
                  {"tool": "define_type_from_element", "id": "new-1", "name": "Counter"},
                  {"tool": "create_element", "storey": "Plan 0", "ifc_class": "IfcFurniture", "name": "Chair", "at": [3, 3], "shape": {"profile": "rectangle", "x": 0.5, "y": 0.5, "depth": 0.9}}])
        bare = ifcopenshell.api.root.create_entity(model, ifc_class="IfcFurniture", name="Bare")
        before = len(model.by_type("IfcTypeObject"))
        for op, words in (({"id": "new-1"}, "has a type already"), ({"id": "new-3"}, "not a building element"), ({"id": "new-2"}, "keeps its own shape"),
                          ({"id": "new-4"}, "keeps its own shape"), ({"id": "new-6", "name": "counter"}, "same name already"),
                          ({"id": bare.GlobalId}, "no shape of its own"), ({"id": "new-5"}, "not a building element")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "define_type_from_element"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcTypeObject")), before, "a refused step leaves nothing behind")
        shared = ifcopenshell.api.root.create_entity(model, ifc_class="IfcFurniture", name="Twin")
        shared.Representation = cs.refs["new-6"].Representation
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "define_type_from_element", "id": "new-6"}])
        self.assertIn("shares its shape", str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SeparationLineTest(unittest.TestCase):
    """create_separation_line (1.33.0, catalogue 1.29.0; phase K5, the course's section 119): an IfcVirtualElement that the
    topology and create_spaces read as a wall of no thickness."""
    STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}], "grid": None}

    def plan(self, schema="IFC4X3_ADD2", changeset_id=None, line=([5, 0], [5, 4])):
        """Four walls round 8 x 4 m (new-1 to new-4) and a separation line (new-5) across them."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        c = [[0, 0], [8, 0], [8, 4], [0, 4], [0, 0]]
        cs.apply([self.STOREY] + [{"tool": "create_wall", "storey": "Plan 0", "start": a, "end": b, "thickness": 0.2, "height": 2.7} for a, b in zip(c, c[1:])]
                 + [{"tool": "create_separation_line", "storey": "Plan 0", "start": line[0], "end": line[1], "name": "Kitchen / living room"}])
        return model, cs

    def test_divides_a_room(self):
        import ifcopenshell.util.element as el
        model, cs = self.plan(changeset_id="k5")
        v = cs.refs["new-5"]
        self.assertEqual((v.is_a(), v.PredefinedType, v.ContainedInStructure[0].RelatingStructure.Name), ("IfcVirtualElement", "BOUNDARY", "Plan 0"))
        [rep] = v.Representation.Representations
        self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, v.HasAssociations), ("Axis", "Curve2D", ()), "a line, no body and no material")
        self.assertEqual([round(c, 6) for c in core._cs_placement(v.ObjectPlacement)[3]], [5.0, 0.0, 0.0])
        [storey] = core.topology(model)
        self.assertEqual((storey["walls"], storey["lines"], storey["closed"], [r["area"] for r in storey["rooms"]]), (4, 1, True, [20.0, 12.0]))
        self.assertTrue(all(v.id() in r["walls"] for r in storey["rooms"]), "it bounds both rooms")
        cs.apply([{"tool": "create_spaces", "storey": "Plan 0", "rooms": [{"at": [2, 2], "name": "Living room"}, {"at": [7, 2], "name": "Kitchen"}]}])
        living, kitchen = cs.refs["new-6"], cs.refs["new-7"]
        for s in (living, kitchen):
            [b] = [b for b in s.BoundedBy if b.RelatedBuildingElement == v]
            self.assertEqual((b.is_a(), b.PhysicalOrVirtualBoundary, b.InternalOrExternalBoundary), ("IfcRelSpaceBoundary1stLevel", "VIRTUAL", "INTERNAL"))
            z = b.ConnectionGeometry.SurfaceOnRelatingElement.BasisSurface.Position.Axis.DirectionRatios
            self.assertAlmostEqual(abs(z[0]), 1.0, 6)
        self.assertEqual(round(el.get_psets(kitchen)["Qto_SpaceBaseQuantities"]["NetFloorArea"], 6) > 0, True)
        self.assertNotIn("Pset_WallCommon", el.get_psets(v), "IsExternal is for walls")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        again = self.plan(changeset_id="k5")[1]
        self.assertEqual(cs.global_ids()[:len(again.global_ids())], again.global_ids(), "the same GlobalIds wherever the change set is applied")
        # Deleted, the rooms are one again for the topology; the spaces lose their boundaries to it.
        cs.apply([{"tool": "delete_elements", "ids": ["new-5"], "confirm": True}])
        self.assertEqual(len(core.topology(model)[0]["rooms"]), 1)
        self.assertFalse([b for s in (living, kitchen) for b in s.BoundedBy if b.RelatedBuildingElement is None])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_bounds_anew_keeping_faces(self):
        """A wall made in a room bounds the space anew, and its boundaries whose faces stay as they were keep their geometry (1.40.1):
        two versions on the same base that each add a wall in the room do not both rewrite every face of the space."""
        model, cs = self.plan()
        cs.apply([{"tool": "create_spaces", "storey": "Plan 0", "rooms": [{"at": [2, 2], "name": "Living room"}]}])
        space = [x for x in model.by_type("IfcSpace") if x.Name == "Living room"][0]
        before = {b.id(): b.ConnectionGeometry.id() for b in space.BoundedBy if b.ConnectionGeometry is not None}
        self.assertTrue(before)
        cs.apply([{"tool": "create_wall", "storey": "Plan 0", "start": [1.5, 1.0], "end": [3.5, 1.0], "thickness": 0.1, "height": 2.7}])
        after = {b.id(): b.ConnectionGeometry.id() for b in space.BoundedBy if b.ConnectionGeometry is not None}
        kept = [i for i in before if after.get(i) == before[i]]
        self.assertTrue(kept, "unchanged faces keep their IfcConnectionSurfaceGeometry: %s -> %s" % (before, after))
        self.assertEqual(sum(1 for _ in model.by_type("IfcConnectionSurfaceGeometry")), len(after), "no geometry left behind")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_closes_an_open_room(self):
        """Three walls and a line across the open side make a room, which create_spaces finds."""
        model = base_model()
        cs = core.ChangeSet(model)
        c = [[0, 4], [0, 0], [4, 0], [4, 4]]
        cs.apply([self.STOREY] + [{"tool": "create_wall", "storey": "Plan 0", "start": a, "end": b, "thickness": 0.2, "height": 2.7} for a, b in zip(c, c[1:])])
        self.assertFalse(core.topology(model)[0]["closed"])
        cs.apply([{"tool": "create_separation_line", "storey": None, "start": [0, 4], "end": [4, 4], "name": None},
                  {"tool": "create_spaces", "storey": None, "rooms": None}])
        [storey] = core.topology(model)
        self.assertEqual((storey["closed"], len(storey["rooms"]), cs.refs["new-4"].Name), (True, 1, "Separation line"))
        [space] = model.by_type("IfcSpace")
        self.assertEqual(sorted(b.PhysicalOrVirtualBoundary for b in space.BoundedBy if b.RelatedBuildingElement.is_a("IfcVirtualElement")), ["VIRTUAL"])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_ifc4_and_ifc2x3(self):
        """IFC4 and IFC2X3 have no PredefinedType on IfcVirtualElement; the boundary is VIRTUAL to it all the same."""
        for schema in ("IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.plan(schema)
                cs.apply([{"tool": "create_spaces", "storey": None, "rooms": None}])
                v = cs.refs["new-5"]
                self.assertFalse(hasattr(v, "PredefinedType"))
                bounds = [b for s in model.by_type("IfcSpace") for b in s.BoundedBy if b.RelatedBuildingElement == v]
                self.assertEqual([b.PhysicalOrVirtualBoundary for b in bounds], ["VIRTUAL", "VIRTUAL"])
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREY])
        for op, words in (({"start": [0, 0], "end": [0, 0.005]}, "at least 0.01 m apart"), ({"start": [0], "end": [1, 1]}, "start must be [x, y]"),
                          ({"start": [0, 0], "end": [1, 1], "storey": "Plan 9"}, "no storey named")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_separation_line"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcVirtualElement")), 0, "a refused step leaves nothing behind")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SpaceInsideTest(unittest.TestCase):
    """B-145 (1.33.0, catalogue 1.29.0): a space's body and quantities reach the walls' inner faces, not their axes, and its body does
    not overlap them; the topology still reads the rooms from the axes."""
    CORNERS = [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]]

    def house(self, schema="IFC4X3_ADD2", inner=True):
        """Four walls 0.2 m thick round 0..6 by 0..4 m (refs new-1 to new-4), with an inner wall 0.1 m thick at x = 4 (new-5) and
        its two rooms as spaces (new-6 west, new-7 east), all in one change set."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id="b145")
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
                 + [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W%d" % i}
                    for i, (a, b) in enumerate(zip(self.CORNERS, self.CORNERS[1:]))]
                 + [{"tool": "create_wall", "storey": "Plan 1", "start": [4, 0], "end": [4, 4], "thickness": 0.1, "height": 2.7, "name": "Inner"},
                    {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [2, 2], "name": "West"}, {"at": [5, 2], "name": "East"}], "height": 2.5}])
        return model, cs

    @staticmethod
    def bounds(cs, space):
        return tuple(round(v, 6) + 0.0 for v in cs.space_outline(space).bounds)

    def test_inside_the_faces(self):
        import ifcopenshell.util.element as el
        from shapely.ops import unary_union
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.house(schema)
                west, east = cs.refs["new-6"], cs.refs["new-7"]
                self.assertEqual(self.bounds(cs, west), (0.1, 0.1, 3.95, 3.9), "to the outer walls' and the inner wall's faces")
                self.assertEqual(self.bounds(cs, east), (4.05, 0.1, 5.9, 3.9))
                feet = unary_union([cs.prism_of(w)[0] for w in model.by_type("IfcWall")])
                for s in (west, east):
                    self.assertLess(cs.space_outline(s).intersection(feet).area, 1e-9, "the body does not overlap the walls")
                q = el.get_psets(west)["Qto_SpaceBaseQuantities"]
                area = 3.85 * 3.8
                self.assertEqual({k: round(v, 6) for k, v in q.items() if k != "id"},
                                 {"Height": 2.5, "GrossPerimeter": round(2 * (3.85 + 3.8), 6), "GrossFloorArea": round(area, 6), "NetFloorArea": round(area, 6),
                                  "GrossVolume": round(area * 2.5, 6), "NetVolume": round(area * 2.5, 6)})
                walls = sorted(b.RelatedBuildingElement.Name for b in west.BoundedBy if b.RelatedBuildingElement.is_a("IfcWall"))
                self.assertEqual(walls, ["Inner", "W0", "W2", "W3"], "bounded by its walls' faces")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                topo = core._ifc_topology(model)
                self.assertEqual([r["area"] for r in topo[0]["rooms"]], [16.0, 8.0], "the topology still reads the axes")
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [2, 2], "name": "Again"}]}])
                self.assertIn("lies in the space", str(caught.exception))

    def test_moved_and_thicker_walls(self):
        """A moved wall and a thicker one take the spaces' faces with them (fit_spaces), to the faces again."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        west, east = cs.refs["new-6"], cs.refs["new-7"]
        cs.apply([{"tool": "transform_elements", "ids": ["new-5"], "dx": -1, "dy": 0, "dz": 0}])
        self.assertEqual((self.bounds(cs, west), self.bounds(cs, east)), ((0.1, 0.1, 2.95, 3.9), (3.05, 0.1, 5.9, 3.9)))
        self.assertEqual(round(el.get_psets(east)["Qto_SpaceBaseQuantities"]["GrossFloorArea"], 6), round(2.85 * 3.8, 6))
        cs.apply([{"tool": "edit_element", "id": "new-5", "thickness": 0.3}])
        self.assertEqual((self.bounds(cs, west), self.bounds(cs, east)), ((0.1, 0.1, 2.85, 3.9), (3.15, 0.1, 5.9, 3.9)))
        self.assertEqual(round(el.get_psets(west)["Qto_SpaceBaseQuantities"]["NetFloorArea"], 6), round(2.75 * 3.8, 6))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_space_drawn_to_the_axes(self):
        """A space drawn to the axes, as before 1.33.0, is fitted to the faces when a wall along it moves."""
        model, cs = self.house()
        west = cs.refs["new-6"]
        item, frame = cs.space_body(west)
        old = item.SweptArea
        from shapely.geometry import box
        item.SweptArea = cs.room_profile(frame, box(0, 0, 4, 4))
        cs.drop(old)
        self.assertEqual(self.bounds(cs, west), (0.0, 0.0, 4.0, 4.0))
        cs.apply([{"tool": "transform_elements", "ids": ["new-5"], "dx": -1, "dy": 0, "dz": 0}])
        self.assertEqual(self.bounds(cs, west), (0.1, 0.1, 2.95, 3.9))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class TerrainTest(unittest.TestCase):
    """create_terrain and cut_terrain (1.34.0, catalogue 1.30.0; phase K5, the course's sections 126, 127 and 135): the ground of the
    site from a grid of heights or from triangles, and cut under a building's footprint."""

    @staticmethod
    def rows(n=9, m=11):
        """A grid of n rows of m heights, sloping up along x and y with a wave in it."""
        return [[round(10 + 0.1 * i + 0.05 * j + 0.3 * math.sin(i * 0.7) * math.cos(j * 0.4), 3) for j in range(m)] for i in range(n)]

    def ground(self, schema="IFC4X3_ADD2", changeset_id=None, rows=None):
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([{"tool": "create_terrain", "grid": {"origin": [-2, -1], "step": 1, "rows": rows or self.rows()}, "name": "Ground"}])
        return model, cs, cs.refs["new-1"]

    @staticmethod
    def surface(e):
        item = e.Representation.Representations[0].Items[0]
        pts = [tuple(p) for p in item.Coordinates.CoordList]
        return item, pts, [tuple(i - 1 for i in t) for t in item.CoordIndex]

    @staticmethod
    def area(pts, t):
        a, b, c = (pts[i] for i in t)
        return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0

    def open_edges(self, pts, tris):
        """The plan length of the edges that only one triangle has: the surface's border, so that a crack shows as more of it."""
        count = {}
        for t in tris:
            for k in range(3):
                edge = tuple(sorted((t[k], t[(k + 1) % 3])))
                count[edge] = count.get(edge, 0) + 1
        self.assertLessEqual(max(count.values()), 2, "no edge has three triangles")
        return round(sum(math.dist(pts[a][:2], pts[b][:2]) for (a, b), n in count.items() if n == 1), 6)

    def test_grid(self):
        import ifcopenshell.util.element as el
        rows = self.rows()
        rows[0][0] = None  # the corner square loses both its triangles, and the corner point goes
        model, cs, t = self.ground(rows=rows)
        self.assertEqual((t.is_a(), t.PredefinedType, t.Name, el.get_container(t).is_a()), ("IfcGeographicElement", "TERRAIN", "Ground", "IfcSite"))
        self.assertEqual(t.ObjectPlacement.PlacementRelTo, model.by_type("IfcSite")[0].ObjectPlacement)
        [rep] = t.Representation.Representations
        self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType), ("Body", "Tessellation"))
        item, pts, tris = self.surface(t)
        self.assertEqual((item.is_a(), item.Closed, set(item.Flags)), ("IfcTriangulatedIrregularNetwork", False, {0}))
        self.assertEqual((len(pts), len(tris)), (9 * 11 - 1, 2 * 8 * 10 - 2))
        self.assertTrue(all(self.area(pts, x) > 0 for x in tris), "counter-clockwise seen from above")
        self.assertIn((1.0, 3.0, rows[4][3]), pts, "a height where the grid puts it: origin (-2, -1), step 1")
        self.assertEqual(round(sum(self.area(pts, x) for x in tris), 6), 10 * 8 - 1)
        self.assertEqual(self.open_edges(pts, tris), 2 * (10 + 8))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_ifc4_and_points(self):
        """IFC4: an IfcTriangulatedFaceSet; points with triangles, one of them clockwise, and a point no triangle uses."""
        model = base_model("IFC4")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_terrain", "points": [[0, 0, 1], [10, 0, 2], [10, 10, 3], [0, 10, 2], [5, 5, 4], [99, 99, 0]],
                   "triangles": [[0, 1, 4], [1, 2, 4], [2, 4, 3], [3, 0, 4]], "name": None}])
        t = cs.refs["new-1"]
        item, pts, tris = self.surface(t)
        self.assertEqual((item.is_a(), item.Closed, len(pts), len(tris), t.Name), ("IfcTriangulatedFaceSet", False, 5, 4, "Terrain"))
        self.assertTrue(all(self.area(pts, x) > 0 for x in tris), "the clockwise triangle turned")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_project_coordinates(self):
        """A site placed away from the origin and turned: the terrain's points are still where the project's coordinates put them."""
        model = base_model()
        site = model.by_type("IfcSite")[0]
        cs = core.ChangeSet(model)
        site.ObjectPlacement = cs.placement(None, 100, 50, 2, 0.0, 1.0)
        cs.apply([{"tool": "create_terrain", "points": [[0, 0, 1], [10, 0, 2], [10, 10, 3]], "triangles": [[0, 1, 2]]}])
        t = cs.refs["new-1"]
        m = core._cs_placement(t.ObjectPlacement)
        self.assertEqual([[round(c, 9) + 0.0 for c in core._cs_at(m, p)] for p in self.surface(t)[1]], [[0.0, 0.0, 1.0], [10.0, 0.0, 2.0], [10.0, 10.0, 3.0]])

    def test_cut_away(self):
        """An L-shaped footprint whose corners lie between the grid's points: in IFC 4.3 the ground inside stays, flagged -2 (a
        void), and the surface stays closed; in IFC4 it goes, and the hole's border is the outline."""
        outline = [[0.3, 0.3], [6.5, 0.3], [6.5, 4.5], [3.2, 4.5], [3.2, 6.7], [0.3, 6.7]]
        hole = 6.2 * 4.2 + 2.9 * 2.2
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                model, cs, t = self.ground(schema, changeset_id="cut")
                guid, z = t.GlobalId, {p[:2]: p[2] for p in self.surface(t)[1]}
                cs.apply([{"tool": "cut_terrain", "id": guid, "outline": outline, "level": None}])
                self.assertEqual(t.GlobalId, guid)
                self.assertIn(t.id(), [c["id"] for c in cs.created], "made in this change set, so not listed as changed as well")
                item, pts, tris = self.surface(t)
                self.assertTrue(all(self.area(pts, x) > 0 for x in tris))
                for p in pts:
                    if p[:2] in z:
                        self.assertEqual(p[2], z[p[:2]], "the grid's points keep their heights")
                if schema == "IFC4X3_ADD2":
                    void = [x for x, f in zip(tris, item.Flags) if f == -2]
                    self.assertEqual(set(item.Flags), {0, -2})
                    self.assertAlmostEqual(sum(self.area(pts, x) for x in void), hole, 6)
                    self.assertAlmostEqual(sum(self.area(pts, x) for x in tris), 80, 6)
                    self.assertEqual(self.open_edges(pts, tris), 36.0, "closed along the outline: the border is the grid's alone")
                else:
                    self.assertAlmostEqual(sum(self.area(pts, x) for x in tris), 80 - hole, 6)
                    self.assertEqual(self.open_edges(pts, tris), round(36.0 + 2 * (6.2 + 6.4), 6), "the grid's border and the outline")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_laid_flat(self):
        """A footprint with its corners on the grid's lines and between them, laid flat at 9.5 m: the points inside and on the outline
        are at the level, the rest keep their heights, and nothing cracks."""
        from shapely.geometry import Point, Polygon
        outline = [[1, 1], [5.5, 1], [5.5, 4], [1, 4]]
        model, cs, t = self.ground()
        before = {p[:2]: p[2] for p in self.surface(t)[1]}
        cs.apply([{"tool": "cut_terrain", "id": "new-1", "outline": outline, "level": 9.5}])
        item, pts, tris = self.surface(t)
        pad = Polygon(outline)
        for p in pts:
            if pad.buffer(1e-9).covers(Point(p[:2])):
                self.assertEqual(p[2], 9.5)
            elif p[:2] in before:
                self.assertEqual(p[2], before[p[:2]])
        self.assertEqual(set(item.Flags), {0})
        self.assertAlmostEqual(sum(self.area(pts, x) for x in tris), 80, 6)
        self.assertEqual(self.open_edges(pts, tris), 36.0)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_global_ids(self):
        def run():
            model, cs, t = self.ground(changeset_id="k6")
            cs.apply([{"tool": "cut_terrain", "id": "new-1", "outline": [[1, 1], [4, 1], [4, 4]], "level": None}])
            return cs.global_ids()
        self.assertEqual(run(), run(), "the same GlobalIds wherever the change set is applied")

    def test_refused(self):
        model, cs, t = self.ground()
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 0", "elevation": 0}], "grid": None},
                  {"tool": "create_wall", "storey": "Plan 0", "start": [0, 0], "end": [4, 0]}])
        grid = {"origin": [0, 0], "step": 1, "rows": [[0, 0], [0, 0]]}
        made = [({"grid": grid, "points": [[0, 0, 0]] * 3, "triangles": [[0, 1, 2]]}, "not both"),
                ({"grid": None}, "give a grid"), ({"grid": dict(grid, rows=[[0, 0], [0]])}, "as many heights"),
                ({"grid": dict(grid, step=101)}, "at most 100 m"), ({"grid": dict(grid, rows=[[0, None], [None, 0]])}, "make no triangle"),
                ({"grid": dict(grid, rows=[[0, "high"], [0, 0]])}, "must be a number"),
                ({"grid": dict(grid, rows=[[0] * 50001] * 2)}, "at most 100000 points"),
                ({"points": [[0, 0, 0], [1, 1, 0], [2, 2, 0]], "triangles": [[0, 1, 2]]}, "stands on edge"),
                ({"points": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 3]]}, "three indices"),
                ({"points": [[0, 0], [1, 0, 0], [0, 1, 0]], "triangles": [[0, 1, 2]]}, "[x, y, z]")]
        for op, words in made:
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_terrain"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcGeographicElement")), 1, "a refused step leaves nothing behind")
        item = t.Representation.Representations[0].Items[0]
        cut = [({"id": "new-2"}, "must name a terrain"), ({"outline": [[0, 0], [4, 4], [4, 0], [0, 4]]}, "crosses itself"),
               ({"outline": [[50, 50], [60, 50], [60, 60]]}, "covers none"), ({"outline": [[1.1, 1.05], [1.3, 1.05], [1.3, 1.1]]}, "inside one triangle"),
               ({"outline": [[0, 0], [1]]}, "at least three"), ({"level": "low"}, "level must be a number")]
        for op, words in cut:
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "cut_terrain", "id": "new-1", "outline": [[0, 0], [2, 0], [2, 2]]}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(t.Representation.Representations[0].Items[0].id(), item.id(), "a refused cut leaves the terrain as it was")
        model, cs, t = self.ground("IFC4")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "cut_terrain", "id": "new-1", "outline": [[-5, -5], [20, -5], [20, 20], [-5, 20]]}])
        self.assertIn("delete it instead", str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(base_model("IFC2X3")).apply([{"tool": "create_terrain", "grid": grid}])
        self.assertIn("'Facetation'", str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class BuildingTest(unittest.TestCase):
    """create_building and create_storeys_and_grid's building (1.34.0, catalogue 1.30.0; phase K5, the course's sections 128 and
    129): a second house on the site, placed and turned, with storeys of the same names as the first's."""
    STOREYS = [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 2.8}]

    @staticmethod
    def box(storey):
        c = [[0, 0], [8, 0], [8, 5], [0, 5], [0, 0]]
        return [{"tool": "create_wall", "storey": storey, "start": a, "end": b, "thickness": 0.2, "height": 2.7} for a, b in zip(c, c[1:])]

    def site(self, schema="IFC4X3_ADD2", changeset_id=None):
        """The base building with Plan 1 and Plan 2 and four walls (new-1 to new-4), and House B (new-5) at (40, 10), 1 m down and
        turned a quarter, with its own Plan 1 and Plan 2 and four walls (new-6 to new-9)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": self.STOREYS, "grid": None}] + self.box("Plan 1")
                 + [{"tool": "create_building", "name": "House B", "long_name": "Housing type B", "at": [40, 10], "elevation": -1, "rotation": 90},
                    {"tool": "create_storeys_and_grid", "building": "new-5", "storeys": self.STOREYS, "grid": None}] + self.box("House B/Plan 1"))
        return model, cs

    def test_second_house(self):
        import ifcopenshell.util.element as el
        model, cs = self.site()
        site, first, b = model.by_type("IfcSite")[0], model.by_type("IfcBuilding")[0], cs.refs["new-5"]
        self.assertEqual((b.is_a(), b.Name, b.LongName, b.CompositionType, el.get_aggregate(b)), ("IfcBuilding", "House B", "Housing type B", "ELEMENT", site))
        self.assertEqual(b.ObjectPlacement.PlacementRelTo, site.ObjectPlacement)
        m = core._cs_placement(b.ObjectPlacement)
        self.assertEqual([[round(c, 9) + 0.0 for c in v] for v in m], [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [40.0, 10.0, -1.0]])
        own = cs.storeys_of(b)
        self.assertEqual(([s.Name for s in own], [s.Name for s in cs.storeys_of(first)]), (["Plan 1", "Plan 2"], ["Plan 1", "Plan 2"]), "storeys of their own")
        wall = cs.refs["new-6"]
        self.assertEqual(el.get_container(wall), own[0])
        self.assertEqual(sorted({tuple(round(c, 6) + 0.0 for c in p[:2]) for p in cs.world_points(wall)})[:2], [(39.9, 9.9), (39.9, 18.1)],
                         "drawn from (0, 0) to (8, 0) in the turned building: from (40, 10) to (40, 18)")
        self.assertEqual(min(round(p[2], 6) for p in cs.world_points(wall)), -1.0)
        # A storey both buildings have is refused by its name alone, and taken as building/storey or by its GlobalId.
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_spaces", "storey": "Plan 1", "rooms": None}])
        self.assertIn("building/storey (Building/Plan 1, House B/Plan 1)", str(caught.exception))
        cs.apply([{"tool": "create_spaces", "storey": "house b/plan 1", "rooms": None}, {"tool": "create_spaces", "storey": cs.storeys_of(first)[0].GlobalId, "rooms": None}])
        ours = [s for s in model.by_type("IfcSpace") if el.get_aggregate(s) == own[0]]
        self.assertEqual(len(ours), 1)
        self.assertAlmostEqual(el.get_psets(ours[0])["Qto_SpaceBaseQuantities"]["Height"], 2.8, 6, "up to House B's own Plan 2")
        self.assertEqual(cs.storey(None), cs.storeys_of(first)[0], "without a name: the first building's lowest storey")
        self.assertEqual([(s["storey"], s["closed"]) for s in core.topology(model)][:2], [("Plan 1", True), ("Plan 1", True)])
        # An existing storey is found in the building named, not in another.
        cs.apply([{"tool": "create_storeys_and_grid", "building": "House B", "storeys": [{"name": "Plan 2", "elevation": 2.8, "description": "Upper"}], "grid": None}])
        self.assertEqual(([s.Description for s in cs.storeys_of(b)], [s.Description for s in cs.storeys_of(first)]), ([None, "Upper"], [None, None]))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_global_ids(self):
        self.assertEqual(self.site(changeset_id="k5")[1].global_ids(), self.site(changeset_id="k5")[1].global_ids(),
                         "the same GlobalIds wherever the change set is applied")

    def test_ifc4_and_ifc2x3(self):
        """The height above the sea that set_site gave goes to the new building's ElevationOfRefHeight, which IFC 4.3 deprecates."""
        for schema in ("IFC4", "IFC2X3", "IFC4X3_ADD2"):
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 12.5},
                          {"tool": "create_building", "name": "Shed", "at": [5, 5], "elevation": -0.5}])
                b = cs.refs["new-1"]
                self.assertEqual(b.ElevationOfRefHeight, None if schema == "IFC4X3_ADD2" else 12.0)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs = self.site()
        for op, words in (({"name": " "}, "needs a name"), ({"name": "A/B"}, "cannot have a slash"), ({"name": "house b"}, "already"),
                          ({"name": "C", "elevation": 300}, "at most 200 m"), ({"name": "C", "at": [1]}, "at must be [x, y]")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_building"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcBuilding")), 2, "a refused step leaves nothing behind")
        for building, words in (("new-6", "must name a building"), ("House C", "no building named 'House C'")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "create_storeys_and_grid", "building": building, "storeys": [{"name": "Plan 9", "elevation": 9}], "grid": None}])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcBuildingStorey")), 4)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply(self.box("House B/Plan 9"))
        self.assertIn("House B/Plan 2", str(caught.exception), "the storeys listed with their buildings")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SiteGridTest(unittest.TestCase):
    """create_site, create_building's site, create_grid and edit_grid (1.46.0, catalogue 1.39.0; Dataspatium's PLAN 27 c, F621 a):
    a second site with a building in it, and grids where IFC allows them, in a site, a building or a storey (bSI rule SPS007)."""
    STOREYS = [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}]
    AXES = {"u_axes": [{"tag": "A", "start": [0, -1], "end": [0, 11]}, {"tag": "B", "start": [6, -1], "end": [6, 11]}],
            "v_axes": [{"tag": "1", "start": [-1, 0], "end": [7, 0]}, {"tag": "2", "start": [-1, 10], "end": [7, 10]}]}

    @staticmethod
    def world(e, p):
        """A point (x, y) of e's frame in the world, in metres, rounded."""
        return [round(c, 9) + 0.0 for c in core._cs_at(core._cs_placement(e.ObjectPlacement), (p[0], p[1], 0.0))]

    @staticmethod
    def lines(g):
        """The grid's axes as {tag: [[x, y], [x, y]]} in its own plane."""
        return {a.AxisTag: [[round(c, 9) + 0.0 for c in p.Coordinates] for p in a.AxisCurve.Points] for axes in (g.UAxes, g.VAxes) for a in axes}

    def check_footprint(self, g):
        """One FootPrint, GeometricCurveSet, whose curve set holds exactly the axes' own curves, in Model/FootPrint."""
        [rep] = [r for r in g.Representation.Representations if r.RepresentationIdentifier == "FootPrint"]
        self.assertEqual((rep.RepresentationType, rep.ContextOfItems.ContextIdentifier, rep.ContextOfItems.ParentContext.ContextType), ("GeometricCurveSet", "FootPrint", "Model"))
        [item] = rep.Items
        self.assertEqual(sorted(c.id() for c in item.Elements), sorted(a.AxisCurve.id() for axes in (g.UAxes, g.VAxes) for a in axes))

    def site_and_house(self, schema="IFC4X3_ADD2"):
        """A second site North (new-1) at (100, 50), 2 m up and turned a quarter, with House N (new-2) in it at (110, 60), and its
        storeys Plan 1 and Plan 2."""
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_site", "name": "North", "long_name": "North plot", "description": "Bought 2026", "at": [100, 50], "elevation": 2, "rotation": 90},
                  {"tool": "create_building", "name": "House N", "site": "new-1", "at": [110, 60], "elevation": 2.5},
                  {"tool": "create_storeys_and_grid", "building": "House N", "storeys": self.STOREYS, "grid": None}])
        return model, cs

    def test_site_and_building_in_it(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site_and_house(schema)
                project, first = model.by_type("IfcProject")[0], model.by_type("IfcSite")[0]
                site, house = cs.refs["new-1"], cs.refs["new-2"]
                self.assertEqual((site.is_a(), site.Name, site.LongName, site.Description, site.CompositionType, el.get_aggregate(site)),
                                 ("IfcSite", "North", "North plot", "Bought 2026", "ELEMENT", project))
                self.assertIsNone(site.ObjectPlacement.PlacementRelTo, "a site is placed in the project's coordinates")
                m = core._cs_placement(site.ObjectPlacement)
                self.assertEqual([[round(c, 9) + 0.0 for c in v] for v in m], [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [100.0, 50.0, 2.0]])
                self.assertEqual((el.get_aggregate(house), house.ObjectPlacement.PlacementRelTo), (site, site.ObjectPlacement))
                self.assertEqual(self.world(house, (0, 0)), [110.0, 60.0, 2.5], "at stays in the project's coordinates")
                self.assertTrue(any("site 'North' is in project" in n for n in cs.notes), cs.notes)
                cs.apply([{"tool": "create_building", "name": "Shed N", "site": "north"}, {"tool": "create_building", "name": "Shed N2", "site": site.GlobalId},
                          {"tool": "create_building", "name": "Shed N3", "site": site.id()}, {"tool": "create_building", "name": "Shed S"}])
                self.assertEqual([el.get_aggregate(cs.refs["new-%d" % i]) for i in (3, 4, 5, 6)], [site, site, site, first], "by name, GlobalId and id; null the first")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_site_refused(self):
        model, cs = self.site_and_house()
        for op, words in (({"tool": "create_site", "name": " "}, "needs a name"), ({"tool": "create_site", "name": "north"}, "a site named 'north' already"),
                          ({"tool": "create_site", "name": "South", "elevation": 300}, "at most 200 m"), ({"tool": "create_site", "name": "South", "at": [1]}, "at must be [x, y]"),
                          ({"tool": "create_building", "name": "X", "site": "new-2"}, "site must name a site (IfcSite), not IfcBuilding"),
                          ({"tool": "create_building", "name": "X", "site": "East"}, "no site named 'East'; the sites are 'Site', 'North'")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([op])
                self.assertIn(words, str(caught.exception))
        self.assertEqual((len(model.by_type("IfcSite")), len(model.by_type("IfcBuilding"))), (2, 2), "a refused step leaves nothing behind")

    def test_grids(self):
        """A rectangular grid in a building, applying to its two storeys, and one of axes given in a storey, in every schema; the
        grid of create_storeys_and_grid has the same tags and lines as before, and a FootPrint too."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site_and_house(schema)
                house = cs.refs["new-2"]
                plan1, plan2 = cs.storeys_of(house)
                cs.apply([{"tool": "create_grid", "name": "Main", "container": "House N", "storeys": ["House N/Plan 1", plan2.GlobalId],
                           "rectangular": {"x_spacing": 6, "x_count": 3, "y_spacing": 5, "y_count": 2}, "origin": [1, 2], "rotation": 90},
                          dict({"tool": "create_grid", "name": "Plan grid", "container": "House N/Plan 2"}, **self.AXES),
                          {"tool": "create_grid", "name": "Site grid", "container": "new-1", "rectangular": {"x_spacing": 10, "x_count": 1, "y_spacing": 10, "y_count": 1}},
                          {"tool": "create_storeys_and_grid", "storeys": [], "grid": {"x_spacing": 6, "x_count": 2, "y_spacing": 5, "y_count": 1}}])
                main, plan, on_site = cs.refs["new-3"], cs.refs["new-4"], cs.refs["new-5"]
                self.assertEqual(([a.AxisTag for a in main.UAxes], [a.AxisTag for a in main.VAxes]), (["A", "B", "C", "D"], ["1", "2", "3"]))
                self.assertEqual(self.lines(main)["D"], [[18.0, 0.0], [18.0, 10.0]])
                self.assertEqual(self.lines(main)["3"], [[0.0, 10.0], [18.0, 10.0]])
                self.assertTrue(all(a.SameSense and a.AxisCurve.is_a("IfcPolyline") for axes in (main.UAxes, main.VAxes) for a in axes))
                self.assertEqual(getattr(main, "PredefinedType", None), None if schema == "IFC2X3" else "RECTANGULAR")
                self.assertEqual(getattr(plan, "PredefinedType", None), None, "axes given one by one say no system")
                self.assertEqual((el.get_container(main), main.ObjectPlacement.PlacementRelTo), (house, house.ObjectPlacement))
                self.assertEqual(self.world(main, (6, 0)), [111.0, 68.0, 2.5], "B1 at origin (1, 2) and 6 m along the grid's x, turned a quarter")
                refs = [r for r in model.by_type("IfcRelReferencedInSpatialStructure") if main in r.RelatedElements]
                self.assertEqual(sorted(r.RelatingStructure.id() for r in refs), sorted([plan1.id(), plan2.id()]))
                self.assertEqual((el.get_container(plan), el.get_container(on_site)), (plan2, cs.refs["new-1"]))
                self.assertEqual(self.lines(plan), {"A": [[0.0, -1.0], [0.0, 11.0]], "B": [[6.0, -1.0], [6.0, 11.0]], "1": [[-1.0, 0.0], [7.0, 0.0]], "2": [[-1.0, 10.0], [7.0, 10.0]]})
                old = next(g for g in model.by_type("IfcGrid") if g.Name == "Grid")
                self.assertEqual(self.lines(old), {"A": [[0.0, 0.0], [0.0, 5.0]], "B": [[6.0, 0.0], [6.0, 5.0]], "C": [[12.0, 0.0], [12.0, 5.0]],
                                                   "1": [[0.0, 0.0], [12.0, 0.0]], "2": [[0.0, 5.0], [12.0, 5.0]]})
                for g in (main, plan, on_site, old):
                    self.check_footprint(g)
                self.assertTrue(any("grid 'Main' has 4 U axes (A to D) and 3 V axes (1 to 3), in building 'House N'; it applies to House N/Plan 1, House N/Plan 2 as well" in n for n in cs.notes), cs.notes)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_grid_refused(self):
        model, cs = self.site_and_house()
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": self.STOREYS, "grid": None},
                  {"tool": "create_site", "name": "Twin"}, {"tool": "create_building", "name": "Twin", "site": "new-3"},
                  {"tool": "create_wall", "storey": "House N/Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3},
                  dict({"tool": "create_grid", "name": "Taken", "container": "North"}, **self.AXES)])
        project = model.by_type("IfcProject")[0]
        rect = {"x_spacing": 6, "x_count": 1, "y_spacing": 5, "y_count": 1}
        one = {"tag": "A", "start": [0, 0], "end": [0, 5]}
        for op, words in (({"container": "Project", "rectangular": rect}, "not directly in the project 'Project'"),
                          ({"container": project.GlobalId, "rectangular": rect}, "not directly in the project (IfcProject"),
                          ({"container": "new-5", "rectangular": rect}, "container must name a site, a building or a storey, not IfcWall"),
                          ({"container": "Twin", "rectangular": rect}, "give the container by its GlobalId"),
                          ({"container": "Nowhere", "rectangular": rect}, "no site, building or storey named 'Nowhere'"),
                          ({"container": "Plan 1", "rectangular": rect}, "storeys of 2 buildings are named 'Plan 1'"),
                          ({"container": "North", "name": "taken", "rectangular": rect}, "a grid named 'taken' already"),
                          ({"container": "North", "name": " ", "rectangular": rect}, "a grid needs a name"),
                          ({"container": "North"}, "give the axes"),
                          ({"container": "North", "rectangular": rect, "u_axes": [one], "v_axes": [one]}, "not both"),
                          ({"container": "North", "u_axes": [one]}, "give the axes"),
                          ({"container": "North", "u_axes": [one], "v_axes": [dict(one, tag="1")] * 2}, "the tag '1' is given twice"),
                          ({"container": "North", "u_axes": [one], "v_axes": [one]}, "the tag 'A' is given twice"),
                          ({"container": "North", "u_axes": [one], "v_axes": [{"tag": "1", "start": [0, 0], "end": [0.005, 0]}]}, "at least 0.01 m apart"),
                          ({"container": "North", "u_axes": [one], "v_axes": []}, "v_axes must be a list of 1 to 101 axes"),
                          ({"container": "North", "u_axes": [dict(one, tag=str(i)) for i in range(102)], "v_axes": [dict(one, tag="x")]}, "u_axes has at most 101 axes"),
                          ({"container": "North", "u_axes": [{"tag": "A", "start": [0, 0]}], "v_axes": [one]}, "u_axes[0] end must be [x, y]"),
                          ({"container": "North", "rectangular": dict(rect, x_count=101)}, "at most 100"),
                          ({"container": "House N", "storeys": ["House N/Plan 1", "House N/Plan 1"], "rectangular": rect}, "listed twice"),
                          ({"container": "House N/Plan 1", "storeys": ["House N/Plan 1"], "rectangular": rect}, "lies in storey House N/Plan 1 already"),
                          ({"container": "House N", "storeys": ["new-1"], "rectangular": rect}, "storeys must name storeys (IfcBuildingStorey), not IfcSite"),
                          ({"container": "North", "origin": [1, 2, 3], "rectangular": rect}, "origin must be [x, y]")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_grid", "name": "G"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcGrid")), 1, "a refused step leaves nothing behind")

    def grid_with_column(self, schema="IFC4X3_ADD2"):
        """Plan grid (new-3) on House N's Plan 1, and a column (new-4) placed on its crossing A/1 by an IfcGridPlacement."""
        model, cs = self.site_and_house(schema)
        cs.apply([dict({"tool": "create_grid", "name": "Plan grid", "container": "House N/Plan 1"}, **self.AXES),
                  {"tool": "create_element", "storey": "House N/Plan 1", "ifc_class": "IfcColumn", "name": "C1", "at": [0, 0], "type": None,
                   "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 2.5}}])
        g, column = cs.refs["new-3"], cs.refs["new-4"]
        a, one = g.UAxes[0], g.VAxes[0]
        crossing = model.create_entity("IfcVirtualGridIntersection", IntersectingAxes=[a, one], OffsetDistances=[0.0, 0.0])
        old = column.ObjectPlacement
        column.ObjectPlacement = model.create_entity("IfcGridPlacement", PlacementLocation=crossing)
        cs.drop(old)
        return model, g, column

    def test_edit_grid(self):
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, g, column = self.grid_with_column(schema)
                before = {a.AxisTag: a.id() for axes in (g.UAxes, g.VAxes) for a in axes}
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "edit_grid", "grid": "plan grid", "changes": [
                    {"tag": "A", "move": [0.5, 0]}, {"tag": "2", "rename": "3"}, {"add": "v", "tag": "2", "start": [-1, 5], "end": [7, 5]},
                    {"add": "u", "tag": "C", "start": [12, -1], "end": [12, 11]}, {"remove": "B"}, {"tag": "A", "move": [0, 0.25]},
                    {"tag": "C", "move": [-1, 0]}]}])
                self.assertEqual(([a.AxisTag for a in g.UAxes], [a.AxisTag for a in g.VAxes]), (["A", "C"], ["1", "3", "2"]))
                after = {a.AxisTag: a.id() for axes in (g.UAxes, g.VAxes) for a in axes}
                self.assertEqual((after["A"], after["1"], after["3"]), (before["A"], before["1"], before["2"]), "the axes that stay keep their identity")
                self.assertEqual(self.lines(g)["A"], [[0.5, -0.75], [0.5, 11.25]], "moved twice: the moves add up")
                self.assertEqual(self.lines(g)["2"], [[-1.0, 5.0], [7.0, 5.0]])
                self.assertEqual(self.lines(g)["C"], [[11.0, -1.0], [11.0, 11.0]], "added and then moved: drawn where it ends up")
                self.assertEqual(len([e for e in model.by_type("IfcGridAxis") if e.AxisTag == "B"]), 0, "the removed axis is gone")
                self.check_footprint(g)
                self.assertIn(column.id(), cs.changed, "the column on the moved axis A moved with it")
                self.assertIn(g.id(), cs.changed)
                self.assertEqual([p for p in model.by_type("IfcCartesianPoint") if not model.get_total_inverses(p)], [], "no point left behind")
                self.assertEqual([c for c in model.by_type("IfcPolyline") if not model.get_total_inverses(c)], [])
                self.assertTrue(any("grid 'Plan grid': 1 moved, 1 renamed, 2 added, 1 removed; it has 2 U axes (A to C) and 3 V axes (1 to 2)" in n for n in cs.notes), cs.notes)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_edit_grid_extended(self):
        """extend: the axes that cross a moved one still reach it, with what they had past it (P-1990, 1.102.0)."""
        def moved(changes, extend=True, schema="IFC4", more=()):
            model, g, _ = self.grid_with_column(schema)
            cs = core.ChangeSet(model)
            cs.apply(list(more) + [dict({"tool": "edit_grid", "grid": "Plan grid", "changes": changes}, **({} if extend is None else {"extend": extend}))])
            self.check_footprint(g)
            self.assertEqual([p for p in model.by_type("IfcCartesianPoint") if not model.get_total_inverses(p)], [], "no point left behind")
            self.assertEqual(rule_errors(model), [])
            return self.lines(g), [n for n in cs.notes if "made longer" in n]
        was = {"A": [[0, -1], [0, 11]], "B": [[6, -1], [6, 11]], "1": [[-1, 0], [7, 0]], "2": [[-1, 10], [7, 10]]}
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            lines, notes = moved([{"tag": "B", "move": [4, 0]}], schema=schema)
            self.assertEqual(lines, dict(was, **{"B": [[10, -1], [10, 11]], "1": [[-1, 0], [11, 0]], "2": [[-1, 10], [11, 10]]}))
            self.assertEqual(notes, ["grid 'Plan grid': made longer, so as to cross the moved axes still: 1, 2"])
        self.assertEqual(moved([{"tag": "B", "move": [4, 0]}], None), (dict(was, B=[[10, -1], [10, 11]]), []), "as before without it")
        self.assertEqual(moved([{"tag": "B", "move": [-2, 0]}]), (dict(was, B=[[4, -1], [4, 11]]), []), "none is made shorter")
        self.assertEqual(moved([{"tag": "A", "move": [-3, 0]}, {"tag": "1", "move": [0, -5]}])[0],
                         {"A": [[-3, -6], [-3, 11]], "B": [[6, -6], [6, 11]], "1": [[-4, -5], [7, -5]], "2": [[-4, 10], [7, 10]]}, "both ways, the moved ones too")
        self.assertEqual(moved([{"tag": t, "move": [50, 0]} for t in "AB12"])[1], [], "the whole grid moved as it is")
        lines, notes = moved([{"add": "v", "tag": "3", "start": [-1, 20], "end": [7, 20]}, {"tag": "B", "move": [1, 0]}])
        self.assertEqual((lines["3"], lines["A"], lines["1"]), ([[-1, 20], [7, 20]], [[0, -1], [0, 11]], [[-1, 0], [7, 0]]), "what did not cross is left, and B is still reached")

    def test_edit_grid_refused(self):
        model, g, column = self.grid_with_column()
        cs = core.ChangeSet(model)
        lines = self.lines(g)
        for changes, words in (([{"remove": "A"}], "axis 'A' of grid 'Plan grid' cannot be removed, since #%d 'C1' stands on it (IfcGridPlacement)" % column.id()),
                               ([{"remove": "B"}, {"tag": "A", "move": [1, 0]}, {"remove": "Q"}], "change 3: grid 'Plan grid' has no axis tagged 'Q'; its axes are A, 1, 2"),
                               ([{"remove": "2"}, {"remove": "1"}], "change 2: axis '1' is the last of the V axes of grid 'Plan grid'"),
                               ([{"tag": "1", "rename": "2"}], "an axis tagged '2' already"),
                               ([{"tag": "1", "rename": "1"}], "has that tag already"),
                               ([{"add": "v", "tag": "A", "start": [0, 3], "end": [6, 3]}], "an axis tagged 'A' already"),
                               ([{"add": "w", "tag": "Z", "start": [0, 3], "end": [6, 3]}], "add is u or v"),
                               ([{"add": "v", "tag": "3", "start": [0, 3], "end": [0, 3]}], "at least 0.01 m apart"),
                               ([{"tag": "A", "move": [0, 0]}], "nothing would move"),
                               ([{"tag": "A", "move": [1, 0], "rename": "Z"}], "change 1 must be one of {tag, move: [dx, dy]}"),
                               ([], "changes must be a list"),
                               ([{"tag": "A", "rename": "Z"}] * 102, "at most 101 changes")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_grid", "grid": g.GlobalId, "changes": changes}])
                self.assertIn(words, str(caught.exception))
                self.assertEqual(self.lines(g), lines, "a refused step changes nothing")
        for grid, words in (("Nowhere", "no grid named 'Nowhere'; the grids are 'Plan grid'"), (column.id(), "grid must name a grid (IfcGrid), not IfcColumn")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_grid", "grid": grid, "changes": [{"tag": "A", "rename": "Z"}]}])
                self.assertIn(words, str(caught.exception))

    @staticmethod
    def circles(g):
        """The grid's circular axes as {tag: (class, [cx, cy], radius, [trim1, trim2] or None)}, in its own plane and units."""
        out = {}
        for axes in (g.UAxes, g.VAxes):
            for a in axes:
                c = core.ChangeSet.grid_circle(a.AxisCurve)
                if c is not None:
                    trims = ([round(float(t.wrappedValue), 9) + 0.0 for t in a.AxisCurve.Trim1 + a.AxisCurve.Trim2 if t.is_a("IfcParameterValue")]
                             if a.AxisCurve.is_a("IfcTrimmedCurve") else None)
                    out[a.AxisTag] = (a.AxisCurve.is_a(), [round(v, 9) + 0.0 for v in c.Position.Location.Coordinates], round(float(c.Radius), 9), trims)
        return out

    @staticmethod
    def drawn(g):
        """The points IfcOpenShell's geometry draws of the grid's FootPrint (curves included), in the grid's own plane."""
        import ifcopenshell.geom
        settings = ifcopenshell.geom.settings()
        settings.set("dimensionality", ifcopenshell.ifcopenshell_wrapper.CURVES)
        v = ifcopenshell.geom.create_shape(settings, g).geometry.verts
        return [(v[i], v[i + 1]) for i in range(0, len(v), 3)]

    RADIAL = {"center": [6, 5], "radii": [4, 8], "angles": [0, 45, 90, 135, 180], "start_angle": 0, "end_angle": 180, "inner": 2}

    def test_radial_grids(self):
        """A radial grid of arcs and one of full circles (1.50.0, PLAN 27 d), and circular axes given one by one, in every schema:
        circles tagged A, B, … from the inside out (U), radial lines 1, 2, … (V), as Revit exports a radial grid; an arc is an
        IfcTrimmedCurve of an IfcCircle trimmed by parameter in radians here, a full circle the IfcCircle; the FootPrint holds them,
        IfcOpenShell draws them, and the schema's rules hold."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site_and_house(schema)
                cs.apply([{"tool": "create_grid", "name": "Rotunda", "container": "House N/Plan 1", "radial": self.RADIAL, "origin": [1, 2], "rotation": 90},
                          {"tool": "create_grid", "name": "Ring", "container": "House N", "radial": {"center": None, "radii": [3, 6, 9], "angles": [-30, 90, 210]}},
                          {"tool": "create_grid", "name": "Mixed", "container": "North",
                           "u_axes": [{"tag": "R", "arc": {"center": None, "radius": 5, "start_angle": 300, "end_angle": 420}}, {"tag": "S", "arc": {"center": [1, 1], "radius": 2}}],
                           "v_axes": [{"tag": "1", "start": [0, 0], "end": [10, 0]}]}])
                rotunda, ring, mixed = cs.refs["new-3"], cs.refs["new-4"], cs.refs["new-5"]
                self.assertEqual(([a.AxisTag for a in rotunda.UAxes], [a.AxisTag for a in rotunda.VAxes]), (["A", "B"], ["1", "2", "3", "4", "5"]))
                self.assertEqual(self.circles(rotunda), {"A": ("IfcTrimmedCurve", [6.0, 5.0], 4.0, [0.0, round(math.pi, 9)]), "B": ("IfcTrimmedCurve", [6.0, 5.0], 8.0, [0.0, round(math.pi, 9)])})
                arc = rotunda.UAxes[0].AxisCurve
                self.assertEqual((arc.SenseAgreement, arc.MasterRepresentation, arc.BasisCurve.Position.is_a(), arc.BasisCurve.Position.RefDirection), (True, "PARAMETER", "IfcAxis2Placement2D", None))
                lines = {a.AxisTag: [[round(c, 9) + 0.0 for c in p.Coordinates] for p in a.AxisCurve.Points] for a in rotunda.VAxes}
                self.assertEqual((lines["1"], lines["3"], lines["5"]), ([[8.0, 5.0], [14.0, 5.0]], [[6.0, 7.0], [6.0, 13.0]], [[4.0, 5.0], [-2.0, 5.0]]),
                                 "each from inner 2 m to the largest radius, 8 m, from the center")
                self.assertTrue(all(a.SameSense for axes in (rotunda.UAxes, rotunda.VAxes) for a in axes))
                self.assertEqual(self.circles(ring), {t: ("IfcCircle", [0.0, 0.0], r, None) for t, r in (("A", 3.0), ("B", 6.0), ("C", 9.0))})
                ring_lines = {a.AxisTag: [[round(c, 9) + 0.0 for c in p.Coordinates] for p in a.AxisCurve.Points] for a in ring.VAxes}
                self.assertEqual(ring_lines["2"], [[0.0, 0.0], [0.0, 9.0]], "from the center, at null inner")
                self.assertEqual(self.circles(mixed), {"R": ("IfcTrimmedCurve", [0.0, 0.0], 5.0, [round(math.radians(300), 9), round(math.radians(60), 9)]),
                                                       "S": ("IfcCircle", [1.0, 1.0], 2.0, None)}, "420 degrees is 60, across 0 counter-clockwise")
                self.assertEqual([getattr(g, "PredefinedType", None) for g in (rotunda, ring, mixed)], [None, None, None] if schema == "IFC2X3" else ["RADIAL", "RADIAL", None])
                self.assertEqual(el.get_container(rotunda), cs.storeys_of(cs.refs["new-2"])[0])
                for g in (rotunda, ring, mixed):
                    self.check_footprint(g)
                drawn = self.drawn(rotunda)
                outer = [p for p in drawn if abs(math.dist(p, (6, 5)) - 8) < 1e-6]
                self.assertTrue(outer and all(p[1] > 5 - 1e-6 for p in outer), "the arcs run counter-clockwise from 0 to 180 degrees, above the center")
                self.assertTrue(any(math.dist(p, (-2, 5)) < 1e-6 for p in outer) and any(math.dist(p, (14, 5)) < 1e-6 for p in outer))
                around = [p for p in self.drawn(ring) if abs(math.hypot(*p) - 9) < 1e-6]
                self.assertTrue(all(any(sx * p[0] > 6 or sy * p[1] > 6 for p in around) for sx, sy in ((1, 0), (-1, 0), (0, 1), (0, -1))), "a full circle drawn all round")
                self.assertTrue(any("grid 'Rotunda' has 2 U axes (A to B) and 5 V axes (1 to 5), in storey 'House N/Plan 1'" in n for n in cs.notes), cs.notes)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_radial_in_degrees(self):
        """A model whose plane angle unit is the degree trims its arcs in degrees, and a slab that follows the grids takes in their
        circular axes (grid_curve_points)."""
        import ifcopenshell.api.unit
        model = base_model("IFC4")
        assignment = model.by_type("IfcUnitAssignment")[0]
        radian = next(u for u in assignment.Units if getattr(u, "UnitType", None) == "PLANEANGLEUNIT")
        degree = ifcopenshell.api.unit.add_conversion_based_unit(model, name="degree")
        assignment.Units = [u for u in assignment.Units if u != radian] + [degree]
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "create_grid", "name": "Quarter", "container": "Plan 1", "radial": {"radii": [5], "angles": [0, 90], "start_angle": 0, "end_angle": 90}}])
        g = cs.refs["new-1"]
        self.assertEqual(self.circles(g)["A"][3], [0.0, 90.0], "parameters in the model's degrees")
        drawn = [p for p in self.drawn(g) if abs(math.hypot(*p) - 5) < 1e-6]
        self.assertTrue(all(p[0] > -1e-6 and p[1] > -1e-6 for p in drawn) and any(math.dist(p, (0, 5)) < 1e-6 for p in drawn), "a quarter circle")
        self.assertEqual([[round(c, 6) + 0.0 for c in p] for p in cs.grid_outline()], [[0.0, 0.0], [5.0, 0.0], [5.0, 5.0], [0.0, 5.0]])
        cs.apply([{"tool": "create_grid", "name": "Round", "container": "Plan 1", "radial": {"center": [20, 0], "radii": [2], "angles": [0]}}])
        self.assertEqual([[round(c, 6) + 0.0 for c in p] for p in cs.grid_outline()], [[0.0, -2.0], [22.0, -2.0], [22.0, 5.0], [0.0, 5.0]], "the full circle all round")
        self.assertEqual(rule_errors(model), [])

    def test_radial_refused(self):
        model, cs = self.site_and_house()
        rect = {"x_spacing": 6, "x_count": 1, "y_spacing": 5, "y_count": 1}
        radial = {"radii": [4, 8], "angles": [0, 90]}
        line = {"tag": "1", "start": [0, 0], "end": [10, 0]}
        for op, words in (({"rectangular": rect, "radial": radial}, "not both rectangular and radial"),
                          ({"radial": radial, "u_axes": [line], "v_axes": [dict(line, tag="2")]}, "not both radial and u_axes and v_axes"),
                          ({"radial": [4, 8]}, "radial must be an object {center, radii, angles"),
                          ({"radial": dict(radial, spokes=3)}, "radial takes no field spokes; its fields are center, radii, angles"),
                          ({"radial": dict(radial, radii=[])}, "radial radii must be a list of 1 to 101 radii"),
                          ({"radial": dict(radial, angles=list(range(102)))}, "radial angles must be a list of 1 to 101 angles"),
                          ({"radial": dict(radial, radii=["4"])}, "radial: radii must be a number"),
                          ({"radial": dict(radial, radii=[8, 4])}, "radial radii must increase"),
                          ({"radial": dict(radial, radii=[0])}, "the first at least 0.01 m"),
                          ({"radial": dict(radial, angles=[0, 0])}, "radial angles must increase"),
                          ({"radial": dict(radial, angles=[0, 360])}, "within less than a full turn"),
                          ({"radial": dict(radial, start_angle=0)}, "give start_angle and end_angle both"),
                          ({"radial": dict(radial, start_angle=90, end_angle=90)}, "end_angle must lie above start_angle"),
                          ({"radial": dict(radial, start_angle=0, end_angle=360)}, "leave both null for full circles"),
                          ({"radial": dict(radial, angles=[0, 120], start_angle=0, end_angle=90)}, "the angle 120 lies outside the arcs, which run from start_angle 0 to end_angle 90"),
                          ({"radial": dict(radial, radii=[0.01], angles=[0], start_angle=0, end_angle=10)}, "the innermost arc must be at least 0.01 m long"),
                          ({"radial": dict(radial, inner=8)}, "inner must be 0 or more and outer at least 0.01 m beyond it"),
                          ({"radial": dict(radial, inner=-1)}, "inner must be 0 or more"),
                          ({"radial": dict(radial, center=[1])}, "radial center must be [x, y]"),
                          ({"u_axes": [{"tag": "R", "arc": {"radius": 0}}], "v_axes": [line]}, "u_axes[0]: radius must be at least 0.01 m"),
                          ({"u_axes": [{"tag": "R", "arc": {"radius": 2, "start_angle": 0}}], "v_axes": [line]}, "u_axes[0]: give start_angle and end_angle both"),
                          ({"u_axes": [{"tag": "R", "arc": {"radius": 2}, "start": [0, 0]}], "v_axes": [line]}, "u_axes[0] must be an object {tag, start, end}, or {tag, arc}"),
                          ({"u_axes": [{"tag": "R", "arc": {"radius": 2, "spin": 1}}], "v_axes": [line]}, "u_axes[0].arc takes no field spin; its fields are center, radius, start_angle, end_angle"),
                          ({"u_axes": [{"tag": "R", "arc": {"radius": 0.01, "start_angle": 0, "end_angle": 1}}], "v_axes": [line]}, "the arc must be at least 0.01 m long")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_grid", "name": "G", "container": "North"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcGrid")), 0, "a refused step leaves nothing behind")

    def test_edit_radial(self):
        """edit_grid on circular axes (1.50.0): an arc added (and moved after), an arc and a full circle moved (their circles'
        centers), renamed and removed; the axes that stay keep their identity and nothing is left behind; a RECTANGULAR grid that
        gets a circular axis is IRREGULAR."""
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site_and_house(schema)
                cs.apply([{"tool": "create_grid", "name": "Rotunda", "container": "House N/Plan 1", "radial": self.RADIAL},
                          {"tool": "create_grid", "name": "Ring", "container": "House N", "radial": {"radii": [3], "angles": [0, 180]}},
                          {"tool": "create_grid", "name": "Rect", "container": "House N/Plan 2", "rectangular": {"x_spacing": 6, "x_count": 1, "y_spacing": 5, "y_count": 1}}])
                rotunda, ring, rect = cs.refs["new-3"], cs.refs["new-4"], cs.refs["new-5"]
                a = rotunda.UAxes[0]
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "edit_grid", "grid": "Rotunda", "changes": [
                    {"tag": "A", "move": [1, 0]}, {"add": "u", "tag": "C", "arc": {"center": [6, 5], "radius": 10, "start_angle": 0, "end_angle": 180}},
                    {"tag": "C", "move": [0, 1]}, {"tag": "B", "rename": "B2"}, {"remove": "5"}]},
                          {"tool": "edit_grid", "grid": "Ring", "changes": [{"tag": "A", "move": [-2, 0.5]}]},
                          {"tool": "edit_grid", "grid": "Rect", "changes": [{"add": "v", "tag": "R", "arc": {"radius": 3}}]}])
                pi = round(math.pi, 9)
                self.assertEqual(self.circles(rotunda), {"A": ("IfcTrimmedCurve", [7.0, 5.0], 4.0, [0.0, pi]), "B2": ("IfcTrimmedCurve", [6.0, 5.0], 8.0, [0.0, pi]),
                                                         "C": ("IfcTrimmedCurve", [6.0, 6.0], 10.0, [0.0, pi])})
                self.assertEqual(rotunda.UAxes[0].id(), a.id(), "the moved axis keeps its identity")
                self.assertEqual([x.AxisTag for x in rotunda.VAxes], ["1", "2", "3", "4"])
                self.assertEqual(self.circles(ring)["A"], ("IfcCircle", [-2.0, 0.5], 3.0, None))
                self.assertEqual((self.circles(rect)["R"], getattr(rect, "PredefinedType", None)), (("IfcCircle", [0.0, 0.0], 3.0, None), None if schema == "IFC2X3" else "IRREGULAR"))
                for g in (rotunda, ring, rect):
                    self.check_footprint(g)
                for cls in ("IfcCartesianPoint", "IfcAxis2Placement2D", "IfcCircle", "IfcTrimmedCurve", "IfcPolyline", "IfcGridAxis"):
                    self.assertEqual([x for x in model.by_type(cls) if not model.get_total_inverses(x)], [], cls + ": nothing left behind")
                self.assertTrue(any("grid 'Rotunda': 1 moved, 1 renamed, 1 added, 1 removed; it has 3 U axes (A to C) and 4 V axes (1 to 4)" in n for n in cs.notes), cs.notes)
                self.assertEqual(any("with a circular axis it is IRREGULAR, no longer RECTANGULAR" in n for n in cs.notes), schema != "IFC2X3")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_edit_radial_shared_and_refused(self):
        """A circle two arcs share is made the moved axis's own, and an arc trimmed by points moves its points; adding an arc with
        a start, a bad arc and moving a curve of another kind are refused."""
        model, cs = self.site_and_house()
        cs.apply([{"tool": "create_grid", "name": "Rotunda", "container": "House N/Plan 1", "radial": self.RADIAL}])
        g = cs.refs["new-3"]
        a, b = g.UAxes
        old = b.AxisCurve.BasisCurve
        b.AxisCurve.BasisCurve = a.AxisCurve.BasisCurve  # B's arc on A's circle: two axes share one circle
        cs.drop(old)
        a.AxisCurve.Trim1 = [cs.point(10.0, 5.0)] + list(a.AxisCurve.Trim1)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_grid", "grid": "Rotunda", "changes": [{"tag": "A", "move": [0, 1]}]}])
        self.assertEqual((self.circles(g)["A"][1], self.circles(g)["B"][1]), ([6.0, 6.0], [6.0, 5.0]), "B keeps the circle where it was")
        self.assertEqual(list(a.AxisCurve.Trim1[0].Coordinates), [10.0, 6.0], "the trimming point moved with the arc")
        g.VAxes[0].AxisCurve = model.createIfcEllipse(model.createIfcAxis2Placement2D(cs.point(0.0, 0.0), None), 2.0, 1.0)
        for changes, words in (([{"add": "u", "tag": "C", "arc": {"radius": 10}, "start": [0, 0]}], "change 1 must be one of"),
                               ([{"add": "u", "tag": "C", "arc": {"radius": -1}}], "change 1: radius must be at least 0.01 m"),
                               ([{"add": "u", "tag": "C", "arc": {"radius": 10, "end_angle": 5}}], "give start_angle and end_angle both"),
                               ([{"tag": "1", "move": [1, 0]}], "axis '1' of grid 'Rotunda' is drawn as IfcEllipse; only an axis drawn as an IfcPolyline, an IfcCircle or an IfcTrimmedCurve of one is moved")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_grid", "grid": "Rotunda", "changes": changes}])
                self.assertIn(words, str(caught.exception))

    def test_copy_into_its_site(self):
        """copy_building places the copy in its original's site, where copy_class aggregates it."""
        import ifcopenshell.util.element as el
        model, cs = self.site_and_house()
        cs.apply([{"tool": "create_wall", "storey": "House N/Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3},
                  {"tool": "copy_building", "id": "House N", "name": "House N2", "at": [130, 60], "elevation": 2.5}])
        site, copy = cs.refs["new-1"], next(b for b in model.by_type("IfcBuilding") if b.Name == "House N2")
        self.assertEqual((el.get_aggregate(copy), copy.ObjectPlacement.PlacementRelTo), (site, site.ObjectPlacement))
        self.assertEqual(self.world(copy, (0, 0)), [130.0, 60.0, 2.5])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class DimensionTest(unittest.TestCase):
    """create_dimension (1.47.0, catalogue 1.40.0; decision F623 a): a measurement of Dataspatium's Mät written as an IfcAnnotation
    DIMENSION as Bonsai writes one, in plan when its points lie at one height, else in 3D."""
    START = [{"tool": "create_building", "name": "House B", "at": [40, 10], "elevation": -1, "rotation": 90},
             {"tool": "create_storeys_and_grid", "building": "new-1", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
             {"tool": "create_dimension", "container": "House B/Plan 2", "points": [[40, 10, 2], [45, 10, 2], [45, 12.25, 2]], "name": "Hall", "description": "Measured on site"},
             {"tool": "create_dimension", "container": "Site", "points": [[1, 2, 0], [4, 6, 12]]}]

    @staticmethod
    def coords(curve):
        """A curve's points: an IfcIndexedPolyCurve's list, or an IfcPolyline's points."""
        if curve.is_a("IfcPolyline"):
            return [[round(c, 9) + 0.0 for c in p.Coordinates] for p in curve.Points]
        return [[round(c, 9) + 0.0 for c in p] for p in curve.Points.CoordList]

    def test_in_plan_and_in_3d(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply(self.START)
                plan, rise = cs.refs["new-2"], cs.refs["new-3"]
                storey = cs.storeys_of(cs.refs["new-1"])[1]
                for e, name, description in ((plan, "Hall", "Measured on site"), (rise, None, None)):
                    self.assertEqual((e.is_a(), e.Name, e.Description, e.ObjectType, getattr(e, "PredefinedType", None)),
                                     ("IfcAnnotation", name, description, "DIMENSION", "DIMENSION" if schema == "IFC4X3_ADD2" else None))
                self.assertEqual((el.get_container(plan), el.get_container(rise)), (storey, model.by_type("IfcSite")[0]))
                self.assertEqual(plan.ObjectPlacement.PlacementRelTo, storey.ObjectPlacement, "placed relative to its container")
                m = core._cs_placement(plan.ObjectPlacement)
                self.assertEqual([[round(c, 9) + 0.0 for c in v] for v in m], [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [40.0, 10.0, 2.0]],
                                 "at its first point, in the project's axes although the building is turned")
                curve = "IfcPolyline" if schema == "IFC2X3" else "IfcIndexedPolyCurve"
                for e, kind, rep_type, view, points in ((plan, "Plan", "Annotation2D", "PLAN_VIEW", [[0.0, 0.0], [5.0, 0.0], [5.0, 2.25]]),
                                                        (rise, "Model", "GeometricSet", "MODEL_VIEW", [[0.0, 0.0, 0.0], [3.0, 4.0, 12.0]])):
                    [rep] = e.Representation.Representations
                    c = rep.ContextOfItems
                    self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, c.ContextType, c.ContextIdentifier, c.TargetView),
                                     ("Annotation", rep_type, kind, "Annotation", view))
                    [item] = rep.Items
                    [line] = item.Elements
                    self.assertEqual((item.is_a(), line.is_a(), self.coords(line)), ("IfcGeometricCurveSet", curve, points))
                self.assertEqual(cs.notes, ["dimension of 3 points, 7.25 m along its 2 stretches, in storey 'House B/Plan 2' (in plan)",
                                            "dimension of 2 points, 13 m along its stretch, in site 'Site' (in 3D)"])
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])
                cs.apply([{"tool": "create_dimension", "container": storey.GlobalId, "points": [[40, 10, 2], [41, 10, 2]]}])
                self.assertEqual(len([c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Annotation"]), 2,
                                 "the sub-contexts are made once")
                cs.apply([{"tool": "delete_elements", "ids": ["new-2", "new-3", "new-4"], "confirm": True}])
                self.assertEqual(list(model.by_type("IfcAnnotation")), [])
                for cls in ("IfcShapeRepresentation", "IfcGeometricCurveSet", "IfcPolyline", "IfcLocalPlacement", "IfcCartesianPoint") + (("IfcCartesianPointList",) if schema != "IFC2X3" else ()):
                    self.assertEqual([x for x in model.by_type(cls) if not model.get_total_inverses(x)], [], "delete_elements leaves no %s behind" % cls)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_refused(self):
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply(self.START[:2] + [{"tool": "create_wall", "storey": "House B/Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}])
        line = [[0, 0, 0], [1, 0, 0]]
        for op, words in (({"container": "Project", "points": line}, "a dimension lies in a site, a building or a storey (bSI rule SPS007), not directly in the project 'Project'"),
                          ({"container": model.by_type("IfcProject")[0].GlobalId, "points": line}, "not directly in the project (IfcProject"),
                          ({"container": "new-2", "points": line}, "container must name a site, a building or a storey, not IfcWall"),
                          ({"container": None, "points": line}, "container names the site, building or storey the dimension lies in"),
                          ({"container": "Site", "points": line[:1]}, "points must be a list of 2 to 100 points"),
                          ({"container": "Site", "points": [[i, 0, 0] for i in range(101)]}, "at most 100 points"),
                          ({"container": "Site", "points": [[0, 0], [1, 0]]}, "point 1 must be [x, y, z]"),
                          ({"container": "Site", "points": [[0, 0, 0], [1, 0, True]]}, "point 2 must be [x, y, z]"),
                          ({"container": "Site", "points": [[0, 0, 0], [1, 0, float("nan")]]}, "point 2 must be [x, y, z]"),
                          ({"container": "Site", "points": [[0, 0, 0], [1, 0, 0], [1, 0.0009, 0]]}, "points 2 and 3 are less than 1 mm apart")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_dimension"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(list(model.by_type("IfcAnnotation")), [], "a refused step leaves nothing behind")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class SpatialTest(unittest.TestCase):
    """create_spatial (1.49.0, catalogue 1.42.0; Dataspatium's PLAN 27 c, decision F621 a): the spatial classes under every parent
    the IFC standards allow, per schema, and nothing else."""
    FACILITIES = {"IfcFacility": "IfcFacilityPartCommon", "IfcBridge": "IfcBridgePart", "IfcRoad": "IfcRoadPart", "IfcRailway": "IfcRailwayPart",
                  "IfcMarineFacility": "IfcMarinePart"}
    SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")

    @classmethod
    def table(cls, schema):
        """The children each parent class takes in the schema, as the Dataspatium app's review of the standards gives them."""
        f = set(cls.FACILITIES)
        out = {"IfcProject": {"IfcSite", "IfcBuilding"}, "IfcSite": {"IfcSite", "IfcBuilding", "IfcSpace"}, "IfcBuilding": {"IfcBuilding", "IfcBuildingStorey"},
               "IfcBuildingStorey": {"IfcBuildingStorey", "IfcSpace"}, "IfcSpace": {"IfcSpace"}}
        if schema == "IFC4":
            out["IfcProject"] |= {"IfcSpatialZone", "IfcExternalSpatialElement", "IfcSpace"}
            out["IfcSite"] |= {"IfcExternalSpatialElement"}
            out.update({"IfcExternalSpatialElement": set(), "IfcSpatialZone": set()})
        if schema == "IFC4X3_ADD2":
            out["IfcProject"] |= {"IfcSpatialZone", "IfcExternalSpatialElement", "IfcSpace"} | f
            out["IfcSite"] |= {"IfcExternalSpatialElement"} | f
            out["IfcBuilding"] |= {"IfcSpace"}
            out.update({"IfcExternalSpatialElement": {"IfcExternalSpatialElement"}, "IfcSpatialZone": {"IfcSpatialZone"}})
            for facility, part in cls.FACILITIES.items():
                out[facility] = {facility, part, "IfcSpace"}
                out[part] = {"IfcSpace", part} | f
        return out

    def parent_of(self, model, cs, schema, cls):
        """An element of the class to put children in: the base model's project, site and building, else one made by create_spatial."""
        if cls in self.made:
            return self.made[cls]
        fixed = {"IfcProject": model.by_type("IfcProject")[0], "IfcSite": model.by_type("IfcSite")[0], "IfcBuilding": model.by_type("IfcBuilding")[0]}
        if cls in fixed:
            return fixed[cls]
        up = {"IfcBuildingStorey": "IfcBuilding", "IfcSpace": "IfcBuildingStorey", "IfcExternalSpatialElement": "IfcProject", "IfcSpatialZone": "IfcProject"}
        up.update({f: "IfcSite" for f in self.FACILITIES})
        up.update({p: f for f, p in self.FACILITIES.items()})
        above = self.parent_of(model, cs, schema, up[cls])
        cs.apply([{"tool": "create_spatial", "ifc_class": cls, "parent": above.GlobalId, "name": "The " + cls}])
        self.made[cls] = cs.refs["new-%d" % cs.n_created]
        return self.made[cls]

    def test_every_combination(self):
        """Each parent class of the schema takes exactly the table's children, each made once under it: aggregated there, PARTIAL in
        its own class where the class has CompositionType, with a ref; the model keeps to the schema's rules."""
        import ifcopenshell.util.element as el
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                self.made = {}
                table = self.table(schema)
                for parent_class, children in table.items():
                    self.assertEqual(set(cs.spatial_children(parent_class)), children, parent_class)
                self.assertEqual(cs.spatial_children("IfcWall"), [])
                made = 0
                for parent_class, children in table.items():
                    parent = self.parent_of(model, cs, schema, parent_class)
                    for child in sorted(children):
                        if schema == "IFC2X3" and (parent_class, child) == ("IfcProject", "IfcSite"):
                            continue  # the base model's site is the one IFC2X3 allows (test_second_site_in_ifc2x3)
                        with self.subTest(parent=parent_class, child=child):
                            cs.apply([{"tool": "create_spatial", "ifc_class": child, "parent": parent.GlobalId, "name": "%s in %s" % (child, parent_class)}])
                            e = cs.refs["new-%d" % cs.n_created]
                            made += 1
                            self.assertEqual((e.is_a(), e.Name, el.get_aggregate(e)), (child, "%s in %s" % (child, parent_class), parent))
                            has = "CompositionType" in e.get_info()
                            self.assertEqual(getattr(e, "CompositionType", None), ("PARTIAL" if child == parent_class else "ELEMENT") if has else None)
                            if child in self.FACILITIES.values():
                                self.assertEqual(e.UsageType, "NOTDEFINED", "IFC requires a part's UsageType")
                            if schema == "IFC2X3" and child == "IfcSpace":
                                self.assertEqual(e.InteriorOrExteriorSpace, "NOTDEFINED", "IFC2X3 requires it")
                self.assertGreater(made, 8)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_refused_where_ifc_does_not_allow_it(self):
        """A child the parent does not take names what goes there; a class the schema lacks, or create_spatial does not make, names
        the classes it makes; and a refused step leaves nothing behind."""
        cases = (("IFC4X3_ADD2", {"ifc_class": "IfcBuildingStorey", "parent": "Site"},
                  "IFC does not put IfcBuildingStorey under IfcSite 'Site' (IfcSite) in IFC4X3_ADD2; under it go IfcSite, IfcBuilding, IfcSpace, IfcExternalSpatialElement, IfcFacility"),
                 ("IFC4", {"ifc_class": "IfcSpace", "parent": "Building"}, "under it go IfcBuilding, IfcBuildingStorey"),
                 ("IFC4X3_ADD2", {"ifc_class": "IfcBuilding", "parent": None, "name": "A/B"}, "cannot have a slash"),
                 ("IFC2X3", {"ifc_class": "IfcSpatialZone", "parent": None}, "ifc_class must be one of IfcSite, IfcBuilding, IfcBuildingStorey, IfcSpace in IFC2X3, not 'IfcSpatialZone'"),
                 ("IFC4", {"ifc_class": "IfcRoad", "parent": "Site"}, "in IFC4, not 'IfcRoad'"),
                 ("IFC4X3_ADD2", {"ifc_class": "IfcFacilityPart", "parent": "Site"}, "IfcFacilityPart is abstract: use IfcFacilityPartCommon"),
                 ("IFC4X3_ADD2", {"ifc_class": "IfcWall", "parent": "Site"}, "ifc_class must be one of"),
                 ("IFC2X3", {"ifc_class": "IfcSite", "parent": "project"}, "IFC2X3 puts at most one site under the project, which has 'Site'"))
        for schema, op, words in cases:
            with self.subTest(words):
                model = base_model(schema)
                before = len(model.by_type("IfcRoot"))
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(model).apply([dict({"tool": "create_spatial", "name": "X"}, **op)])
                self.assertIn(words, str(caught.exception))
                self.assertEqual(len(model.by_type("IfcRoot")), before, "a refused step leaves nothing behind")

    def test_second_site_in_ifc2x3(self):
        """IFC2X3 takes one site under the project: refused beside the base model's, made when the project has none."""
        model = base_model("IFC2X3")
        project = model.by_type("IfcProject")[0]
        for rel in list(project.IsDecomposedBy):
            model.remove(rel)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_spatial", "ifc_class": "IfcSite", "name": "Only"}])
        self.assertEqual([s.Name for r in project.IsDecomposedBy for s in r.RelatedObjects], ["Only"])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_spatial", "ifc_class": "IfcSite", "name": "Second"}])
        self.assertIn("at most one site under the project, which has 'Only'", str(caught.exception))

    def test_placement_and_storey_elevation(self):
        """at, elevation and rotation are the project's, each left out its parent's; a storey's Elevation is its height above its
        building (not in IFC 4.3); a part storey is PARTIAL."""
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                top = "Site" if schema == "IFC2X3" else None  # IFC2X3's project has its one site
                cs.apply([{"tool": "create_spatial", "ifc_class": "IfcSite", "parent": top, "name": "North", "at": [100, 50], "elevation": 2, "rotation": 90},
                          {"tool": "create_spatial", "ifc_class": "IfcSite", "parent": "North", "name": "North east"},
                          {"tool": "create_spatial", "ifc_class": "IfcBuilding", "parent": "new-1", "name": "House N", "at": [110, 60], "elevation": 2.5, "rotation": 0},
                          {"tool": "create_spatial", "ifc_class": "IfcBuildingStorey", "parent": "House N", "name": "Plan 1", "elevation": 2.5},
                          {"tool": "create_spatial", "ifc_class": "IfcBuildingStorey", "parent": "House N", "name": "Plan 2", "elevation": 5.5},
                          {"tool": "create_spatial", "ifc_class": "IfcBuildingStorey", "parent": "House N/Plan 2", "name": "Mezzanine", "elevation": 7}])
                north, east, house, plan1, plan2, mezzanine = (cs.refs["new-%d" % i] for i in range(1, 7))
                rows = lambda e: [[round(c, 9) + 0.0 for c in v] for v in core._cs_placement(e.ObjectPlacement)]  # noqa: E731
                self.assertEqual(north.ObjectPlacement.PlacementRelTo, None if top is None else model.by_type("IfcSite")[0].ObjectPlacement)
                self.assertEqual(north.CompositionType, "ELEMENT" if top is None else "PARTIAL")
                self.assertEqual(rows(north), [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [100.0, 50.0, 2.0]])
                self.assertEqual((east.ObjectPlacement.PlacementRelTo, rows(east)), (north.ObjectPlacement, rows(north)), "the parent's own place and turn")
                self.assertEqual(east.CompositionType, "PARTIAL")
                self.assertEqual(rows(house), [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [110.0, 60.0, 2.5]], "in the project's coordinates")
                self.assertEqual(house.ObjectPlacement.PlacementRelTo, north.ObjectPlacement)
                self.assertEqual(rows(mezzanine)[3], [110.0, 60.0, 7.0], "at the building's origin, at its own height")
                self.assertEqual(mezzanine.CompositionType, "PARTIAL")
                self.assertEqual([getattr(s, "Elevation", None) for s in (plan1, plan2, mezzanine)], [None] * 3 if schema == "IFC4X3_ADD2" else [0.0, 3.0, 4.5])
                self.assertEqual(cs.storey("House N/Mezzanine"), mezzanine)
                self.assertTrue(any("IfcBuildingStorey 'Mezzanine' is in IfcBuildingStorey 'Plan 2' as a part of it (CompositionType PARTIAL), at (110, 60), 7 m up, "
                                    "turned 0 degrees" in n for n in cs.notes), cs.notes)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_predefined_types(self):
        """predefined_type checked against the class's enumeration in the schema, USERDEFINED with object_type; a part's usage_type."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_spatial", "ifc_class": "IfcRoad", "parent": "Site", "name": "Access road", "predefined_type": "USERDEFINED", "object_type": "Private road"},
                  {"tool": "create_spatial", "ifc_class": "IfcRoadPart", "parent": "new-1", "name": "Carriageway", "predefined_type": "carriageway", "usage_type": "LONGITUDINAL"},
                  {"tool": "create_spatial", "ifc_class": "IfcBridge", "parent": "Site", "name": "Bridge", "predefined_type": "ARCHED"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Building", "name": "Hall", "long_name": "Entrance hall", "predefined_type": "SPACE"}])
        road, lane, bridge, hall = (cs.refs["new-%d" % i] for i in range(1, 5))
        self.assertEqual((road.PredefinedType, road.ObjectType), ("USERDEFINED", "Private road"))
        self.assertEqual((lane.PredefinedType, lane.UsageType, lane.CompositionType), ("CARRIAGEWAY", "LONGITUDINAL", "ELEMENT"))
        self.assertEqual((bridge.PredefinedType, hall.PredefinedType, hall.LongName, hall.Representation), ("ARCHED", "SPACE", "Entrance hall", None))
        for op, words in (({"ifc_class": "IfcRoad", "predefined_type": "USERDEFINED"}, "IfcRoad USERDEFINED needs ObjectType"),
                          ({"ifc_class": "IfcBridge", "predefined_type": "SUSPENDED"}, "SUSPENDED is not a PredefinedType of IfcBridge in IFC4X3_ADD2; it takes ARCHED"),
                          ({"ifc_class": "IfcSpace", "predefined_type": "INTERNAL"}, "INTERNAL is deprecated for IfcSpace"),
                          ({"ifc_class": "IfcSite", "predefined_type": "ELEMENT"}, "IfcSite has no PredefinedType in IFC4X3_ADD2"),
                          ({"ifc_class": "IfcSpace", "usage_type": "LATERAL"}, "usage_type is a facility part's"),
                          ({"ifc_class": "IfcFacility", "parent": "new-1"}, "IFC does not put IfcFacility under IfcRoad 'Access road'"),
                          ({"ifc_class": "IfcFacilityPartCommon", "parent": "new-1"}, "under it go IfcRoad, IfcRoadPart, IfcSpace")):
            with self.subTest(words):
                before = len(model.by_type("IfcRoot"))
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_spatial", "parent": "Site", "name": "Y"}, **op)])
                self.assertIn(words, str(caught.exception))
                self.assertEqual(len(model.by_type("IfcRoot")), before, "a refused step leaves nothing behind")
        self.assertEqual(rule_errors(model), [])

    def test_parent_and_names(self):
        """The parent by name, building/storey, GlobalId, id and ref, a name two have refused; the new name's uniqueness."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "plan 1", "name": "Hall"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "Plan 2", "name": "Hall"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "new-1", "name": "Nook"}])
        hall1, hall2, nook = cs.refs["new-1"], cs.refs["new-2"], cs.refs["new-3"]
        wall = {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}
        cs.apply([wall, {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": hall2.id(), "name": "Nook"},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": hall2.GlobalId, "name": "Bay"}])
        self.assertEqual(sorted(x.Name for r in hall2.IsDecomposedBy for x in r.RelatedObjects), ["Bay", "Nook"])
        self.assertEqual(nook.CompositionType, "PARTIAL")
        for op, words in (({"ifc_class": "IfcSpace", "parent": "Hall", "name": "X"}, "IfcSpace #%d, IfcSpace #%d are all named 'Hall'; give the parent by its GlobalId" % (hall1.id(), hall2.id())),
                          ({"ifc_class": "IfcSpace", "parent": "Nowhere", "name": "X"}, "no spatial element named 'Nowhere'"),
                          ({"ifc_class": "IfcSpace", "parent": "new-4", "name": "X"}, "parent must name the project or a spatial element"),
                          ({"ifc_class": "IfcSpace", "parent": True, "name": "X"}, "parent names the project"),
                          ({"ifc_class": "IfcSpace", "parent": "new-1", "name": "nook"}, "IfcSpace 'Hall' has an IfcSpace named 'nook' already"),
                          ({"ifc_class": "IfcBuildingStorey", "parent": "Plan 1", "name": "plan 2"}, "building 'Building' has an IfcBuildingStorey named 'plan 2' already"),
                          ({"ifc_class": "IfcSite", "parent": "Site", "name": "site"}, "the model has an IfcSite named 'site' already"),
                          ({"ifc_class": "IfcSpace", "parent": "Plan 1", "name": " "}, "an IfcSpace needs a name"),
                          ({"ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Z", "elevation": 300}, "at most 200 m"),
                          ({"ifc_class": "IfcSpace", "parent": "Plan 1", "name": "Z", "at": [1]}, "at must be [x, y]")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_spatial"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(rule_errors(model), [])

    def test_refs_in_the_same_change_set(self):
        """What create_spatial makes is named by its ref in later steps: a building's site, a storey's building, a grid's and a
        dimension's container, and another create_spatial's parent."""
        import ifcopenshell.util.element as el
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_spatial", "ifc_class": "IfcSite", "name": "North", "at": [0, 80]},
                  {"tool": "create_building", "name": "Shed", "site": "new-1"},
                  {"tool": "create_spatial", "ifc_class": "IfcBuilding", "parent": "new-1", "name": "House"},
                  {"tool": "create_storeys_and_grid", "building": "new-3", "storeys": [{"name": "Ground", "elevation": 0}], "grid": None},
                  {"tool": "create_spatial", "ifc_class": "IfcBuildingStorey", "parent": "new-3", "name": "Loft", "elevation": 3},
                  dict({"tool": "create_grid", "name": "Loft grid", "container": "new-4", "rectangular": {"x_spacing": 4, "x_count": 1, "y_spacing": 4, "y_count": 1}}),
                  {"tool": "create_dimension", "container": "new-4", "points": [[0, 80, 3], [4, 80, 3]]},
                  {"tool": "create_spatial", "ifc_class": "IfcSpace", "parent": "new-4", "name": "Attic"}])
        site, shed, house, loft = cs.refs["new-1"], cs.refs["new-2"], cs.refs["new-3"], cs.refs["new-4"]
        self.assertEqual((el.get_aggregate(shed), el.get_aggregate(house), el.get_aggregate(loft)), (site, site, house))
        self.assertEqual([s.Name for s in cs.storeys_of(house)], ["Ground", "Loft"])
        self.assertEqual((el.get_container(cs.refs["new-5"]), el.get_container(cs.refs["new-6"]), el.get_aggregate(cs.refs["new-7"])), (loft, loft, loft))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ExistingBuildingTest(unittest.TestCase):
    """create_existing_building (1.34.0, catalogue 1.30.0; phase K5, the course's section 128): the neighbours' houses and a shed to
    be demolished as simple volumes with their status."""
    GROUND = {"tool": "create_terrain", "grid": {"origin": [-10, -10], "step": 5, "rows": [[i + 0.1 * j for j in range(7)] for i in range(7)]}, "name": "Ground"}
    HOUSE = [[2, 3], [9, 3], [9, 8], [2, 8]]

    def site(self, schema="IFC4X3_ADD2", changeset_id=None):
        """A terrain (new-1) rising 0.2 m a metre along y, a neighbour's house (new-2) standing on it and a shed (new-3) in the site."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        ops = [{"tool": "create_existing_building", "name": "Neighbour", "outline": self.HOUSE, "height": 6},
               {"tool": "create_existing_building", "name": "Shed", "outline": [[-4, -4], [-1, -4], [-1, -2], [-4, -2], [-4, -4]], "base": 0.5,
                "top": 3, "status": "DEMOLISH", "building": False}]
        cs.apply(([self.GROUND] if schema != "IFC2X3" else [{"tool": "set_site", "latitude": 59.3, "longitude": 18.0}]) + ops)
        return model, cs

    def test_neighbour_and_shed(self):
        import ifcopenshell.util.element as el
        model, cs = self.site()
        site = model.by_type("IfcSite")[0]
        house, shed = cs.refs["new-2"], cs.refs["new-3"]
        holder = el.get_container(house)
        self.assertEqual((house.is_a(), house.Name, house.PredefinedType, holder.is_a(), holder.Name, el.get_aggregate(holder)),
                         ("IfcBuildingElementProxy", "Neighbour", "NOTDEFINED", "IfcBuilding", "Neighbour", site))
        self.assertEqual((el.get_container(shed), shed.Name), (site, "Shed"), "without a building of its own: in the site")
        self.assertEqual(el.get_psets(house)["Pset_BuildingElementProxyCommon"]["Status"], ["EXISTING"])
        self.assertEqual(el.get_psets(shed)["Pset_BuildingElementProxyCommon"]["Status"], ["DEMOLISH"])
        low = 2.6  # the terrain at the house's lowest corner, (2, 3): row 2.6, column 2.4 of the 5 m grid from (-10, -10)
        pts = cs.world_points(house)
        self.assertEqual([round(f(p[k] for p in pts), 6) + 0.0 for f in (min, max) for k in range(3)], [2.0, 3.0, round(13 / 5 + 0.1 * 12 / 5, 6), 9.0, 8.0, round(13 / 5 + 0.1 * 12 / 5 + 6, 6)])
        self.assertAlmostEqual(min(p[2] for p in pts), low + 0.24, 6)
        q = el.get_psets(house)["Qto_BuildingElementProxyQuantities"]
        self.assertAlmostEqual(q["NetVolume"], 35 * 6, 6)
        self.assertAlmostEqual(q["NetSurfaceArea"], 2 * 35 + 24 * 6, 6)
        self.assertEqual([round(f(p[2] for p in cs.world_points(shed)), 6) for f in (min, max)], [0.5, 3.0])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        # Deleted, the volume takes its building with it; the shed's site stays.
        with removed_instances_refused():  # the building is read after its volume is removed no more (0.9.1)
            cs.apply([{"tool": "delete_elements", "ids": ["new-2", "new-3"], "confirm": True}])
        self.assertEqual([b.Name for b in model.by_type("IfcBuilding")], ["Building"])
        self.assertEqual([d["ifc_class"] for d in cs.deleted], ["IfcBuildingElementProxy", "IfcBuildingElementProxy", "IfcBuilding"])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_global_ids(self):
        self.assertEqual(self.site(changeset_id="k5")[1].global_ids(), self.site(changeset_id="k5")[1].global_ids(),
                         "the same GlobalIds wherever the change set is applied")

    def test_ifc4_and_ifc2x3(self):
        """IFC4 as IFC 4.3; IFC2X3's Pset_BuildingElementProxyCommon has no Status, which a note says, and its site has no terrain."""
        for schema in ("IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site(schema)
                house = cs.refs["new-1" if schema == "IFC2X3" else "new-2"]
                import ifcopenshell.util.element as el
                status = el.get_psets(house).get("Pset_BuildingElementProxyCommon", {}).get("Status")
                self.assertEqual(status, None if schema == "IFC2X3" else ["EXISTING"])
                self.assertEqual(any("no Status in IFC2X3" in n for n in cs.notes), schema == "IFC2X3")
                self.assertEqual(round(min(p[2] for p in cs.world_points(house)), 6), 0.0 if schema == "IFC2X3" else 2.84, "on the ground, or at 0 without a terrain")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs = self.site()
        ok = {"name": "Other", "outline": self.HOUSE, "height": 5}
        for op, words in (({"name": ""}, "needs a name"), ({"name": "neighbour"}, "already"), ({"name": "A/B"}, "slash"),
                          ({"outline": [[0, 0], [1, 1]]}, "at least three"), ({"outline": [[0, 0], [2, 2], [2, 0], [0, 2]]}, "crosses itself"),
                          ({"top": 9}, "one of them"), ({"height": None}, "one of them"), ({"height": 0.05}, "0.1 to 200 m high"),
                          ({"height": None, "top": 1, "base": 2}, "0.1 to 200 m high"), ({"status": "OLD"}, "status must be")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_existing_building"}, **dict(ok, **op))])
                self.assertIn(words, str(caught.exception))
        self.assertEqual((len(model.by_type("IfcBuildingElementProxy")), len(model.by_type("IfcBuilding"))), (2, 2), "a refused step leaves nothing behind")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class PropertyLineTest(unittest.TestCase):
    """create_property_line (1.34.0, catalogue 1.30.0; decision B-146, the course's section 127): the plot's boundary and a setback
    line as IfcAnnotation SURVEY in the site, the site itself without a shape (SPS008)."""
    PLOT = [[-8, -6], [24, -6], [24, 20], [-8, 20]]

    def plot(self, schema="IFC4X3_ADD2", changeset_id=None, crs=True):
        """With set_site's map conversion (IFC4 and later), the boundary (new-1) with its land id and a setback (new-2)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        site = {"tool": "set_site", "latitude": 59.3, "longitude": 18.0, "elevation": 10}
        if crs and schema != "IFC2X3":
            site.update(crs="EPSG:3006", eastings=674000, northings=6580000)
        cs.apply([site, {"tool": "create_property_line", "outline": self.PLOT + [self.PLOT[0]], "land_id": "Exampleton 1:1"},
                  {"tool": "create_property_line", "points": [[-8, -2], [24, -2]], "kind": "setback", "name": "Building line"}])
        return model, cs

    def test_boundary_and_setback(self):
        import ifcopenshell.util.element as el
        model, cs = self.plot()
        site = model.by_type("IfcSite")[0]
        line, setback = cs.refs["new-1"], cs.refs["new-2"]
        self.assertEqual([(a.is_a(), a.PredefinedType, a.ObjectType, a.Name, el.get_container(a)) for a in (line, setback)],
                         [("IfcAnnotation", "SURVEY", "PROPERTYLINE", "Property boundary", site), ("IfcAnnotation", "SURVEY", "SETBACK", "Building line", site)])
        for a, closed in ((line, True), (setback, False)):
            [rep] = a.Representation.Representations
            c = rep.ContextOfItems
            self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, c.ContextIdentifier, c.TargetView, c.ContextType, c.ParentContext.ContextType),
                             ("Annotation", "Curve2D", "Annotation", "PLAN_VIEW", "Plan", "Plan"))
            [curve] = rep.Items
            pts = curve.Points
            self.assertEqual((curve.is_a(), pts[0] == pts[-1], len(pts[0].Coordinates)), ("IfcPolyline", closed, 2), "a closed outline ends on its first point")
            self.assertEqual(a.ObjectPlacement.PlacementRelTo, site.ObjectPlacement)
        self.assertEqual([tuple(p.Coordinates) for p in line.Representation.Representations[0].Items[0].Points[:4]], [tuple(map(float, p)) for p in self.PLOT])
        self.assertEqual(el.get_psets(site)["Pset_LandRegistration"]["LandID"], "Exampleton 1:1")
        self.assertEqual(site.Representation, None, "the site has no shape of its own (SPS008)")
        self.assertEqual(len(model.by_type("IfcGeometricRepresentationSubContext")), 3, "Body, Axis and the plan's Annotation, made once")
        # Every parent context has the same map conversion (GRF001).
        conversions = {c.SourceCRS.ContextType: (c.Eastings, c.Northings, c.OrthogonalHeight, c.TargetCRS) for c in model.by_type("IfcMapConversion")}
        self.assertEqual(sorted(conversions), ["Model", "Plan"])
        self.assertEqual(conversions["Model"], conversions["Plan"])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_global_ids(self):
        self.assertEqual(self.plot(changeset_id="b146")[1].global_ids(), self.plot(changeset_id="b146")[1].global_ids(),
                         "the same GlobalIds wherever the change set is applied")

    def test_ifc4_and_ifc2x3(self):
        """IFC4 and IFC2X3 have no PredefinedType on IfcAnnotation: ObjectType alone says which line it is; IFC2X3 has no
        Pset_LandRegistration, which a note says."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.plot(schema)
                line = cs.refs["new-1"]
                self.assertEqual((line.ObjectType, hasattr(line, "PredefinedType")), ("PROPERTYLINE", False))
                site = model.by_type("IfcSite")[0]
                self.assertEqual(el.get_psets(site).get("Pset_LandRegistration", {}).get("LandID"), None if schema == "IFC2X3" else "Exampleton 1:1")
                self.assertEqual(any("no Pset_LandRegistration" in n for n in cs.notes), schema == "IFC2X3")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs = self.plot()
        for op, words in (({}, "one of them"), ({"outline": self.PLOT, "points": [[0, 0], [1, 0]]}, "one of them"),
                          ({"outline": [[0, 0], [1, 1]]}, "at least three"), ({"points": [[0, 0]]}, "at least two"),
                          ({"outline": [[0, 0], [2, 2], [2, 0], [0, 2]]}, "crosses itself"), ({"points": [[0, 0], [2, 2], [2, 0], [0, 2]]}, "crosses itself"),
                          ({"points": [[0, 0], [0, 0], [1, 0]]}, "the same"), ({"points": [[0, 0], [1, 0]], "kind": "fence"}, "boundary, setback or easement"),
                          ({"points": [[0, 0], [1]]}, "points must be [x, y]")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_property_line"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(len(model.by_type("IfcAnnotation")), 2, "a refused step leaves nothing behind")
        # Without a map conversion, the Plan context made gets none either.
        model, cs = self.plot(crs=False)
        self.assertEqual(len(model.by_type("IfcMapConversion")), 0)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])


def _shape(e):
    """The world's vertices (metres, rounded to a tenth of a millimetre) and volume of an element's body as IfcOpenShell's geometry
    gives it."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    g = ifcopenshell.geom.create_shape(settings, e).geometry
    v, f = g.verts, g.faces
    pts = [tuple(v[i:i + 3]) for i in range(0, len(v), 3)]
    volume = sum(_dot(pts[a], _cross(pts[b], pts[c])) for a, b, c in (f[i:i + 3] for i in range(0, len(f), 3))) / 6.0
    return {tuple(round(c, 4) + 0.0 for c in p) for p in pts}, volume


def _dot(u, v):
    return sum(a * b for a, b in zip(u, v))


def _seg_dist(p, a, b):
    """The distance in plan from p to the segment from a to b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class TerrainBandTest(unittest.TestCase):
    """cut_terrain's slope and margin (1.35.0, catalogue 1.31.0; the gaps of phase K5): the ground round a level shaped as a band, the
    outline offset outward and cut into the surface, its points set by their distance from the outline."""
    ORIGIN, STEP, LEVEL = (-2.0, -1.0), 1.0, 10.6
    OUTLINE = [[3.3, 3.3], [9.5, 3.3], [9.5, 8.6], [3.3, 8.6]]

    @staticmethod
    def rows():
        return TerrainTest.rows(21, 21)

    def z_at(self, x, y):
        """The original ground's height at (x, y) on create_terrain's triangles of the grid."""
        rows = self.rows()
        u, v = (x - self.ORIGIN[0]) / self.STEP, (y - self.ORIGIN[1]) / self.STEP
        j, i = min(int(math.floor(u)), len(rows[0]) - 2), min(int(math.floor(v)), len(rows) - 2)
        fu, fv = u - j, v - i
        z00, z01, z11, z10 = rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]
        if fu >= fv:  # the triangle (i, j), (i, j + 1), (i + 1, j + 1)
            return z00 + fu * (z01 - z00) + fv * (z11 - z01)
        return z00 + fv * (z10 - z00) + fu * (z11 - z10)

    def cut(self, schema="IFC4X3_ADD2", changeset_id=None, history=False, **band):
        model = core.new_model(schema) if history else base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id, history={"application": HistoryTest.APP, "time": 1000} if history else None)
        cs.apply([{"tool": "create_terrain", "grid": {"origin": list(self.ORIGIN), "step": self.STEP, "rows": self.rows()}, "name": "Ground"},
                  dict({"tool": "cut_terrain", "id": "new-1", "outline": self.OUTLINE, "level": self.LEVEL}, **band)])
        return model, cs, cs.refs["new-1"]

    def check_surface(self, t):
        """Closed and not overlapping seen from above: every triangle counter-clockwise, no edge of three, the plan's area the grid's and
        the border the grid's alone."""
        item, pts, tris = TerrainTest.surface(t)
        self.assertTrue(all(TerrainTest.area(pts, x) > 0 for x in tris))
        self.assertAlmostEqual(sum(TerrainTest.area(pts, x) for x in tris), 400, 6)
        self.assertEqual(TerrainTest.open_edges(self, pts, tris), 80.0)
        return item, pts, tris

    def test_slope(self):
        """A slope of 1:2 from the level: each point d from the outline at level plus or minus d / 2 toward the ground until it meets
        it, the ground beyond as it was, the pad at the level."""
        from shapely.geometry import Point, Polygon
        pad = Polygon(self.OUTLINE)
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for history in (False, True):
                with self.subTest(schema=schema, history=history):
                    model, cs, t = self.cut(schema, history=history, slope=0.5)
                    item, pts, tris = self.check_surface(t)
                    sloped = met = 0
                    for x, y, z in pts:
                        d, z0 = pad.exterior.distance(Point(x, y)), self.z_at(x, y)
                        if pad.covers(Point(x, y)) or d < 1e-9:
                            self.assertAlmostEqual(z, self.LEVEL, 9)
                        elif abs(z0 - self.LEVEL) > 0.5 * d:
                            self.assertAlmostEqual(z, self.LEVEL + math.copysign(0.5 * d, z0 - self.LEVEL), 6, (x, y))
                            sloped += 1
                        else:
                            self.assertAlmostEqual(z, z0, 6, (x, y))
                            met += d < 3
                    self.assertGreater(sloped, 10, "points on the slope")
                    self.assertGreater(met, 10, "and points where it has met the ground")
                    self.assertEqual(set(item.Flags) if schema == "IFC4X3_ADD2" else {0}, {0})
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])

    def test_margin(self):
        """A band 2 m wide (its corners rounded in four chords): from the level at the outline in a straight line to the ground at the
        band's edge, the ground beyond as it was; the band's edge is a line of the surface."""
        from shapely.geometry import Point, Polygon
        pad = Polygon(self.OUTLINE)
        band = Polygon(pad.buffer(2.0, 4).exterior)
        model, cs, t = self.cut(margin=2)
        item, pts, tris = self.check_surface(t)
        edge = 0
        for x, y, z in pts:
            at = Point(x, y)
            d, e, z0 = pad.exterior.distance(at), band.exterior.distance(at), self.z_at(x, y)
            if pad.covers(at):
                want = self.LEVEL
            elif band.covers(at) and e > 1e-9:
                want = self.LEVEL + (z0 - self.LEVEL) * d / (d + e)
            else:
                want, edge = z0, edge + (e < 1e-9)
            self.assertAlmostEqual(z, want, 6, (x, y))
        self.assertGreater(edge, 20, "the offset outline's corners and the points where it crosses the triangles, on the ground")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_global_ids(self):
        def run():
            model, cs, t = self.cut(changeset_id="k7", slope=0.33)
            return cs.global_ids(), [tuple(p) for p in t.Representation.Representations[0].Items[0].Coordinates.CoordList]
        self.assertEqual(run(), run(), "the same GlobalIds and the same surface wherever the change set is applied")

    def test_refused(self):
        model, cs, t = self.cut()
        item = t.Representation.Representations[0].Items[0]
        for band, words in (({"slope": 0.5, "margin": 1}, "not both"), ({"slope": 0.5, "level": None}, "give level too"),
                            ({"slope": 0}, "slope must be a number greater than 0 and at most 10"), ({"slope": 11}, "at most 10"),
                            ({"margin": -1}, "margin must be"), ({"margin": "wide"}, "margin must be"),
                            ({"within": [[0, 0], [5, 0], [5, 5]]}, "give one of them too"), ({"slope": 0.5, "within": [[0, 0], [5, 0]]}, "within must be a closed outline"),
                            ({"slope": 0.5, "keep": "pads"}, "keep must be a list"), ({"slope": 0.5, "keep": [[[0, 0], [1, 1]]]}, "each outline of keep must be"),
                            ({"slope": 0.5, "within": [[0, 0], [5, 5], [5, 0], [0, 5]]}, "crosses itself")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "cut_terrain", "id": "new-1", "outline": [[1, 1], [2, 1], [2, 2]], "level": 10}, **band)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(t.Representation.Representations[0].Items[0].id(), item.id(), "a refused cut leaves the terrain as it was")

    PAD = [[11, 3.3], [15, 3.3], [15, 8.6], [11, 8.6]]  # a pad 1.5 m east of OUTLINE, laid flat first

    def two_pads(self, schema="IFC4X3_ADD2", history=False, **band):
        model = core.new_model(schema) if history else base_model(schema)
        cs = core.ChangeSet(model, history={"application": HistoryTest.APP, "time": 1000} if history else None)
        cs.apply([{"tool": "create_terrain", "grid": {"origin": list(self.ORIGIN), "step": self.STEP, "rows": self.rows()}, "name": "Ground"},
                  {"tool": "cut_terrain", "id": "new-1", "outline": self.PAD, "level": 11.5},
                  dict({"tool": "cut_terrain", "id": "new-1", "outline": self.OUTLINE, "level": self.LEVEL, "slope": 0.5}, **band)])
        return model, cs, cs.refs["new-1"]

    def test_keep(self):
        """keep: a band that reaches into a pad an earlier cut laid flat leaves the pad as it is, inside and on its outline; without
        keep it would change it."""
        from shapely.geometry import Point, Polygon
        pad = Polygon(self.PAD).buffer(1e-6)

        def off(t):
            return max(abs(z - 11.5) for x, y, z in TerrainTest.surface(t)[1] if pad.covers(Point(x, y)))
        self.assertGreater(off(self.two_pads()[2]), 0.1, "the band alone reaches into the pad")
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for history in (False, True):
                with self.subTest(schema=schema, history=history):
                    model, cs, t = self.two_pads(schema, history, keep=[self.PAD])
                    self.check_surface(t)
                    self.assertLess(off(t), 1e-9)
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])

    def test_within(self):
        """within: the band ends at the line x = 10.5 (a plot's boundary, say), which is cut into the surface; the ground on it and
        beyond it stays as it was, the band inside it slopes as before."""
        from shapely.geometry import Point, Polygon
        plot = [[0, 0], [10.5, 0], [10.5, 12], [0, 12]]
        pad, inner = Polygon(self.OUTLINE), Polygon(plot)
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                model, cs, t = self.cut(schema, slope=0.5, within=plot)
                item, pts, tris = self.check_surface(t)
                on = sloped = 0
                for x, y, z in pts:
                    at = Point(x, y)
                    if not inner.buffer(-1e-6).covers(at):
                        self.assertAlmostEqual(z, self.z_at(x, y), 6, (x, y))
                        on += abs(x - 10.5) < 1e-9 and 3 < y < 9
                    elif not pad.covers(at) and abs(z - self.z_at(x, y)) > 1e-6:
                        d = pad.exterior.distance(at)
                        self.assertAlmostEqual(z, self.LEVEL + math.copysign(0.5 * d, self.z_at(x, y) - self.LEVEL), 6, (x, y))
                        sloped += 1
                self.assertGreater(on, 8, "the boundary is a line of the surface where the band reaches it")
                self.assertGreater(sloped, 10)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_hair(self):
        """An outline that passes the grid's corners within 2 micrometres leaves no triangle thinner seen from above than create_terrain
        takes ((0.1 mm)^2 twice over): its new points there are the corners."""
        hair = [[3.000002, 3.3], [9.5, 3.3], [9.5, 8.000002], [3.000002, 8.000002]]
        for band in ({"level": None}, {"level": self.LEVEL}, {"level": self.LEVEL, "slope": 0.5}, {"level": self.LEVEL, "margin": 2.000001}):
            with self.subTest(band):
                model = base_model("IFC4X3_ADD2")
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_terrain", "grid": {"origin": list(self.ORIGIN), "step": self.STEP, "rows": self.rows()}, "name": "Ground"},
                          dict({"tool": "cut_terrain", "id": "new-1", "outline": hair}, **band)])
                item, pts, tris = self.check_surface(cs.refs["new-1"])
                self.assertGreaterEqual(min(2 * TerrainTest.area(pts, x) for x in tris), 1e-8)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_closed_near_points(self):
        """Outlines that pass the grid's corners and the band's points a tenth or two of a millimetre off, the snap's distance, leave
        the surface closed: every edge inside it shared by two triangles, the border the grid's alone. A crossing snaps only to a
        point on its own edge of the triangle, so that no piece's corner moves off it (the course rebuild's within at 0.17 mm)."""
        plot = [[0, 1.000246], [12.000167, 1.000001], [12.0267, 12], [0, 12]]  # along the grid's line y = 1, 0.08 mm above (8, 1)
        cases = (({"slope": 0.5, "within": plot}, None),
                 ({"margin": 1.99985, "within": [[0, 1.00007], [10.000258, 1.000163], [9.7979, 12], [0, 12]]}, None),
                 ({"slope": 0.5, "within": [[0, 1.000098], [10.50034, 0.999821], [10.7223, 12], [0, 12]],
                   "keep": [[[11.00034, 3.3], [15, 3.3], [15, 8.6], [11.00034, 8.6]]]}, [[11.00034, 3.3], [15, 3.3], [15, 8.6], [11.00034, 8.6]]),
                 ({"level": None, "outline": [[3.000266, 3.000129], [8.999755, 3.5], [8.999885, 7.999952], [3.5, 8.000004]]}, None),
                 ({"outline": [[2.99988, 3.00021], [9.00017, 3.5], [9.00009, 7.99993], [3.5, 8.00012]]}, None))
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for band, pad in cases:
                with self.subTest(schema=schema, band=band):
                    model = base_model(schema)
                    cs = core.ChangeSet(model)
                    steps = [{"tool": "create_terrain", "grid": {"origin": list(self.ORIGIN), "step": self.STEP, "rows": self.rows()}, "name": "Ground"}]
                    if pad:
                        steps.append({"tool": "cut_terrain", "id": "new-1", "outline": pad, "level": 11.5})
                    steps.append(dict({"tool": "cut_terrain", "id": "new-1", "outline": self.OUTLINE, "level": self.LEVEL}, **band))
                    cs.apply(steps)
                    if band.get("level", self.LEVEL) is None and schema == "IFC4":
                        continue  # the ground inside goes: the border is the outline's too (test_cut_away)
                    self.check_surface(cs.refs["new-1"])
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_tidy(self):
        """terrain_tidy flips a sliver away across its longest edge, keeping every point, the area and the border."""
        cs = core.ChangeSet(base_model("IFC4X3_ADD2"))
        a, b, c, d, p, q, r = range(7)
        pts = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0), (0.5, 1, 0), (1.5, 1, 0), (1, 1 + 1e-9, 0)]
        tris = [(a, b, q), (a, q, p), (p, q, r), (b, c, q), (q, c, r), (r, c, d), (r, d, p), (p, d, a)]
        out, flags = cs.terrain_tidy(pts, tris, [0] * len(tris))
        self.assertEqual((len(out), len(flags)), (8, 8))
        self.assertGreater(min(TerrainTest.area(pts, t) for t in out), 0.1)
        self.assertAlmostEqual(sum(TerrainTest.area(pts, t) for t in out), 4.0, 9)
        self.assertEqual(TerrainTest.open_edges(self, pts, out), 8.0)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ExistingRoofMeshTest(unittest.TestCase):
    """create_existing_building's roof, mesh and building (1.35.0, catalogue 1.31.0; the gaps of phase K5): a volume with a gable or
    hip roof from a map's eaves and ridge, a closed mesh, and a second volume in a building of the model."""
    CUBE = {"points": [[0, 0, 0], [4, 0, 0], [4, 3, 0], [0, 3, 0], [0, 0, 5], [4, 0, 5], [4, 3, 5], [0, 3, 5]],
            "triangles": [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]}

    @classmethod
    def cube(cls, dx=20, dy=30, dz=1, high=5):
        """The cube moved, as high as given, with every third triangle turned the wrong way."""
        return {"points": [[x + dx, y + dy, (high if z else 0) + dz] for x, y, z in cls.CUBE["points"]],
                "triangles": [t[::-1] if i % 3 == 0 else t for i, t in enumerate(cls.CUBE["triangles"])]}

    def site(self, schema="IFC4X3_ADD2", changeset_id=None, history=False):
        """A gable house (new-1), the same with its ridge along the short side (new-2), a hip-roofed house (new-3), a turned gable house
        (new-4), a box of a mesh in a building of its own (new-5) and a lower wing of a mesh in that building (new-6)."""
        model = core.new_model(schema) if history else base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id, history={"application": HistoryTest.APP, "time": 1000} if history else None)
        cs.apply([{"tool": "create_existing_building", "name": "Gable", "outline": [[0, 0], [10, 0], [10, 6], [0, 6]], "base": 0, "top": 7, "roof": {"shape": "gable", "eaves": 4}},
                  {"tool": "create_existing_building", "name": "Gable across", "outline": [[20, 0], [30, 0], [30, 6], [20, 6]], "base": 0, "top": 7,
                   "roof": {"eaves": 4, "ridge_along": "short"}},
                  {"tool": "create_existing_building", "name": "Hip", "outline": [[0, 10], [10, 10], [10, 16], [0, 16]], "base": 0, "top": 7, "roof": {"shape": "hip", "eaves": 4}},
                  {"tool": "create_existing_building", "name": "Turned", "outline": [[0, 20], [8, 26], [5, 30], [-3, 24]], "base": 1, "height": 6, "roof": {"shape": "gable", "eaves": 4}},
                  {"tool": "create_existing_building", "name": "Box", "mesh": self.cube()},
                  {"tool": "create_existing_building", "name": "Box wing", "mesh": self.cube(24, 30, 1, 2), "building": "Box", "status": "DEMOLISH"}])
        return model, cs

    def test_roofs(self):
        """The walls to the eaves and the roof to the ridge, the ridge where ridge_along puts it, as IfcOpenShell's geometry reads the
        clipped body; the quantities count the roof."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            for history in ((False, True) if schema != "IFC2X3" else (False,)):
                with self.subTest(schema=schema, history=history):
                    model, cs = self.site(schema, history=history)
                    found = {}
                    for ref, volume, surface, planes in (("new-1", 330, 60 + 128 + 18 + 60 * math.sqrt(2), 2), ("new-2", 330, 60 + 128 + 30 + 60 * math.hypot(5, 3) / 5, 2),
                                                         ("new-3", 312, 60 + 128 + 60 * math.sqrt(2), 4), ("new-4", 225, 50 + 90 + 15 + 50 * math.hypot(2.5, 3) / 2.5, 2)):
                        e = cs.refs[ref]
                        rep = e.Representation.Representations[0]
                        self.assertEqual((rep.RepresentationType, rep.Items[0].is_a()), ("Clipping", "IfcBooleanClippingResult"))
                        self.assertEqual(len(core._cs_clip_chain(rep.Items[0])[1]), planes)
                        pts, v = _shape(e)
                        self.assertAlmostEqual(v, volume, 4, ref)
                        q = el.get_psets(e)["Qto_BuildingElementProxyQuantities"]
                        self.assertAlmostEqual(q["NetVolume"], volume, 6)
                        self.assertAlmostEqual(q["NetSurfaceArea"], surface, 6)
                        found[ref] = pts
                    self.assertEqual({p[:2] for p in found["new-1"] if p[2] == 7}, {(0.0, 3.0), (10.0, 3.0)}, "the ridge along the long side")
                    self.assertEqual({p[:2] for p in found["new-2"] if p[2] == 7}, {(25.0, 0.0), (25.0, 6.0)}, "and along the short side")
                    self.assertEqual({p[:2] for p in found["new-3"] if p[2] == 7}, {(3.0, 13.0), (7.0, 13.0)}, "a hip roof's ridge, shorter by the width")
                    self.assertEqual({p[:2] for p in found["new-1"] if p[2] == 4}, {(0.0, 0.0), (10.0, 0.0), (10.0, 6.0), (0.0, 6.0)}, "the eaves")
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])

    def test_mesh_and_building(self):
        """A closed IfcTriangulatedFaceSet (an IfcFacetedBrep in IFC2X3) with every triangle facing outward, placed at the lowest
        corner; a second volume in the building of the first, which stays until its last volume is deleted."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4", "IFC2X3"):
            with self.subTest(schema):
                model, cs = self.site(schema)
                box, wing = cs.refs["new-5"], cs.refs["new-6"]
                holder = el.get_container(box)
                self.assertEqual((holder.is_a(), holder.Name, el.get_container(wing)), ("IfcBuilding", "Box", holder))
                self.assertEqual(len(model.by_type("IfcBuilding")), 6, "the base's, five of their own, none for the wing")
                for e, volume, area, low in ((box, 60, 94, (20, 30, 1)), (wing, 24, 52, (24, 30, 1))):
                    item = e.Representation.Representations[0].Items[0]
                    pts, v = _shape(e)
                    self.assertAlmostEqual(v, volume, 6)
                    self.assertEqual(min(pts), tuple(float(c) for c in low))
                    self.assertEqual(core._cs_placement(e.ObjectPlacement)[3], [float(c) for c in low], "placed at the lowest corner")
                    q = el.get_psets(e)["Qto_BuildingElementProxyQuantities"]
                    self.assertAlmostEqual(q["NetVolume"], volume, 6)
                    self.assertAlmostEqual(q["NetSurfaceArea"], area, 6)
                    if schema == "IFC2X3":
                        self.assertEqual((item.is_a(), item.Outer.is_a(), len(item.Outer.CfsFaces)), ("IfcFacetedBrep", "IfcClosedShell", 12))
                        continue
                    self.assertEqual((item.is_a(), item.Closed, e.Representation.Representations[0].RepresentationType), ("IfcTriangulatedFaceSet", True, "Tessellation"))
                    c = [tuple(p) for p in item.Coordinates.CoordList]
                    faces = [tuple(i - 1 for i in t) for t in item.CoordIndex]
                    self.assertTrue(all(_dot(_cross([c[b][k] - c[a][k] for k in range(3)], [c[cc][k] - c[a][k] for k in range(3)]),
                                             [c[a][k] - sum(p[k] for p in c) / len(c) for k in range(3)]) > 0 for a, b, cc in faces), "every face outward")
                self.assertEqual(el.get_psets(wing).get("Pset_BuildingElementProxyCommon", {}).get("Status"), None if schema == "IFC2X3" else ["DEMOLISH"])
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])
                with removed_instances_refused():
                    cs.apply([{"tool": "delete_elements", "ids": ["new-6"], "confirm": True}])
                self.assertIn("Box", [b.Name for b in model.by_type("IfcBuilding")], "the building keeps its other volume")
                with removed_instances_refused():
                    cs.apply([{"tool": "delete_elements", "ids": ["new-5"], "confirm": True}])
                self.assertNotIn("Box", [b.Name for b in model.by_type("IfcBuilding")], "and goes with its last")
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_global_ids(self):
        self.assertEqual(self.site(changeset_id="k7")[1].global_ids(), self.site(changeset_id="k7")[1].global_ids(),
                         "the same GlobalIds wherever the change set is applied")

    def test_refused(self):
        model, cs = self.site()
        house = {"name": "Other", "outline": [[0, 40], [10, 40], [10, 46], [0, 46]], "base": 0, "top": 7}
        open_box = dict(self.cube(0, 50), triangles=self.CUBE["triangles"][:-1])
        flat = dict(self.cube(0, 50), triangles=[[0, 1, 1]] + self.CUBE["triangles"][1:])
        cases = (({"roof": {"shape": "gable", "eaves": 4}, "outline": [[0, 40], [10, 40], [10, 43], [5, 43], [5, 46], [0, 46]]}, "give the volume as a mesh"),
                 ({"roof": {"shape": "gable", "eaves": 6.95}}, "below the top"), ({"roof": {"shape": "gable"}}, "needs eaves"),
                 ({"roof": {"shape": "hip", "eaves": 4, "ridge_along": "short"}}, "runs along the longer side"),
                 ({"roof": {"shape": "flat", "eaves": 4}}, "no eaves"), ({"roof": {"shape": "dome", "eaves": 4}}, "flat, gable or hip"),
                 ({"roof": {"eaves": 4, "pitch": 30}}, "roof takes no field pitch; its fields are shape, eaves, ridge_along"),
                 ({"outline": None, "base": None, "top": None, "mesh": open_box}, "does not close a volume"),
                 ({"outline": None, "base": None, "top": None, "mesh": flat}, "has no area"),
                 ({"mesh": self.cube(0, 50)}, "a mesh is the whole volume"),
                 ({"outline": None, "base": None, "top": None, "mesh": {"points": [[0, 0, 0]] * 4, "triangles": [[0, 1, 4]] * 4}}, "three indices"),
                 ({"building": "Nowhere"}, "no building named 'Nowhere'"), ({"building": "new-1"}, "must name a building"),
                 ({"name": "Gable"}, "named 'Gable' already"))
        for op, words in cases:
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "create_existing_building"}, **dict(house, **op))])
                self.assertIn(words, str(caught.exception))
        self.assertEqual((len(model.by_type("IfcBuildingElementProxy")), len(model.by_type("IfcBuilding"))), (6, 6), "a refused step leaves nothing behind")
        cs.apply([dict({"tool": "create_existing_building"}, **dict(house, name="Gable", building="Gable"))])
        self.assertEqual(len(model.by_type("IfcBuildingElementProxy")), 7, "the name of a building's other volume need not be unique")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class CopyBuildingTest(unittest.TestCase):
    """copy_building (1.35.0, catalogue 1.31.0; the gaps of phase K5): a house copied to another place on the site, turned, and
    mirrored, with its storeys and everything in them, types and materials shared."""
    C = [[0, 0], [8, 0], [8, 5], [0, 5], [0, 0]]
    HOUSE = ([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
              {"tool": "define_type", "kind": "door", "name": "D1", "layers": None, "operation": "SINGLE_SWING_LEFT", "width": 1, "height": 2.1, "lining_depth": 0.08},
              {"tool": "define_type", "kind": "wall", "name": "YV", "predefined_type": None,
               "layers": [{"material": "Brick", "thickness": 0.12, "category": None, "role": None}, {"material": "Insulation", "thickness": 0.1, "category": None, "role": None}]}]
             + [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "type": "new-2", "height": 2.7} for a, b in zip(C, C[1:])]
             + [{"tool": "create_opening", "wall_id": "new-3", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "type": "new-1", "name": "Entrance"},
                {"tool": "create_opening", "wall_id": "new-3", "offset": 5, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window", "name": "Win"},
                {"tool": "create_slab", "storey": "Plan 1", "outline": [[-0.2, -0.2], [8.2, -0.2], [8.2, 5.2], [3, 5.2], [3, 7], [-0.2, 7]], "thickness": 0.25, "name": "Floor"},
                {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "name": "C1", "at": [2, 3],
                 "z": 0, "rotation": 0, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 2.7}},
                {"tool": "create_footings", "ids": ["new-3", "new-4"], "width": 0.6, "depth": 0.4, "name": "Footing"},
                {"tool": "create_roof", "storey": "Plan 2", "shape": "gable", "outline": [[0, 0], [8, 0], [8, 5], [0, 5]], "pitch": 30, "overhang": 0.3,
                 "thickness": 0.2, "ridge": "x", "base": 0, "name": "Roof"},
                {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [3, 2], "name": "Room"}]}])
    AT, ELEVATION, ROTATION = (20.0, 0.0), 0.5, 90.0

    def house(self, schema="IFC4X3_ADD2", history=False, changeset_id=None):
        model = core.new_model(schema) if history else base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id, history={"application": HistoryTest.APP, "time": 1000} if history else None)
        cs.apply(self.HOUSE)
        if schema != "IFC2X3":
            cs.apply([{"tool": "create_coverings", "ids": [model.by_type("IfcSpace")[0].GlobalId], "predefined_type": "FLOORING", "thickness": 0.02}])
        return model, cs

    def copy(self, model, mirror=False, changeset_id=None, history=False):
        cs = core.ChangeSet(model, changeset_id=changeset_id, history={"application": HistoryTest.APP, "time": 2000} if history else None)
        with removed_instances_refused():
            cs.apply([{"tool": "copy_building", "id": "Building", "name": "House B", "at": list(self.AT), "elevation": self.ELEVATION,
                       "rotation": self.ROTATION, "mirror": mirror}])
        return cs

    def to_copy(self, p, mirror=False):
        """Where the copy of the original's point p (metres, the world's) lies: the building turned a quarter about the origin and
        moved to AT and ELEVATION, mirrored first in its own y axis (x to -x) if asked."""
        x, y, z = p
        if mirror:
            x = -x
        return (round(self.AT[0] - y, 4) + 0.0, round(self.AT[1] + x, 4) + 0.0, round(z + self.ELEVATION, 4) + 0.0)

    @staticmethod
    def pairs(model, cs):
        """The originals and their copies by the GlobalIds the change set keeps; its note only counts them."""
        [note] = [n for n in cs.notes if n.startswith("copy_building copied")]
        assert len(note) < 200 and cs.copies[0][0] not in note, note
        return [(model.by_guid(a), model.by_guid(b)) for a, b in cs.copies]

    def test_copy(self):
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for history in (False, True):
                with self.subTest(schema=schema, history=history):
                    model, cs0 = self.house(schema, history)
                    first = model.by_type("IfcBuilding")[0]
                    before = {c: len(model.by_type(c)) for c in ("IfcWall", "IfcDoor", "IfcWindow", "IfcOpeningElement", "IfcSlab", "IfcRoof", "IfcColumn",
                                                                 "IfcFooting", "IfcSpace", "IfcCovering", "IfcBuildingStorey")}
                    shared = {c: len(model.by_type(c)) for c in ("IfcDoorType", "IfcWallType", "IfcMaterial", "IfcMaterialLayerSet", "IfcMaterialLayer")}
                    cs = self.copy(model, history=history)
                    nb = cs.refs["new-1"]
                    self.assertEqual((nb.is_a(), nb.Name, el.get_aggregate(nb)), ("IfcBuilding", "House B", model.by_type("IfcSite")[0]))
                    self.assertEqual({c: len(model.by_type(c)) for c in before}, {c: 2 * n for c, n in before.items()}, "everything copied once")
                    self.assertEqual({c: len(model.by_type(c)) for c in shared}, shared, "types and materials shared, not copied")
                    self.assertEqual(sorted(s.Name for s in cs.storeys_of(nb)), ["Plan 1", "Plan 2"])
                    self.assertEqual(sorted(round(core._cs_placement(s.ObjectPlacement)[3][2], 6) for s in cs.storeys_of(nb)), [0.5, 3.5])
                    pairs = self.pairs(model, cs)
                    self.assertEqual(len(pairs), 3 + 4 + 2 + 1 + 1 + 1 + 2 + 1 + 1 + 2 + 1 + 1, "the building, its storeys, walls, openings, door, window, "
                                     "slab, the roof with its two slabs, column, footings, space and covering")
                    for o, c in pairs:
                        self.assertNotEqual(o.GlobalId, c.GlobalId)
                        if o.is_a("IfcBuilding"):
                            continue
                        self.assertEqual((o.is_a(), o.Name), (c.is_a(), c.Name))
                        self.assertEqual(el.get_type(c), el.get_type(o))
                        home = el.get_container(c) or el.get_aggregate(c)
                        if home is not None and home.is_a("IfcSpatialElement"):
                            if not home.is_a("IfcBuilding"):
                                home = cs.building_of(cs.space_storey(home) if home.is_a("IfcSpace") else home)
                            self.assertEqual(home, nb, c.Name)
                        if c.is_a("IfcProduct") and c.Representation is not None:
                            self.assertEqual(sorted(self.to_copy(p) for p in _shape(o)[0]), sorted(_shape(c)[0]), c.Name)
                    door = next(c for o, c in pairs if c.is_a("IfcDoor"))
                    self.assertEqual(el.get_type(door).Name, "D1")
                    wall = next(c for o, c in pairs if c.is_a("IfcWall"))
                    usage = el.get_material(wall)
                    self.assertEqual((usage.is_a(), usage.ForLayerSet.LayerSetName), ("IfcMaterialLayerSetUsage", "YV"))
                    joins = [r for r in model.by_type("IfcRelConnectsPathElements") if r.RelatingElement.is_a("IfcWall") and cs.building_of(el.get_container(r.RelatingElement)) == nb]
                    self.assertEqual(len(joins), 4, "the copied walls joined at their corners")
                    footings = [c for o, c in pairs if c.is_a("IfcFooting")]
                    self.assertTrue(any({r.RelatingElement, r.RelatedElement} == set(footings) for r in model.by_type("IfcRelConnectsPathElements")),
                                    "the footings' joint made between their copies")
                    space = next(c for o, c in pairs if c.is_a("IfcSpace"))
                    self.assertTrue(space.BoundedBy, "the copied space bounded anew")
                    covering = next(c for o, c in pairs if c.is_a("IfcCovering"))
                    self.assertEqual(el.get_container(covering), space, "the covering in the copied space")
                    self.assertEqual([s.Name for s in cs.storeys_of(first)], ["Plan 1", "Plan 2"], "the original as it was")
                    if history:
                        self.assertEqual(len(model.by_type("IfcApplication")), 1)
                        made = [e for e in model.by_type("IfcRoot") if e.id() > cs._top_before]
                        self.assertEqual([e.id() for e in made if e.OwnerHistory is None or e.OwnerHistory.ChangeAction != "ADDED"], [])
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])

    def more(self, model):
        """The house of HOUSE with more to mirror: a ceiling in the room, a door without a type, a beam of an I and one of an L, and an
        assembly of the partition wall with the I beam and two copies of it in a row."""
        cs = core.ChangeSet(model)
        space = model.by_type("IfcSpace")[0].GlobalId
        cs.apply([{"tool": "create_coverings", "ids": [space], "predefined_type": "CEILING", "thickness": 0.013, "height": 2.4},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [5, 0], "end": [5, 5], "height": 2.7, "thickness": 0.1, "name": "Partition"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 1.5, "width": 0.9, "height": 2.0, "sill": 0, "fill": "door", "name": "Inner door",
                   "side": "right"},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "predefined_type": "BEAM", "name": "Joist", "at": [5.2, 0.5], "z": 2.4,
                   "rotation": 0, "shape": {"profile": "i", "x": 0.1, "y": 0.2, "wall": 0.006, "flange": 0.009, "depth": 2.6, "along": "x"}},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "predefined_type": "BEAM", "name": "Angle", "at": [7.6, 0.4], "z": 2.3,
                   "rotation": 90, "shape": {"profile": "l", "x": 0.1, "y": 0.15, "wall": 0.01, "depth": 4.0, "along": "x"}},
                  {"tool": "create_assembly", "ids": ["new-2", "new-4"], "name": "Wall with joists", "predefined_type": None, "object_type": None, "type_name": None},
                  {"tool": "array_elements", "ids": ["new-4"], "count": 3, "dx": 0, "dy": 1.5, "dz": 0, "assembly": "new-6"}])
        return cs

    def test_mirror(self):
        """Mirrored in the building's own y axis, every copy is its original's mirror image, placed (to_copy), as IfcOpenShell's geometry
        reads them, within a tenth of a millimetre: the joined walls with their openings, the doors with and without a type, the
        window, the slab, the roof, the column, the footings, the beams (the L's through a mirroring map, with a note), the parts of
        an assembly, the space, its floor and its ceiling. Every wall runs from the mirror image of its end to that of its start in
        create_wall's form, its left side (where its layers lie) the mirror image of the original's, and the typed door, of a type that
        opens to the left, maps the shape of a type of the other hand made for it (1.36.0), its type's mirror image, as it is."""
        import ifcopenshell.util.element as el
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for history in (False, True):
                with self.subTest(schema=schema, history=history):
                    model, cs0 = self.house(schema, history)
                    self.more(model)
                    cs = self.copy(model, mirror=True, history=history)
                    pairs = self.pairs(model, cs)
                    shaped = [(o, c) for o, c in pairs if getattr(o, "Representation", None) is not None and not o.is_a("IfcBuildingStorey")]
                    self.assertEqual(sorted({c.is_a() for o, c in shaped}), ["IfcBeam", "IfcColumn", "IfcCovering", "IfcDoor", "IfcFooting", "IfcOpeningElement",
                                                                             "IfcSlab", "IfcSpace", "IfcWall", "IfcWindow"])
                    self.assertEqual(sum(1 for o, c in pairs if c.is_a("IfcCovering")), 2, "the floor and the ceiling")
                    self.assertEqual(sum(1 for o, c in pairs if c.is_a("IfcBeam") and el.get_aggregate(c) is not None), 3, "the assembly's beams")
                    for o, c in shaped:
                        want, got = sorted(self.to_copy(p, True) for p in _shape(o)[0]), sorted(_shape(c)[0])
                        self.assertEqual(len(want), len(got), c.Name)
                        self.assertLess(max(min(math.dist(p, q) for q in got) for p in want), 1e-4, (c.is_a(), c.Name))
                        self.assertLess(max(min(math.dist(p, q) for q in want) for p in got), 1e-4, (c.is_a(), c.Name))
                    for o, c in pairs:
                        if o.is_a("IfcWall"):
                            fo, fc = cs.wall_frame(o), cs.wall_frame(c)
                            self.assertEqual([round(v, 6) + 0.0 for v in fc["start"]], [round(-fo["end"][0], 6) + 0.0, round(fo["end"][1], 6) + 0.0],
                                             "from the mirror image of its end, in its storey's plane")
                            self.assertEqual([round(v, 6) + 0.0 for v in fc["end"]], [round(-fo["start"][0], 6) + 0.0, round(fo["start"][1], 6) + 0.0])
                            yo, yc = core._cs_placement(o.ObjectPlacement)[1], core._cs_placement(c.ObjectPlacement)[1]
                            self.assertEqual([round(v, 9) + 0.0 for v in yc], [round(v, 9) + 0.0 for v in (-yo[1], -yo[0], 0.0)], "its left side mirrored")
                            self.assertEqual(getattr(el.get_material(c), "ForLayerSet", None), getattr(el.get_material(o), "ForLayerSet", None), "its layers shared")
                    door = next(c for o, c in pairs if c.is_a("IfcDoor") and el.get_type(c) is not None)
                    original = next(o for o, c in pairs if c == door)
                    item = door.Representation.Representations[0].Items[0]
                    target = item.MappingTarget
                    self.assertEqual([tuple(target.Axis1.DirectionRatios), tuple(target.Axis2.DirectionRatios)], [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
                                     "the type's shape mapped as it was, not through a mirror")
                    hand = el.get_type(door)
                    self.assertEqual((hand.Name, hand.OperationType, el.get_type(original).Name, el.get_type(original).OperationType),
                                     ("D1 (mirrored)", "SINGLE_SWING_RIGHT", "D1", "SINGLE_SWING_LEFT"), "a type of the other hand, made once")
                    self.assertEqual(len(model.by_type("IfcDoorType")), 2)
                    self.assertIn(item.MappingSource, hand.RepresentationMaps)
                    self.assertEqual([r.RelatingContext for r in hand.HasContext], [r.RelatingContext for r in el.get_type(original).HasContext], "declared as D1 is")
                    self.assertFalse(any("'D1' states SINGLE_SWING_LEFT" in n for n in cs.notes), cs.notes)
                    self.assertTrue(any("'Angle' holds an IfcLShapeProfileDef" in n for n in cs.notes), cs.notes)
                    self.assertFalse(any("is turned" in n or "not mirrored" in n for n in cs.notes))
                    for rel in model.by_type("IfcRelConnectsPathElements"):  # the copies' joins at the walls' ends, swapped as their ends are
                        a, b = rel.RelatingElement, rel.RelatedElement
                        if a.is_a("IfcWall") and b.is_a("IfcWall") and cs.building_of(cs.container(a)) == cs.refs["new-1"]:
                            for w, kind in ((a, rel.RelatingConnectionType), (b, rel.RelatedConnectionType)):
                                if kind in ("ATSTART", "ATEND"):
                                    f = cs.wall_frame(w)
                                    end = f["start"] if kind == "ATSTART" else f["end"]
                                    other = cs.wall_frame(b if w == a else a)
                                    self.assertTrue(min(math.dist(end, other["start"]), math.dist(end, other["end"]),
                                                        _seg_dist(end, other["start"], other["end"])) < 0.3, (w.Name, kind))
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])
                    with removed_instances_refused():
                        cs.apply([{"tool": "edit_element", "id": next(c for o, c in pairs if c.is_a("IfcWall")).GlobalId, "height": 2.9}])
                    self.assertEqual(cs.findings()[1], 0, "a mirrored wall is still create_wall's, to edit")

    def test_ifc2x3(self):
        """IFC2X3: the same copy, mirrored too, with the file's owner history on what it makes."""
        for mirror in (False, True):
            with self.subTest(mirror=mirror):
                model, cs0 = self.house("IFC2X3")
                cs = self.copy(model, mirror=mirror)
                self.assertEqual(len(model.by_type("IfcWall")), 8)
                self.assertTrue(all(e.OwnerHistory is not None for e in model.by_type("IfcRoot")))
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_global_ids(self):
        def run():
            model = self.house(changeset_id="k7-house")[0]
            return self.copy(model, mirror=True, changeset_id="k7").global_ids()
        self.assertEqual(run(), run(), "the same GlobalIds wherever the change set is applied")

    def test_refused(self):
        model, cs0 = self.house()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_building", "name": "Empty"}])
        top, count = int(model.get_max_id()), len(list(model))
        for op, words in (({"id": None}, "id names the building to copy"), ({"id": "Nowhere"}, "no building named 'Nowhere'"),
                          ({"id": model.by_type("IfcWall")[0].GlobalId}, "id must name a building"), ({"name": "building"}, "already"),
                          ({"name": "A/B"}, "slash"), ({"mirror": "yes"}, "mirror must be"), ({"id": "Empty"}, "holds no storeys"),
                          ({"elevation": 300}, "at most 200 m")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "copy_building", "id": "Building", "name": "House B"}, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual((int(model.get_max_id()), len(list(model))), (top, count), "a refused step leaves nothing behind")
        # A copy that fails once it has begun takes back what it made.
        original = core._ChangeSet.mirror_building

        def failing(cs, *args):
            raise core.ModelOpsError("mirroring failed")
        core._ChangeSet.mirror_building = failing
        try:
            created = len(cs.created)
            with self.assertRaises(core.ModelOpsError):
                cs.apply([{"tool": "copy_building", "id": "Building", "name": "House B", "mirror": True}])
        finally:
            core._ChangeSet.mirror_building = original
        self.assertEqual(len(list(model)), count, "nothing of the copy left")
        self.assertEqual(len(cs.created), created)
        self.assertEqual([b.Name for b in model.by_type("IfcBuilding")], ["Building", "Empty"])
        cs.apply([{"tool": "copy_building", "id": "Building", "name": "House B"}])
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])


def _is_guard(e):
    return core._ifc_is_guard(e)


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class TidyTest(unittest.TestCase):
    """remove_psets, tidy_owner_history, tidy_relations, purge_unused's ports and empty relationships, set_material's rename and
    description, and doors of the other hand (1.36.0, catalogue 1.32.0; phase K8, the fixes for the faults of the course's files)."""

    @staticmethod
    def house(schema="IFC4X3_ADD2", history=False, door="SINGLE_SWING_LEFT", name="D9 left"):
        """Plan 1, a wall W1 from (0, 0) to (6, 0) (new-2) with a door of the type `name` (new-1) 1 m from its start, and a column
        C1 (new-4)."""
        model = core.new_model(schema) if history else base_model(schema)
        cs = core.ChangeSet(model, history={"application": HistoryTest.APP, "time": 1000} if history else None)
        cs.apply([{"tool": "define_type", "kind": "door", "name": name, "layers": None, "operation": door, "width": 0.9, "height": 2.1},
                  {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W1"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door",
                   "name": "Door", "type": "new-1"},
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "name": "C1", "at": [3, 3],
                   "z": 0, "rotation": 0, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "depth": 3}}])
        return model, cs

    def test_quantities_taken_off(self):
        """Base quantities that a step takes off stay off when the steps are done (G443, 1.102.0), and a later change set writes them anew."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        wall, column = cs.refs["new-2"], cs.refs["new-4"]
        names = {e.id(): next(iter(el.get_psets(e, qtos_only=True))) for e in (wall, column)}
        self.assertEqual(names[wall.id()], "Qto_WallBaseQuantities")
        had = set(el.get_pset(column, names[column.id()]))
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "remove_psets", "ids": [wall.GlobalId], "psets": [names[wall.id()]], "confirm": True},
                  {"tool": "remove_properties", "ids": [column.GlobalId], "pset": names[column.id()], "properties": ["Length"], "confirm": True}])
        self.assertEqual(el.get_psets(wall, qtos_only=True), {})
        self.assertEqual(set(el.get_pset(column, names[column.id()])), had - {"Length"})
        self.assertEqual(rule_errors(model), [])
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "height": 2.8}])
        self.assertIn("Height", el.get_pset(wall, names[wall.id()]))

    def test_remove_psets(self):
        """A program's own set taken off every object and type that has it, with its properties; a standard set only off the objects
        named; a set shared through one relationship stays the others'."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        wall, column, door_type = cs.refs["new-2"], cs.refs["new-4"], cs.refs["new-1"]
        cs.apply([{"tool": "set_properties", "ids": ["new-2", "new-4", "new-1"], "pset": "BBIM_Array", "properties": {"Count": 3}},
                  {"tool": "set_properties", "ids": ["new-2", "new-4"], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}},
                  {"tool": "set_properties", "ids": ["new-2"], "pset": "EPset_Status", "properties": {"Status": "NEW"}}])
        shared = model.by_type("IfcRelDefinesByProperties")
        status = next(r for r in shared if r.RelatingPropertyDefinition.Name == "EPset_Status")
        status.RelatedObjects = [wall, column]  # one set, shared by the wall and the column
        props = len(model.by_type("IfcPropertySingleValue"))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "remove_psets", "psets": ["Pset_WallCommon"], "confirm": True}])
        self.assertIn("never the whole model at once", str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "remove_psets", "psets": ["BBIM_Array"]}])
        self.assertIn("confirm", str(caught.exception))
        with removed_instances_refused():
            cs.apply([{"tool": "remove_psets", "ids": None, "psets": ["BBIM_Array"], "confirm": True}])
        self.assertEqual([x for x in model.by_type("IfcPropertySet") if x.Name == "BBIM_Array"], [], "gone from the wall, the column and the type")
        self.assertNotIn("BBIM_Array", el.get_psets(door_type))
        self.assertLess(len(model.by_type("IfcPropertySingleValue")), props, "with its properties")
        with removed_instances_refused():
            cs.apply([{"tool": "remove_psets", "ids": [wall.GlobalId], "psets": ["Pset_WallCommon", "EPset_Status"], "confirm": True}])
        self.assertEqual((sorted(el.get_psets(wall)), sorted(el.get_psets(column))), (["Qto_WallBaseQuantities"], ["EPset_Status", "Pset_WallCommon", "Qto_ColumnBaseQuantities"]),
                         "the column keeps its own and the shared set")
        self.assertEqual(status.RelatedObjects, (column,))
        self.assertTrue(any("remove_psets took EPset_Status, Pset_WallCommon off 1 objects" in n for n in cs.notes), cs.notes)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "remove_psets", "ids": None, "psets": ["BBIM_Array"], "confirm": True}])
        self.assertIn("no object has a property set named BBIM_Array", str(caught.exception))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_remove_properties(self):
        """Properties taken out of an object's own set (1.44.0): a set it shares is first made its own, so the other keeps all; a set
        left empty goes; a name the set lacks, an object without the set, no ids or no confirm is refused."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        wall, column = cs.refs["new-2"], cs.refs["new-4"]
        cs.apply([{"tool": "set_properties", "ids": ["new-2"], "pset": "EPset_Status", "properties": {"Status": "NEW"}},
                  {"tool": "set_properties", "ids": ["new-2"], "pset": "SE-ACME-42_Note", "properties": {"A": "a", "B": "b"}}])
        status = next(r for r in model.by_type("IfcRelDefinesByProperties") if r.RelatingPropertyDefinition.Name == "EPset_Status")
        status.RelatedObjects = [wall, column]  # one set, shared by the wall and the column
        refused = [({"tool": "remove_properties", "ids": ["new-2"], "pset": "SE-ACME-42_Note", "properties": ["A"]}, "confirm"),
                   ({"tool": "remove_properties", "pset": "SE-ACME-42_Note", "properties": ["A"], "confirm": True}, "name the objects"),
                   ({"tool": "remove_properties", "ids": ["new-2"], "pset": "SE-ACME-42_Note", "properties": ["C"], "confirm": True}, "holds no C"),
                   ({"tool": "remove_properties", "ids": ["new-4"], "pset": "SE-ACME-42_Note", "properties": ["A"], "confirm": True}, "no set of its own named SE-ACME-42_Note")]
        for op, words in refused:
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([op])
            self.assertIn(words, str(caught.exception))
        with removed_instances_refused():
            cs.apply([{"tool": "remove_properties", "ids": ["new-2"], "pset": "SE-ACME-42_Note", "properties": ["A"], "confirm": True},
                      {"tool": "remove_properties", "ids": ["new-2"], "pset": "EPset_Status", "properties": ["Status"], "confirm": True}])
        self.assertEqual(el.get_psets(wall, should_inherit=False).get("SE-ACME-42_Note", {}).get("B"), "b", "the other property stays")
        self.assertNotIn("A", el.get_psets(wall)["SE-ACME-42_Note"])
        self.assertNotIn("EPset_Status", el.get_psets(wall), "the wall's own copy, left empty, is gone")
        self.assertEqual(el.get_psets(column)["EPset_Status"]["Status"], "NEW", "the column keeps the shared set")
        self.assertTrue(any("remove_properties took Status out of EPset_Status of 1 objects and types and removed 1 sets left empty" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_set_quantities(self):
        """Quantities of the person's own method (1.45.0, F624 a): an IfcElementQuantity of its own with MethodOfMeasurement, in the
        file's units, never measured over by the base quantities; a base set of another method stays as it is; Qto_, BaseQuantities,
        a wrong kind or a negative value is refused."""
        import ifcopenshell.util.element as el
        model, cs = self.house()
        wall = cs.refs["new-2"]
        refused = [({"qto": "Qto_WallBaseQuantities", "method": "SS 21054:2020", "quantities": {"A": {"kind": "area", "value": 1}}}, "buildingSMART's sets"),
                   ({"qto": "SE-ACME-42_Areas", "method": "BaseQuantities", "quantities": {"A": {"kind": "area", "value": 1}}}, "name the method of your own"),
                   ({"qto": "SE-ACME-42_Areas", "method": "SS 21054:2020", "quantities": {"A": {"kind": "mass", "value": 1}}}, "needs kind"),
                   ({"qto": "SE-ACME-42_Areas", "method": "SS 21054:2020", "quantities": {"A": {"kind": "area", "value": -1}}}, "zero or more"),
                   ({"qto": "SE-ACME-42_Areas", "method": "SS 21054:2020", "quantities": {"N": {"kind": "count", "value": 1.5}}}, "whole number")]
        for args, words in refused:
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([dict({"tool": "set_quantities", "ids": ["new-2"]}, **args)])
            self.assertIn(words, str(caught.exception))
        cs.apply([{"tool": "set_quantities", "ids": ["new-2"], "qto": "SE-ACME-42_Areas", "method": "SS 21054:2020",
                   "quantities": {"BTA": {"kind": "area", "value": 12.5}, "Rooms": {"kind": "count", "value": 3}}}])
        qto = next(r.RelatingPropertyDefinition for r in wall.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.Name == "SE-ACME-42_Areas")
        self.assertEqual((qto.is_a(), qto.MethodOfMeasurement, sorted(q.is_a() for q in qto.Quantities)),
                         ("IfcElementQuantity", "SS 21054:2020", ["IfcQuantityArea", "IfcQuantityCount"]))
        self.assertAlmostEqual(el.get_psets(wall, qtos_only=True)["SE-ACME-42_Areas"]["BTA"], 12.5)
        # A base set written by another method is the person's: changing the wall measures it no more.
        base = next(r.RelatingPropertyDefinition for r in wall.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") and r.RelatingPropertyDefinition.Name == "Qto_WallBaseQuantities")
        side = lambda: el.get_psets(wall, qtos_only=True)["Qto_WallBaseQuantities"]["GrossSideArea"]
        before = side()
        cs.apply([{"tool": "edit_element", "id": "new-2", "height": 3.5}])
        self.assertGreater(side(), before, "measured on the geometry while its method is BaseQuantities")
        base.MethodOfMeasurement = "SS 21054:2020"
        kept = side()
        cs.apply([{"tool": "edit_element", "id": "new-2", "height": 4}])
        self.assertEqual(side(), kept, "and no more once it is another method's")
        self.assertEqual(base.MethodOfMeasurement, "SS 21054:2020")
        self.assertAlmostEqual(el.get_psets(wall, qtos_only=True)["SE-ACME-42_Areas"]["BTA"], 12.5, msg="and the own set stays")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_number_quantity(self):
        """Q_NUMBER is written as an IfcQuantityNumber's measure (1.44.0), no longer as a length."""
        import ifcopenshell.guid
        model, cs = self.house()
        template = model.create_entity("IfcSimplePropertyTemplate", GlobalId=ifcopenshell.guid.new(),
                                       Name="Count of something", TemplateType="Q_NUMBER")
        value = cs.property_value("Qto_Test", template, 3.5)
        self.assertEqual((value.is_a(), value.wrappedValue), ("IfcNumericMeasure", 3.5))

    def people(self, model, n):
        """n owner histories of a program that writes one for every element, all the same person with an e-mail, in two versions of
        the program: as many applications, people and organisations, alike but for the versions."""
        import ifcopenshell.guid
        roots = [e for e in model.by_type("IfcRoot") if not e.is_a("IfcProject")][:n]
        for k, e in enumerate(roots):
            mail = model.create_entity("IfcTelecomAddress", Purpose="OFFICE", ElectronicMailAddresses=["someone@example.org"])
            person = model.create_entity("IfcPerson", "someone@example.org", "Someone", "Some", Addresses=[mail])
            org = model.create_entity("IfcOrganization", None, "Example office")
            dev = model.create_entity("IfcOrganization", None, "Example developer")
            app = model.create_entity("IfcApplication", dev, "0.8.%d" % (k % 2), "Example modeller", "Example")
            user = model.create_entity("IfcPersonAndOrganization", person, org)
            e.OwnerHistory = model.create_entity("IfcOwnerHistory", user, app, None, "ADDED", 1000 + k % 3, None, None, 1000 + k % 3)
        return roots, ifcopenshell.guid

    def test_tidy_owner_history(self):
        """Twenty owner histories of three times and two versions become six, the applications two (the second identified with its
        version), the developer and the office one each; anonymised, the people become the neutral user without addresses."""
        for anonymise in (False, True):
            with self.subTest(anonymise=anonymise):
                model, cs = self.house()
                roots, _ = self.people(model, 20)
                cs = core.ChangeSet(model)
                with self.assertRaises(core.ModelOpsError):
                    cs.apply([{"tool": "tidy_owner_history", "anonymise": anonymise}])
                with removed_instances_refused():
                    cs.apply([{"tool": "tidy_owner_history", "anonymise": anonymise, "confirm": True}])
                self.assertEqual(len(model.by_type("IfcOwnerHistory")), 6, "one for each time and version")
                apps = sorted((a.ApplicationIdentifier, a.Version) for a in model.by_type("IfcApplication"))
                self.assertEqual(apps, [("Example", "0.8.0"), ("Example 0.8.1", "0.8.1")], "UR1: one identifier, one application")
                self.assertEqual(sorted(o.Name for o in model.by_type("IfcOrganization")), ["Example developer", "Example office"])
                self.assertEqual(len(model.by_type("IfcPerson")), 1)
                self.assertTrue(all(e.OwnerHistory is not None for e in roots), "no object loses its owner history")
                person = model.by_type("IfcPerson")[0]
                if anonymise:
                    self.assertEqual((person.Identification, person.FamilyName, person.GivenName, person.Addresses), ("user", "User", None, None))
                    self.assertEqual(list(model.by_type("IfcTelecomAddress")), [])
                else:
                    self.assertEqual((person.Identification, len(model.by_type("IfcTelecomAddress"))), ("someone@example.org", 1))
                self.assertTrue(any("kept 6 of 20 owner histories, 2 of 20 applications, 1 of 20 persons and 2 of 40 organisations" in n for n in cs.notes), cs.notes)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])

    def test_tidy_owner_history_ifc2x3(self):
        """IFC2X3, where every IfcRoot has an owner history: the change set's own, merged away, is the one kept, and what the next
        step makes has it."""
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}])
        first = model.by_type("IfcOwnerHistory")[0]
        for h in model.by_type("IfcOwnerHistory"):  # made one by one, so a second may have passed between two of them
            h.CreationDate, h.LastModifiedDate = first.CreationDate, first.LastModifiedDate
        twin = model.create_entity("IfcOwnerHistory", *list(first))
        model.by_type("IfcBuildingStorey")[0].OwnerHistory = twin
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "tidy_owner_history", "anonymise": True, "confirm": True},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3}])
        self.assertEqual(len(model.by_type("IfcOwnerHistory")), 1)
        self.assertTrue(all(e.OwnerHistory == model.by_type("IfcOwnerHistory")[0] for e in model.by_type("IfcRoot")))
        self.assertEqual(model.by_type("IfcPerson")[0][0], "user")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_tidy_relations(self):
        """A column made a part of an assembly and contained in the storey as well is taken out of the storey; an assembly in no
        storey is contained where its part was."""
        import ifcopenshell.guid
        import ifcopenshell.util.element as el
        model, cs = self.house()
        column = cs.refs["new-4"]
        storey = model.by_type("IfcBuildingStorey")[0]
        cs.apply([{"tool": "create_assembly", "ids": ["new-4"], "name": "Frame", "predefined_type": None, "object_type": None, "type_name": None}])
        frame = cs.refs["new-5"]
        model.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), RelatedElements=[column], RelatingStructure=storey)
        for rel in list(frame.ContainedInStructure):
            model.remove(rel)
        with removed_instances_refused():
            cs.apply([{"tool": "tidy_relations", "confirm": True}])
        self.assertEqual((column.ContainedInStructure, el.get_aggregate(column), el.get_container(frame)), ((), frame, storey))
        self.assertTrue(any("took 1 parts" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_purge_ports_and_relations(self):
        """purge_unused removes a port that nothing nests or connects, and relationships that relate nothing (with the set an empty
        one held); a port nested in an element stays."""
        import ifcopenshell.api.root
        import ifcopenshell.api.system
        import ifcopenshell.guid
        model, cs = self.house()
        column = cs.refs["new-4"]
        loose = ifcopenshell.api.root.create_entity(model, ifc_class="IfcDistributionPort", name="Loose")
        kept = ifcopenshell.api.root.create_entity(model, ifc_class="IfcDistributionPort", name="Kept")
        ifcopenshell.api.system.assign_port(model, element=column, port=kept)
        pset = model.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name="Orphan",
                                   HasProperties=[model.create_entity("IfcPropertySingleValue", "A", None, model.create_entity("IfcLabel", "x"))])
        model.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[], RelatingPropertyDefinition=pset)
        model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=column, RelatedObjects=[])
        model.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[], RelatingPropertyDefinition=pset)
        loose_id = loose.id()
        with removed_instances_refused():
            cs.apply([{"tool": "purge_unused", "confirm": True}])
        self.assertEqual([p.Name for p in model.by_type("IfcDistributionPort")], ["Kept"])
        self.assertIn(loose_id, [d["id"] for d in cs.deleted])
        self.assertEqual([x for x in model.by_type("IfcPropertySet") if x.Name == "Orphan"], [])
        self.assertEqual([r for r in model.by_type("IfcRelAggregates") if not r.RelatedObjects], [])
        self.assertTrue(any("1 distribution ports and 3 relationships without objects" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_material_rename(self):
        """set_material's rename and description: a specification moved out of the name; another material's name is refused, and
        IFC2X3 notes that it has no description."""
        for schema in ("IFC4X3_ADD2", "IFC2X3"):
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "define_type", "kind": "wall", "name": "YV", "predefined_type": None,
                           "layers": [{"material": "Concrete C30/37 XC4", "thickness": 0.2, "category": None, "role": None},
                                      {"material": "Mineral wool", "thickness": 0.1, "category": None, "role": None}]},
                          {"tool": "set_material", "material": "Concrete C30/37 XC4", "category": "concrete", "density": None, "resource": None,
                           "rename": "Concrete", "description": "C30/37, exposure class XC4"}])
                [mat] = [m for m in model.by_type("IfcMaterial") if m.Name == "Concrete"]
                self.assertEqual(getattr(mat, "Description", None), None if schema == "IFC2X3" else "C30/37, exposure class XC4")
                self.assertEqual(any("IFC2X3's IfcMaterial has no Description" in n for n in cs.notes), schema == "IFC2X3")
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "set_material", "material": "Concrete", "category": None, "density": None, "resource": None, "rename": "Mineral wool"}])
                self.assertIn("has a material named 'Mineral wool' already", str(caught.exception))
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_mirror_door_hand(self):
        """mirror_elements across a line at right angles to the wall: the door of a left-hand type becomes its exact mirror image, as
        IfcOpenShell's geometry reads it, with a type of the other hand (D9 right), made once; mirrored back it takes D9 left again,
        and a type without Left or Right in its name gets (mirrored)."""
        import ifcopenshell.util.element as el
        for schema, name, other in (("IFC4X3_ADD2", "D9 left", "D9 right"), ("IFC4", "D9", "D9 (mirrored)")):
            for history in (False, True):
                with self.subTest(schema=schema, history=history):
                    model, cs = self.house(schema, history, name=name)
                    door = model.by_type("IfcDoor")[0]
                    before = _shape(door)[0]
                    with removed_instances_refused():
                        cs.apply([{"tool": "mirror_elements", "ids": ["new-2"], "start": [3, -1], "end": [3, 5]}])
                    after = _shape(door)[0]
                    want = sorted((round(6 - x, 4) + 0.0, y, z) for x, y, z in before)
                    self.assertLess(max(min(math.dist(p, q) for q in after) for p in want), 1e-4)
                    self.assertLess(max(min(math.dist(p, q) for q in want) for p in after), 1e-4)
                    hand = el.get_type(door)
                    self.assertEqual((hand.Name, hand.OperationType), (other, "SINGLE_SWING_RIGHT"))
                    self.assertEqual([i.MappingSource in hand.RepresentationMaps for r in door.Representation.Representations for i in r.Items],
                                     [True] * sum(len(r.Items) for r in door.Representation.Representations))
                    self.assertFalse(any("keep their types" in n for n in cs.notes), cs.notes)
                    cs.apply([{"tool": "mirror_elements", "ids": ["new-2"], "start": [3, -1], "end": [3, 5]}])
                    back = _shape(door)[0]
                    self.assertLess(max(min(math.dist(p, q) for q in back) for p in before), 1e-4, "where it was")
                    self.assertEqual((el.get_type(door).Name, len(model.by_type("IfcDoorType"))), (name, 2), "its first type again")
                    self.assertEqual(el.get_type(door).OperationType, "SINGLE_SWING_LEFT")
                    self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                    self.assertEqual(rule_errors(model), [])

    def test_hand_names(self):
        self.assertEqual([CS.hand_name(n) for n in ("D9 left", "Door LEFT 9x21", "Right door", "D10", None)],
                         ["D9 right", "Door RIGHT 9x21", "Left door", "D10 (mirrored)", "Type (mirrored)"])
        self.assertEqual([CS.hand_swapped(v) for v in ("SLIDING_TO_LEFT", "DOUBLE_SWING_RIGHT", "SIDEHUNGLEFTHAND", "DOUBLE_DOOR_SINGLE_SWING")],
                         ["SLIDING_TO_RIGHT", "DOUBLE_SWING_LEFT", "SIDEHUNGRIGHTHAND", None])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class DrawingTest(unittest.TestCase):
    """create_drawing, update_drawing and remove_drawing (1.37.0, catalogue 1.33.0): a drawing stored as IFC holds one, as Bonsai
    does without its EPset_Drawing: the camera an IfcAnnotation's placement, the view volume its 'Box', the view and the scale its
    sub-context's, the selection its IfcGroup's members, its labels IfcTextLiteralWithExtent, its sheet an IfcDocumentInformation."""
    PLAN = {"tool": "create_drawing", "name": "Plan 1, 1:100", "identification": "A-101", "target_view": "PLAN_VIEW", "target_scale": 100,
            "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [1, 0, 0]},
            "volume": {"width": 20, "height": 15, "near": 0, "far": 1.5}, "storey": "Plan 1", "members": ["new-1"],
            "labels": [{"element": "new-1", "text": "W1", "position": [3, -0.5, 1.2], "extent": [1.2, 0.3]},
                       {"text": "North", "position": [3, 6, 1.2], "extent": [1.5, 0.4]}],
            "sheet": {"identification": "S-1", "name": "Plans and sections", "revision": "A", "status": "DRAFT"}}
    SECTION = {"tool": "create_drawing", "name": "Section A", "target_view": "SECTION_VIEW", "target_scale": 50,
               "camera": {"location": [3, -5, 1.5], "axis": [0, 2, 0], "ref_direction": [1, 0.5, 0]},
               "volume": {"width": 12, "height": 6, "near": 4, "far": 12},
               "sheet": {"identification": "S-1", "name": "Plans and sections", "revision": None, "status": None}}
    KINDS = ("IfcAnnotation", "IfcGroup", "IfcDocumentInformation", "IfcDocumentReference", "IfcRelAssignsToGroup", "IfcRelAssignsToProduct",
             "IfcRelAssociatesDocument", "IfcDocumentInformationRelationship", "IfcTextLiteralWithExtent", "IfcBoundingBox", "IfcPlanarExtent")

    def model(self, schema="IFC4X3_ADD2", changeset_id=None, drawings=True):
        """Plan 1 at 0 m and Plan 2 at 3 m, walls W1 (new-1) and W2 (new-2), and with drawings the plan (new-3) and the section (new-4)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 3}], "grid": None},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3, "name": "W1"},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 4], "thickness": 0.2, "height": 3, "name": "W2"}]
                 + ([self.PLAN, self.SECTION] if drawings else []))
        return model, cs

    def left(self, model):
        return {k: len(model.by_type(k)) for k in self.KINDS if model.by_type(k)}

    def test_plan_and_section(self):
        import ifcopenshell.util.element as el
        model, cs = self.model()
        plan, section = cs.refs["new-3"], cs.refs["new-4"]
        w1 = cs.refs["new-1"]
        storey, site = cs.storey("Plan 1"), model.by_type("IfcSite")[0]
        self.assertEqual([(d.is_a(), d.ObjectType, d.PredefinedType, d.Name, el.get_container(d)) for d in (plan, section)],
                         [("IfcAnnotation", "DRAWING", "USERDEFINED", "Plan 1, 1:100", storey), ("IfcAnnotation", "DRAWING", "USERDEFINED", "Section A", site)])
        # The camera is the placement: x the drawing's right, z toward the viewer (up for a plan), the origin its location.
        m = core._cs_placement(plan.ObjectPlacement)
        self.assertEqual([[round(c, 9) + 0.0 for c in v] for v in m], [[1, 0, 0], [0, 1, 0], [0, 0, 1], [3, 2, 1.2]])
        m = core._cs_placement(section.ObjectPlacement)
        self.assertEqual([[round(c, 9) + 0.0 for c in v] for v in m], [[1, 0, 0], [0, 0, 1], [0, -1, 0], [3, -5, 1.5]], "the right made square to the axis")
        # The volume is a Box from near to far in front of the camera, in the sub-context of the view and scale.
        [rep] = section.Representation.Representations
        [box] = rep.Items
        c = rep.ContextOfItems
        self.assertEqual((rep.RepresentationIdentifier, rep.RepresentationType, box.is_a(), tuple(box.Corner.Coordinates), box.XDim, box.YDim, box.ZDim),
                         ("Box", "BoundingBox", "IfcBoundingBox", (-6.0, -3.0, -12.0), 12.0, 6.0, 8.0))
        self.assertEqual((c.is_a(), c.ContextIdentifier, c.ContextType, c.TargetView, c.TargetScale, c.ParentContext.ContextType),
                         ("IfcGeometricRepresentationSubContext", "Annotation", "Model", "SECTION_VIEW", 0.02, "Model"))
        self.assertEqual(plan.Representation.Representations[0].ContextOfItems.TargetScale, 0.01)
        # The group holds the drawing, its labels and the members given; the section's none.
        p = cs.drawing_parts(plan)
        self.assertEqual((p["group"].is_a(), p["group"].ObjectType, p["group"].Name), ("IfcGroup", "DRAWING", "Plan 1, 1:100"))
        self.assertEqual(p["assigns"].RelatedObjects[0], plan)
        self.assertEqual((len(p["labels"]), p["members"]), (2, [w1]))
        self.assertEqual(cs.drawing_parts(section)["members"], [])
        a, b = p["labels"]
        self.assertEqual((a.ObjectType, a.PredefinedType, el.get_container(a)), ("TEXT", "USERDEFINED", storey))
        [literal] = a.Representation.Representations[0].Items
        self.assertEqual((a.Representation.Representations[0].RepresentationType, literal.is_a(), literal.Literal, literal.Path, literal.BoxAlignment,
                          literal.Extent.SizeInX, literal.Extent.SizeInY, a.Representation.Representations[0].ContextOfItems),
                         ("Text", "IfcTextLiteralWithExtent", "W1", "RIGHT", "center", 1.2, 0.3, plan.Representation.Representations[0].ContextOfItems))
        self.assertEqual([(r.is_a(), r.RelatingProduct) for r in a.HasAssignments if r.is_a("IfcRelAssignsToProduct")], [("IfcRelAssignsToProduct", w1)])
        self.assertEqual([r for r in b.HasAssignments if r.is_a("IfcRelAssignsToProduct")], [], "a label of no element")
        # The drawing's document, and the sheet that holds both drawings.
        self.assertEqual((p["information"].Identification, p["information"].Name, p["information"].Scope, p["reference"].Identification, p["reference"].Name),
                         ("A-101", "Plan 1, 1:100", "DRAWING", "A-101", None))
        self.assertEqual(cs.drawing_parts(section)["information"].Identification, "Section A", "the name without an identification")
        [rel] = model.by_type("IfcDocumentInformationRelationship")
        sheet = rel.RelatingDocument
        self.assertEqual((sheet.Identification, sheet.Name, sheet.Scope, sheet.Revision, sheet.Status, rel.RelationshipType),
                         ("S-1", "Plans and sections", "SHEET", "A", "DRAFT", "Includes"))
        self.assertEqual(list(rel.RelatedDocuments), [p["information"], cs.drawing_parts(section)["information"]])
        self.assertEqual([r["ifc_class"] for r in cs.created if r["ifc_class"] not in ("IfcBuildingStorey", "IfcWall")],
                         ["IfcAnnotation", "IfcGroup", "IfcRelAssignsToProduct", "IfcAnnotation", "IfcAnnotation", "IfcRelAssignsToGroup", "IfcRelAssociatesDocument",
                          "IfcAnnotation", "IfcGroup", "IfcRelAssignsToGroup", "IfcRelAssociatesDocument"])
        self.assertTrue(all(len(r["guid"]) == 22 for r in cs.created if r["ifc_class"] != "IfcBuildingStorey"), "created with their GlobalIds")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_facts_read_back(self):
        """drawing_facts gives a drawing as create_drawing takes it."""
        model, cs = self.model()
        facts = cs.drawing_facts("Plan 1, 1:100")
        given = {k: v for k, v in self.PLAN.items() if k != "tool"}
        self.assertEqual(facts["storey"], cs.storey("Plan 1").GlobalId)
        self.assertEqual(facts["members"], [cs.refs["new-1"].GlobalId])
        self.assertEqual(facts["labels"][0]["element"], cs.refs["new-1"].GlobalId)
        for k in ("name", "identification", "target_view", "target_scale", "camera", "volume", "sheet"):
            self.assertEqual(json.loads(json.dumps(facts[k])), json.loads(json.dumps(given[k])), k)
        self.assertEqual([{k: v for k, v in x.items() if k != "element"} for x in facts["labels"]],
                         [{k: v for k, v in x.items() if k != "element"} for x in given["labels"]])
        section = cs.drawing_facts(cs.refs["new-4"])
        self.assertEqual((section["storey"], section["members"], section["labels"]), (None, None, []))
        self.assertEqual(section["camera"]["axis"], [0.0, 1.0, 0.0])
        self.assertEqual(section["sheet"]["status"], "DRAFT", "the sheet keeps what null did not change")

    def test_ifc4_and_ifc2x3(self):
        model, cs = self.model("IFC4")
        self.assertEqual((cs.refs["new-3"].ObjectType, hasattr(cs.refs["new-3"], "PredefinedType")), ("DRAWING", False))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        model, cs = self.model("IFC2X3", drawings=False)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([self.PLAN])
        self.assertIn("IFC2X3", str(caught.exception))
        self.assertFalse(model.by_type("IfcAnnotation"))

    def test_global_ids(self):
        self.assertEqual(self.model(changeset_id="k9")[1].global_ids(), self.model(changeset_id="k9")[1].global_ids())

    def test_update(self):
        """In place: the GlobalIds kept, the scale's sub-context changed and the old one gone, a storey alone keeping where the drawing
        and its labels are, labels changed in order, members replaced, the sheet changed."""
        model, cs = self.model()
        plan = cs.refs["new-3"]
        p = cs.drawing_parts(plan)
        guids = [x.GlobalId for x in (plan, p["group"], p["assigns"], p["associates"], p["labels"][0], p["labels"][1])]
        old = p["context"].id()
        where = core._cs_placement(plan.ObjectPlacement)
        label_at = core._cs_placement(p["labels"][1].ObjectPlacement)[3]
        cs.apply([{"tool": "update_drawing", "id": plan.GlobalId, "target_scale": 200, "storey": "Plan 2"}])
        q = cs.drawing_parts(plan)
        self.assertEqual([x.GlobalId for x in (plan, q["group"], q["assigns"], q["associates"], q["labels"][0], q["labels"][1])], guids)
        self.assertEqual((q["context"].TargetView, q["context"].TargetScale), ("PLAN_VIEW", 0.005))
        self.assertNotIn(old, [x.id() for x in model.by_type("IfcGeometricRepresentationSubContext")], "the 1:100 sub-context nothing uses goes")
        self.assertEqual([x.Representation.Representations[0].ContextOfItems for x in q["labels"]], [q["context"]] * 2)
        near = lambda a, b: self.assertLess(max(abs(x - y) for u, v in zip(a, b) for x, y in zip(u, v)), 1e-9)  # noqa: E731
        near(core._cs_placement(plan.ObjectPlacement), where)
        self.assertEqual(cs.drawing_facts(plan)["camera"]["location"], [3.0, 2.0, -1.8], "in Plan 2's coordinates")
        near([core._cs_placement(q["labels"][1].ObjectPlacement)[3]], [label_at])
        self.assertEqual([cs.container(x).Name for x in [plan] + q["labels"]], ["Plan 2"] * 3)
        # A camera turned, the labels changed in order (one fewer), no members, renamed, another sheet.
        cs.apply([{"tool": "update_drawing", "id": "Plan 1, 1:100", "name": "Plan 2, 1:200", "identification": "A-201",
                   "camera": {"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [0, 1, 0]}, "volume": {"width": 30, "height": 20, "near": 0.2, "far": 2},
                   "labels": [{"element": "new-2", "text": "W2", "position": [6.5, 2, 1.2], "extent": [1, 0.3]}], "members": [],
                   "sheet": {"identification": "S-2", "name": "Plans", "revision": "B", "status": "FINAL"}}])
        q = cs.drawing_parts(plan)
        self.assertEqual((q["labels"][0].GlobalId, q["members"], plan.Name, q["group"].Name, q["information"].Name, q["information"].Identification),
                         (guids[4], [], "Plan 2, 1:200", "Plan 2, 1:200", "Plan 2, 1:200", "A-201"))
        self.assertEqual(len(model.by_type("IfcAnnotation")), 3, "the second label removed")
        facts = cs.drawing_facts(plan)
        self.assertEqual((facts["camera"]["ref_direction"], facts["volume"], facts["labels"][0]["text"], facts["labels"][0]["element"]),
                         ([0.0, 1.0, 0.0], {"width": 30.0, "height": 20.0, "near": 0.2, "far": 2.0}, "W2", cs.refs["new-2"].GlobalId))
        self.assertEqual(facts["labels"][0]["position"], [6.5, 2.0, 1.2])
        self.assertEqual(facts["sheet"], {"identification": "S-2", "name": "Plans", "revision": "B", "status": "FINAL"})
        self.assertEqual(sorted(x.Identification for x in model.by_type("IfcDocumentInformation") if x.Scope == "SHEET"), ["S-1", "S-2"], "S-1 holds the section")
        self.assertEqual(len(model.by_type("IfcBoundingBox")), 2, "the old volume dropped")
        cs.apply([{"tool": "update_drawing", "id": "Section A", "sheet": {"identification": "S-2", "name": "Plans", "revision": None, "status": None}}])
        self.assertEqual(sorted(x.Identification for x in model.by_type("IfcDocumentInformation") if x.Scope == "SHEET"), ["S-2"], "S-1 holds nothing and goes")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_remove_takes_a_program_s_own_annotations(self):
        """An annotation of another context (Bonsai's texts and dimensions) that is on the drawing alone goes with it; one on another
        drawing too, or in a storey, stays."""
        import ifcopenshell.guid
        model, cs = self.model()
        plan = cs.drawing_parts(cs.refs["new-3"])
        section = cs.drawing_parts(cs.drawing_of("Section A"))
        alone, shared, placed = (cs.annotation(n, "DIMENSION") for n in ("Alone", "Shared", "Placed"))
        plan["assigns"].RelatedObjects = list(plan["assigns"].RelatedObjects) + [alone, shared, placed]
        section["assigns"].RelatedObjects = list(section["assigns"].RelatedObjects) + [shared]
        model.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, [placed], model.by_type("IfcBuildingStorey")[0])
        cs.apply([{"tool": "remove_drawing", "id": plan["group"].GlobalId, "confirm": True}])
        self.assertEqual(sorted(a.Name for a in model.by_type("IfcAnnotation") if a.ObjectType == "DIMENSION"), ["Placed", "Shared"])

    def foreign(self, scale="1/50", view="PLAN_VIEW", perspective=False):
        """A drawing as Bonsai stores one, made here by hand: contained in nothing, its view volume a CSG block, its view and scale in
        EPset_Drawing, its texts (one through its type's shape) and a dimension in Model/Annotation/MODEL_VIEW and in no spatial
        structure, and its sheet known by a reference to the drawing's file. Returns (model, change set, drawing, sheet)."""
        import ifcopenshell.api.pset
        import ifcopenshell.guid
        model, cs = self.model(drawings=False)
        w1 = cs.refs["new-1"]
        body = next(c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
        notes = cs.model_annotation_context()
        at = lambda *p: model.createIfcAxis2Placement3D(cs.point(*p), None, None)  # noqa: E731
        rooted = lambda cls, **a: model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **a)  # noqa: E731
        shape = lambda context, name, kind, items: model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(context, name, kind, items)])  # noqa: E731
        solid = model.createIfcRectangularPyramid(at(0, 0, -8), 10.0, 6.0, 8.0) if perspective else model.createIfcBlock(at(-5, -3, -8), 10.0, 6.0, 8.0)
        drawing = cs.annotation("Ground floor", "DRAWING")
        drawing.ObjectPlacement = model.createIfcLocalPlacement(None, at(3, 2, 1.5))
        drawing.Representation = shape(body, "Body", "CSG", [model.createIfcCsgSolid(solid)])
        pset = ifcopenshell.api.pset.add_pset(model, product=drawing, name="EPset_Drawing")
        ifcopenshell.api.pset.edit_pset(model, pset=pset, properties={"TargetView": view, "Scale": scale, "HumanScale": "1:50", "HasUnderlay": False})
        literal = lambda text: model.createIfcTextLiteralWithExtent(text, at(0, 0, 0), "RIGHT", model.createIfcPlanarExtent(1.0, 0.2), "center")  # noqa: E731
        text, tag, line = cs.annotation("T", "TEXT"), cs.annotation("Tag", "TEXT"), cs.annotation("D", "DIMENSION")
        for i, a in enumerate((text, tag, line)):
            a.ObjectPlacement = model.createIfcLocalPlacement(None, at(1 + i, 4, 0))
        text.Representation = shape(notes, "Annotation", "Annotation3D", [literal("Hall"), literal("12 m2")])
        source = model.createIfcRepresentationMap(at(0, 0, 0), model.createIfcShapeRepresentation(notes, "Annotation", "Annotation3D", [literal("{{Name}}")]))
        rooted("IfcTypeProduct", Name="Wall tag", RepresentationMaps=[source])
        operator = model.createIfcCartesianTransformationOperator3D(None, None, cs.point(0, 0, 0), None, None)
        tag.Representation = shape(notes, "Annotation", "MappedRepresentation", [model.createIfcMappedItem(source, operator)])
        rooted("IfcRelAssignsToProduct", RelatedObjects=[tag], RelatingProduct=w1)
        line.Representation = shape(notes, "Annotation", "GeometricSet", [model.createIfcGeometricCurveSet([cs.annotation_curve([[0, 0, 0], [6, 0, 0]])])])
        group = rooted("IfcGroup", Name="Ground floor", ObjectType="DRAWING")
        rooted("IfcRelAssignsToGroup", RelatedObjects=[drawing, text, tag, line, w1], RelatingGroup=group)
        information = model.create_entity("IfcDocumentInformation", Identification="X", Name="Ground floor", Scope="DRAWING")
        reference = model.create_entity("IfcDocumentReference", Location="drawings/ground.svg", Identification="X", ReferencedDocument=information)
        rooted("IfcRelAssociatesDocument", RelatedObjects=[drawing], RelatingDocument=reference)
        every = model.create_entity("IfcDocumentInformation", Identification="DRAWINGS", Name="DRAWINGS")  # its list of all drawings, no sheet
        rooted("IfcRelAssociatesDocument", RelatedObjects=[model.by_type("IfcProject")[0]], RelatingDocument=every)
        model.create_entity("IfcDocumentInformationRelationship", RelatingDocument=every, RelatedDocuments=[information])
        sheet = model.create_entity("IfcDocumentInformation", Identification="S-9", Name="Plans", Scope="SHEET")
        model.create_entity("IfcDocumentReference", Location="drawings\\ground.svg", Identification="1", Description="DRAWING", ReferencedDocument=sheet)
        model.create_entity("IfcDocumentReference", Location="sheets/S-9.svg", Identification="X", Description="SHEET", ReferencedDocument=sheet)
        return model, cs, drawing, sheet

    def test_a_program_s_own_form_read(self):
        """drawing_facts of a drawing as Bonsai stores it: its volume, view, scale and sheet, and its annotations not its members."""
        model, cs, drawing, _ = self.foreign()
        facts = cs.drawing_facts("Ground floor")
        w1 = cs.refs["new-1"].GlobalId
        self.assertEqual((facts["target_view"], facts["target_scale"], facts["storey"], facts["camera"]["location"], facts["volume"]),
                         ("PLAN_VIEW", 50.0, None, [3.0, 2.0, 1.5], {"width": 10.0, "height": 6.0, "near": 0.0, "far": 8.0}))
        self.assertEqual((facts["sheet"]["identification"], facts["sheet"]["name"], facts["members"]), ("S-9", "Plans", [w1]))
        self.assertEqual([(x["text"], x["element"], x["position"], x["extent"]) for x in facts["labels"]],
                         [("Hall\n12 m2", None, [1.0, 4.0, 0.0], [1.0, 0.2]), ("{{Name}}", w1, [2.0, 4.0, 0.0], [1.0, 0.2])])
        self.assertEqual([(x["object_type"], x["name"]) for x in facts["annotations"]], [("DIMENSION", "D")])
        for scale, told in (("1:20", 20.0), ("1/48", 48.0), ("2/1", 0.5), ("NTS", None), ("1/0", None)):
            with self.subTest(scale):
                _, cs, drawing, _ = self.foreign(scale)
                self.assertEqual(cs.drawing_facts(drawing)["target_scale"], told)
        _, cs, drawing, _ = self.foreign(perspective=True)
        self.assertEqual(cs.drawing_facts(drawing)["volume"], None, "a view in perspective has no such volume")

    def test_a_program_s_own_form_changed(self):
        """update_drawing writes such a drawing IFC's way beside the block and the set Bonsai opens it from, in step, and keeps its
        annotations where they are; what Bonsai changes after that is read; a dimension attached is the drawing's own; removed,
        nothing of it is left."""
        import ifcopenshell.util.element as el
        model, cs, drawing, sheet = self.foreign()
        cs.apply([{"tool": "create_dimension", "container": "Plan 1", "points": [[0, 1, 0], [6, 1, 0]], "name": "Attached", "drawing": "Ground floor"}])
        attached = cs.refs["new-3"]
        self.assertEqual([x["name"] for x in cs.drawing_facts(drawing)["annotations"]], ["D", "Attached"])
        before = cs.drawing_facts(drawing)
        cs.apply([{"tool": "update_drawing", "id": "Ground floor", "target_scale": 100}])
        p = cs.drawing_parts(drawing)
        body, rep = drawing.Representation.Representations
        self.assertEqual((body.RepresentationIdentifier, body.RepresentationType, body.ContextOfItems.TargetView), ("Body", "CSG", "MODEL_VIEW"))
        self.assertEqual((rep.RepresentationIdentifier, rep.Items[0].is_a(), rep.ContextOfItems.TargetView, rep.ContextOfItems.TargetScale),
                         ("Box", "IfcBoundingBox", "PLAN_VIEW", 0.01))
        self.assertEqual((attached.Representation.Representations[0].ContextOfItems, len(model.by_type("IfcCsgSolid")), len(model.by_type("IfcBlock"))), (rep.ContextOfItems, 1, 1))
        self.assertEqual([r.RelatingDocument for r in p["sheets"]], [sheet])
        cs.apply([{"tool": "update_drawing", "id": "Ground floor", "volume": {"width": 9, "height": 5, "near": 1, "far": 4}}])
        [block] = model.by_type("IfcBlock")
        self.assertEqual((block.XLength, block.YLength, block.ZLength, block.Position.Location.Coordinates), (9.0, 5.0, 4.0, (-4.5, -2.5, -4.0)), "from the camera, as Bonsai's")
        self.assertEqual((cs.drawing_facts(drawing)["volume"], len(model.by_type("IfcBoundingBox"))), ({"width": 9.0, "height": 5.0, "near": 1.0, "far": 4.0}, 1))
        # Bonsai changes its own block and set and leaves the Box: they are read, and the next change puts the Box in step.
        block.XLength, block.YLength, block.ZLength = 10.0, 6.0, 8.0
        block.Position.Location.Coordinates = (-5.0, -3.0, -8.0)
        next(x for x in model.by_type("IfcPropertySingleValue") if x.Name == "Scale").NominalValue.wrappedValue = "1/20"
        self.assertEqual([cs.drawing_facts(drawing)[k] for k in ("target_scale", "volume")], [20.0, before["volume"]])
        cs.apply([{"tool": "update_drawing", "id": "Ground floor", "name": "Ground floor plan"}])
        [box], [now] = model.by_type("IfcBoundingBox"), [r for r in drawing.Representation.Representations if r.RepresentationIdentifier == "Box"]
        self.assertEqual((box.XDim, box.YDim, box.ZDim, now.ContextOfItems.TargetScale), (10.0, 6.0, 8.0, 0.05))
        cs.apply([{"tool": "update_drawing", "id": drawing.GlobalId, "name": "Ground floor", "target_scale": 100}])
        self.assertEqual(el.get_container(drawing).is_a(), "IfcSite")
        self.assertEqual({k: v for k, v in el.get_pset(drawing, "EPset_Drawing").items() if k != "id"},
                         {"TargetView": "PLAN_VIEW", "Scale": "1/100", "HumanScale": "1:100", "HasUnderlay": False})
        self.assertEqual({**before, "target_scale": 100.0}, cs.drawing_facts(drawing), "all else is as it was")
        self.assertEqual([c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.TargetScale == 0.02], [], "the 1:50 sub-context goes")
        cs.apply([{"tool": "update_drawing", "id": "Ground floor", "labels": [{"element": "new-1", "text": "W1", "position": [1, 4, 0], "extent": [1, 0.2]}],
                   "sheet": {"identification": "S-1", "name": "New"}}])
        facts = cs.drawing_facts(drawing)
        self.assertEqual(([x["text"] for x in facts["labels"]], len(facts["annotations"]), facts["sheet"]["identification"]), (["W1"], 2, "S-1"))
        self.assertEqual([r.Location for r in model.by_type("IfcDocumentReference")], ["drawings/ground.svg", "sheets/S-9.svg"], "off the sheet it was on")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "remove_drawing", "id": "Ground floor", "confirm": True}])
        self.assertEqual((len(model.by_type("IfcAnnotation")), len(model.by_type("IfcGroup")), len(model.by_type("IfcWall"))), (0, 0, 2))
        self.assertEqual([x.Identification for x in model.by_type("IfcDocumentInformation")], ["DRAWINGS", "S-9"], "the list and the sheet, which others refer to")
        self.assertEqual((rule_errors(model), cs.findings()[1]), ([], 0))

    def test_a_program_s_own_form_refused(self):
        for given, op, words in (({"perspective": True}, {"target_scale": 100}, "in perspective"), ({"view": "MODEL_VIEW"}, {"target_scale": 100}, "give target_view"),
                                 ({"scale": "NTS"}, {"name": "X"}, "give target_scale")):
            with self.subTest(words):
                model, cs, drawing, _ = self.foreign(**given)
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "update_drawing", "id": "Ground floor", **op}])
                self.assertIn(words, str(caught.exception))
                self.assertEqual(drawing.Name, "Ground floor")
        model, cs, drawing, _ = self.foreign(view="MODEL_VIEW")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_dimension", "container": "Plan 1", "points": [[0, 1, 0], [6, 1, 0]], "drawing": "Ground floor"}])
        self.assertIn("states no view and scale", str(caught.exception))
        model, cs, drawing, _ = self.foreign(perspective=True)
        cs.apply([{"tool": "update_drawing", "id": "Ground floor", "volume": {"width": 9, "height": 5, "near": 1, "far": 4}}])
        self.assertEqual(cs.drawing_facts(drawing)["volume"], {"width": 9.0, "height": 5.0, "near": 1.0, "far": 4.0})
        self.assertEqual((len(model.by_type("IfcRectangularPyramid")), len(model.by_type("IfcBlock"))), (0, 1), "a parallel view to Bonsai too")

    def test_dimension_on_a_drawing(self):
        """create_dimension's drawing (catalogue 1.58.0): in the drawing's group and sub-context, moving with its scale, removed with it
        unless another drawing has it too."""
        model, cs = self.model()
        plan, section = cs.refs["new-3"], cs.refs["new-4"]
        step = {"tool": "create_dimension", "container": "Plan 1", "points": [[0, -1, 1.2], [6, -1, 1.2]], "drawing": "new-3"}
        cs.apply([{**step, "name": "One"}, {**step, "name": "Two"}])
        one, two = cs.refs["new-5"], cs.refs["new-6"]
        p = cs.drawing_parts(plan)
        self.assertEqual((p["annotations"], p["members"], len(p["labels"])), ([one, two], [cs.refs["new-1"]], 2))
        [rep] = one.Representation.Representations
        self.assertEqual((rep.ContextOfItems, rep.RepresentationType, cs.container(one).Name), (p["context"], "GeometricSet", "Plan 1"))
        self.assertIn("on the drawing 'Plan 1, 1:100'", cs.notes[-1])
        other = cs.drawing_parts(section)["assigns"]
        other.RelatedObjects = list(other.RelatedObjects) + [two]
        cs.apply([{"tool": "update_drawing", "id": "new-3", "target_scale": 200, "members": []}])
        self.assertEqual((cs.drawing_parts(plan)["annotations"], one.Representation.Representations[0].ContextOfItems.TargetScale), ([one, two], 0.005))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{**step, "drawing": "Plan 9"}])
        self.assertIn("no drawing named", str(caught.exception))
        cs.apply([{"tool": "remove_drawing", "id": "new-3", "confirm": True}])
        self.assertEqual([a.Name for a in model.by_type("IfcAnnotation") if a.ObjectType == "DIMENSION"], ["Two"])

    def test_remove(self):
        """Removing both leaves nothing of them, only the walls, and no sub-context of theirs."""
        model, cs = self.model()
        before = len(model.by_type("IfcWall"))
        cs.apply([{"tool": "remove_drawing", "id": cs.drawing_parts(cs.refs["new-3"])["group"].GlobalId, "confirm": True}])
        self.assertEqual(self.left(model)["IfcDocumentInformation"], 2, "the section and its sheet")
        cs.apply([{"tool": "remove_drawing", "id": "Section A", "confirm": True}])
        self.assertEqual(self.left(model), {})
        self.assertEqual(len(model.by_type("IfcWall")), before)
        self.assertEqual(sorted(c.ContextIdentifier for c in model.by_type("IfcGeometricRepresentationSubContext")), ["Axis", "Body"])  # base_model's own
        self.assertEqual({r["ifc_class"] for r in cs.deleted}, {"IfcAnnotation", "IfcGroup"})
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "remove_drawing", "id": "Section A", "confirm": True}])
        self.assertIn("no drawing named", str(caught.exception))

    def test_other_operations(self):
        """delete_elements refuses a drawing, and a deleted wall takes the label that names it alone along (1.78.0); a copy of an element
        joins none of its drawings, and copy_building copies no drawing (a view of the original) and says so."""
        model, cs = self.model()
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "delete_elements", "ids": ["new-3"], "confirm": True}])
        self.assertIn("remove_drawing", str(caught.exception))
        cs.apply([{"tool": "copy_elements", "ids": ["new-1"], "dx": 0, "dy": 10, "dz": 0}])
        facts = cs.drawing_facts("Plan 1, 1:100")
        w1 = cs.refs["new-1"].GlobalId
        self.assertEqual((facts["members"], [x["element"] for x in facts["labels"]]), ([w1], [w1, None]), "a copy joins no drawing and no label names it")
        cs.apply([{"tool": "copy_building", "id": "Building", "name": "House 2", "at": [20, 0]}])
        self.assertEqual((len(cs.drawings()), len(model.by_type("IfcAnnotation")), len(model.by_type("IfcGroup"))), (2, 4, 2))
        self.assertTrue(any("drawings and their labels" in n for n in cs.notes), cs.notes)
        cs.apply([{"tool": "delete_elements", "ids": ["new-1"], "confirm": True}])
        facts = cs.drawing_facts("Plan 1, 1:100")
        self.assertEqual((facts["members"], [x["element"] for x in facts["labels"]]), (None, [None]))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs = self.model()
        before = self.left(model)
        camera = self.PLAN["camera"]
        for op, words in (({"name": "Section A"}, "has a drawing named"), ({"name": "A/B"}, "slash"), ({"target_view": "MODEL_VIEW"}, "target_view must be"),
                          ({"target_scale": 0}, "greater than zero"), ({"target_scale": 200000}, "at most 100000"),
                          ({"camera": dict(camera, axis=[0, 0, 0])}, "must not be [0, 0, 0]"), ({"camera": dict(camera, ref_direction=[0, 0, 2])}, "along the view direction"),
                          ({"camera": {"location": [0, 0, 0]}}, "camera must be"), ({"volume": {"width": 1, "height": 1, "near": 2, "far": 1}}, "far more than near"),
                          ({"volume": {"width": 20000, "height": 1, "near": 0, "far": 1}}, "at most 10000"),
                          ({"labels": [{"text": " ", "position": [0, 0, 0], "extent": [1, 1]}]}, "text is required"),
                          ({"labels": [{"text": "A", "position": [0, 0], "extent": [1, 1]}]}, "[x, y, z]"),
                          ({"labels": [{"text": "A", "position": [0, 0, 0], "extent": [0, 1]}]}, "more than 0"),
                          ({"labels": [{"element": "new-3", "text": "A", "position": [0, 0, 0], "extent": [1, 1]}]}, "not a product a label can name"),
                          ({"members": ["new-4"]}, "not drawings"), ({"storey": "Plan 9"}, "no storey named"),
                          ({"sheet": {"identification": "S", "name": "S", "status": "SIGNED"}}, "sheet.status must be"),
                          ({"sheet": {"identification": "S"}}, "sheet must be")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{**self.PLAN, "name": "Plan 3", **op}])
                self.assertIn(words, str(caught.exception))
        for op, words in (({"tool": "update_drawing", "id": "Plan 1, 1:100"}, "nothing to change"), ({"tool": "update_drawing", "id": "new-1", "name": "X"}, "is not a drawing"),
                          ({"tool": "remove_drawing", "id": "Section A"}, "confirm must be true"), ({"tool": "update_drawing", "id": "Nothing", "name": "X"}, "no drawing named")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([op])
                self.assertIn(words, str(caught.exception))
        self.assertEqual(self.left(model), before, "a refused step leaves nothing behind")


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class MaterialStyleTest(unittest.TestCase):
    """set_material_style (1.37.0, catalogue 1.33.0): how a material is drawn where it is cut, as an IfcMaterialDefinitionRepresentation
    with an IfcCurveStyle and an IfcFillAreaStyle of hatching, in every view or in one view's and scale's sub-context."""
    CUT = {"tool": "set_material_style", "material": "Concrete", "curve": {"colour": "#000000", "width": 0.5},
           "hatching": [{"angle": 45, "spacing": 2, "colour": "#404040", "width": 0.13}, {"angle": -45, "spacing": 2, "colour": "#404040", "width": 0.13}],
           "fill": "#d0d0d0"}

    def model(self, schema="IFC4X3_ADD2"):
        model = base_model(schema)
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "define_type", "kind": "wall", "name": "W", "predefined_type": None,
                   "layers": [{"material": "Concrete", "thickness": 0.2, "category": "concrete", "role": None}]},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "height": 3, "type": "new-1"}])
        return model, cs

    def test_cut_styles(self):
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                model, cs = self.model(schema)
                cs.apply([self.CUT, {"tool": "set_material_style", "material": "Concrete", "target_view": "SECTION_VIEW", "target_scale": 50,
                                     "curve": {"colour": "#ff0000", "width": 0.7}, "hatching": None, "fill": None}])
                [mdr] = model.by_type("IfcMaterialDefinitionRepresentation")
                self.assertEqual(mdr.RepresentedMaterial.Name, "Concrete")
                every, section = mdr.Representations
                self.assertEqual((every.ContextOfItems.is_a(), every.RepresentationIdentifier, every.RepresentationType), ("IfcGeometricRepresentationContext", "Style", "Material"))
                self.assertEqual((section.ContextOfItems.TargetView, section.ContextOfItems.TargetScale), ("SECTION_VIEW", 0.02))
                [item] = every.Items
                curve, area = item.Styles
                self.assertEqual((curve.is_a(), curve.CurveWidth.wrappedValue, curve.ModelOrDraughting, (curve.CurveColour.Red, curve.CurveColour.Green)),
                                 ("IfcCurveStyle", 0.0005, False, (0.0, 0.0)))
                hatches = [f for f in area.FillStyles if f.is_a("IfcFillAreaStyleHatching")]
                self.assertEqual([(round(math.degrees(h.HatchLineAngle), 9), h.StartOfNextHatchLine.wrappedValue, h.HatchLineAppearance.CurveWidth.wrappedValue) for h in hatches],
                                 [(45.0, 0.002, 0.00013), (-45.0, 0.002, 0.00013)])
                self.assertEqual([round(f.Red, 6) for f in area.FillStyles if f.is_a("IfcColourRgb")], [round(208 / 255, 6)])
                self.assertFalse(area[2], "of draughting (ModelorDraughting in IFC4, ModelOrDraughting in IFC 4.3)")
                self.assertEqual(section.Items[0].Styles[0].CurveColour.Red, 1.0)
                self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
                self.assertEqual(rule_errors(model), [])
                # Again in every view: the earlier one replaced, nothing of it left; then both taken off.
                cs.apply([dict(self.CUT, hatching=[], fill=None)])
                self.assertEqual((len(model.by_type("IfcFillAreaStyle")), len(model.by_type("IfcFillAreaStyleHatching")), len(model.by_type("IfcCurveStyle"))), (0, 0, 2))
                cs.apply([{"tool": "set_material_style", "material": "Concrete", "remove": True},
                          {"tool": "set_material_style", "material": "Concrete", "target_view": "SECTION_VIEW", "target_scale": 50, "remove": True}])
                self.assertEqual([len(model.by_type(k)) for k in ("IfcMaterialDefinitionRepresentation", "IfcStyledItem", "IfcCurveStyle", "IfcColourRgb")], [0, 0, 0, 0])
                self.assertEqual(sorted(c.ContextIdentifier for c in model.by_type("IfcGeometricRepresentationSubContext")), ["Axis", "Body"])  # base_model's own
                self.assertEqual(rule_errors(model), [])

    def test_refused(self):
        model, cs = self.model()
        for op, words in (({"material": "Brick"}, "no material named"), ({"curve": None, "hatching": None, "fill": None}, "give curve, hatching or fill"),
                          ({"remove": True}, "give curve, hatching and fill null"), ({"fill": "grey"}, "#rrggbb"),
                          ({"curve": {"colour": "#000000", "width": 0}}, "millimetres on the sheet"),
                          ({"hatching": [{"angle": 200, "spacing": 2, "colour": "#000000", "width": 0.1}]}, "-180 to 180"),
                          ({"target_scale": 50}, "needs a target_view"), ({"target_view": "PLAN"}, "target_view must be")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict(self.CUT, **op)])
                self.assertIn(words, str(caught.exception))
        self.assertEqual([len(model.by_type(k)) for k in ("IfcMaterialDefinitionRepresentation", "IfcCurveStyle", "IfcColourRgb")], [0, 0, 0])
        model, cs = self.model("IFC2X3")
        with self.assertRaises(core.ModelOpsError):
            cs.apply([self.CUT])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class StatusTest(unittest.TestCase):
    """set_properties writes Pset_*Common.Status as IFC's enumeration (an IfcPropertyEnumeratedValue of PEnum_ElementStatus), and since
    1.37.0 what it writes stays, also on an element whose create step gave another status (write_marked wrote over it before)."""

    def test_status(self):
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                import ifcopenshell.util.element as el
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                          {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3, "status": "EXISTING"},
                          {"tool": "create_wall", "storey": "Plan 1", "start": [0, 2], "end": [4, 2], "thickness": 0.2, "height": 3, "status": "NEW"},
                          {"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_WallCommon", "properties": {"Status": "demolish"}},
                          {"tool": "create_wall", "storey": "Plan 1", "start": [0, 4], "end": [4, 4], "thickness": 0.2, "height": 3}])
                cs.apply([{"tool": "set_properties", "ids": ["new-3"], "pset": "Pset_WallCommon", "properties": {"Status": "TEMPORARY"}}])
                walls = [cs.refs["new-%d" % i] for i in (1, 2, 3)]
                self.assertEqual([el.get_psets(w)["Pset_WallCommon"]["Status"] for w in walls], [["DEMOLISH"], ["NEW"], ["TEMPORARY"]])
                for w in walls:
                    [prop] = [p for r in w.IsDefinedBy if r.is_a("IfcRelDefinesByProperties") for p in getattr(r.RelatingPropertyDefinition, "HasProperties", ()) if p.Name == "Status"]
                    self.assertEqual((prop.is_a(), prop.EnumerationReference.Name), ("IfcPropertyEnumeratedValue", "PEnum_ElementStatus"))
                    self.assertTrue({"NEW", "EXISTING", "DEMOLISH", "TEMPORARY"} <= {v.wrappedValue for v in prop.EnumerationReference.EnumerationValues})
                self.assertEqual(len(model.by_type("IfcPropertyEnumeration")), 1, "one enumeration, shared")
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "set_properties", "ids": ["new-1"], "pset": "Pset_WallCommon", "properties": {"Status": "RENOVATED"}}])
                self.assertIn("takes one of", str(caught.exception))
                self.assertEqual(rule_errors(model), [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class ShapesTest(unittest.TestCase):
    """More shapes and building parts (1.38.0, catalogue 1.34.0): a stair found from its rise, a railing along a stair, a slab whose top
    slopes and a roof that follows an outline, in IFC 4.3, IFC4 and IFC2X3, without errors of the schemas' rules."""
    SCHEMAS = ("IFC4X3_ADD2", "IFC4", "IFC2X3")
    STOREYS = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}, {"name": "Plan 2", "elevation": 2.8}], "grid": None}

    @staticmethod
    def stair(name, at, **st):
        stair = {"risers": None, "riser_height": None, "tread_length": None, "width": 1, "thickness": None, "landing": None}
        stair.update(st)
        return {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcStair", "name": name, "at": at, "z": 0, "rotation": None,
                "shape": None, "stair": stair, "part_of": None, "host": None}

    @staticmethod
    def railing(part_of, sides="both", panel=None, **kw):
        rl = {"path": None, "height": 0.9, "rail": 0.04, "spacing": 1.0, "panel": panel, "sides": sides, "inset": None}
        rl.update(kw)
        return {"tool": "create_element", "storey": None, "ifc_class": "IfcRailing", "predefined_type": "HANDRAIL", "name": None, "at": None, "z": None,
                "rotation": None, "shape": None, "railing": rl, "part_of": part_of, "host": None}

    def test_stair_from_its_rise(self):
        """risers from the storey's height and max_riser, treads from end, and Pset_StairCommon, a note and stair_facts with the
        measures; what does not add up is refused."""
        import ifcopenshell.util.element as el
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.STOREYS, self.stair("S1", [1, 1], end=[1, 5]),
                          self.stair("S2", [5, 1], tread_length=0.26, landing=1, turn="left", max_riser=0.17),
                          self.stair("S3", [10, 1], risers=16, riser_height=0.175, tread_length=0.27, rise=2.8)])
                s1, s2, s3 = (cs.refs["new-%d" % i] for i in (1, 2, 3))
                facts = cs.stair_facts(s1)
                self.assertEqual({k: facts[k] for k in ("risers", "treads", "riser_height", "tread_length", "rise", "run", "step", "width")},
                                 {"risers": 16, "treads": 15, "riser_height": 0.175, "tread_length": 0.266667, "rise": 2.8, "run": 4.0, "step": 0.616667, "width": 1.0},
                                 "the fewest risers no higher than 0.18 m up to Plan 2, the treads sharing the run to end")
                placed = core._cs_placement(s1.ObjectPlacement)
                self.assertEqual([round(c, 9) + 0.0 for c in placed[0]], [0.0, 1.0, 0.0], "it rises toward end")
                self.assertEqual((cs.stair_facts(s2)["risers"], [f["risers"] for f in cs.stair_facts(s2)["flights"]]), (17, [8, 9]))
                self.assertEqual(cs.stair_facts(s3)["step"], 0.62)
                common = el.get_pset(s1, "Pset_StairCommon")
                self.assertEqual((round(common["NumberOfRiser"]), round(common["NumberOfTreads"]), round(common["RiserHeight"], 6)), (16, 15, 0.175))
                self.assertEqual("WaistThickness" in common, schema != "IFC2X3", "IFC2X3's Pset_StairCommon has no waist")
                self.assertIn("stair S1: 16 risers of 0.175 m and 15 treads of 0.2667 m rise 2.8 m over a run of 4 m; 2R+G 0.6167 m, pitch 33.3 degrees", cs.notes)
                self.assertEqual(rule_errors(model), [])
        for st, words in ((dict(riser_height=0.175, rise=2.7), "does not divide"), (dict(risers=16, riser_height=0.175, rise=2.7), "is not risers"),
                          (dict(end=[1, 5], turn="left"), "for a straight stair"), (dict(risers=16, max_riser=0.18), "leave it null"),
                          (dict(end=[1, 5], risers=16, tread_length=0.3), "leave tread_length null"), (dict(rise=20.0), "from 2 to 60")):
            with self.subTest(st=st):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(base_model()).apply([self.STOREYS, self.stair("S", [1, 1], **st)])
                self.assertIn(words, str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            op = self.stair("S", [1, 1], end=[1, 5])
            op["rotation"] = 0
            core.ChangeSet(base_model()).apply([self.STOREYS, op])
        self.assertIn("leave rotation null", str(caught.exception))

    def test_railing_along_a_stair(self):
        """A railing part_of a stair with path null follows its flights at its height above the nosings' line, round the landing's
        outer edges of a quarter and a half turn, straight across their inner corners; its length is along the slope."""
        import ifcopenshell.util.element as el
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.STOREYS, self.stair("S1", [1, 1], risers=16, riser_height=0.175, tread_length=0.27),
                          self.stair("S2", [5, 1], risers=16, riser_height=0.175, tread_length=0.27, landing=1, turn="left"),
                          self.stair("S3", [10, 1], risers=16, riser_height=0.175, tread_length=0.27, turn="right", angle=180),
                          self.railing("new-1"), self.railing("new-2", panel=0.01), self.railing("new-3", sides="left")])
                straight, quarter, half = (cs.refs["new-%d" % i] for i in (4, 5, 6))
                run = math.hypot(15 * 0.27, 15 * 0.175)
                self.assertAlmostEqual(el.get_pset(straight, "Qto_RailingBaseQuantities")["Length"], 2 * run, 6, "both sides along the slope")
                self.assertEqual({k: round(v, 6) for k, v in el.get_pset(straight, "Pset_RailingCommon").items() if k != "id"}, {"Height": 0.9, "Diameter": 0.04})
                self.assertEqual(straight.Decomposes[0].RelatingObject, cs.refs["new-1"])
                pts, volume = _shape(straight)
                self.assertAlmostEqual(max(p[2] for p in pts), 16 * 0.175 + 0.9, 2, "the rail's top at the height above the last nosing")
                self.assertAlmostEqual(min(p[2] for p in pts), 0.175, 6, "the first post on the first tread")
                self.assertGreater(volume, 2 * run * math.pi * 0.02 ** 2, "a rail and posts")
                runs = cs.stair_runs(cs.refs["new-2"], {"inset": 0.05, "sides": "both"})
                corner = [tuple(round(c, 6) for c in p) for p, q, f in runs[1] if f is None] + [tuple(round(c, 6) for c in q) for p, q, f in runs[1] if f is None][-1:]
                self.assertEqual(corner, [(1.89, -0.45, 1.4), (2.84, -0.45, 1.4), (2.84, 0.5, 1.575)],
                                 "the outer rail round the landing, its corner 0.05 m in, up to the second flight's first nosing")
                self.assertEqual(sum(1 for _, _, f in runs[0] if f is None), 1, "the inner rail straight across the corner")
                runs = cs.stair_runs(cs.refs["new-3"], {"inset": 0.05, "sides": "left"})
                self.assertEqual([tuple(round(c, 6) for c in p[:2]) for p, q, f in runs[0] if f is None], [(1.89, 0.45), (2.84, 0.45), (2.84, -1.45)],
                                 "a half turn: round the landing's far side to the second flight")
                self.assertGreater(_shape(quarter)[1], _shape(straight)[1], "the panels")
                self.assertGreater(_shape(half)[1], 0.0)
                self.assertEqual(rule_errors(model), [])
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([self.STOREYS, self.stair("S1", [1, 1], risers=16, riser_height=0.175, tread_length=0.27),
                  {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcBeam", "name": "B", "at": [0, 0], "z": 2, "rotation": 0,
                   "shape": {"profile": "rectangle", "x": 0.1, "y": 0.2, "depth": 3, "along": "x"}}])
        for op, words in ((self.railing("new-2"), "only for a railing along a stair"), (self.railing("new-1", inset=0.5), "less than half"),
                          (dict(self.railing("new-1"), z=1), "z must be null or 0")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([op])
                self.assertIn(words, str(caught.exception))

    def test_sloping_slab(self):
        """create_slab's slope: the top in the sloping plane through the storey at `at` (or the lowest corner), the edges plumb, the
        thickness at right angles to the top; a type's layers down from it; mirrored exactly, with an opening; edit_element refuses."""
        import ifcopenshell.util.element as el
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.STOREYS,
                          {"tool": "define_type", "kind": "slab", "name": "Deck", "layers": [{"material": "Concrete", "thickness": 0.2, "category": None, "role": None}], "predefined_type": None},
                          {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 2], [0, 2]], "thickness": 0.2, "name": "Ramp",
                           "slope": {"direction": 0, "angle": None, "rise": 0.5, "at": None}},
                          {"tool": "create_slab", "storey": "Plan 1", "outline": [[10, 0], [14, 0], [14, 4], [10, 4]], "thickness": None, "type": "new-1", "name": "Terrace",
                           "slope": {"direction": 270, "angle": math.degrees(math.atan(0.02)), "rise": None, "at": [12, 4]}},
                          {"tool": "create_slab_opening", "slab_id": "new-2", "outline": None, "at": [2, 0.5], "width": 1, "length": 1, "depth": None, "side": None, "name": "Hole"}])
                ramp, terrace = cs.refs["new-2"], cs.refs["new-3"]
                pts, volume = _shape(ramp)
                drop = 0.2 / math.cos(math.atan2(0.5, 6))
                tops = {c: max(z for x, y, z in pts if (x, y) == c) for c in ((0, 0), (6, 0), (6, 2), (0, 2))}
                self.assertEqual(tops, {(0, 0): 0.0, (6, 0): 0.5, (6, 2): 0.5, (0, 2): 0.0})
                self.assertAlmostEqual(min(p[2] for p in pts), -round(drop, 4), 3, "straight down from the top, the thickness at right angles")
                sloped = math.hypot(6, 0.5) * 2
                self.assertAlmostEqual(volume, (sloped - 1 * math.hypot(1, 0.5 / 6)) * 0.2, 3, "less the hole")
                q = el.get_pset(ramp, "Qto_SlabBaseQuantities")
                self.assertAlmostEqual(q["GrossArea"], sloped, 6)
                self.assertAlmostEqual(q["Width"], 0.2, 9)
                tops = sorted(z for x, y, z in _shape(terrace)[0] if z > -0.01)
                self.assertAlmostEqual(tops[-1], 0.08, 4, "2 % over 4 m, rising away from the drain at y = 4")
                self.assertEqual(tops[0], 0.0)
                usage = [r.RelatingMaterial for r in terrace.HasAssociations if r.is_a("IfcRelAssociatesMaterial")][0]
                self.assertEqual((usage.is_a(), usage.DirectionSense), ("IfcMaterialLayerSetUsage", "NEGATIVE"))
                self.assertTrue(any(n.startswith("slab Ramp rises 4.764 degrees (8.333 %) toward 0 degrees") for n in cs.notes))
                self.assertEqual(cs.parameters(ramp)["slope"]["direction"], 0, "read back since 1.57.0, so that it can be changed")
                self.assertEqual(rule_errors(model), [])
                core.ChangeSet(model).apply([{"tool": "mirror_elements", "ids": [ramp.id()], "start": [0, -1], "end": [6, -1]}])
                pts, after = _shape(ramp)
                self.assertAlmostEqual(after, volume, 6)
                self.assertEqual({c: max(z for x, y, z in pts if (x, y) == c) for c in ((0, -2), (6, -2), (6, -4), (0, -4))},
                                 {(0, -2): 0.0, (6, -2): 0.5, (6, -4): 0.5, (0, -4): 0.0}, "its mirror image, rising the same way")
                self.assertEqual(rule_errors(model), [])
        for slope, words in (({"direction": 0, "angle": 5, "rise": 0.5, "at": None}, "one of the two"), ({"direction": 0, "angle": None, "rise": None, "at": None}, "one of the two"),
                             ({"direction": 0, "angle": 61, "rise": None, "at": None}, "at most 60")):
            with self.subTest(slope=slope):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(base_model()).apply([self.STOREYS, {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 2]], "thickness": 0.2, "name": None, "slope": slope}])
                self.assertIn(words, str(caught.exception))

    def test_roof_over_an_outline(self):
        """create_roof follows an outline that is not a rectangle along x and y: flat and shed over an L, hip over a hexagon and a
        triangle, a gable turned by direction; a hip over an L too (1.82.0). edit_element changes such a roof too, and
        walls reach up under it."""
        import ifcopenshell.util.element as el
        L = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 9], [0, 9]]
        hexagon = [[3 + 3 * math.cos(math.radians(60 * i)), 3 + 3 * math.sin(math.radians(60 * i))] for i in range(6)]
        a = math.radians(30)
        turned = [[30, 0], [30 + 8 * math.cos(a), 8 * math.sin(a)], [30 + 8 * math.cos(a) - 5 * math.sin(a), 8 * math.sin(a) + 5 * math.cos(a)], [30 - 5 * math.sin(a), 5 * math.cos(a)]]

        def roof(shape, outline, name, **kw):
            op = {"tool": "create_roof", "storey": "Plan 1", "shape": shape, "outline": outline, "pitch": 0 if shape == "flat" else 30, "overhang": 0.5,
                  "thickness": 0.25, "ridge": None, "base": 3, "name": name}
            op.update(kw)
            return op
        for schema in self.SCHEMAS:
            with self.subTest(schema):
                model = base_model(schema)
                cs = core.ChangeSet(model)
                cs.apply([self.STOREYS, roof("flat", L, "Flat"), roof("shed", L, "Shed"), roof("hip", hexagon, "Hexagon"),
                          roof("hip", [[20, 0], [26, 0], [23, 5]], "Triangle"), roof("gable", turned, "Turned", direction=30),
                          roof("hip", [[p[0] + 40, p[1]] for p in L], "Box")])
                slabs = {r.Name: [o for rel in r.IsDecomposedBy for o in rel.RelatedObjects] for r in model.by_type("IfcRoof")}
                self.assertEqual({k: len(v) for k, v in slabs.items()}, {"Flat": 1, "Shed": 1, "Hexagon": 6, "Triangle": 3, "Turned": 2, "Box": 6})
                from shapely.geometry import Polygon
                wide = Polygon(L).buffer(0.5, join_style=2)
                self.assertAlmostEqual(_shape(slabs["Flat"][0])[1], wide.area * 0.25, 4, "the L widened by the overhang")
                self.assertAlmostEqual(el.get_pset(cs.refs["new-2"], "Qto_RoofBaseQuantities")["ProjectedArea"], wide.area, 4)
                top = max(p[2] for s in slabs["Hexagon"] for p in _shape(s)[0])
                self.assertAlmostEqual(top, 3 + 3 * math.cos(math.radians(30)) * math.tan(a) + 0.25 / math.cos(a), 3, "a point over the hexagon's middle")
                for s in slabs["Turned"]:
                    falls = core._cs_unit([float(c) for c in s.Representation.Representations[0].Items[0].Position.Axis.DirectionRatios])
                    self.assertAlmostEqual(abs(falls[0] * math.cos(a) + falls[1] * math.sin(a)), 0.0, 9, "the ridge along the given direction")
                self.assertEqual((cs.parameters(cs.refs["new-3"])["shape"], len(cs.parameters(cs.refs["new-3"])["outline"])), ("hip", 6))
                self.assertEqual(rule_errors(model), [])
                hexa = cs.refs["new-3"]
                cs.apply([{"tool": "edit_element", "id": hexa.id(), "base": 3.5},
                          {"tool": "create_wall", "storey": "Plan 1", "start": [1, 3], "end": [5, 3], "thickness": 0.2, "height": 2, "name": "Under"},
                          {"tool": "extend_walls", "ids": ["new-7"], "to": hexa.id()}])
                self.assertAlmostEqual(min(p[2] for s in slabs["Hexagon"] for p in _shape(s)[0]), 3.5 - 0.5 * math.tan(a), 3, "lifted half a metre")
                wall = _shape(cs.refs["new-7"])[0]
                self.assertAlmostEqual(max(p[2] for p in wall), 3.5 + 3 * math.cos(a) * math.tan(a), 3, "the wall up to the underside over the middle")
                self.assertAlmostEqual(max(p[2] for p in wall if p[0] < 1.001), 3.5 + math.sin(math.radians(60)) * math.tan(a), 3, "and clipped by the faces toward its ends")
                cs.apply([{"tool": "edit_element", "id": hexa.id(), "pitch": 40}])  # since 1.57.0
                self.assertEqual((cs.parameters(hexa)["pitch"], cs.parameters(hexa)["base"]), (40.0, 3.5))
        for op, words in ((roof("hip", L, "Roof", direction=0), "leave it null for a hip roof"), (roof("gable", L, "Roof", direction=0, ridge="x"), "not both"),
                          (roof("shed", [[0, 0], [6, 0], [0, 4], [3, -1], [6, 4]], "Roof"), "does not cross itself")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    core.ChangeSet(base_model()).apply([self.STOREYS, op])
                self.assertIn(words, str(caught.exception))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class RenovationTest(unittest.TestCase):
    """set_status, create_phase, assign_phase, remove_phase and phase_facts (1.39.0, catalogue 1.35.0): what stands, what is built
    and what is taken down, and when, as IFC4 and later hold it: Status in each element's common set, the phases as IfcTask in an
    IfcWorkSchedule, the elements they operate on by an IfcRelAssignsToProcess."""
    BOX = [[0, 0], [8, 0], [8, 6], [0, 6], [0, 0]]

    def model(self, schema="IFC4X3_ADD2", changeset_id=None):
        """Four walls round a room (new-1 to new-4, the first EXISTING by its create step), a door in the first (new-5), a slab
        (new-6), a column (new-7), a shed that stands already (new-8, a proxy) and the room (new-9)."""
        model = base_model(schema)
        cs = core.ChangeSet(model, changeset_id=changeset_id)
        ops = [{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}]
        ops += [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 3, "name": "W%d" % (i + 1)}
                for i, (a, b) in enumerate(zip(self.BOX, self.BOX[1:]))]
        ops[1]["status"] = "EXISTING"
        ops += [{"tool": "create_opening", "wall_id": "new-1", "offset": 2, "width": 0.9, "height": 2.1, "sill": 0, "fill": "door", "name": "D1"},
                {"tool": "create_slab", "storey": "Plan 1", "outline": self.BOX[:4], "thickness": 0.25, "name": "Floor"},
                {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcColumn", "predefined_type": "COLUMN", "object_type": None, "name": "C1", "at": [4, 3], "z": 0,
                 "rotation": 0, "shape": {"profile": "rectangle", "x": 0.3, "y": 0.3, "radius": None, "outline": None, "depth": 3, "along": "z"}, "stair": None, "part_of": None, "host": None},
                {"tool": "create_existing_building", "name": "Shed", "outline": [[12, 0], [15, 0], [15, 3], [12, 3]], "base": 0, "height": 2.5, "top": None, "status": None, "building": None},
                {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [2, 2], "name": "Room"}]}]
        cs.apply(ops)
        return model, cs

    PHASES = [{"tool": "create_phase", "name": "Demolition", "identification": "E1", "schedule": "Renovation", "predefined_type": "DEMOLITION",
               "start": "2027-03-01", "finish": "2027-03-31"},
              {"tool": "create_phase", "name": "New build", "identification": "E2", "description": "The extension", "schedule": "Renovation",
               "predefined_type": "CONSTRUCTION", "start": "2027-04-01", "finish": "2027-09-30", "sequence_after": "new-10"}]

    @staticmethod
    def status(e):
        import ifcopenshell.util.element as el
        return {k: v["Status"] for k, v in el.get_psets(e, psets_only=True).items() if "Status" in v}

    def test_status(self):
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                model, cs = self.model(schema)
                r = cs.refs
                door = r["new-5"]
                self.assertTrue(door.is_a("IfcDoor") or door.is_a("IfcOpeningElement"), door)
                cs.apply([{"tool": "set_status", "ids": ["new-1", "new-5", "new-6", "new-7", "new-8"], "status": "demolish"},
                          {"tool": "set_status", "ids": ["new-2"], "status": "NEW"}])
                self.assertEqual(self.status(r["new-1"]), {"Pset_WallCommon": ["DEMOLISH"]}, "over the create step's EXISTING")
                self.assertEqual(self.status(r["new-2"]), {"Pset_WallCommon": ["NEW"]})
                self.assertEqual(self.status(r["new-6"]), {"Pset_SlabCommon": ["DEMOLISH"]})
                self.assertEqual(self.status(r["new-7"]), {"Pset_ColumnCommon": ["DEMOLISH"]})
                self.assertEqual(self.status(r["new-8"]), {"Pset_BuildingElementProxyCommon": ["DEMOLISH"]}, "over its EXISTING")
                self.assertEqual(list(self.status(door).values()), [["DEMOLISH"]])
                self.assertEqual(cs.status_of(r["new-3"]), None, "a wall no step gave a status")
                for e in (r["new-1"], r["new-8"]):
                    [prop] = [p for rel in e.IsDefinedBy if rel.is_a("IfcRelDefinesByProperties")
                              for p in getattr(rel.RelatingPropertyDefinition, "HasProperties", ()) if p.Name == "Status"]
                    self.assertEqual((prop.is_a(), prop.EnumerationReference.Name), ("IfcPropertyEnumeratedValue", "PEnum_ElementStatus"))
                self.assertEqual(len(model.by_type("IfcPropertyEnumeration")), 1, "one enumeration, shared")
                self.assertEqual(rule_errors(model), [])
                for op, words in (({"ids": ["new-9"], "status": "NEW"}, "#%d IfcSpace has no property set with Status" % r["new-9"].id()),
                                  ({"ids": ["new-1"], "status": "RENOVATED"}, "status must be one of NEW, EXISTING")):
                    with self.assertRaises(core.ModelOpsError) as caught:
                        cs.apply([dict(op, tool="set_status")])
                    self.assertIn(words, str(caught.exception))
        model, _ = self.model()
        t = core.ChangeSet(model)
        t.apply([{"tool": "define_type", "kind": "wall", "name": "T", "predefined_type": None, "layers": [{"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]}])
        with self.assertRaises(core.ModelOpsError) as caught:
            t.apply([{"tool": "set_status", "ids": ["new-1"], "status": "NEW"}])
        self.assertIn("is a type", str(caught.exception))

    def test_status_sets(self):
        """status_set walks up the class hierarchy and takes a TypeCommon set where IFC keeps Status there (furniture, terminals)."""
        import ifcopenshell.api.root
        for schema, cases in (("IFC4X3_ADD2", {"IfcWall": "Pset_WallCommon", "IfcFurniture": "Pset_FurnitureTypeCommon", "IfcSanitaryTerminal": "Pset_SanitaryTerminalTypeCommon",
                                                "IfcFooting": "Pset_FootingCommon", "IfcCovering": "Pset_CoveringCommon", "IfcSpace": None, "IfcAnnotation": None}),
                              ("IFC4", {"IfcWallStandardCase": "Pset_WallCommon", "IfcDoorStandardCase": "Pset_DoorCommon", "IfcFurniture": "Pset_FurnitureTypeCommon",
                                        "IfcBuildingStorey": None}),
                              ("IFC2X3", {"IfcWall": None, "IfcBuildingElementProxy": None})):
            model = base_model(schema)
            cs = core.ChangeSet(model)
            for cls, name in cases.items():
                e = ifcopenshell.api.root.create_entity(model, ifc_class=cls)
                self.assertEqual(cs.status_set(e), name, (schema, cls))
        two = base_model("IFC2X3")
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(two).apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                                       {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [4, 0], "thickness": 0.2, "height": 3},
                                       {"tool": "set_status", "ids": ["new-1"], "status": "NEW"}])
        self.assertIn("IFC2X3's common property sets have no Status", str(caught.exception))

    def test_phases(self):
        for schema in ("IFC4X3_ADD2", "IFC4"):
            with self.subTest(schema):
                model, cs = self.model(schema)
                cs.apply(self.PHASES + [{"tool": "assign_phase", "ids": ["new-1", "new-5", "new-8"], "phase": "new-10"},
                                        {"tool": "assign_phase", "ids": ["new-2", "new-9"], "phase": "New build"},
                                        {"tool": "assign_phase", "ids": ["new-2", "new-3"], "phase": "new-11"},
                                        {"tool": "set_status", "ids": ["new-1", "new-5", "new-8"], "status": "DEMOLISH"},
                                        {"tool": "set_status", "ids": ["new-2", "new-3"], "status": "NEW"}])
                demolition, build = cs.refs["new-10"], cs.refs["new-11"]
                [schedule] = model.by_type("IfcWorkSchedule")
                self.assertEqual((schedule.Name, schedule.PredefinedType, schedule.StartTime, schedule.FinishTime),
                                 ("Renovation", "PLANNED", "2027-03-01T00:00:00", "2027-09-30T23:59:59"))
                [declares] = [r for r in schedule.HasContext]
                self.assertEqual((declares.is_a(), declares.RelatingContext.is_a()), ("IfcRelDeclares", "IfcProject"))
                [control] = schedule.Controls
                self.assertEqual((control.is_a(), list(control.RelatedObjects)), ("IfcRelAssignsToControl", [demolition, build]))
                self.assertEqual((demolition.Name, demolition.Identification, demolition.PredefinedType, demolition.IsMilestone), ("Demolition", "E1", "DEMOLITION", False))
                tt = demolition.TaskTime
                self.assertEqual((tt.ScheduleStart, tt.ScheduleFinish, tt.ScheduleDuration, tt.DurationType), ("2027-03-01T00:00:00", "2027-03-31T23:59:59", "P31D", "ELAPSEDTIME"))
                [seq] = build.IsSuccessorFrom
                self.assertEqual((seq.RelatingProcess, seq.SequenceType), (demolition, "FINISH_START"))
                [on] = build.OperatesOn
                self.assertEqual((on.is_a(), [e.Name for e in on.RelatedObjects]), ("IfcRelAssignsToProcess", ["W2", "Room", "W3"]), "one assignment, W2 once")
                facts = cs.phase_facts()
                g = lambda ref: cs.refs[ref].GlobalId  # noqa: E731
                self.assertEqual(facts["schedules"], [{"id": schedule.GlobalId, "name": "Renovation", "identification": None, "predefined_type": "PLANNED",
                                                       "start": "2027-03-01", "finish": "2027-09-30", "phases": [demolition.GlobalId, build.GlobalId]}])
                self.assertEqual(facts["phases"][1], {"id": build.GlobalId, "name": "New build", "identification": "E2", "predefined_type": "CONSTRUCTION",
                                                      "schedule": schedule.GlobalId, "parent": None, "start": "2027-04-01", "finish": "2027-09-30",
                                                      "after": [demolition.GlobalId], "elements": [g("new-2"), g("new-9"), g("new-3")]})
                self.assertEqual(facts["elements"][g("new-1")], {"status": "DEMOLISH", "phases": [demolition.GlobalId]})
                self.assertEqual(facts["elements"][g("new-2")], {"status": "NEW", "phases": [build.GlobalId]})
                self.assertEqual(facts["elements"][g("new-9")], {"status": None, "phases": [build.GlobalId]}, "a space has no status")
                self.assertNotIn(g("new-4"), facts["elements"], "neither a status nor a phase")
                self.assertEqual(rule_errors(model), [])
                # A step taken out again, and a refusal for what a phase cannot take.
                cs.apply([{"tool": "assign_phase", "ids": ["new-9"], "phase": "New build", "remove": True}])
                self.assertEqual([e.Name for e in build.OperatesOn[0].RelatedObjects], ["W2", "W3"])
                for op, words in (({"tool": "create_phase", "name": "New build", "schedule": "Renovation", "predefined_type": "CONSTRUCTION"}, "has a phase named 'New build' already"),
                                  ({"tool": "create_phase", "name": "X", "predefined_type": "PAINTING"}, "predefined_type must be one of"),
                                  ({"tool": "create_phase", "name": "X", "predefined_type": "MOVE", "start": "2027-05-01", "finish": "2027-04-01"}, "is before start"),
                                  ({"tool": "create_phase", "name": "X", "predefined_type": "MOVE", "start": "1 May"}, "must be a date YYYY-MM-DD"),
                                  ({"tool": "create_phase", "name": "X", "predefined_type": "MOVE", "sequence_after": "Nothing"}, "no phase named 'Nothing'"),
                                  ({"tool": "assign_phase", "ids": [schedule.id()], "phase": "Demolition"}, "not a product a phase can build"),
                                  ({"tool": "assign_phase", "ids": ["new-1"], "phase": cs.refs["new-1"].GlobalId}, "not a phase (an IfcTask)"),
                                  ({"tool": "delete_elements", "ids": [demolition.GlobalId], "confirm": True}, "remove a phase with remove_phase"),
                                  ({"tool": "remove_phase", "id": "Demolition"}, "confirm must be true")):
                    with self.assertRaises(core.ModelOpsError, msg=op) as caught:
                        cs.apply([op])
                    self.assertIn(words, str(caught.exception))
        model, cs = self.model("IFC4")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "create_phase", "name": "Check", "predefined_type": "INSPECTION"}])
        self.assertIn("INSPECTION is not a PredefinedType of IfcTask in IFC4", str(caught.exception))
        with self.assertRaises(core.ModelOpsError) as caught:
            core.ChangeSet(base_model("IFC2X3")).apply([{"tool": "create_phase", "name": "Demolition", "predefined_type": "DEMOLITION"}])
        self.assertIn("IFC2X3 has none of them", str(caught.exception))
        self.assertEqual(core.ChangeSet(base_model("IFC2X3")).phase_facts(), {"schedules": [], "phases": [], "elements": {}}, "read in IFC2X3 too")

    def test_default_schedule_and_names(self):
        """Without a schedule the model's one schedule, or a new one named Phases; a name two phases share is refused."""
        model, cs = self.model()
        cs.apply([{"tool": "create_phase", "name": "Stage 1", "predefined_type": "CONSTRUCTION"},
                  {"tool": "create_phase", "name": "Stage 2", "predefined_type": "CONSTRUCTION"},
                  {"tool": "create_phase", "name": "Stage 1", "schedule": "Other", "predefined_type": "CONSTRUCTION"}])
        self.assertEqual(sorted(s.Name for s in model.by_type("IfcWorkSchedule")), ["Other", "Phases"])
        self.assertEqual(cs.refs["new-11"].TaskTime, None, "no dates, no task time")
        self.assertEqual(len(cs.phase_tasks(cs.schedule_named("Phases", False))), 2)
        for op, words in (({"tool": "assign_phase", "ids": ["new-1"], "phase": "Stage 1"}, "2 phases are named 'Stage 1'"),
                          ({"tool": "create_phase", "name": "Stage 3", "predefined_type": "CONSTRUCTION"}, "the model has 2 work schedules")):
            with self.assertRaises(core.ModelOpsError) as caught:
                cs.apply([op])
            self.assertIn(words, str(caught.exception))
        self.assertEqual(rule_errors(model), [])

    def test_remove_phase(self):
        """remove_phase takes the task with its time, sequences, assignments and the tasks another program nested in it; a schedule
        left without tasks goes with its declaration; the elements stay."""
        import ifcopenshell.api.sequence
        model, cs = self.model()
        cs.apply(self.PHASES + [{"tool": "assign_phase", "ids": ["new-1", "new-8"], "phase": "new-10"}, {"tool": "assign_phase", "ids": ["new-2"], "phase": "new-11"}])
        demolition, build = cs.refs["new-10"], cs.refs["new-11"]
        ifcopenshell.api.sequence.add_task(model, parent_task=demolition, name="Strip-out")  # as another program nests one
        ifcopenshell.api.sequence.assign_product(model, relating_product=cs.refs["new-3"], related_object=build)  # Bonsai's output
        self.assertEqual(cs.phase_facts()["phases"][2]["parent"], demolition.GlobalId)
        self.assertEqual(cs.phase_facts()["phases"][1]["elements"], [cs.refs["new-2"].GlobalId, cs.refs["new-3"].GlobalId], "outputs too")
        top = len(model.by_type("IfcRelAssignsToProcess"))
        cs.apply([{"tool": "remove_phase", "id": "Demolition", "confirm": True}])
        self.assertEqual([t.Name for t in model.by_type("IfcTask")], ["New build"])
        self.assertEqual((len(model.by_type("IfcTaskTime")), len(model.by_type("IfcRelSequence")), len(model.by_type("IfcRelNests")),
                          len(model.by_type("IfcRelAssignsToProcess"))), (1, 0, 0, top - 1))
        self.assertEqual(sorted(d["name"] for d in cs.deleted if d["ifc_class"] == "IfcTask"), ["Demolition", "Strip-out"])
        self.assertIsNotNone(model.by_id(cs.refs["new-1"].id()), "the elements stay")
        self.assertEqual(rule_errors(model), [])
        cs.apply([{"tool": "remove_phase", "id": "new-11", "confirm": True}])
        self.assertEqual([list(model.by_type(k)) for k in ("IfcWorkSchedule", "IfcTask", "IfcRelDeclares", "IfcRelAssignsToControl", "IfcRelAssignsToProcess", "IfcRelAssignsToProduct")],
                         [[], [], [], [], [], []], "the schedule went with its last phase")
        self.assertEqual(rule_errors(model), [])

    def test_delete_copy_and_derived(self):
        """A deleted element leaves its phases (an assignment left empty goes), a copy is in its original's phases, and the GlobalIds
        of the schedule, the phases and their relationships are derived."""
        model, cs = self.model(changeset_id="renovation")
        cs.apply(self.PHASES + [{"tool": "assign_phase", "ids": ["new-8"], "phase": "new-10"}, {"tool": "assign_phase", "ids": ["new-2", "new-3"], "phase": "new-11"},
                                {"tool": "copy_elements", "ids": ["new-2"], "dx": 0, "dy": 1, "dz": 0},
                                {"tool": "delete_elements", "ids": ["new-8"], "confirm": True}])
        copy = cs.refs["new-12"]
        self.assertEqual([e.Name for e in cs.refs["new-11"].OperatesOn[0].RelatedObjects], ["W2", "W3", copy.Name])
        self.assertEqual(cs.refs["new-10"].OperatesOn, (), "the shed's assignment went with it")
        self.assertEqual(rule_errors(model), [])
        guids = lambda m: sorted(x.GlobalId for k in ("IfcWorkSchedule", "IfcTask", "IfcRelAssignsToControl", "IfcRelSequence", "IfcRelDeclares") for x in m.by_type(k))  # noqa: E731
        made = []
        for _ in range(2):
            again, cs2 = self.model(changeset_id="renovation")
            cs2.apply(self.PHASES)
            made.append(guids(again))
        self.assertEqual(made[0], made[1], "the same steps give the same GlobalIds")
        self.assertEqual(len(made[0]), 6, "the schedule, two phases, the control, the sequence and the declaration")


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class BonsaiWallTest(unittest.TestCase):
    """The write tools take a wall as Bonsai draws it (1.41.0), and a mitred end stays mitred where it does not move (1.57.0)."""

    REFUSED = "its body is not one extruded rectangle along its axis"
    MITRED = [(0.0, 0.0), (0.2, 0.2), (4.8, 0.2), (5.0, 0.0)]  # Bonsai's order, its layers on the axis's left

    @staticmethod
    def model(corners=MITRED, length=5.0, closing=False, tilt=0.0):
        """A storey Plan 1 and a wall W1 drawn as Bonsai draws it: its Axis an IfcIndexedPolyCurve from (0, 0) to (length, 0), its body
        an IfcExtrudedAreaSolid 3 m high of an IfcArbitraryClosedProfileDef of the corners, its outline an IfcIndexedPolyCurve; tilt
        puts the Axis's end that far off its x, as Bonsai leaves a few micrometres."""
        import ifcopenshell.api.root
        import ifcopenshell.api.spatial
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}])
        storey = model.by_type("IfcBuildingStorey")[0]
        body = next(c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
        axis = next(c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Axis")
        wall = ifcopenshell.api.root.create_entity(model, ifc_class="IfcWall", name="W1")
        ifcopenshell.api.spatial.assign_container(model, products=[wall], relating_structure=storey)
        origin = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)
        wall.ObjectPlacement = model.createIfcLocalPlacement(storey.ObjectPlacement, origin)
        line = model.createIfcIndexedPolyCurve(model.createIfcCartesianPointList2D([(0.0, 0.0), (length, tilt)]), None, None)
        points = list(corners)
        outline = model.createIfcIndexedPolyCurve(model.createIfcCartesianPointList2D(points),
                                                  [model.create_entity("IfcLineIndex", list(range(1, len(points) + 1)) + [1])] if closing else None, None)
        solid = model.createIfcExtrudedAreaSolid(model.createIfcArbitraryClosedProfileDef("AREA", None, outline),
                                                 model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None),
                                                 model.createIfcDirection((0.0, 0.0, 1.0)), 3.0)
        wall.Representation = model.createIfcProductDefinitionShape(None, None, [
            model.createIfcShapeRepresentation(axis, "Axis", "Curve2D", [line]), model.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])])
        return model, cs, wall

    @staticmethod
    def profile(wall):
        item = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Body").Items[0]
        return item.SweptArea

    def corners(self, wall):
        """The corners of a body with mitred ends, rounded: (x, y) from the start's right face round."""
        p = self.profile(wall)
        self.assertEqual(p.is_a(), "IfcArbitraryClosedProfileDef")
        return [tuple(round(float(v), 6) for v in q) for q in core._cs_profile_points(p)[:4]]

    def rectangle(self, wall):
        """The squared body's profile as (centre x, centre y, XDim, YDim), rounded."""
        p = self.profile(wall)
        self.assertEqual(p.is_a(), "IfcRectangleProfileDef")
        return tuple(round(float(v), 6) for v in list(p.Position.Location.Coordinates) + [p.XDim, p.YDim])

    def test_read_only(self):
        """get_parameters reads Bonsai's wall without changing it."""
        model, cs, wall = self.model(closing=True)
        top, profile = model.get_max_id(), self.profile(wall)
        out = cs.parameters(wall)
        self.assertEqual((out["kind"], out["start"], out["end"], out["thickness"], out["height"]), ("wall", [0.0, 0.0], [5.0, 0.0], 0.2, 3.0))
        self.assertEqual((model.get_max_id(), self.profile(wall)), (top, profile), "nothing made, the profile as it was")
        self.assertEqual(cs.notes, [])

    def test_edit_end_and_thickness(self):
        model, cs, wall = self.model(closing=True)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
        self.assertEqual(self.corners(wall), [(0.0, 0.0), (4.5, 0.0), (4.5, 0.2), (0.2, 0.2)], "the end that moved is square, the start still mitred")
        self.assertEqual(CopyTurnMirrorTest.axis(cs, wall), [(0.0, 0.0), (4.5, 0.0)])
        self.assertEqual(len(model.by_type("IfcArbitraryClosedProfileDef")), 1, "the old profile is dropped")
        self.assertEqual(len(model.by_type("IfcCartesianPointList2D")), 0, "with its points (the Axis is drawn anew too)")
        self.assertEqual(sum("square now" in n for n in cs.notes), 1, cs.notes)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "thickness": 0.3}])
        self.assertEqual(self.corners(wall), [(-0.05, -0.05), (4.5, -0.05), (4.5, 0.25), (0.25, 0.25)], "the mitre runs on along the new faces")
        self.assertEqual(sum("square now" in n for n in cs.notes), 1, "noted once")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_height_keeps_the_footprint(self):
        """A height alone keeps its corners."""
        model, cs, wall = self.model(corners=[(-0.2, 0.0), (5.2, 0.0), (5.0, 0.2), (0.0, 0.2)])
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "height": 2.5}])
        self.assertEqual(self.corners(wall), [(-0.2, 0.0), (5.2, 0.0), (5.0, 0.2), (0.0, 0.2)])

    def test_split_and_mirror(self):
        model, cs, wall = self.model()
        cs.apply([{"tool": "split_wall", "id": wall.GlobalId, "at": 2}])
        new = next(w for w in model.by_type("IfcWall") if w.id() != wall.id())
        self.assertEqual(self.corners(wall), [(0.0, 0.0), (2.0, 0.0), (2.0, 0.2), (0.2, 0.2)], "square where it is split")
        self.assertEqual(self.corners(new), [(0.0, 0.0), (3.0, 0.0), (2.8, 0.2), (0.0, 0.2)])
        self.assertEqual(CopyTurnMirrorTest.axis(cs, new), [(2.0, 0.0), (5.0, 0.0)])
        self.assertFalse([n for n in cs.notes if "square now" in n], "no end of the wall moved")
        cs.apply([{"tool": "merge_walls", "ids": [wall.GlobalId, new.GlobalId]}])
        self.assertEqual(self.corners(wall), [(0.0, 0.0), (5.0, 0.0), (4.8, 0.2), (0.2, 0.2)], "both mitres kept")
        model, cs, wall = self.model()
        cs.apply([{"tool": "mirror_elements", "ids": [wall.GlobalId], "start": [0, 1], "end": [1, 1]}])
        self.assertEqual(CopyTurnMirrorTest.axis(cs, wall), [(5.0, 2.0), (0.0, 2.0)])
        self.assertEqual(self.corners(wall), [(0.0, 0.0), (5.0, 0.0), (4.8, 0.2), (0.2, 0.2)])

    def test_align_and_extend(self):
        """Bonsai's wall as the wall to align with is read and stays as drawn, also extended to a slab."""
        model, cs, wall = self.model()
        profile = self.profile(wall)
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 2], "end": [5, 2], "thickness": 0.1, "height": 3},
                  {"tool": "align_walls", "ids": ["new-1"], "to": wall.GlobalId, "side": "left"}])
        self.assertEqual(CopyTurnMirrorTest.axis(cs, cs.refs["new-1"]), [(0.0, 0.15), (5.0, 0.15)], "its centre 0.05 m inside the face at 0.2 m")
        self.assertEqual(self.profile(wall), profile)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 2", "elevation": 3.5}], "grid": None},
                  {"tool": "create_slab", "storey": "Plan 2", "outline": [[0, 0], [5, 0], [5, 3], [0, 3]], "thickness": 0.2}])
        slab = cs.refs["new-2"]
        cs.apply([{"tool": "extend_walls", "ids": [wall.GlobalId], "to": slab.GlobalId}])
        self.assertEqual(self.corners(wall), self.MITRED)
        self.assertEqual(cs.parameters(wall)["height"], 3.3, "up to the underside of the slab")

    def test_other_bodies_refused(self):
        """A profile of five corners, or one without two faces along its axis, is refused as before, and the model stays."""
        for corners in ([(0.0, 0.0), (0.2, 0.2), (2.0, 0.3), (4.8, 0.2), (5.0, 0.0)], [(0.0, 0.0), (0.2, 0.2), (5.2, 0.3), (5.0, 0.1)],
                        [(0.0, 0.0), (4.8, 0.2), (0.2, 0.2), (5.0, 0.0)]):
            with self.subTest(corners=corners):
                model, cs, wall = self.model(corners=corners)
                top, profile = model.get_max_id(), self.profile(wall)
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
                self.assertIn(self.REFUSED, str(caught.exception))
                self.assertEqual((model.get_max_id(), self.profile(wall)), (top, profile))
                self.assertIn(self.REFUSED, cs.parameters(wall)["note"])

    def test_axis_off_by_micrometres(self):
        """An Axis whose end lies 3 micrometres off its x, as on Bonsai's walls in the course house, is straight; 0.1 mm is not."""
        model, cs, wall = self.model(tilt=3e-6)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
        self.assertEqual(self.corners(wall)[1:3], [(4.5, 0.0), (4.5, 0.2)])
        model, cs, wall = self.model(tilt=1e-4)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
        self.assertIn("no straight Axis", str(caught.exception))

    def test_failed_step_puts_it_back(self):
        """A step refused leaves its profile, and no note."""
        model, cs, wall = self.model()
        profile = self.profile(wall)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "start": [5, 0]}])
        self.assertIn("the same point", str(caught.exception))
        self.assertEqual(self.profile(wall), profile)
        self.assertEqual(len(model.by_type("IfcRectangleProfileDef")), 0)
        self.assertEqual(cs.notes, [])


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class BonsaiOpeningTest(unittest.TestCase):
    """A wall drawn by Bonsai keeps its openings of Bonsai's form, and their windows, where they lie on it (opening_extent, 1.42.0)."""

    @staticmethod
    def opening(model, wall, x=1.0, width=1.0, through=0.3, faces=False):
        """An opening as Bonsai draws one for a window, placed in the wall at x along it: its body an IfcMappedItem of a map of its own
        holding an IfcExtrudedAreaSolid of an outline width wide and 2.1 m high in the wall's xz plane, extruded across the wall from
        `through` m behind its axis to as far before it (or with faces an IfcPolygonalFaceSet of a shape that is not its own mirror
        image), and an IfcWindow placed in the opening that fills it."""
        import ifcopenshell.api.root
        import ifcopenshell.guid
        body = next(c for c in model.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")

        def placed(rel, at):
            return model.createIfcLocalPlacement(rel, model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(at), None, None))
        o = ifcopenshell.api.root.create_entity(model, ifc_class="IfcOpeningElement", name="Opening")
        o.ObjectPlacement = placed(wall.ObjectPlacement, (x, 0.0, 0.0))
        if faces:  # a step: 2.1 m high over its first half, 1 m over the rest
            pts = [(0.0, -through, 0.0), (width, -through, 0.0), (width, -through, 1.0), (width / 2, -through, 1.0), (width / 2, -through, 2.1), (0.0, -through, 2.1)]
            pts += [(a, through, c) for a, _b, c in pts]
            shape = model.createIfcPolygonalFaceSet(model.createIfcCartesianPointList3D(pts), True,
                                                    [model.createIfcIndexedPolygonalFace(list(range(1, 7))), model.createIfcIndexedPolygonalFace(list(range(7, 13)))], None)
        else:
            outline = model.createIfcIndexedPolyCurve(model.createIfcCartesianPointList2D([(0.0, 0.0), (width, 0.0), (width, 2.1), (0.0, 2.1), (0.0, 0.0)]), None, None)
            shape = model.createIfcExtrudedAreaSolid(model.createIfcArbitraryClosedProfileDef("AREA", None, outline),
                                                     model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, -through, 0.0)), model.createIfcDirection((0.0, -1.0, 0.0)),
                                                                                     model.createIfcDirection((1.0, 0.0, 0.0))),
                                                     model.createIfcDirection((0.0, 0.0, -1.0)), 2 * through)
        source = model.createIfcRepresentationMap(model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None),
                                                  model.createIfcShapeRepresentation(body, "Body", "SweptSolid", [shape]))
        item = model.createIfcMappedItem(source, model.createIfcCartesianTransformationOperator3D(None, None, model.createIfcCartesianPoint((0.0, 0.0, 0.0)), 1.0, None))
        o.Representation = model.createIfcProductDefinitionShape(None, None, [model.createIfcShapeRepresentation(body, "Body", "MappedRepresentation", [item])])
        model.create_entity("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(), RelatingBuildingElement=wall, RelatedOpeningElement=o)
        window = ifcopenshell.api.root.create_entity(model, ifc_class="IfcWindow", name="Window")
        window.ObjectPlacement = placed(o.ObjectPlacement, (0.0, -0.04, 0.0))
        model.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), RelatingOpeningElement=o, RelatedBuildingElement=window)
        return o, window

    @staticmethod
    def at(e):
        """Where e's placement lies in the world, rounded."""
        return tuple(round(v, 6) for v in core._cs_placement(e.ObjectPlacement)[3][:3])

    @staticmethod
    def along(cs, o, wall):
        """The opening's extent along the wall from its start's end of the body, in metres."""
        box = cs.opening_extent(o, wall)
        return round(box[0] * cs.scale, 6), round(box[1] * cs.scale, 6)

    def test_ends_and_move(self):
        """The end moved, the start moved along the line and the whole wall moved across: the opening and its window stay where they
        lie on the wall, with their own bodies."""
        model, cs, wall = BonsaiWallTest.model()
        o, window = self.opening(model, wall)
        shape = o.Representation.Representations[0].Items[0]
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
        self.assertEqual((self.at(o), self.at(window)), ((1.0, 0.0, 0.0), (1.0, -0.04, 0.0)), "the start stayed: so did they")
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "start": [0.5, 0]}])
        self.assertEqual((self.at(o), self.at(window)), ((1.0, 0.0, 0.0), (1.0, -0.04, 0.0)), "their place along the line stays")
        self.assertEqual(self.along(cs, o, wall), (0.5, 1.5), "now from 0.5 m along the wall from its start")
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "start": [0.5, 2], "end": [4.5, 2]}])
        self.assertEqual((self.at(o), self.at(window)), ((1.0, 2.0, 0.0), (1.0, 1.96, 0.0)), "moved across with the wall")
        self.assertEqual(o.Representation.Representations[0].Items[0], shape, "its body as it was")
        self.assertEqual(BonsaiWallTest().rectangle(wall), (2.0, 0.1, 4.0, 0.2))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_beyond_refused(self):
        """An end moved past the opening is refused, and the wall is put back."""
        model, cs, wall = BonsaiWallTest.model()
        o, _window = self.opening(model, wall)
        profile, place = BonsaiWallTest.profile(wall), self.at(o)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [1.5, 0]}])
        self.assertIn("would reach beyond wall", str(caught.exception))
        self.assertEqual((BonsaiWallTest.profile(wall), self.at(o)), (profile, place))

    def test_thickness(self):
        """A new thickness the opening reaches through already is taken, and its body stays; one it does not is refused."""
        model, cs, wall = BonsaiWallTest.model()
        o, _window = self.opening(model, wall)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "thickness": 0.4}])
        self.assertEqual(BonsaiWallTest().corners(wall), [(-0.1, -0.1), (5.1, -0.1), (4.7, 0.3), (0.3, 0.3)])
        self.assertEqual(tuple(round(v, 6) for v in cs.opening_extent(o, wall)[4:]), (-0.3, 0.3), "its body as it was")
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "thickness": 0.6}])
        self.assertIn("does not reach through a wall 0.6 m thick", str(caught.exception))
        self.assertEqual(BonsaiWallTest().corners(wall), [(-0.1, -0.1), (5.1, -0.1), (4.7, 0.3), (0.3, 0.3)])

    def test_split(self):
        """Each opening goes to the part it lies on, its window with it, where they were; one across the split is refused."""
        model, cs, wall = BonsaiWallTest.model()
        first, _w1 = self.opening(model, wall, x=0.5)
        second, w2 = self.opening(model, wall, x=3.0)
        maps = len(model.by_type("IfcRepresentationMap"))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "split_wall", "id": wall.GlobalId, "at": 1}])
        self.assertIn("reaches across", str(caught.exception))
        self.assertEqual(BonsaiWallTest.profile(wall).is_a(), "IfcArbitraryClosedProfileDef", "put back")
        cs.apply([{"tool": "split_wall", "id": wall.GlobalId, "at": 2}])
        new = cs.refs["new-1"]
        self.assertEqual(([r.RelatedOpeningElement for r in wall.HasOpenings], [r.RelatedOpeningElement for r in new.HasOpenings]), ([first], [second]))
        self.assertEqual((self.at(first), self.at(second), self.at(w2)), ((0.5, 0.0, 0.0), (3.0, 0.0, 0.0), (3.0, -0.04, 0.0)))
        self.assertEqual(self.along(cs, second, new), (1.0, 2.0))
        self.assertEqual(len(model.by_type("IfcRepresentationMap")), maps, "the copies' openings went without their maps")
        self.assertEqual(second.Representation.Representations[0].Items[0].MappingSource.MappedRepresentation.Items[0].is_a(), "IfcExtrudedAreaSolid")
        self.assertEqual(len(model.by_type("IfcOpeningElement")), 2)
        self.assertEqual(len(model.by_type("IfcWindow")), 2)

    def test_merge(self):
        """The second wall's opening moves to the first with its window, where it was."""
        model, cs, wall = BonsaiWallTest.model()
        cs.apply([{"tool": "split_wall", "id": wall.GlobalId, "at": 2}])
        other = cs.refs["new-1"]
        o, window = self.opening(model, other, x=1.0)
        cs.apply([{"tool": "merge_walls", "ids": [wall.GlobalId, other.GlobalId]}])
        self.assertEqual([r.RelatedOpeningElement for r in wall.HasOpenings], [o])
        self.assertEqual((self.at(o), self.at(window)), ((3.0, 0.0, 0.0), (3.0, -0.04, 0.0)))

    def test_mirror(self):
        """Mirrored, the opening runs as far from the wall's new start as it ran from its old end; one that is not its own mirror image
        is refused."""
        model, cs, wall = BonsaiWallTest.model()
        o, _window = self.opening(model, wall, x=0.5)
        cs.apply([{"tool": "mirror_elements", "ids": [wall.GlobalId], "start": [0, 1], "end": [1, 1]}])
        self.assertEqual(CopyTurnMirrorTest.axis(cs, wall), [(5.0, 2.0), (0.0, 2.0)])
        self.assertEqual(self.along(cs, o, wall), (3.5, 4.5))
        model, cs, wall = BonsaiWallTest.model()
        o, _window = self.opening(model, wall, x=0.5, faces=True)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4, 0]}])  # moved, as it is
        self.assertEqual(self.along(cs, o, wall), (0.5, 1.5))
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "mirror_elements", "ids": [wall.GlobalId], "start": [0, 1], "end": [1, 1]}])
        self.assertIn("not its own mirror image", str(caught.exception))

    def test_not_placed_in_the_wall(self):
        """An opening the file places in the storey instead of in its wall is placed in the wall where it stands (1.66.0; refused before)."""
        model, cs, wall = BonsaiWallTest.model()
        o, _window = self.opening(model, wall)
        o.ObjectPlacement.PlacementRelTo = wall.ObjectPlacement.PlacementRelTo
        where = core._cs_placement(o.ObjectPlacement)
        cs.apply([{"tool": "edit_element", "id": wall.GlobalId, "end": [4.5, 0]}])
        self.assertEqual(o.ObjectPlacement.PlacementRelTo, wall.ObjectPlacement)
        for a, b in zip(core._cs_placement(o.ObjectPlacement), where):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, 6)


@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class EditTypeTest(unittest.TestCase):
    """edit_type (1.43.0, catalogue 1.36.0): a layered type changed in place, and the elements of its layers fitted to them."""

    @staticmethod
    def layers(*pairs):
        return [{"material": m, "thickness": t, "category": None, "role": None} for m, t in pairs]

    @staticmethod
    def extent(cs, e):
        """The world's bounding box of an element's body, rounded to millimetres."""
        pts = cs.world_points(e)
        return tuple(tuple(round(f(p[i] for p in pts), 3) + 0.0 for i in range(3)) for f in (min, max))

    @staticmethod
    def usage(e):
        import ifcopenshell.util.element as el
        u = el.get_material(e, should_skip_usage=False)
        return u.DirectionSense, round(float(u.OffsetFromReferenceLine), 6)

    def test_walls_with_their_openings(self):
        """Walls of create_wall's form take the new thickness, centred as their layers are; the set and its first layers keep their
        entities, materials are found by name, and create_opening's openings reach through the new thickness."""
        model = base_model()
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "define_type", "kind": "wall", "name": "YV1", "predefined_type": "SOLIDWALL",
                   "layers": [{"material": "Brick", "thickness": 0.12, "category": "brick", "role": "outer_finish"},
                              {"material": "Mineral wool", "thickness": 0.1, "category": None, "role": "insulation"},
                              {"material": "Concrete", "thickness": 0.15, "category": "concrete", "role": "load_bearing"}]},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "height": 3, "type": "new-1", "name": "W1"},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [6, 0], "end": [6, 4], "height": 3, "type": "new-1", "name": "W2"},
                  {"tool": "create_opening", "wall_id": "new-2", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door"}])
        t, w1 = cs.refs["new-1"], cs.refs["new-2"]
        opening = w1.HasOpenings[0].RelatedOpeningElement
        s = cs.type_layers(t)
        guid, first, brick = t.GlobalId, s.MaterialLayers[0], s.MaterialLayers[0].Material
        cs.apply([{"tool": "edit_type", "id": guid, "name": "YV2", "layers": [
            {"material": "Brick", "thickness": 0.12, "category": "brick", "role": "outer_finish"},
            {"material": "Wood fibre", "thickness": 0.2, "category": "wood", "role": "insulation"}]}])
        self.assertEqual((t.GlobalId, t.Name, s.LayerSetName, cs.type_layers(t).id()), (guid, "YV2", "YV2", s.id()), "the same type and set, renamed")
        self.assertEqual([(x.Material.Name, round(x.LayerThickness, 6)) for x in s.MaterialLayers], [("Brick", 0.12), ("Wood fibre", 0.2)])
        self.assertEqual((s.MaterialLayers[0], s.MaterialLayers[0].Material), (first, brick), "the first layer and its material kept")
        self.assertEqual(len(model.by_type("IfcMaterialLayer")), 2, "the layer left over is removed")
        self.assertEqual(cs.parameters(w1)["thickness"], 0.32)
        self.assertEqual(self.extent(cs, w1)[0][1], -0.16, "centred on its axis as before")
        self.assertEqual(self.usage(w1), ("POSITIVE", -0.16))
        self.assertEqual(round(core._ChangeSet.wall_box(opening).SweptArea.YDim, 6), 0.36, "the opening as much narrower, still through it")
        self.assertIsNone(cs.opening_outside(opening, w1))
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])
        cs.apply([{"tool": "edit_type", "id": guid, "predefined_type": "PARTITIONING"}])
        self.assertEqual((t.PredefinedType, cs.parameters(w1)["thickness"]), ("PARTITIONING", 0.32))

    def test_ifc2x3(self):
        """IFC2X3 has neither material categories nor layer roles, which a note says; the walls are fitted as in IFC4."""
        model = base_model("IFC2X3")
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                  {"tool": "define_type", "kind": "wall", "name": "YV1", "layers": self.layers(("Brick", 0.12), ("Concrete", 0.15))},
                  {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "height": 3, "type": "new-1", "name": "W1"}])
        cs.apply([{"tool": "edit_type", "id": "new-1", "layers": [{"material": "Brick", "thickness": 0.12, "category": "brick", "role": "outer_finish"},
                                                                  {"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]}])
        self.assertEqual(cs.parameters(cs.refs["new-2"])["thickness"], 0.32)
        self.assertTrue(any("IFC2X3 has no material categories" in n for n in cs.notes), cs.notes)
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def bonsai(self, sense="POSITIVE"):
        """BonsaiWallTest's wall, 0.2 m thick from its axis to its left (or with NEGATIVE to its right), typed by a wall type of one
        layer with a usage of its own, offset 0, as Bonsai writes it."""
        model, cs, wall = BonsaiWallTest.model(corners=[(0.0, 0.0), (0.2, 0.2), (4.8, 0.2), (5.0, 0.0)] if sense == "POSITIVE"
                                               else [(0.0, 0.0), (0.2, -0.2), (4.8, -0.2), (5.0, 0.0)])
        cs.apply([{"tool": "define_type", "kind": "wall", "name": "B1", "layers": self.layers(("Stud", 0.2))}])
        t = cs.refs["new-1"]
        cs.relate_type(wall, t)
        cs.associate(wall, model.create_entity("IfcMaterialLayerSetUsage", ForLayerSet=cs.type_layers(t), LayerSetDirection="AXIS2",
                                               DirectionSense=sense, OffsetFromReferenceLine=0.0))
        return model, cs, wall, t

    def test_bonsai_wall_from_its_face(self):
        """A wall Bonsai drew from one face keeps that face on its axis, with Bonsai's opening reaching through."""
        for sense, face in (("POSITIVE", (0.0, 0.25)), ("NEGATIVE", (-0.25, 0.0))):
            with self.subTest(sense):
                model, cs, wall, t = self.bonsai(sense)
                o, _window = BonsaiOpeningTest.opening(model, wall)
                cs.apply([{"tool": "edit_type", "id": t.GlobalId, "layers": self.layers(("Stud", 0.25))}])
                self.assertEqual(self.extent(cs, wall)[0][1], face[0])
                self.assertEqual(self.extent(cs, wall)[1][1], face[1])
                self.assertEqual(self.usage(wall), (sense, 0.0), "the reference line stays at the face")
                self.assertEqual(tuple(round(v, 6) for v in cs.opening_extent(o, wall)[4:]), (-0.3, 0.3), "Bonsai's opening as it was")
                self.assertEqual(sum("square now" in n for n in cs.notes), 0)

    def test_refused_leaves_the_model(self):
        """A wall whose opening does not reach through the new thickness refuses the step, naming it, after another wall of the type
        was squared by the check: the model is as it was, to the letter."""
        model, cs, wall, t = self.bonsai()
        cs.apply([{"tool": "copy_elements", "ids": [wall.GlobalId], "dx": 0, "dy": 3, "dz": 0}])
        copy = cs.refs["new-2"]
        o, _window = BonsaiOpeningTest.opening(model, copy, through=0.15)
        self.assertLess(wall.id(), copy.id(), "the wall checked first is squared before the copy refuses")
        text, notes = model.to_string(), list(cs.notes)
        with self.assertRaises(core.ModelOpsError) as caught:
            cs.apply([{"tool": "edit_type", "id": t.GlobalId, "name": "B2", "layers": self.layers(("Stud", 0.25))}])
        message = str(caught.exception)
        self.assertIn("IfcWall %s" % cs.element_label(copy), message)
        self.assertIn("does not reach through a wall 0.25 m thick", message)
        self.assertEqual(model.to_string(), text, "nothing changed")
        self.assertEqual(cs.notes, notes)

    def test_slab_roof_and_coverings(self):
        """A slab keeps its top, a roof's slabs their undersides, a cladding the face on its wall and a flooring its underside on the
        slab, with its width."""
        import ifcopenshell.util.element as el
        house = CoveringTest()
        model, cs = house.house()
        cs.apply([{"tool": "define_type", "kind": "slab", "name": "BJ1", "layers": self.layers(("Concrete", 0.2))},
                  {"tool": "create_slab", "storey": "Plan 1", "outline": [[8, 0], [12, 0], [12, 3], [8, 3]], "type": "new-10", "name": "Deck"},
                  {"tool": "define_type", "kind": "roof", "name": "T1", "layers": self.layers(("Tiles", 0.05), ("Rafters", 0.2))},
                  {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[14, 0], [20, 0], [20, 5], [14, 5]], "pitch": 30,
                   "overhang": 0.3, "type": "new-12", "ridge": "x", "name": "Roof"},
                  {"tool": "define_type", "kind": "covering", "name": "Board", "predefined_type": "CLADDING",
                   "layers": self.layers(("Spruce", 0.022), ("Battens", 0.028))},
                  {"tool": "create_coverings", "ids": ["new-3"], "type": "new-14"},
                  {"tool": "create_coverings", "ids": ["new-8"], "type": "new-9"}])
        deck, roof, cladding, flooring = cs.refs["new-11"], cs.refs["new-13"], cs.refs["new-15"], cs.refs["new-16"]
        slabs = cs.parts_of(roof)
        under = [self.extent(cs, x)[0][2] for x in slabs]
        floor = self.extent(cs, flooring)
        cs.apply([{"tool": "edit_type", "id": "new-10", "layers": self.layers(("Concrete", 0.3))},
                  {"tool": "edit_type", "id": "new-12", "layers": self.layers(("Tiles", 0.05), ("Rafters", 0.25))},
                  {"tool": "edit_type", "id": "new-14", "layers": self.layers(("Spruce", 0.022), ("Battens", 0.058))},
                  {"tool": "edit_type", "id": "new-9", "layers": self.layers(("Oak", 0.014), ("Underlay", 0.016))}])
        self.assertEqual((cs.parameters(deck)["thickness"], self.extent(cs, deck)[1][2]), (0.3, 2.7), "its top at the storey")
        self.assertEqual([self.extent(cs, x)[0][2] for x in slabs], under, "the roof's undersides stay")
        self.assertEqual(round(cs.roof_frame(roof)["thickness"], 6), 0.3)
        self.assertEqual(self.extent(cs, cladding), ((-0.15, 4.1, 0.0), (6.1, 4.18, 2.7)), "on the wall's face, as thick as its layers")
        self.assertEqual(self.usage(cladding), ("POSITIVE", -0.18))
        self.assertEqual(el.get_pset(cladding, "Qto_CoveringBaseQuantities", "Width"), 0.08)
        self.assertEqual(self.extent(cs, flooring), (floor[0], floor[1][:2] + (round(floor[1][2] + 0.008, 3),)), "its underside on the slab")
        self.assertEqual(cs.findings()[1], 0, cs.findings()[0][:5])

    def test_notes_and_refusals(self):
        """An element of the type without a usage of its layers keeps its body, with a note; what edit_type does not take is refused."""
        model, cs, wall, t = self.bonsai()
        cs.apply([{"tool": "create_wall", "storey": "Plan 1", "start": [0, 5], "end": [4, 5], "thickness": 0.2, "height": 3, "name": "Untyped"},
                  {"tool": "define_type", "kind": "door", "name": "D1"},
                  {"tool": "define_type", "kind": "slab", "name": "BJ1", "layers": self.layers(("Concrete", 0.2))},
                  {"tool": "define_type", "kind": "wall", "name": "B9", "layers": self.layers(("Stud", 0.1))}])
        plain = cs.refs["new-2"]
        cs.relate_type(plain, t)  # typed, but without a usage of the type's layers
        cs.apply([{"tool": "edit_type", "id": t.GlobalId, "layers": self.layers(("Stud", 0.22))}])
        self.assertEqual(cs.parameters(plain)["thickness"], 0.2)
        self.assertTrue(any("no layer set usage of its layers" in n and "Untyped" in n for n in cs.notes), cs.notes)
        cs.associate(cs.refs["new-5"], cs.type_layers(t))  # B9 shares B1's layers from here on
        for op, words in (({"id": "new-2", "name": "X"}, "must name a type"),
                          ({"id": "new-3", "name": "X"}, "edit_fill_type"),
                          ({"id": t.GlobalId}, "nothing to change"),
                          ({"id": t.GlobalId, "name": "b9"}, "of the same name already"),
                          ({"id": "new-4", "predefined_type": "ROOF"}, "kind roof"),
                          ({"id": "new-4", "predefined_type": "PARTITIONING"}, "is not a PredefinedType"),
                          ({"id": t.GlobalId, "layers": self.layers(("Stud", 0.3))}, "are also those of IfcWallType"),
                          ({"id": "new-4", "layers": [{"material": "Stud", "thickness": 0, "category": None, "role": None}]}, "layer 1")):
            with self.subTest(words):
                with self.assertRaises(core.ModelOpsError) as caught:
                    cs.apply([dict({"tool": "edit_type"}, **op)])
                self.assertIn(words, str(caught.exception))



@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class OutlineTest(unittest.TestCase):
    """An outline closes without repeated points or spikes (closed, 1.43.1): the course house's walls meet a few micrometres apart,
    and a room's outline found between them repeated a corner and went out to a wall's corner and back (GEM111, SWE001)."""

    def corners(self, outline):
        cs = core.ChangeSet(base_model())
        line = cs.closed(outline)
        pts = [tuple(round(v, 6) for v in p.Coordinates) for p in line.Points]
        self.assertEqual(line.Points[0].id(), line.Points[-1].id())
        return pts[:-1]

    def test_near_corners_are_one(self):
        """Corners 3 micrometres apart are one corner, also the last and the first."""
        self.assertEqual(self.corners([(0, 0), (4, 0), (4, 3e-6), (4, 3), (0, 3), (3e-6, 0)]), [(0, 0), (4, 0), (4, 3), (0, 3)])

    def test_spike_goes(self):
        """A corner the outline goes out to and comes back from goes, with the corner it comes back to."""
        rectangle = [(0.5, -0.5), (4, -0.5), (4, -3), (0.5, -3)]
        self.assertEqual(self.corners([(0, 0)] + rectangle + [(0.5, -0.50003)]), [(4, -0.5), (4, -3), (0.5, -3), (0.5, -0.50003)])

    def test_corners_apart_stay(self):
        """Corners 0.1 mm apart and more stay, and an outline with too few corners left is refused."""
        self.assertEqual(len(self.corners([(0, 0), (1e-4, 0), (1, 1), (0, 1)])), 4)
        with self.assertRaises(core.ModelOpsError):
            self.corners([(0, 0), (1, 0), (1e-6, 0)])



@unittest.skipUnless(HAS_IFCOPENSHELL, "IfcOpenShell is not installed")
class EntityAttributesTest(unittest.TestCase):
    """set_entity_attributes (1.51.0, catalogue 1.44.0): explicit attributes of any instance in place, checked against the schema, and
    entity_attributes, which reads them in the same JSON form; in IFC2X3, IFC4 and IFC 4.3."""

    SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")

    @staticmethod
    def setx(model, ref, attributes):
        cs = core.ChangeSet(model)
        cs.apply([{"tool": "set_entity_attributes", "id": ref, "attributes": attributes}])
        return cs

    def refused(self, model, ref, attributes, *words):
        """The step is refused with every word in its message, and the model is as it was."""
        before = sorted(str(e) for e in model)
        with self.assertRaises(core.ModelOpsError) as caught:
            self.setx(model, ref, attributes)
        for w in words:
            self.assertIn(w, str(caught.exception))
        self.assertEqual(sorted(str(e) for e in model), before, "a refused step changes nothing")
        return str(caught.exception)

    @staticmethod
    def site_parts(model):
        site = model.by_type("IfcSite")[0]
        return site, site.ObjectPlacement, site.ObjectPlacement.RelativePlacement, site.ObjectPlacement.RelativePlacement.Location

    @staticmethod
    def place(model):
        """An IfcLocalPlacement of its own (the base's sites have none)."""
        point = model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
        return model.create_entity("IfcLocalPlacement", RelativePlacement=model.create_entity("IfcAxis2Placement3D", Location=point))

    def model(self, schema):
        model = base_model(schema)
        site = model.by_type("IfcSite")[0]
        site.ObjectPlacement = self.place(model)
        model.by_type("IfcBuilding")[0].ObjectPlacement = model.create_entity("IfcLocalPlacement", PlacementRelTo=site.ObjectPlacement,
                                                                               RelativePlacement=self.place(model).RelativePlacement)
        return model

    def test_each_value_form(self):
        """A number (an integer given for a real), a text, null, an enumeration, a reference, a reference in a select, a list, a
        list of lists, and typed values of a select: a text, an integer, a boolean, a logical UNKNOWN and a list."""
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                site, placement, axis, point = self.site_parts(model)
                self.setx(model, site.GlobalId, {"Name": "Tomt 1", "Description": None, "CompositionType": {"enum": "PARTIAL"}, "RefElevation": 12})
                self.assertEqual((site.Name, site.Description, site.CompositionType, site.RefElevation), ("Tomt 1", None, "PARTIAL", 12.0))
                self.setx(model, point.id(), {"Coordinates": [1, 2.5, -3]})
                self.assertEqual(point.Coordinates, (1.0, 2.5, -3.0))
                building = model.by_type("IfcBuilding")[0]
                other = self.place(model)
                self.setx(model, building.ObjectPlacement.id(), {"PlacementRelTo": {"ref": other.id()}, "RelativePlacement": {"ref": axis.id()}})
                self.assertEqual((building.ObjectPlacement.PlacementRelTo, building.ObjectPlacement.RelativePlacement), (other, axis))
                p1, p2 = (model.create_entity("IfcCartesianPoint", Coordinates=(float(i), 0.0)) for i in (0, 1))
                line = model.create_entity("IfcPolyline", Points=(p1, p1))
                self.setx(model, line.id(), {"Points": [{"ref": p1.id()}, {"ref": p2.id()}]})
                self.assertEqual(line.Points, (p1, p2))
                prop = model.create_entity("IfcPropertySingleValue", Name="P")
                for cls, given, value in (("IfcLabel", "Röd", "Röd"), ("IfcInteger", 7, 7), ("IfcBoolean", True, True), ("IfcLogical", "UNKNOWN", "UNKNOWN"),
                                          ("IfcCompoundPlaneAngleMeasure", [55, 40, 10], (55, 40, 10))):
                    self.setx(model, prop.id(), {"NominalValue": {"type": cls, "value": given}})
                    self.assertEqual((prop.NominalValue.is_a(), prop.NominalValue.wrappedValue), (cls, value))
                self.setx(model, prop.id(), {"NominalValue": None, "Name": "Färg"})
                self.assertEqual((prop.NominalValue, prop.Name), (None, "Färg"))
                if schema != "IFC2X3":
                    points = model.create_entity("IfcCartesianPointList3D", CoordList=((0.0, 0.0, 0.0),))
                    self.setx(model, points.id(), {"CoordList": [[0, 0, 0], [4, 0, 0], [4, 3, 1.5]]})
                    self.assertEqual(points.CoordList, ((0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 3.0, 1.5)))
                self.assertEqual(model.by_type("IfcSite")[0].GlobalId, site.GlobalId)

    def test_refusals(self):
        """Each thing the schema does not allow is refused with what it takes, and the model is left as it was."""
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                site, placement, axis, point = self.site_parts(model)
                g = site.GlobalId
                said = self.refused(model, g, {"Colour": "red"}, "has no attribute Colour", "Name", "RefElevation")
                self.assertNotIn("IsDecomposedBy", said)
                self.refused(model, g, {"IsDecomposedBy": []}, "inverse attribute")
                self.refused(model, g, {"GlobalId": "0" * 22}, "never changes")
                self.refused(model, g, {"ifc_class": "IfcBuilding"}, "keeps its class", "change_class")
                self.refused(model, g, {"ObjectPlacement": {"ref": 99999}}, "no instance #99999")
                self.refused(model, g, {"ObjectPlacement": {"ref": point.id()}}, "is an IfcCartesianPoint", "IfcObjectPlacement")
                self.refused(model, g, {"ObjectPlacement": point.id()}, '{"ref": id}')
                self.refused(model, g, {"RefElevation": "12"}, "a number")
                self.refused(model, g, {"RefElevation": True}, "a number")
                self.refused(model, g, {"Name": 5}, "a text")
                self.refused(model, g, {"Name": "x" * 256}, "at most 255")
                self.refused(model, g, {"CompositionType": "ELEMENT"}, '{"enum": one of', "PARTIAL")
                self.refused(model, g, {"CompositionType": {"enum": "WHOLE"}}, "IfcElementCompositionEnum")
                self.refused(model, point.id(), {"Coordinates": [1, 2, 3, 4]}, "1 to 3 items, not 4")
                self.refused(model, point.id(), {"Coordinates": []}, "not 0")
                self.refused(model, point.id(), {"Coordinates": [1, None]}, "no $")
                self.refused(model, point.id(), {"Coordinates": 1}, "a list")
                self.refused(model, point.id(), {"Coordinates": None}, "not optional")
                self.refused(model, axis.id(), {"Location": None}, "not optional")
                self.refused(model, placement.id(), {"PlacementRelTo": {"ref": placement.id()}}, "cannot refer to itself")
                self.refused(model, placement.id(), {"RelativePlacement": {"ref": point.id()}}, "IfcAxis2Placement2D", "IfcAxis2Placement3D")
                prop = model.create_entity("IfcPropertySingleValue", Name="P")
                self.refused(model, prop.id(), {"NominalValue": "x"}, "select IfcValue", '"type"')
                self.refused(model, prop.id(), {"NominalValue": {"type": "IfcWall", "value": 1}}, "not a type of IfcValue")
                self.refused(model, prop.id(), {"NominalValue": {"type": "IfcInteger", "value": 1.5}}, "a whole number")
                self.refused(model, prop.id(), {"NominalValue": {"type": "IfcLogical", "value": "MAYBE"}}, '"UNKNOWN"')
                unit = next(u for u in model.by_type("IfcSIUnit"))
                self.refused(model, unit.id(), {"Dimensions": {"ref": point.id()}}, "derived")
                self.refused(model, 123456, {"Name": "x"}, "no element with id")
                self.refused(model, g, {}, "1 or more")
                guard = model.create_entity("IfcDocumentReference", None, "500", core.STEP_ID_GUARD)
                self.refused(model, guard.id(), {"Location": "x"}, "STEP id guard")
                doc = model.create_entity("IfcDocumentReference", None, "7", "Plan")
                self.refused(model, doc.id(), {"Name": core.STEP_ID_GUARD}, "STEP id guard")

    def test_new_entities_of_the_change_set(self):
        """id and a reference may name what an earlier step of the change set made, by its ref."""
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                import ifcopenshell.guid
                model = self.model(schema)
                history = (model.by_type("IfcOwnerHistory") or [None])[0]
                storey = model.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, Name="Plan 1")
                rel = model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), OwnerHistory=history,
                                          RelatingObject=model.by_type("IfcBuilding")[0], RelatedObjects=(storey,))
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_building", "name": "Garage", "long_name": None, "description": None, "at": [20, 2], "elevation": None, "rotation": None},
                          {"tool": "set_entity_attributes", "id": "new-1", "attributes": {"LongName": "Garage and store"}},
                          {"tool": "set_entity_attributes", "id": rel.id(), "attributes": {"RelatingObject": {"ref": "new-1"}}}])
                garage = cs.refs["new-1"]
                self.assertEqual((garage.LongName, rel.RelatingObject), ("Garage and store", garage))
                self.assertEqual(next(r for r in cs.created if r["id"] == garage.id())["name"], "Garage")
                self.assertIn(rel.id(), cs.changed)

    def test_geometry_keeps_every_step_id(self):
        """A point, a profile and an extrusion changed in place: no instance is made or removed, and every STEP id stays."""
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None},
                          {"tool": "create_wall", "storey": "Plan 1", "start": [0, 0], "end": [6, 0], "thickness": 0.2, "height": 3}])
                wall = cs.refs["new-1"]
                solid = next(i for r in wall.Representation.Representations for i in r.Items if i.is_a("IfcExtrudedAreaSolid"))
                profile = solid.SweptArea
                before = {e.id(): e.is_a() for e in model}
                top = model.get_max_id()
                cs = core.ChangeSet(model)
                cs.apply([{"tool": "set_entity_attributes", "id": solid.id(), "attributes": {"Depth": 2.7}},
                          {"tool": "set_entity_attributes", "id": profile.id(), "attributes": {"ProfileName": "Wall 200", "YDim": 0.25}},
                          {"tool": "set_entity_attributes", "id": solid.Position.Location.id(), "attributes": {"Coordinates": [0, 0, 0.1]}}])
                self.assertEqual((solid.Depth, profile.ProfileName, profile.YDim, solid.Position.Location.Coordinates), (2.7, "Wall 200", 0.25, (0.0, 0.0, 0.1)))
                after = {e.id(): e.is_a() for e in model}
                self.assertEqual({i: c for i, c in after.items() if i in before}, before, "every instance keeps its id and class")
                self.assertTrue(all(i > top for i in set(after) - set(before)), "what the change set adds (its quantities) lies above the ids there were")
                self.assertTrue({solid.id(), profile.id(), solid.Position.Location.id()} <= set(cs.changed))

    def test_read_and_write_back(self):
        """entity_attributes gives each attribute with its type and value; every value written back as it was read leaves the
        records as they were."""
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                site, placement, axis, point = self.site_parts(model)
                prop = model.create_entity("IfcPropertySingleValue", Name="P", NominalValue=model.create_entity("IfcLengthMeasure", 2.5))
                unit = model.by_type("IfcSIUnit")[0]
                read = core.entity_attributes(model, site.GlobalId)
                by = {a["name"]: a for a in read["attributes"]}
                self.assertEqual((read["id"], read["ifc_class"]), (site.id(), "IfcSite"))
                self.assertTrue(by["GlobalId"]["locked"] and not by["Name"]["locked"])
                self.assertEqual(by["CompositionType"]["type"]["kind"], "enum")
                self.assertIn("PARTIAL", by["CompositionType"]["type"]["items"])
                self.assertEqual(by["ObjectPlacement"]["type"], {"kind": "entity", "name": "IfcObjectPlacement"})
                self.assertEqual(by["ObjectPlacement"]["value"], {"ref": placement.id()})
                self.assertEqual(by["Name"]["type"], {"kind": "simple", "simple": "STRING", "name": "IfcLabel"})
                self.assertEqual(core.entity_attributes(model, point.id())["attributes"][0]["type"]["min"], 1)
                rel = core.entity_attributes(model, placement.id())["attributes"][1]["type"]
                self.assertEqual((rel["kind"], rel["classes"]), ("select", ["IfcAxis2Placement2D", "IfcAxis2Placement3D"]))
                self.assertEqual(core.entity_attributes(model, prop.id())["attributes"][2]["value"], {"type": "IfcLengthMeasure", "value": 2.5})
                dims = next(a for a in core.entity_attributes(model, unit.id())["attributes"] if a["name"] == "Dimensions")
                self.assertTrue(dims["derived"])
                for e in (site, placement, axis, point, prop, unit):
                    text = str(e)
                    attrs = {a["name"]: a["value"] for a in core.entity_attributes(model, e.id())["attributes"] if not a["derived"] and not a["locked"]}
                    self.setx(model, e.id(), attrs)
                    self.assertEqual(str(e), text)
                with self.assertRaises(core.ModelOpsError):
                    core.entity_attributes(model, 987654)

    # ISO 10303-21 as IfcOpenShell writes it: a text's apostrophe doubled and its backslash too, a character outside ASCII as
    # \X2\ (UTF-16) or, in a text with one outside the BMP, \X4\, a REAL always with its point and an exponent of two digits at least.
    TEXTS = (("it's", "'it''s'"), ("back\\slash", "'back\\\\slash'"), ("åäö", "'\\X2\\00E500E400F6\\X0\\'"),
             ("emoji \U0001F600", "'emoji \\X4\\0001F600\\X0\\'"), ("line\nbreak", "'line\\X2\\000A\\X0\\break'"),
             ("å \U0001F600", "'\\X4\\000000E5\\X0\\ \\X4\\0001F600\\X0\\'"), ("\\X2\\00E5\\X0\\", "'\\\\X2\\\\00E5\\\\X0\\\\'"))
    REALS = (([1, 1e-12, -0.0], "(1.,1.E-12,-0.)"), ([0.1, 1e20, 2.5e-5], "(0.1,1.E+20,2.5E-05)"),
             ([100, 10000.0, 100000.0], "(100.,10000.,1.E+05)"), ([0.001, 0.0001, 123456789.125], "(0.001,1.E-04,123456789.125)"))

    @staticmethod
    def lines(model):
        """The model written: its lines, and the model read back."""
        import tempfile
        import ifcopenshell
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.ifc")
            model.write(path)
            with open(path, "r", encoding="ascii") as fh:  # ISO 10303-21 is ASCII: everything else is escaped
                text = fh.read().splitlines()
            return text, ifcopenshell.open(path)

    def test_part21_round_trip(self):
        """A text and a REAL written by set_entity_attributes are the record's ISO 10303-21 text exactly, read back the same by
        IfcOpenShell, and nothing else in the file changes: no other line, not the header."""
        import math
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                prop = model.create_entity("IfcPropertySingleValue", Name="P")
                point = model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
                for text, written in self.TEXTS:
                    before, _ = self.lines(model)
                    self.setx(model, prop.id(), {"Name": text})
                    after, back = self.lines(model)
                    line = "#%d=IFCPROPERTYSINGLEVALUE(%s,$,$,$);" % (prop.id(), written)
                    self.assertIn(line, after)
                    self.assertEqual(back.by_id(prop.id()).Name, text)
                    self.assertEqual([x for x in after if not x.startswith("#%d=" % prop.id())], [x for x in before if not x.startswith("#%d=" % prop.id())],
                                     "only the record's own line changes, and not the header")
                for given, written in self.REALS:
                    self.setx(model, point.id(), {"Coordinates": given})
                    after, back = self.lines(model)
                    self.assertIn("#%d=IFCCARTESIANPOINT(%s);" % (point.id(), written), after)
                    read = back.by_id(point.id()).Coordinates
                    self.assertEqual(list(read), [float(x) for x in given])
                    self.assertEqual([math.copysign(1, x) for x in read], [math.copysign(1, x) for x in given], "-0. stays negative")
                self.refused(model, prop.id(), {"Name": "nul\x00"}, "U+0000")
                self.refused(model, prop.id(), {"Name": "half \ud800"}, "lone surrogate")

    def test_schema_rules(self):
        """Once written, the step breaks none of the schema's rules that held: a WHERE rule of a value's type, of the instance's
        entity and of an entity that refers to it, a global rule, an INVERSE count, a UNIQUE rule and a LIST OF UNIQUE; each
        refusal names the rule. A rule the file broke already does not stop a step."""
        import ifcopenshell.guid
        for schema in self.SCHEMAS:
            with self.subTest(schema=schema):
                model = self.model(schema)
                site, placement, axis, point = self.site_parts(model)
                history = (model.by_type("IfcOwnerHistory") or [None])[0]
                root = lambda cls, **kw: model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), OwnerHistory=history, **kw)
                # a type's WHERE rule: a positive length
                profile = model.create_entity("IfcRectangleProfileDef", ProfileType="AREA", Position=model.create_entity(
                    "IfcAxis2Placement2D", Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0))), XDim=1.0, YDim=1.0)
                self.refused(model, profile.id(), {"XDim": -1}, "IfcPositiveLengthMeasure.WR1")
                self.setx(model, profile.id(), {"XDim": 2})
                # an entity's WHERE rule on the instance that refers to the one changed: a 3D placement's point
                said = self.refused(model, point.id(), {"Coordinates": [1, 2]}, "IfcAxis2Placement3D.", "on IfcAxis2Placement3D #%d" % axis.id())
                self.assertIn(schema, said)
                # the instance's own entity rule: an aggregation of itself
                building = model.by_type("IfcBuilding")[0]
                storey, other = root("IfcBuildingStorey", Name="Plan 1"), root("IfcBuildingStorey", Name="Plan 2")
                rel = root("IfcRelAggregates", RelatingObject=building, RelatedObjects=(storey,))
                self.refused(model, rel.id(), {"RelatingObject": {"ref": storey.id()}}, "IfcRelAggregates.NoSelfReference" if schema != "IFC2X3" else "IfcRelDecomposes.WR31")
                # an INVERSE count: a part in two aggregations
                part, part2 = root("IfcBuildingElementProxy", Name="Part 1"), root("IfcBuildingElementProxy", Name="Part 2")
                root("IfcRelAggregates", RelatingObject=other, RelatedObjects=(part,))
                rel2 = root("IfcRelAggregates", RelatingObject=other, RelatedObjects=(part2,))
                self.refused(model, rel2.id(), {"RelatedObjects": [{"ref": part.id()}]}, "the inverse Decomposes of IfcBuildingElementProxy #%d would hold 2" % part.id())
                # a SET holds each item once, and a LIST OF UNIQUE too; a LIST without UNIQUE may repeat an item
                self.refused(model, rel.id(), {"RelatedObjects": [{"ref": storey.id()}, {"ref": storey.id()}]}, "SET: each item once")
                p1, p2, p3 = (model.create_entity("IfcCartesianPoint", Coordinates=c) for c in ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
                loop = model.create_entity("IfcPolyLoop", Polygon=(p1, p2, p3))
                self.refused(model, loop.id(), {"Polygon": [{"ref": p1.id()}, {"ref": p2.id()}, {"ref": p3.id()}, {"ref": p1.id()}]},
                             "LIST of unique items", "#%d is in it twice" % p1.id())
                line = model.create_entity("IfcPolyline", Points=(p1, p2))
                self.setx(model, line.id(), {"Points": [{"ref": p1.id()}, {"ref": p2.id()}, {"ref": p3.id()}, {"ref": p1.id()}]})
                # a UNIQUE rule: two applications of one identifier
                org = model.create_entity("IfcOrganization", Name="Example")
                first = model.create_entity("IfcApplication", ApplicationDeveloper=org, Version="1", ApplicationFullName="A", ApplicationIdentifier="a")
                second = model.create_entity("IfcApplication", ApplicationDeveloper=org, Version="1", ApplicationFullName="B", ApplicationIdentifier="b")
                self.refused(model, second.id(), {"ApplicationIdentifier": "a"}, "IfcApplication.UR1", "#%d has the same" % first.id())
                # a global rule: the contexts' world coordinate system
                context = next(c for c in model.by_type("IfcGeometricRepresentationContext") if not c.is_a("IfcGeometricRepresentationSubContext"))
                plan = model.create_entity("IfcGeometricRepresentationContext", ContextType="Plan", CoordinateSpaceDimension=2,
                                           Precision=context.Precision, WorldCoordinateSystem=context.WorldCoordinateSystem)
                direction = lambda *xyz: model.create_entity("IfcDirection", DirectionRatios=xyz)
                turned = model.create_entity("IfcAxis2Placement3D", Location=model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
                                             Axis=direction(0.0, 1.0, 0.0), RefDirection=direction(1.0, 0.0, 0.0))
                self.refused(model, plan.id(), {"WorldCoordinateSystem": {"ref": turned.id()}}, "the global rule IfcRepresentationContextSameWCS of %s" % schema)
                # what the file broke before does not stop a step: a 2D point in a 3D placement, changed to another 2D point
                flat = model.create_entity("IfcCartesianPoint", Coordinates=(1.0, 1.0))
                model.create_entity("IfcAxis2Placement3D", Location=flat)
                self.setx(model, flat.id(), {"Coordinates": [2, 2]})
                twin = model.create_entity("IfcApplication", ApplicationDeveloper=org, Version="2", ApplicationFullName="C", ApplicationIdentifier="a")
                self.setx(model, twin.id(), {"ApplicationFullName": "D"})


if __name__ == "__main__":
    unittest.main()
