# SPDX-License-Identifier: AGPL-3.0-or-later
"""The same steps on the same model written in other ways (1.67.0): the file other programs could have written of it, with what is
alike written once, everything placed in the world instead of in its storey or wall, a turned storey, a moved and turned building, bodies
as mapped items, a placement two elements share, or other units. The steps must do the same in each: the same shapes at the same places,
ports, quantities, costs, joints and drawings.

Each case runs in one schema and in a few variants of many kinds at once, to be quick. ``VARIANTS=all`` tries every kind by itself in
every schema of the case, and ``python -I tests/test_variants.py <text>`` the cases whose name has the text.

Skipped without IfcOpenShell:
    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -m pytest tests/test_variants.py
"""
import collections
import importlib.util
import json
import math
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
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.guid  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.placement  # noqa: E402
import ifcopenshell.util.shape  # noqa: E402
import ifcopenshell.util.unit as units  # noqa: E402
import numpy as np  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_grading import SECTION, hills, road  # noqa: E402
from test_merge_georef import put  # noqa: E402
from test_pipes import pipe  # noqa: E402
from test_shapes import house, run  # noqa: E402

X2, X4, X43 = "IFC2X3", "IFC4", "IFC4X3_ADD2"
WORLD = ("IfcGeographicElement", "IfcAlignment", "IfcReferent", "IfcSite")  # given in the project's coordinates


def at(placement):
    return np.array((getattr(ifcopenshell.util.placement, "get_local_placement", None) or ifcopenshell.util.placement.get_placement)(placement))


def unit(v):
    return [float(x) for x in v]


def axes(model, m):
    return model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(unit(m[:3, 3])), model.createIfcDirection(unit(m[:3, 2])), model.createIfcDirection(unit(m[:3, 0])))


# ---- the ways a model may be written: each changes it in place and gives the matrix (metres) its building's things moved by, or None

def absolute(model):
    """Every placement but the spatial structure's in the world."""
    todo = []
    for p in model.by_type("IfcProduct"):
        pl = p.ObjectPlacement
        if pl is None or not pl.is_a("IfcLocalPlacement") or pl.PlacementRelTo is None or p.is_a("IfcSpatialStructureElement") and not p.is_a("IfcSpace") or p.is_a("IfcAlignment"):
            continue
        todo.append((pl, axes(model, at(pl))))
    for pl, own in todo:
        pl.PlacementRelTo, pl.RelativePlacement = None, own


def turned(model, e, angle, x, y, z):
    s, pl = core.ChangeSet(model).scale, e.ObjectPlacement
    was, c, n = at(pl), math.cos(math.radians(angle)), math.sin(math.radians(angle))
    new = np.array([[c, -n, 0, x / s], [n, c, 0, y / s], [0, 0, 1, z / s], [0, 0, 0, 1]])
    pl.RelativePlacement = axes(model, new)
    move = at(pl) @ np.linalg.inv(was)
    move[:3, 3] *= s
    return move


def storey(model):
    return turned(model, model.by_type("IfcBuildingStorey")[0], 40, 30, -12, 1)


def building(model):
    """The building placed, with its storeys in it."""
    b = model.by_type("IfcBuilding")[0]
    if b.ObjectPlacement is None:
        b.ObjectPlacement = model.createIfcLocalPlacement(None, axes(model, np.eye(4)))
        for x in model.by_type("IfcBuildingStorey"):
            x.ObjectPlacement.PlacementRelTo = b.ObjectPlacement
    return turned(model, model.by_type("IfcBuilding")[0], -25, 7, 40, 2)


def mapped(model):
    """The bodies of columns, beams and pipes as mapped items."""
    for e in model.by_type("IfcElement"):
        if not (e.is_a("IfcColumn") or e.is_a("IfcBeam")) or e.Representation is None:
            continue
        for r in e.Representation.Representations:
            if r.RepresentationIdentifier == "Body" and r.RepresentationType != "MappedRepresentation":
                source = model.createIfcRepresentationMap(axes(model, np.eye(4)), model.createIfcShapeRepresentation(r.ContextOfItems, "Body", r.RepresentationType, r.Items))
                r.Items = [model.createIfcMappedItem(source, model.createIfcCartesianTransformationOperator3D(None, None, model.createIfcCartesianPoint((0.0, 0.0, 0.0)), 1.0, None))]
                r.RepresentationType = "MappedRepresentation"


def once(model):
    """What is alike written once, as programs that make files smaller do, also a representation two elements could share."""
    keep = ("IfcRoot", "IfcObjectPlacement", "IfcRepresentationContext", "IfcOwnerHistory", "IfcStyledItem", "IfcAlignmentParameterSegment", "IfcCurveSegment")
    keep += ("IfcProductDefinitionShape", "IfcShapeRepresentation") if model.schema == "IFC2X3" else ()  # each belongs to one there
    for _ in range(12):
        seen, same = {}, []
        for x in list(model):
            if any(x.is_a(k) for k in keep if k in SCHEMA[model.schema_identifier]):
                continue
            key = (x.is_a(),) + tuple(repr(v) for v in x)
            if key in seen:
                same.append((x, seen[key]))
            else:
                seen[key] = x
        if not same:
            return
        for x, y in same:
            for u in list(model.get_inverse(x)):
                for i, v in enumerate(u):
                    if v == x:
                        u[i] = y
                    elif isinstance(v, tuple) and x in v:
                        u[i] = tuple(y if w == x else w for w in v)
        for x, _ in same:
            if not model.get_total_inverses(x):
                model.remove(x)


class _Schemas(dict):
    def __missing__(self, name):
        import ifcopenshell.ifcopenshell_wrapper as wrapper
        self[name] = {d.name() for d in wrapper.schema_by_name(name).entities()}
        return self[name]


SCHEMA = _Schemas()


def share(model):
    """Each element's placement also that of a proxy, which is not to move; not a door's, whose placement is in its wall and moves with it."""
    for e in [x for x in model.by_type("IfcElement") if x.ObjectPlacement and not x.is_a("IfcFeatureElement") and el.get_container(x) and not x.is_a("IfcVirtualElement") and not getattr(x, "FillsVoids", None)]:
        x = model.create_entity("IfcBuildingElementProxy", GlobalId=ifcopenshell.guid.new(), OwnerHistory=e.OwnerHistory, Name="beside", ObjectPlacement=e.ObjectPlacement)
        model.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), OwnerHistory=e.OwnerHistory, RelatedElements=[x], RelatingStructure=el.get_container(e))


def fits(kinds, schema):
    """Whether a schema lets a model be written so: a placement is one product's in IFC2X3."""
    return schema != X2 or share not in kinds


def in_units(**asked):
    def variant(model):
        core.ChangeSet(model).apply([dict({"tool": "set_units", "convert": True}, **asked)])
    return variant


MM, FOOT = in_units(length="mm", area="mm2", volume="cm3", angle="deg"), in_units(length="ft", area="ft2", volume="ft3")
SINGLE = {"absolute": [absolute], "storey": [storey], "building": [building], "mapped": [mapped], "once": [once], "share": [share], "mm": [MM], "foot": [FOOT]}
MIXED = {"moved": [building, storey, absolute, MM], "written once": [mapped, once, FOOT]}


def vary(model, kinds):
    frame = np.eye(4)
    for kind in kinds:
        move = kind(model)
        if move is not None:
            frame = move @ frame
    return frame


# ---- what is compared

def points_of(model, e):
    """The points a representation's items are drawn from, as an annotation has no body to measure."""
    out = []
    for r in e.Representation.Representations:
        for x in model.traverse(r):
            if x.is_a("IfcCartesianPoint"):
                out.append((list(x.Coordinates) + [0.0])[:3])
            elif x.is_a("IfcCartesianPointList"):
                out += [(list(c) + [0.0])[:3] for c in x.CoordList]
            elif x.is_a("IfcBoundingBox"):
                out.append([x.Corner.Coordinates[0] + x.XDim, x.Corner.Coordinates[1] + x.YDim, x.Corner.Coordinates[2] + x.ZDim])
            elif x.is_a("IfcPlanarExtent"):
                out.append([x.SizeInX, x.SizeInY, 0.0])
    return out


def shapes(model, frame, fixed=()):
    """[(class, name, low, high, volume)] in metres, the building's things taken back by frame."""
    s, back, out = core.ChangeSet(model).scale, np.linalg.inv(frame), []
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    for p in model.by_type("IfcProduct"):
        if p.Representation is None or p.is_a("IfcOpeningElement"):
            continue
        volume = 0.0
        if p.is_a("IfcAnnotation"):
            m = at(p.ObjectPlacement)
            v = np.array([(m @ np.array(list(c) + [1.0]))[:3] for c in points_of(model, p)]) * s
        else:
            try:
                g = ifcopenshell.geom.create_shape(settings, p).geometry
            except RuntimeError:
                continue
            k = core._kernel_scale(p)
            v = np.array(g.verts).reshape(-1, 3) * k
            if len(g.faces):
                volume = ifcopenshell.util.shape.get_volume(g) * k ** 3
        if not len(v):
            continue
        if not any(p.is_a(c) for c in WORLD if c in SCHEMA[model.schema_identifier]) and p.Name not in fixed:
            v = (np.c_[v, np.ones(len(v))] @ back.T)[:, :3]
        out.append((p.is_a(), p.Name or "", unit(v.min(0)), unit(v.max(0)), abs(float(volume))))
    return out


def ports(model, frame):
    s, back, out = core.ChangeSet(model).scale, np.linalg.inv(frame), []
    for x in model.by_type("IfcPort"):
        if x.ObjectPlacement:
            m = at(x.ObjectPlacement)
            m[:3, 3] *= s
            m = back @ m
            out.append(("IfcPort", "%s %s %s" % (x.Name, x.FlowDirection, bool(x.ConnectedTo or x.ConnectedFrom)), unit(m[:3, 3]), unit(m[:3, 2]), 0.0))
    return out


def quantities(model):
    out, scales = [], {}
    for q in model.by_type("IfcElementQuantity"):
        for r in getattr(q, "DefinesOccurrence", None) or getattr(q, "PropertyDefinitionOf", None) or ():
            for o in r.RelatedObjects:
                for x in q.Quantities:
                    kind = {"IfcQuantityLength": "LENGTHUNIT", "IfcQuantityArea": "AREAUNIT", "IfcQuantityVolume": "VOLUMEUNIT"}.get(x.is_a())
                    if kind and kind not in scales:
                        scales[kind] = units.calculate_unit_scale(model, kind)
                    if kind:
                        out.append((o.is_a() + " " + x.Name, o.Name or "", [x[3] * scales[kind]], [0.0], 0.0))
    return out


def costs(model):
    """What each cost item counts, and each task's times."""
    out = []
    if model.schema != "IFC2X3":
        for c in model.by_type("IfcCostItem"):
            total = 0.0
            for q in c.CostQuantities or ():
                kind = {"IfcQuantityLength": "LENGTHUNIT", "IfcQuantityArea": "AREAUNIT", "IfcQuantityVolume": "VOLUMEUNIT"}.get(q.is_a())
                total += q[3] * (units.get_project_unit(model, kind) and units.calculate_unit_scale(model, kind) if kind and not q.Unit else 1.0)
            out.append(("IfcCostItem", c.Name, [total], [0.0], 0.0))
        for t in model.by_type("IfcTask"):
            out.append(("IfcTask", "%s %s %s" % (t.Name, t.TaskTime and t.TaskTime.ScheduleStart, t.TaskTime and t.TaskTime.ScheduleFinish), [0.0], [0.0], 0.0))
    return out


def work(model):
    """The cost items, tasks, calendars and resources as the core reads them, what they name by its name."""
    cs, names = core.ChangeSet(model), {r.GlobalId: "%s %s" % (r.is_a(), r.Name) for r in model.by_type("IfcRoot")}

    def told(v):
        if isinstance(v, dict):
            return {k: told(x) for k, x in v.items() if k != "id"}
        if isinstance(v, (list, tuple)):
            return sorted((told(x) for x in v), key=str)
        return float("%.6g" % v) if isinstance(v, float) else names.get(v, v)
    rows = cs.cost_facts()["items"] + cs.schedule_facts()["tasks"] + cs.resource_facts() + (cs.calendar_facts() if model.schema != "IFC2X3" else [])
    return [("work", json.dumps(told(r), sort_keys=True), [0.0], [0.0], 0.0) for r in rows]


def lines(model):
    """Where each alignment runs, by the core's own reading of it."""
    out = []
    for a in model.by_type("IfcAlignment") if model.schema == "IFC4X3" else ():
        line = core.ChangeSet(model).alignment_line(a)
        for d in (0.0, 13.0, 41.0):
            x, _y, _z, o = line.frame(d)
            out.append(("IfcAlignment", "%s %g" % (a.Name, d), unit(o), unit(x), 0.0))
    return out


def joints(model):
    return collections.Counter(tuple(sorted(((r.RelatingElement.Name or "", r.RelatingConnectionType), (r.RelatedElement.Name or "", r.RelatedConnectionType))))
                               for r in model.by_type("IfcRelConnectsPathElements"))


def differences(a, b, near=1e-3):
    """What is in only one of two lists of measured things, or measures otherwise."""
    left, out = collections.defaultdict(list), []
    for x in b:
        left[x[:2]].append(x)
    for x in a:
        same = left[x[:2]]
        if not same:
            out.append("gone: %s %s" % x[:2])
            continue
        far = lambda y: max(abs(p - q) for p, q in zip(x[2] + x[3] + [0], y[2] + y[3] + [0]))  # noqa: E731, B023
        y = min(same, key=far)
        same.remove(y)
        if far(y) > max(near, 1e-4 * max(abs(v) for v in x[2] + x[3])) or abs(x[4] - y[4]) > max(1e-3, 2e-3 * x[4]):
            out.append("%s %s: %s %.4f, not %s %.4f" % (x[0], x[1], [[round(v, 3) for v in p] for p in y[2:4]], y[4], [[round(v, 3) for v in p] for p in x[2:4]], x[4]))
    return out + ["new: %s %s" % x[:2] for v in left.values() for x in v]


# ---- the cases: a model, then steps whose "@Name" is the GlobalId of what has the name

LAYERS = [{"material": "Render", "thickness": 0.02, "category": None, "role": None}, {"material": "Concrete", "thickness": 0.2, "category": None, "role": None}]


def wall(name, a, b, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.22, "height": 3, "name": name}, **more)


def op(tool, **fields):
    return dict({"tool": tool}, **fields)


def element(cls, name, spot, shape, **more):
    return dict(op("create_element", storey="Plan 1", ifc_class=cls, name=name, at=spot, shape=shape), **more)


HOUSE = [op("define_type", kind="wall", name="YV", layers=LAYERS, predefined_type=None),
         wall("A", [0, 0], [8, 0], type="new-1"), wall("B", [8, 0], [8, 5], type="new-1"), wall("C", [8, 5], [0, 5], type="new-1"), wall("D", [0, 5], [0, 0], type="new-1"),
         wall("I", [4, 0], [4, 5]), op("create_slab", storey="Plan 1", outline=[[0, 0], [8, 0], [8, 5], [0, 5]], thickness=0.25, name="S"),
         op("create_opening", wall_id="new-2", offset=1.5, width=1.2, height=1.2, sill=0.9, fill="window", name="F1"),
         op("create_opening", wall_id="new-2", offset=5.5, width=1, height=2.1, sill=0, fill="door", name="D1"),
         op("create_opening", wall_id="new-6", offset=2, width=0.9, height=2.1, sill=0, fill="door", name="D2"),
         element("IfcColumn", "P", [2, 2], {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3}),
         element("IfcColumn", "P2", [6, 2], {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3}),
         element("IfcBeam", "BM", [0, 2.5], {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 4, "along": "x"}, z=2.6),
         op("create_spaces", storey=None, rooms=None, height=2.5, default_name="R{n}")]

BOARDS = op("define_type", kind="slab", name="MB", layers=[{"material": "Boards", "thickness": 0.022, "category": None, "role": None}, {"material": "Wool", "thickness": 0.2, "category": None, "role": None}], predefined_type=None)
FLOOR = op("create_slab", storey="Plan 1", outline=[[20, 0], [24, 0], [24, 3], [20, 3]], thickness=None, type="new-14", name="BJ")
JOISTS = [{"layer": 1, "as": "sheet", "width": 1.2}, {"layer": 2, "as": "frame", "fill": True, "material": "C24"}]

BOX = {"profile": "rectangle", "x": 0.8, "y": 0.4, "depth": 0.5}
BENCHES = [element("IfcBuildingElementProxy", "BX", [20, 1], BOX), op("define_type_from_element", id="@BX", name="BT"), element("IfcBuildingElementProxy", "BY", [22, 1], None, rotation=30, type="@@BT"),
           element("IfcBuildingElementProxy", "BZ", [20, 5], BOX)]


DOORS = [wall("A", [0, 0], [8, 0]),
         op("define_type", kind="door", name="DT", layers=[], width=0.9, height=2.1, lining_depth=0.08),
         op("define_type", kind="window", name="WT", layers=[], width=1.2, height=1.2, lining_depth=0.1),
         op("create_opening", wall_id="new-1", offset=1.5, width=0.9, height=2.1, sill=0, type="new-2", name="D1"),
         op("create_opening", wall_id="new-1", offset=5, width=1.2, height=1.2, sill=0.9, type="new-3", name="F1")]


def pipes(schema):
    cls = "IfcFlowSegment" if schema == X2 else "IfcPipeSegment"
    wide = {"profile": "circle_hollow", "radius": 0.1, "wall": 0.005}
    other = "IfcFlowTerminal" if schema == X2 else "IfcSanitaryTerminal"
    flow = {"flow": "along"}
    return [pipe(p, name=n, ports=flow, cls=cls, **k) for p, n, k in (
        ([(0, 10), (3, 10)], "P1", {}), ([(3, 10), (3, 13)], "P2", {}), ([(0, 14), (3, 14), (3, 16)], "P3", {}), ([(5, 10), (9, 10)], "P4", {}), ([(7, 10), (7, 13)], "P5", {}),
        ([(12, 10), (14, 10)], "P6", {}), ([(14.4, 10), (16, 10)], "P7", {"shape": wide}))] + [
        element(other, "WC", [18, 10], {"profile": "rectangle", "x": 0.4, "y": 0.5, "depth": 0.4})]


DRAWING = op("create_drawing", name="Plan 1, 1:100", identification="A-101", target_view="PLAN_VIEW", target_scale=100,
             camera={"location": [3, 2, 1.2], "axis": [0, 0, -1], "ref_direction": [1, 0, 0]}, volume={"width": 20, "height": 15, "near": 0, "far": 1.5}, storey="Plan 1", members=["@A"],
             labels=[{"element": "@A", "text": "W1", "position": [3, -0.5, 1.2], "extent": [1.2, 0.3]}])
COSTS = [op("create_cost_schedule", name="K", currency="SEK"), op("create_cost_item", schedule="K", name="Walls", values=[{"amount": 100, "unit_basis": {"value": 1, "unit": "m2"}}]),
         op("create_cost_item", schedule="K", name="Rent", values=[{"amount": 95}], quantities=[{"name": "Area", "value": 240, "unit": "m2"}]),
         op("assign_cost", item="Walls", ids=["@A", "@B"], quantity_name="NetSideArea")]
PLANNED = COSTS[:1] + [op("create_work_calendar", name="Site", work_times=[{"name": "Week", "weekdays": [1, 2, 3, 4, 5], "hours": [{"start": "07:00", "finish": "16:00"}]}], days_off=[{"name": "Break", "start": "2027-04-05"}]),
           op("create_work_schedule", name="MS"), op("assign_work_calendar", calendar="Site", ids=["@MS"]), op("create_task", schedule="MS", name="Walls", start="2027-04-01", duration=20)]
CREW = [op("create_resource", name="Carpenters", kind="labor", tasks=["Walls"], quantity={"value": 8, "unit": "h"}, costs=[{"amount": 450, "category": "Labor", "unit_basis": {"value": 1, "unit": "h"}}]),
        op("create_resource", name="Concrete", kind="material", tasks=["Walls"], quantity={"value": 12.5, "unit": "m3"}, costs=[{"amount": 2000, "category": "Material", "unit_basis": {"value": 1, "unit": "m3"}}])]
OLD = [op("create_cost_schedule", name="K", currency="SEK", identification="K1"),
       op("create_cost_item", schedule="K", name="Walls", values=[{"amount": 100, "category": "Material", "unit_basis": {"value": 1, "unit": "m2"}}]),
       op("create_work_schedule", name="MS", identification="M1"), op("create_task", schedule="MS", name="Walls work", identification="T1", start="2027-04-01", duration=20)]
OLD_CREW = [dict(op("create_resource", name=n, kind=k, tasks=["Walls work"], quantity=q)) for n, k, q in (("Carpenters", "labor", {"value": 8, "unit": "h"}), ("Concrete", "material", {"value": 12.5, "unit": "m3"}))]
GROUND = [hills(31, 4.0), road()]
MAST = element("IfcColumn", "M", [2, 2], {"profile": "rectangle", "x": 0.3, "y": 0.4, "depth": 3})
CASES = {
    # name: (the model's steps, the steps tried, the schemas, the names of what the steps place in the project's coordinates)
    "move a wall": (HOUSE, [op("transform_elements", ids=["@B"], dx=1, dy=0, dz=0)], (X4, X2, X43)),
    "turn a wall and a column": (HOUSE, [op("rotate_elements", ids=["@I", "@P"], angle=20, about=[4, 0])], (X43, X4, X2)),
    "mirror": (HOUSE, [op("mirror_elements", ids=["@A", "@I", "@P", "@BM"], start=[0, 1], end=[5, 3])], (X4, X2, X43)),
    "edit a wall": (HOUSE, [op("edit_element", id="@A", end=[9, 1], height=2.6)], (X2, X4, X43)),
    "copy a wall": (HOUSE, [op("copy_elements", ids=["@A", "@P"], dx=0, dy=9, dz=0, angle=25, about=[0, 0])], (X4, X2, X43)),
    "split and merge": (HOUSE, [op("split_wall", id="@A", at=4.7), op("move_opening", id="@D2", wall_id="@A", offset=3.2, sill=0)], (X43, X4, X2)),
    "a space": (HOUSE, [op("transform_elements", ids=["@R1"], dx=0.5, dy=0.2, dz=0)], (X4, X2, X43)),
    "a wall built up in parts": (HOUSE, [op("layers_to_parts", ids=["@A"], layers=[{"layer": 1, "as": "sheet", "width": 1.2}, {"layer": 2, "as": "frame", "fill": True, "material": "C24"}])], (X4, X2, X43)),
    "and taken back": (HOUSE, [[op("layers_to_parts", ids=["@A"], layers=[{"layer": 1, "as": "sheet", "width": 1.2}, {"layer": 2, "as": "frame", "fill": True, "material": "C24"}]), op("parts_to_layers", ids=["@A"])]], (X4, X2, X43)),
    "a door built up in parts": (DOORS, [op("fill_to_parts", type="@@DT"), op("fill_to_parts", type="@@WT")], (X4, X43)),
    "and drawn as one again": (DOORS, [op(t, type=n) for t in ("fill_to_parts", "parts_to_fill") for n in ("@@DT", "@@WT")], (X4, X43)),  # both, since IfcOpenShell measures a hole wrongly
    # whose curve is written once with the outline of the glass in it
    "a slab built up in parts": (HOUSE + [BOARDS, FLOOR], [op("layers_to_parts", ids=["@BJ"], layers=JOISTS)], (X4, X2, X43)),
    "and taken back to layers": (HOUSE + [BOARDS, FLOOR], [[op("layers_to_parts", ids=["@BJ"], layers=JOISTS), op("parts_to_layers", ids=["@BJ"])]], (X4, X2, X43)),
    "the origin of a type and of an element": (HOUSE + BENCHES, [op("move_origin", id="@@BT", point=[0.4, 0.2, 0.1], x_axis=[0, 1, 0]), op("move_origin", id="@BZ", point=[0, 0, 0.4])], (X4, X2, X43)),
    "a type drawn as solids": (HOUSE + BENCHES, [op("set_type_solids", type="@@BT", solids=[{"outline": [[0, 0], [1.2, 0], [1.2, 0.4], [0, 0.4]], "depth": 0.03}, {"outline": [[0, 0], [1.2, 0], [1.2, 0.5], [0, 0.5]], "z_axis": [0, -1, 0], "depth": 0.02}])], (X4, X2, X43)),
    "a type turned and cut": (HOUSE + BENCHES, [op("set_type_solids", type="@@BT", solids=[{"outline": [[0, 0], [0.1, 0], [0.1, 0.8], [0, 0.8]], "z_axis": [0, -1, 0], "axis": [[0, 0], [0, 1]], "angle": 180},
                                                {"outline": [[0.2, 0], [1.2, 0], [1.2, 0.4], [0.2, 0.4]], "depth": 0.1, "cuts": [{"outline": [[0.3, 0.1], [0.5, 0.1], [0.5, 0.3], [0.3, 0.3]], "point": [0, 0, 0.06], "depth": 0.04}]}])], (X4, X2, X43)),
    "a form for a type": (HOUSE + [op("create_type", name="BU", ifc_class=None), element("IfcBuildingElementProxy", "BZ", [20, 5], BOX)], [op("update_type_from_element", id="@BZ", type="@@BU")], (X4, X2, X43)),
    "a frame in a wall": (HOUSE, [op("create_wall_framing", id="@C", name="FR")], (X4, X2, X43)),
    "stirrups": (HOUSE, [op("create_stirrups", id="@BM", spacing=0.2, diameter=0.008, mark="B1", part_of="@BM"), op("rotate_elements", ids=["@BM"], angle=30, about=[1, 1])], (X4, X2, X43)),
    "a bar": (HOUSE, [op("create_reinforcing_bar", part_of="@BM", path=[[0.05, 0.05, 0.35], [0.05, 0.05, 0.05], [3.9, 0.05, 0.05]], diameter=0.016, mark="A1", count=2, spacing=0.1, direction=[0, 1, 0]),
                      op("mirror_elements", ids=["@BM"], start=[0, 1], end=[5, 3])], (X4, X2, X43)),
    "plan symbols": (HOUSE, [op("create_plan_symbols", replace=True), op("flip_fill", ids=["@D1"], flip="both"), op("copy_elements", ids=["@A"], dx=0, dy=9, dz=0, angle=90, about=[0, 0])], (X4, X2, X43)),
    "bend": (pipes, [op("create_fitting", kind="bend", segments=["@P1", "@P2"], radius=0.2), op("transform_elements", ids=["@P1", "@P2"], dx=1, dy=1, dz=0.3)], (X4, X2, X43)),
    "tee": (pipes, [op("create_fitting", kind="tee", segments=["@P4", "@P5"])], (X2, X4, X43)),
    "a network": (pipes, [op("create_fitting", kind="bend", segments=["@P1", "@P2"], radius=0.2), op("insert_in_segment", id="@P2", at=1.5, element="@WC"), op("create_fitting", kind="cap", segments=["@P1"]),
                          op("set_run_fall", per_mille=20, outlet="@P1")], (X4, X2, X43)),
    "another section": (pipes, [[op("create_fitting", kind="tee", segments=["@P4", "@P5"]), op("resize_run", ids=["@P4", "@P5"], extent="run", shape={"profile": "circle_hollow", "x": None, "y": None, "radius": 0.08, "wall": 0.005})],
                                op("resize_run", ids=["@P7"], shape={"profile": "circle_hollow", "x": None, "y": None, "radius": 0.12, "wall": 0.005})], (X4, X2, X43)),
    "transition": (pipes, [op("create_fitting", kind="transition", segments=["@P6", "@P7"], length=0.6, name="T")], (X4, X2, X43)),
    "split a segment": (pipes, [op("split_segment", id="@P3", at=1, gap=0.2), op("split_segment", id="@P1", at=1)], (X4, X2, X43)),
    "ports by hand": (pipes, [[op("create_port", element="@WC", name="Q", flow_direction="SINK", at=[0.1, 0, 0.2]), op("create_port", element="@P1", name="Tap", flow_direction="SOURCE", at=[1, 0, 0.05]),
                              op("connect_ports", port="new-1", other="new-2")], op("rotate_elements", ids=["@WC", "@P1"], angle=35, about=[1, 1]), op("copy_elements", ids=["@WC"], dx=1, dy=1, dz=0)], (X4, X2, X43)),
    "drawings": (HOUSE, [DRAWING, op("update_drawing", id="Plan 1, 1:100", target_scale=50, camera={"location": [4, 2, 1.4], "axis": [0, 0, -1], "ref_direction": [0, 1, 0]}),
                         op("create_dimension", container="Plan 1", points=[[0, 0, 0], [6, 0, 0], [6, 5, 0]], name="Hall"), op("create_dimension", container="Plan 1", points=[[6, 5, 0], [6, 5, 5.8]], name="High")], (X4, X43), ("Hall", "High")),
    "a drawing of old": (HOUSE + [DRAWING], [op("update_drawing", id="Plan 1, 1:100", target_scale=50, labels=[{"text": "N", "position": [3, 6, 1.2], "extent": [1.5, 0.4]}])], (X4, X43)),
    "the plot": (HOUSE, [op("create_property_line", outline=[[-8, -6], [24, -6], [24, 20], [-8, 20]], kind="boundary", name="Plot"), op("create_geographic_element", name="Road", object_type="ROAD", path=[[-20, -10, 0.1], [0, -10, 0.2], [20, -14, 0.4]], width=6),
                         op("create_geographic_element", name="Oak", object_type="VEGETATION", tree={"at": [-8, 12, 0.3], "height": 14, "crown": 9, "trunk": 0.6}),
                         op("create_existing_building", name="Shed", outline=[[14, 10], [17, 10], [17, 12.5], [14, 12.5]], base=0.4, top=3, building=True)], (X4, X43), ("Shed", "Plot")),
    "terrain": ([hills(15, 4.0)], [op("cut_terrain", id="@Terrain", outline=[[0, -40], [12, -40], [12, -30], [0, -30]], level=9.5),
                                   op("grade_terrain", id="@Terrain", path=[[5, -50, 10.5], [30, -48, 11]], section=SECTION, slope=0.667)], (X4, X43)),
    "an old terrain moved": ([hills(15, 4.0)], [op("transform_elements", ids=["@Terrain"], dx=3, dy=1, dz=0.5)], (X4, X43)),
    "alignment": (GROUND + [MAST], [op("edit_alignment", id="Road", direction=20, start=[6, -19]), op("set_stationing", id="Road", referents=[{"distance": 10, "station": 400}]),
                                    op("place_along", ids=["@M"], alignment="Road", distance=12, offset_lateral=-3)], (X43,), ("M",)),
    "a road": (GROUND, [op("grade_terrain", id="@Terrain", alignment="Road", section=SECTION, slope=0.667, earthworks=True)], (X43,)),
    "schedule and costs": (HOUSE + COSTS, [op("edit_element", id="@A", height=2.5), op("create_work_schedule", name="MS"), op("create_task", schedule="MS", name="Walls", start="2027-04-01", duration=20),
                                           op("assign_cost", item="Rent", ids=["@S"]), op("edit_element", id="@S", thickness=0.3)], (X4, X43)),
    "resources and a calendar": (HOUSE + PLANNED, CREW + [op("set_task_time", task="Walls", start="2027-04-01", duration=12, worktime=True), op("assign_work_calendar", calendar="Site", ids=["@Carpenters"])], (X4, X43)),
    "costs and tasks of old": (HOUSE + OLD, OLD_CREW + [op("assign_cost", item="Walls", ids=["@A", "@B"]), op("set_task_time", task="Walls work", start="2027-04-05", duration=10), op("edit_element", id="@A", height=2.5)], (X2,)),
}
CACHE = {}


def model_of(steps, schema):
    steps = steps(schema) if callable(steps) else steps
    key = (schema, repr(steps))
    if key not in CACHE:
        model = house(schema)
        first = next((i for i, s in enumerate(steps) if '"@' in json.dumps(s)), len(steps))
        for some in [steps[:first]] + [[s] for s in steps[first:]]:
            if some:
                core.ChangeSet(model, changeset_id="m%d" % steps.index(some[0])).apply(named(model, some))
        CACHE[key] = model.to_string()
    return ifcopenshell.file.from_string(CACHE[key])


def named(model, value):
    """A step with "@Name" as the GlobalId of the product with the name, @Terrain the terrain's."""
    if isinstance(value, dict):
        return {k: named(model, v) for k, v in value.items()}
    if isinstance(value, list):
        return [named(model, v) for v in value]
    if not (isinstance(value, str) and value.startswith("@")):
        return value
    if value.startswith("@@"):  # a type
        return next(x.GlobalId for x in model.by_type("IfcTypeProduct") if x.Name == value[2:])
    if value == "@Terrain":
        return model.by_type("IfcGeographicElement")[0].GlobalId
    return next(x.GlobalId for x in model.by_type("IfcProduct") + model.by_type("IfcObject") if x.Name == value[1:] and not x.is_a("IfcOpeningElement"))


def measured(model, frame, fixed=()):
    return shapes(model, frame, fixed) + ports(model, frame) + quantities(model) + costs(model) + work(model) + lines(model)


def result(case, schema, kinds):
    """(what is measured, the joints, the rule errors) after the case's steps on its model written in these ways."""
    steps, tried, _schemas = CASES[case][:3]
    model = model_of(steps, schema)
    frame = vary(model, kinds)
    beside = {x.GlobalId: at(x.ObjectPlacement) for x in model.by_type("IfcBuildingElementProxy") if x.Name == "beside"}
    for i, s in enumerate(tried):
        core.ChangeSet(model, changeset_id="v%d" % i).apply(named(model, s if isinstance(s, list) else [s]))
    moved = [g for g, m in beside.items() if not np.allclose(at(model.by_guid(g).ObjectPlacement), m, atol=1e-5)]
    if moved:
        raise AssertionError("%d others moved with a shared placement" % len(moved))
    return measured(model, frame, CASES[case][3] if len(CASES[case]) > 3 else ()), joints(model), rule_errors(model)


def compare(case, schema, variants):
    """[(variant, what differs)] of a case."""
    out = []
    try:
        base = result(case, schema, ())
    except core.ModelOpsError as e:
        return [("base", [str(e)])]
    if base[2]:
        out.append(("base", [str(x.get("message"))[:200] for x in base[2][:3]]))
    for name, kinds in variants.items():
        if not fits(kinds, schema):
            continue
        try:
            try:
                got = result(case, schema, kinds)
            except core.ModelOpsError as e:  # what is drawn as a mapped item has no line of its own to follow
                if mapped not in kinds or "is not drawn as a profile along a line" not in str(e):
                    raise
                got = result(case, schema, [k for k in kinds if k is not mapped])
        except (core.ModelOpsError, AssertionError) as e:
            out.append((name, [str(e)]))
            continue
        except Exception as e:  # noqa: BLE001 - every fault is told
            out.append((name, ["%s: %s" % (type(e).__name__, e)]))
            continue
        bad = differences(base[0], got[0])
        if base[1] != got[1]:
            bad.append("joints %s, not %s" % (dict(got[1] - base[1]), dict(base[1] - got[1])))
        bad += [str(x.get("message"))[:200] for x in got[2][:3]]
        if bad:
            out.append((name, bad))
    return out


class VariantTest(unittest.TestCase):
    """One test for each case, made below."""


def told(before, after, model):
    """What differs between two measurements, and the rule errors of the model."""
    return differences(before, after) + [str(x.get("message"))[:200] for x in rule_errors(model)[:3]]


PLACES = {k: v for k, v in SINGLE.items() if k not in ("mm", "foot")}
ALL = os.environ.get("VARIANTS") == "all"


def everything(schema):
    """The house, the pipes and a drawing in one model."""
    return HOUSE + ([DRAWING] if schema != X2 else []) + [dict(p, shape=dict(p["shape"], bend=0.2)) if p["name"] == "P3" else p for p in pipes(schema)]


def append_differences(schema, kinds, library=True, placed=False):
    """Elements copied out of a library written in these ways, or into a model written so, against the plain ones. An element put at no
    place keeps the library's in the project's coordinates, so what a moved library gives has moved as it has, but for the height,
    which is the one over its storey."""
    out = []
    for some in ((), kinds):
        lib, model = model_of(everything, schema), house(schema)
        frame = vary(lib if library else model, some)
        if library:
            frame[2, 3] = 0.0
        elif not placed:  # it stays where it is in the project, on the storey
            frame[:, :] = np.eye(4) + np.array([[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, frame[2, 3]], [0, 0, 0, 0]])
        there = {"at": [20, 3], "z": 0.2, "rotation": 30} if placed else {}
        cs = core.ChangeSet(model, changeset_id="a", libraries={"Lib": {"file": lib, "name": "Lib", "uri": "https://example.com/lib.ifc"}})
        cs.apply([op("append_element", library="Lib", element=n, **there) for n in ("A", "P", "BM", "P3", "WC", "S")])
        out.append(measured(model, frame))
    return told(out[0], out[1], model)


def run_with(model, libraries, *steps):
    cs = core.ChangeSet(model, libraries=libraries)
    cs.apply(list(steps))
    return cs


class OtherFilesTest(unittest.TestCase):
    """What makes one file of others: append_element, merge_models and migrate_schema."""
    def each(self, kinds, schemas, tried):
        for schema in schemas if ALL else schemas[:1]:
            for name, some in kinds.items():
                if not fits(some, schema if isinstance(schema, str) else schema[0]):
                    continue
                with self.subTest(schema=schema, variant=name):
                    self.assertEqual(tried(schema, some), [])

    def test_append_from_a_library(self):
        self.each(SINGLE if ALL else MIXED, (X4, X2, X43), append_differences)

    def test_append_into_a_model(self):
        self.each({k: v for k, v in SINGLE.items() if k in ("storey", "building", "mm", "foot")} if ALL else {"moved": [building, storey, MM]}, (X4, X2, X43),
                  lambda schema, some: append_differences(schema, some, library=False) + append_differences(schema, some, library=False, placed=True))

    def test_types_from_a_library_in_other_units(self):
        """append_type, lift_type and update_type give a type the library's sizes, whatever units each file counts in: its layers, and the
        lengths, areas, volumes and angles of its properties."""
        def sizes(model):
            t, s = next(t for t in model.by_type("IfcWallType") if t.Name == "YV"), {k: units.calculate_unit_scale(model, k) for k in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT", "PLANEANGLEUNIT")}
            kinds = {"IfcPositiveLengthMeasure": "LENGTHUNIT", "IfcLengthMeasure": "LENGTHUNIT", "IfcAreaMeasure": "AREAUNIT", "IfcVolumeMeasure": "VOLUMEUNIT", "IfcPlaneAngleMeasure": "PLANEANGLEUNIT"}
            got = {p.Name: round(p.NominalValue.wrappedValue * s[kinds[p.NominalValue.is_a()]], 6) for x in t.HasPropertySets if x.Name == "Sizes" for p in x.HasProperties}
            return got, [round(x.LayerThickness * s["LENGTHUNIT"], 6) for x in el.get_material(t).MaterialLayers]
        for schema in (X4, X2, X43) if ALL else (X4,):
            for name in ("mm", "foot"):
                for swapped in (False, True):
                    with self.subTest(schema=schema, units=name, swapped=swapped):
                        lib, model = model_of(HOUSE[:1], schema), house(schema)
                        t = lib.by_type("IfcWallType")[0]
                        values = [("Length", "IfcLengthMeasure", 1.5), ("Area", "IfcAreaMeasure", 2.5), ("Volume", "IfcVolumeMeasure", 0.5), ("Angle", "IfcPlaneAngleMeasure", 0.7)]
                        t.HasPropertySets = [lib.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), OwnerHistory=t.OwnerHistory, Name="Sizes", HasProperties=[
                            lib.create_entity("IfcPropertySingleValue", Name=n, NominalValue=lib.create_entity(c, v)) for n, c, v in values])]
                        want = ({n: v for n, _c, v in values}, [0.02, 0.2])
                        self.assertEqual(sizes(lib), want)
                        vary(model if swapped else lib, SINGLE[name])
                        libraries = {"Lib": {"file": lib, "name": "Lib", "uri": "https://example.com/lib.ifc"}}
                        core.ChangeSet(model, libraries=libraries).apply([op("append_type", library="Lib", type="YV")])
                        self.assertEqual(sizes(model), want)
                        core.ChangeSet(model, libraries=libraries).apply([op("update_type", library="Lib", id=t.GlobalId)])
                        self.assertEqual(sizes(model), want)
                        self.assertEqual(rule_errors(model), [])

    def test_ports_come_along(self):
        """A segment copied out of another file keeps its ports, also in IFC2X3, which relates them otherwise."""
        for schema in (X2, X4):
            with self.subTest(schema):
                model, libraries = house(schema), {"Lib": {"file": model_of(pipes, schema), "name": "Lib", "uri": None}}
                e = run_with(model, libraries, op("append_element", library="Lib", element="P3")).refs["new-1"]
                self.assertEqual([p.Name for p in core.ChangeSet(model).own_ports(e)], ["Start", "End"])

    def test_adopt_guids_from_an_earlier_version(self):
        """The earlier version written in these ways: every element that kept its name and place gets its GlobalId back."""
        kinds = {k: v for k, v in SINGLE.items() if k not in ("storey", "building")} if ALL else {"written once": [absolute, mapped, once, FOOT], "millimetres": [MM]}

        def tried(schema, some):
            before, model = model_of(HOUSE, schema), model_of(HOUSE, schema)
            want = {e.Name: e.GlobalId for e in before.by_type("IfcElement") if not e.is_a("IfcOpeningElement")}
            for e in model.by_type("IfcElement"):
                e.GlobalId = ifcopenshell.guid.new()
            vary(before, some)
            run_with(model, {"Old": {"file": before, "name": "Old", "uri": None}}, op("adopt_guids", library="Old", by="name", confirm=True))
            got = {e.Name: e.GlobalId for e in model.by_type("IfcElement") if not e.is_a("IfcOpeningElement")}
            return [n for n in want if got.get(n) != want[n]] + [str(x.get("message"))[:200] for x in rule_errors(model)[:3]]
        self.each(kinds, (X4, X2, X43), tried)

    def test_merge_by_the_map(self):
        """Two models with map conversions of their own, the second written in these ways: it lies on the map where it lay."""
        def tried(schema, some):
            got = []
            for kinds in ((), some):
                base, other = put(house(schema), 674032.418, 6580821.973, 12.4, 10.0), put(model_of(HOUSE + pipes(schema), schema), 674187.105, 6580903.664, 14.85, 33.7)
                frame = vary(other, kinds)
                merged, report = core.merge_models(base, [other], placement="map")
                place = report["inputs"][0]["placement"]
                c, s = math.cos(math.radians(place["rotation"])), math.sin(math.radians(place["rotation"]))
                laid = np.array([[c, -s, 0, place["offset"][0]], [s, c, 0, place["offset"][1]], [0, 0, 1, place["offset"][2]], [0, 0, 0, 1]])
                got.append(measured(merged, laid @ frame))
                got.append(measured(other, frame))
            return ["merged: " + x for x in told(got[3], got[2], merged)] + differences(got[0], got[2])
        self.each(PLACES if ALL else {"moved": [building, storey, absolute], "written once": [mapped, once]}, (X4, X2, X43), tried)

    def test_merge(self):
        def tried(schema, some):
            got = []
            for kinds in ((), some):
                other = model_of(everything, schema)
                frame = vary(other, kinds)
                merged, _report = core.merge_models(house(schema), [other], placement="origin")
                got.append(measured(merged, frame))
                got.append(measured(other, frame))
            return ["merged: " + x for x in told(got[3], got[2], merged)] + differences(got[0], got[2])
        self.each(PLACES if ALL else {"moved": [building, storey, absolute], "written once": [mapped, once]}, (X4, X2, X43), tried)

    def test_merge_into_a_model(self):
        """The base written in these ways: its own things stay, and the other's lie where they lay."""
        def tried(schema, some):
            got = []
            for kinds in ((), some):
                base, other = model_of(HOUSE, schema), model_of(pipes, schema)
                frame = vary(base, kinds)
                merged, _report = core.merge_models(base, [other], placement="origin", named=True)
                got.append(shapes(merged, frame, ["P%d" % i for i in range(1, 8)] + ["WC"]))
            return told([x for x in got[0] if x[1] != "P2"], [x for x in got[1] if x[1] != "P2"], merged)
        self.each(PLACES if ALL else {"moved": [building, storey, absolute], "written once": [mapped, once]}, (X4, X2, X43), tried)

    def test_migrate(self):
        def tried(pair, some):
            schema, to = pair
            model = model_of(everything, schema)
            frame = vary(model, some)
            new, _report = core.migrate_schema(model, to)
            return told([x for x in measured(model, frame)], [x for x in measured(new, frame) if not x[0].startswith(("IfcCostItem", "IfcTask"))], new)
        self.each(SINGLE if ALL else MIXED, ((X2, X43), (X2, X4), (X4, X43)), tried)


def _add(case):
    def test(self):
        for schema in CASES[case][2] if ALL else CASES[case][2][:1]:
            with self.subTest(schema):
                self.assertEqual(compare(case, schema, SINGLE if ALL else MIXED), [])
    test.__name__ = "test_" + case.replace(" ", "_")
    setattr(VariantTest, test.__name__, test)


for _case in CASES:
    _add(_case)


if __name__ == "__main__":
    for _case in CASES:
        if any(t in _case for t in sys.argv[1:] or [""]):
            for _schema in CASES[_case][2] if ALL else CASES[_case][2][:1]:
                for _name, _bad in compare(_case, _schema, SINGLE if ALL else MIXED):
                    print("%s | %s | %s: %s" % (_case, _schema, _name, "\n    ".join(_bad[:5])[:900]), flush=True)
    print("done")
