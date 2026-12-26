# SPDX-License-Identifier: AGPL-3.0-or-later
"""Walls of layers built up in parts and taken back to layers, 1.134.0; walls that lean or curve, 1.151.0."""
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
import ifcopenshell.util.element as el  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import box, measure  # noqa: E402
from test_parts import BOX, wall  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

HAS_IFC5D = importlib.util.find_spec("ifc5d") is not None  # compute_quantities needs it; what it writes of these walls the core measures itself
LAYERS = [("Plaster", 0.015), ("Gypsum", 0.013), ("Mineral wool", 0.145), ("Wood fibre board", 0.012), ("Brick", 0.1)]
TYPE = {"tool": "define_type", "kind": "wall", "name": "YV1", "layers": [{"material": m, "thickness": t} for m, t in LAYERS]}
RULES = [{"layer": 1, "as": "cladding"}, {"layer": 2, "as": "sheet", "width": 1.2}, {"layer": 3, "as": "frame", "fill": True, "material": "C24", "material_category": "wood"},
         {"layer": 4, "as": "sheet"}]
WINDOW = {"tool": "create_opening", "wall_id": "new-2", "offset": 1.5, "width": 1.2, "height": 1.2, "sill": 0.9, "fill": "window"}
UP = {"tool": "layers_to_parts", "ids": ["new-2"], "layers": RULES}


def layered(start, end, **more):
    return dict(wall(start, end), thickness=None, type="new-1", **more)


def state(w):
    """What a wall is that has to come back: its body, usage, openings and quantities, in metres."""
    s = ifcopenshell.util.unit.calculate_unit_scale(w.file)
    form = core._cs_wall_body(w)
    arc = [round(c * s, 6) for p in form["arc"]["parts"] for c in (*p[1], p[2])] if form["arc"] is not None else None
    form = {k: [round(c * s, 6) for c in (v if isinstance(v, tuple) else (v,))] for k, v in form.items() if k != "arc"}
    form["arc"] = arc
    usage = el.get_material(w, should_inherit=False)
    usage = (usage.is_a(), usage.ForLayerSet.id(), usage.LayerSetDirection, usage.DirectionSense, round(usage.OffsetFromReferenceLine * s, 6)) if usage is not None else None
    reps = [(r.RepresentationIdentifier, r.RepresentationType, [i.is_a() for i in r.Items]) for r in w.Representation.Representations]
    numbers = {k: round(v, 4) for k, v in el.get_psets(w, qtos_only=True).get("Qto_WallBaseQuantities", {}).items() if k != "id"}
    return w.GlobalId, form, usage, reps, [r.RelatedOpeningElement.GlobalId for r in w.HasOpenings], numbers


def measured(e):
    """What the core measures of a wall or a part of one, in metres, without writing it: {name: value}."""
    cs = core._ChangeSet(e.file)
    values = cs.qto_wall(e) if e.is_a("IfcWall") else (cs.built_quantities(e) or (None, None))[1]
    return {k: v for k, (_, v) in values.items()}


def numbers(values):
    return {k: round(v, 4) for k, v in values.items()}


def compute(model, *elements):
    """compute_quantities, where ifc5d is there."""
    if HAS_IFC5D:
        run(model, {"tool": "compute_quantities", "ids": [e.GlobalId for e in elements]})


def parts(w, cls=None):
    return [p for p in el.get_parts(w) if cls is None or p.is_a(cls)]


def material(p):
    return el.get_material(p, should_inherit=False).Name


class LayerPartsTest(unittest.TestCase):
    def test_there_and_back(self):
        for schema in SCHEMAS:
            for unit in ("METRE", "MILLIMETRE"):
                with self.subTest(schema, unit=unit):
                    model = house(schema)
                    ops = [TYPE, layered((0, 0), (4, 0), name="W"), WINDOW]
                    if unit == "MILLIMETRE":
                        run(model, {"tool": "set_units", "length": "mm", "convert": True})
                    cs = run(model, *ops)
                    guid = cs.refs["new-2"].GlobalId
                    before = state(model.by_guid(guid))
                    volume = measure(model.by_guid(guid))[0]
                    errors = rule_errors(model)
                    cs = run(model, dict(UP, ids=[guid]))
                    w = model.by_guid(guid)
                    self.assertFalse(any(r.RepresentationIdentifier == "Body" for r in w.Representation.Representations))
                    self.assertIsNone(state(w)[2])
                    self.assertEqual({k: v for k, v in before[5].items() if "Volume" not in k}, state(w)[5])
                    self.assertEqual(collections(parts(w)), {"IfcCovering": 1, "IfcPlate": 5, "IfcMember": 17, "IfcBeam": 1, "IfcBuildingElementPart": 2})
                    self.assertEqual(rule_errors(model), errors)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(w)), volume, 4)
                    per = {}
                    for p in parts(w):
                        per[material(p)] = per.get(material(p), 0.0) + measure(p)[0]
                    net = (4 * 2.7 - 1.2 * 1.2)
                    for name, thick in LAYERS:
                        got = per[name] + (per["C24"] if name == "Mineral wool" else 0.0)
                        self.assertAlmostEqual(got, net * thick, 4, name)
                    run(model, {"tool": "parts_to_layers", "ids": [guid]})
                    self.assertEqual(before, state(model.by_guid(guid)))
                    self.assertEqual(parts(model.by_guid(guid)), [])
                    self.assertEqual(rule_errors(model), errors)
                    self.assertEqual(len(model.by_type("IfcMember")) + len(model.by_type("IfcPlate")) + len(model.by_type("IfcCovering")), 0)

    def built(self, schema="IFC4", *more, rules=RULES, ops=None):
        model = house(schema)
        cs = run(model, *(ops or [TYPE, layered((0, 0), (4, 0), name="W"), WINDOW]))
        guid = cs.refs["new-2"].GlobalId
        cs = run(model, dict(UP, ids=[guid], layers=rules), *more)
        return model, model.by_guid(guid), cs

    def test_what_the_parts_are(self):
        model, w, cs = self.built()
        kinds = {(p.is_a(), p.PredefinedType, p.Name, material(p)) for p in parts(w) if p.is_a() not in ("IfcMember", "IfcPlate")}
        self.assertEqual(kinds, {("IfcCovering", "CLADDING", "Plaster", "Plaster"), ("IfcBeam", "LINTEL", "Header", "C24"), ("IfcBuildingElementPart", "INSULATION", "Mineral wool", "Mineral wool"),
                                 ("IfcBuildingElementPart", "USERDEFINED", "Brick", "Brick")})
        self.assertEqual(sorted(p.Name for p in parts(w, "IfcPlate")), ["Gypsum 1", "Gypsum 2", "Gypsum 3", "Gypsum 4", "Wood fibre board"])
        whole = next(p for p in parts(w, "IfcPlate") if p.Name == "Wood fibre board")
        for name, value in (("Width", 0.012), ("GrossArea", 10.8), ("NetArea", 10.8 - 1.44), ("NetVolume", (10.8 - 1.44) * 0.012), ("Perimeter", 13.4)):
            self.assertAlmostEqual(quantity(whole, name), value, 6, name)
        plaster = parts(w, "IfcCovering")[0]
        self.assertAlmostEqual(quantity(plaster, "NetArea"), 10.8 - 1.44, 6)
        for p in parts(w, "IfcPlate") + parts(w, "IfcMember") + parts(w, "IfcBeam"):
            self.assertAlmostEqual(quantity(p, "NetVolume"), measure(p)[0], 6, p.Name)
        view = core.to_view(model)[0]
        self.assertAlmostEqual(sum(measure(p)[0] for p in parts(view.by_guid(w.GlobalId))), (10.8 - 1.44) * 0.285, 4)
        self.assertTrue(any("21 parts" in n or "parts_to_layers takes it back" in n for n in cs.notes))
        self.assertAlmostEqual(quantity(w, "NetSideArea"), 10.8 - 1.44, 6)
        self.assertIsNone(quantity(w, "NetVolume"))
        self.assertEqual(view.by_guid(w.GlobalId).Representation.Representations[0].RepresentationIdentifier, "Box")
        # measured again, they stay net of the wall's openings
        if importlib.util.find_spec("ifc5d"):  # what measures needs it; the rest does not
            run(model, {"tool": "compute_quantities", "ids": [w.id()] + [p.id() for p in parts(w)]})
            self.assertIsNone(quantity(w, "NetVolume"))
            self.assertAlmostEqual(quantity(whole, "NetArea"), 10.8 - 1.44, 6)

    def test_the_other_way_round_and_in_corners(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, TYPE, *[layered(o["start"], o["end"], name="W%d" % i) for i, o in enumerate(BOX)], {"tool": "create_spaces", "storey": "Plan 1"},
                         {"tool": "join_walls", "ids": ["new-2", "new-3"], "join": "mitre", "ends": None})
                guids = [cs.refs["new-%d" % n].GlobalId for n in (2, 3, 4, 5)]
                w = model.by_guid(guids[0])
                usage = el.get_material(w, should_inherit=False)
                usage.DirectionSense, usage.OffsetFromReferenceLine = "NEGATIVE", -usage.OffsetFromReferenceLine
                before = [state(model.by_guid(g)) for g in guids]
                self.assertNotEqual(*before[0][1]["hi"])
                volume = [measure(model.by_guid(g))[0] for g in guids]
                room = model.by_type("IfcSpace")[0]
                area = quantity(room, "NetFloorArea")
                run(model, dict(UP, ids=guids))
                for g, v in zip(guids[2:], volume[2:]):
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(model.by_guid(g))), v, 4)
                brick = {round(box(p)[0][1], 3) for p in parts(model.by_guid(guids[0])) if material(p) == "Brick"}
                self.assertEqual(brick, {-0.142})  # to the right of its line now, where the plaster was
                self.assertEqual(rule_errors(model), [])
                run(model, {"tool": "delete_elements", "ids": [room.GlobalId], "confirm": True}, {"tool": "create_spaces", "storey": "Plan 1"})
                self.assertAlmostEqual(quantity(model.by_type("IfcSpace")[0], "NetFloorArea"), area, 6)
                run(model, {"tool": "parts_to_layers", "ids": guids})
                self.assertEqual(before, [state(model.by_guid(g)) for g in guids])

    def test_moved_and_copied_whole(self):
        model, w, _ = self.built()
        n, was = len(parts(w)), box(parts(w, "IfcCovering")[0])
        cs = run(model, {"tool": "transform_elements", "ids": [w.GlobalId], "dx": 1, "dy": 2}, {"tool": "copy_elements", "ids": [w.GlobalId], "dx": 0, "dy": 5})
        self.assertAlmostEqual(box(parts(w, "IfcCovering")[0])[0][1], was[0][1] + 2, 6)
        copy = next(x for x in model.by_type("IfcWall") if x != w)
        self.assertEqual(len(parts(copy)), n)
        self.assertAlmostEqual(box(parts(copy, "IfcCovering")[0])[0][1], was[0][1] + 7, 6)
        run(model, {"tool": "parts_to_layers", "ids": [copy.GlobalId, w.GlobalId]})
        self.assertEqual(state(copy)[1:4], state(w)[1:4])
        self.assertEqual(cs.errors if hasattr(cs, "errors") else [], [])

    def test_what_would_be_lost_is_told_first(self):
        model, w, _ = self.built()
        back = {"tool": "parts_to_layers", "ids": [w.GlobalId]}
        stud = next(p for p in parts(w, "IfcMember") if p.Name == "Stud")
        run(model, {"tool": "transform_elements", "ids": [stud.GlobalId], "dx": 0.05, "dy": 0})
        refused(self, model, "is not as the rules lay it", back)
        self.assertEqual(len(parts(w)), 26)
        run(model, {"tool": "transform_elements", "ids": [stud.GlobalId], "dx": -0.05, "dy": 0})
        plaster = parts(w, "IfcCovering")[0]
        run(model, {"tool": "set_properties", "ids": [plaster.GlobalId], "pset": "Pset_CoveringCommon", "properties": {"FireRating": "EI 30"}})
        refused(self, model, "properties (Pset_CoveringCommon) of", back)
        extra = {"tool": "create_element", "ifc_class": "IfcMember", "part_of": w.GlobalId, "storey": None, "at": [1, 0], "shape": {"profile": "rectangle", "x": 0.3, "y": 0.1, "depth": 1}}
        run(model, extra)
        refused(self, model, "none of the wall's layers", back)
        cs = run(model, dict(back, lose=True))
        self.assertTrue(any(n.startswith("lost with the parts: ") and "FireRating" not in n for n in cs.notes))
        self.assertEqual(parts(w), [])

    def test_refused_and_what_is_not(self):
        model, w, _ = self.built()
        for op in ({"tool": "edit_element", "id": w.GlobalId, "height": 3}, {"tool": "create_opening", "wall_id": w.GlobalId, "offset": 0.2, "width": 0.5, "height": 1, "sill": 0},
                   {"tool": "edit_element", "id": w.HasOpenings[0].RelatedOpeningElement.GlobalId, "width": 1}, {"tool": "transform_elements", "ids": [model.by_type("IfcWindow")[0].GlobalId], "dx": 0.1, "dy": 0},
                   {"tool": "edit_type", "id": el.get_type(w).GlobalId, "layers": [{"material": "Brick", "thickness": 0.285}]},
                   {"tool": "change_type", "ids": [w.GlobalId], "type": el.get_type(w).GlobalId},
                   {"tool": "create_wall_framing", "id": w.GlobalId}, {"tool": "split_wall", "id": w.GlobalId, "at": 2}):
            with self.subTest(op["tool"]):
                refused(self, model, "take it back to layers with parts_to_layers", op)
        refused(self, model, "is built up in parts already", dict(UP, ids=[w.GlobalId]))
        run(model, {"tool": "edit_element", "id": w.GlobalId, "name": "Outer"}, {"tool": "set_properties", "ids": [w.GlobalId], "pset": "Pset_WallCommon", "properties": {"FireRating": "EI 60"}},
            {"tool": "edit_element", "id": model.by_type("IfcWindow")[0].GlobalId, "name": "F1"})
        self.assertEqual(w.Name, "Outer")
        model = house("IFC4")
        cs = run(model, wall((0, 0), (4, 0)), TYPE, dict(layered((0, 9), (4, 9)), type="new-2", through=[2, 10]), dict(layered((0, 5), (4, 5)), type="new-2"))
        at = lambda n: cs.refs["new-%d" % n].GlobalId  # noqa: E731
        refused(self, model, "has no layers across it", dict(UP, ids=[at(1)]))
        refused(self, model, "layer 6", dict(UP, ids=[at(4)], layers=[{"layer": 6, "as": "none"}]))
        refused(self, model, "two rules", dict(UP, ids=[at(4)], layers=[{"layer": 1, "as": "none"}, {"layer": 1, "as": "sheet"}]))
        refused(self, model, "what the studs are of", dict(UP, ids=[at(4)], layers=[{"layer": 3, "as": "frame", "fill": True}]))
        refused(self, model, "goes with as: frame", dict(UP, ids=[at(4)], layers=[{"layer": 1, "as": "sheet", "spacing": 0.6}]))
        refused(self, model, "is no wall or slab that layers_to_parts built up", {"tool": "parts_to_layers", "ids": [at(4)]})
        run(model, {"tool": "create_wall_framing", "id": at(4), "layer": 3})
        refused(self, model, "has a frame drawn within it already", dict(UP, ids=[at(4)]))

    def test_a_wall_beside_it_and_a_standard_case(self):
        model, w, _ = self.built()
        was = [box(p) for p in parts(w)]
        cs = run(model, dict(wall((4, 0), (4, 5))), dict(wall((0, 0), (0, 5))), dict(wall((3.5, 0), (3.5, 5))))
        self.assertEqual(was, [box(p) for p in parts(w)])
        self.assertAlmostEqual(measure(cs.refs["new-3"])[0], 0.2 * 2.7 * (5 - 0.1425), 5)  # stops at the face of the wall that is built up
        run(model, {"tool": "parts_to_layers", "ids": [w.GlobalId]})
        model = house("IFC4")
        cs = run(model, TYPE, layered((0, 0), (4, 0)))
        w = cs.refs["new-2"]
        guid = w.GlobalId
        for r in w.IsTypedBy:
            model.remove(r)
        core._ChangeSet(model).reclass(w, "IfcWallStandardCase")
        cs = run(model, dict(UP, ids=[guid], layers=[{"layer": 1, "as": "none"}, {"layer": 3, "as": "frame"}]))
        w = model.by_guid(guid)
        self.assertEqual(w.is_a(), "IfcWall")
        self.assertTrue(any("is an IfcWall now" in n for n in cs.notes))
        self.assertEqual({material(p) for p in parts(w, "IfcMember")}, {"Mineral wool"})
        self.assertEqual(rule_errors(model), [])
        run(model, {"tool": "parts_to_layers", "ids": [guid]})
        self.assertEqual(state(model.by_guid(guid))[2][0], "IfcMaterialLayerSetUsage")

    def test_a_wall_that_leans(self):
        """Its layers lean with it, as wide at right angles to the faces as the type says, its window goes through them, and it comes back as it was."""
        rules = RULES[:2] + [{"layer": 3, "as": "insulation"}] + RULES[3:]
        for schema, unit, slant in [(s, "METRE", 15) for s in SCHEMAS] + [("IFC4", "MILLIMETRE", -10)]:
            with self.subTest(schema, unit=unit):
                model = house(schema)
                if unit == "MILLIMETRE":
                    run(model, {"tool": "set_units", "length": "mm", "convert": True})
                cs = run(model, TYPE, layered((0, 0), (4, 0), name="W", slant=slant), WINDOW)
                guid = cs.refs["new-2"].GlobalId
                w = model.by_guid(guid)
                compute(model, model.by_guid(guid))
                before, volume, spans, sizes = state(w), measure(w)[0], box(w), measured(w)
                self.assertAlmostEqual(sizes["NetVolume"], volume, 5)
                self.assertGreater(spans[1][1] - spans[0][1], 0.7)
                cs = run(model, dict(UP, ids=[guid], layers=rules))
                w = model.by_guid(guid)
                self.assertEqual({r.RepresentationIdentifier for r in w.Representation.Representations}, {"Axis", "FootPrint", "Reference"})
                self.assertEqual((state(w)[1], state(w)[2]), (before[1], None))
                self.assertEqual(collections(parts(w)), {"IfcCovering": 1, "IfcPlate": 5, "IfcBuildingElementPart": 2})
                self.assertAlmostEqual(sum(measure(p)[0] for p in parts(w)), volume, 5)
                self.assertEqual(rule_errors(model), [])
                compute(model, w, *parts(w))
                self.assertEqual({k: v for k, v in before[5].items() if "Volume" not in k}, state(w)[5])
                board = next(p for p in parts(w, "IfcPlate") if material(p) == "Wood fibre board")
                self.assertEqual(numbers({k: v for k, v in sizes.items() if "Volume" not in k}), numbers(measured(w)))
                got = measured(board)
                self.assertAlmostEqual(got["Width"], 0.012, 6)
                self.assertAlmostEqual(got["NetVolume"], measure(board)[0], 6)
                self.assertAlmostEqual(got["NetArea"], measure(board)[0] / 0.012, 4)
                if HAS_IFC5D:
                    self.assertAlmostEqual(quantity(board, "Width"), 12.0 if unit == "MILLIMETRE" else 0.012, 6)
                    self.assertAlmostEqual(quantity(board, "NetVolume"), got["NetVolume"], 6)
                run(model, {"tool": "transform_elements", "ids": [guid], "dx": 2, "dy": 1}, {"tool": "rotate_elements", "ids": [guid], "angle": 90, "about": [3, 1]})
                run(model, {"tool": "rotate_elements", "ids": [guid], "angle": -90, "about": [3, 1]}, {"tool": "transform_elements", "ids": [guid], "dx": -2, "dy": -1})
                run(model, {"tool": "parts_to_layers", "ids": [guid]})
                w = model.by_guid(guid)
                self.assertEqual(parts(w), [])
                self.assertAlmostEqual(measure(w)[0], volume, 6)
                compute(model, model.by_guid(guid))
                self.assertEqual(state(w)[:5], before[:5])
                self.assertEqual(numbers(measured(w)), numbers(sizes))
                self.assertEqual({k: round(v, 3) for k, v in state(w)[5].items()}, {k: round(v, 3) for k, v in before[5].items()})
                self.assertEqual(rule_errors(model), [])

    def test_what_a_leaning_wall_refuses(self):
        model = house("IFC4X3")
        w = run(model, TYPE, layered((0, 0), (4, 0), slant=15)).refs["new-2"]
        run(model, dict(UP, ids=[w.GlobalId], layers=[{"layer": 1, "as": "none"}]))
        for op in ({"tool": "edit_element", "id": w.GlobalId, "height": 3}, {"tool": "create_opening", "wall_id": w.GlobalId, "offset": 0.2, "width": 0.5, "height": 1, "sill": 0}):
            refused(self, model, "take it back to layers with parts_to_layers", op)
        self.assertEqual({p.ObjectType for p in parts(w)}, {"Gypsum", "Mineral wool", "Wood fibre board", "Brick"})
        going = parts(w)[0]
        run(model, {"tool": "transform_elements", "ids": [going.GlobalId], "dx": 0, "dy": 0.05})
        refused(self, model, "do not fill the layer as it was built", {"tool": "parts_to_layers", "ids": [w.GlobalId]})

    def test_a_wall_that_curves(self):
        """Its layers are rings of it, its sheets as wide along them as said, its window goes through them, and it comes back as it was, whichever way it runs."""
        rules = [{"layer": n, "as": "sheet"} for n in (1, 3, 4, 5)] + [{"layer": 2, "as": "sheet", "width": 1.2}]
        for schema, unit, bulge, face in (("IFC2X3", "METRE", 2, "left"), ("IFC4", "METRE", -2, "right"), ("IFC4", "MILLIMETRE", 2, "right"), ("IFC4X3", "METRE", -1, "left")):
            with self.subTest(schema, unit=unit, bulge=bulge, face=face):
                model = house(schema)
                if unit == "MILLIMETRE":
                    run(model, {"tool": "set_units", "length": "mm", "convert": True})
                far = [4, 0] if face == "left" else [0, 0]
                cs = run(model, TYPE, layered([4 - far[0], 0], far, name="W", through=[2, bulge]), WINDOW)
                guid = cs.refs["new-2"].GlobalId
                w = model.by_guid(guid)
                compute(model, model.by_guid(guid))
                before, volume, sizes = state(w), measure(w)[0], measured(w)
                net, long = sizes["NetVolume"], sizes["Length"]
                self.assertAlmostEqual(volume / net, 1.0, 2)  # the kernel draws an arc as chords
                cs = run(model, dict(UP, ids=[guid], layers=rules))
                w = model.by_guid(guid)
                self.assertEqual({r.RepresentationIdentifier for r in w.Representation.Representations}, {"Axis", "FootPrint", "Reference"})
                self.assertEqual((state(w)[1], state(w)[2]), (before[1], None))
                self.assertEqual(rule_errors(model), [])
                self.assertAlmostEqual(sum(measure(p)[0] for p in parts(w)) / volume, 1.0, 2)
                compute(model, w, *parts(w))
                self.assertEqual({k: v for k, v in before[5].items() if "Volume" not in k}, state(w)[5])
                self.assertEqual(numbers({k: v for k, v in sizes.items() if "Volume" not in k}), numbers(measured(w)))
                self.assertAlmostEqual(sum(measured(p)["NetVolume"] for p in parts(w)), net, 5)
                if HAS_IFC5D:
                    self.assertAlmostEqual(sum(quantity(p, "NetVolume") for p in parts(w)), net, 5)
                sheets = [p for p in parts(w) if material(p) == "Gypsum"]
                self.assertIn(len(sheets), (int(long / 1.2), int(long / 1.2) + 1, int(long / 1.2) + 2))
                widest = max(measured(p)["GrossArea"] for p in sheets)
                self.assertAlmostEqual(widest, 1.2 * before[1]["height"][0], 5)
                run(model, {"tool": "transform_elements", "ids": [guid], "dx": 2, "dy": 1}, {"tool": "rotate_elements", "ids": [guid], "angle": 90, "about": [3, 1]})
                run(model, {"tool": "rotate_elements", "ids": [guid], "angle": -90, "about": [3, 1]}, {"tool": "transform_elements", "ids": [guid], "dx": -2, "dy": -1})
                run(model, {"tool": "parts_to_layers", "ids": [guid]})
                w = model.by_guid(guid)
                self.assertEqual(parts(w), [])
                self.assertAlmostEqual(measure(w)[0], volume, 6)
                compute(model, model.by_guid(guid))
                self.assertEqual(state(w)[:5], before[:5])
                self.assertEqual(numbers(measured(w)), numbers(sizes))
                self.assertEqual({k: round(v, 3) for k, v in state(w)[5].items()}, {k: round(v, 3) for k, v in before[5].items()})
                self.assertEqual(rule_errors(model), [])

    def test_a_curved_wall_in_a_corner(self):
        """Joined to a straight wall in a mitre its layers end on the mitre; a part that has been moved is refused."""
        model = house("IFC4")
        cs = run(model, TYPE, layered([0, 0], [4, 0], through=[2, 1]), layered([4, 0], [4, 4]), {"tool": "join_walls", "ids": ["new-2", "new-3"], "join": "mitre"})
        self.up_and_back(model, cs.refs["new-2"])  # its mitre is cut off by a plane
        model = house("IFC4")
        cs = run(model, TYPE, layered([0, 0], [4, 0], through=[2, 1]), layered([4, 0], [7, 0]), {"tool": "join_walls", "ids": ["new-2", "new-3"], "join": "mitre"})
        w = cs.refs["new-2"]
        guid, was = w.GlobalId, state(w)
        form = core._ChangeSet(model).wall_form(w)
        self.assertNotAlmostEqual(*form["arc"]["to"], 3)
        compute(model, model.by_guid(guid))
        net = measured(w)["NetVolume"]
        run(model, dict(UP, ids=[guid], layers=[{"layer": n, "as": "sheet", "width": 0.6} for n in range(1, 6)]))
        compute(model, *parts(w))
        self.assertAlmostEqual(sum(measured(p)["NetVolume"] for p in parts(w)), net, 5)
        self.assertEqual(rule_errors(model), [])
        kept = model.to_string()
        run(model, {"tool": "parts_to_layers", "ids": [guid]})
        self.assertEqual(state(model.by_guid(guid))[1:4], was[1:4])
        model = ifcopenshell.file.from_string(kept)
        w = model.by_guid(guid)
        run(model, {"tool": "transform_elements", "ids": [parts(w)[2].GlobalId], "dx": 0, "dy": 0.002})
        refused(self, model, "do not fill the layer", {"tool": "parts_to_layers", "ids": [guid]})


    def up_and_back(self, model, w, rules=None, least=0.9, errors=()):
        """A wall built up in parts, each as large as its layer, and taken back to what it was; its studs lie within their layer beside what fills it."""
        rules = rules or RULES
        guid = w.GlobalId
        compute(model, w)
        before, volume, sizes = state(w), measure(w)[0], measured(w)
        run(model, dict(UP, ids=[guid], layers=rules))
        w = model.by_guid(guid)
        self.assertEqual({r.RepresentationIdentifier for r in w.Representation.Representations}, {"Axis", "FootPrint", "Reference"})
        self.assertEqual((state(w)[1], state(w)[2]), (before[1], None))
        self.assertEqual(rule_errors(model), list(errors))
        framed = [n for n, x in enumerate(rules) if x["as"] == "frame"]
        per = {}
        for p in parts(w):
            per[material(p)] = per.get(material(p), 0.0) + measure(p)[0]
        thick = sum(t for _, t in LAYERS)
        for name, t in LAYERS:
            full = volume * t / thick
            if name == "Mineral wool" and framed:
                self.assertLessEqual(per[name] + per["C24"], full * (1.0001 if before[1]["arc"] is None else 1.02))  # the outer layers of a curve are longer
                self.assertGreater(per[name] + per["C24"], full * least)
            elif before[1]["arc"] is None and not self.beveled(w):
                self.assertAlmostEqual(per[name] / full, 1.0, 3, name)
        self.assertAlmostEqual(sum(per.values()) / volume, 1.0, delta=0.08 if framed else 0.002)
        self.assertEqual(numbers({k: v for k, v in sizes.items() if "Volume" not in k}), numbers(measured(w)))
        for p in parts(w, "IfcPlate") + parts(w, "IfcCovering"):
            got = measured(p)
            self.assertAlmostEqual(got["NetArea"] * got["Width"] / measure(p)[0], 1.0, 2, p.Name)
        kept = model.to_string()
        run(model, {"tool": "parts_to_layers", "ids": [guid]})
        w = model.by_guid(guid)
        self.assertEqual(parts(w), [])
        self.assertAlmostEqual(measure(w)[0], volume, 6)
        compute(model, w)
        self.assertEqual(state(w)[:5], before[:5])
        self.assertEqual(numbers(measured(w)), numbers(sizes))
        self.assertEqual(rule_errors(model), list(errors))
        again = ifcopenshell.file.from_string(kept)
        w = again.by_guid(guid)
        for kind, word in (("IfcMember", "is not as the rules lay it"), ("IfcPlate", "")):
            moved = [p for p in parts(w, kind) if p.Name != "End stud"]
            if moved and word:
                run(again, {"tool": "transform_elements", "ids": [moved[len(moved) // 2].GlobalId], "dx": 0.03, "dy": 0})
                refused(self, again, word, {"tool": "parts_to_layers", "ids": [guid]})
        return ifcopenshell.file.from_string(kept)

    @staticmethod
    def beveled(w):
        return any(abs(n[1]) > 1e-6 for _, n in core._ChangeSet(w.file).kept_form(w)["roofs"] + core._ChangeSet(w.file).kept_form(w)["ends"])

    def test_studs_in_a_wall_that_leans(self):
        for schema, slant, unit in (("IFC2X3", 15, "METRE"), ("IFC4", -10, "MILLIMETRE"), ("IFC4X3", 5, "METRE")):
            with self.subTest(schema, slant=slant):
                model = house(schema)
                if unit == "MILLIMETRE":
                    run(model, {"tool": "set_units", "length": "mm", "convert": True})
                w = run(model, TYPE, layered((0, 0), (4, 0), name="W", slant=slant), WINDOW).refs["new-2"]
                self.up_and_back(model, w)

    def test_studs_in_a_wall_that_curves(self):
        for schema, bulge, unit in (("IFC2X3", 1, "METRE"), ("IFC4", -1, "MILLIMETRE"), ("IFC4X3", 0.5, "METRE")):
            with self.subTest(schema, bulge=bulge):
                model = house(schema)
                if unit == "MILLIMETRE":
                    run(model, {"tool": "set_units", "length": "mm", "convert": True})
                w = run(model, TYPE, layered((0, 0), (4, 0), name="W", through=[2, bulge]), WINDOW).refs["new-2"]
                self.up_and_back(model, w)

    ROOF = {"tool": "create_roof", "storey": "Plan 1", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "shape": "gable", "pitch": 30, "thickness": 0.2, "ridge": "x", "overhang": 0.3, "base": 2.5}

    def test_walls_under_a_roof(self):
        """A gable's layers follow both slopes, one under the eaves is cut along its slope, and one that curves is cut by a plane."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                cs = run(model, TYPE, layered((0, 0), (0, 6)), layered((0, 0), (8, 0)), self.ROOF, dict(WINDOW, wall_id="new-2"), {"tool": "extend_walls", "ids": ["new-2", "new-3"], "to": "new-4"})
                gable, eaves = cs.refs["new-2"], cs.refs["new-3"]
                kept = self.up_and_back(model, gable)
                w = kept.by_guid(gable.GlobalId)
                boards = [p for p in parts(w, "IfcPlate")]
                self.assertEqual({r.RepresentationType for p in boards for r in p.Representation.Representations}, {"SweptSolid"})
                self.assertGreater(max(box(p)[1][2] for p in boards), 3.5)
                self.up_and_back(model, eaves, least=0.85)
        model = house("IFC4")
        c = 4 * 0.5 ** 0.5
        w = run(model, TYPE, layered((4, 0), (0, 4), through=[c, c])).refs["new-2"]
        cut = core.ChangeSet(model)
        n = [0.1, 0.1, (1.0 - 0.02) ** 0.5]
        cut.set_wall_planes(cut.wall_form(w), roofs=[([0.0, 0.0, cut.u(2.9)], n)])
        self.up_and_back(model, w, least=0.8)

    def test_walls_with_slanting_ends(self):
        """Leaning walls in a mitre have their ends cut by a plane each, and so have the layers that reach it."""
        for schema, slant in (("IFC2X3", 12), ("IFC4", -12), ("IFC4X3", 20)):
            with self.subTest(schema, slant=slant):
                model = house(schema)
                cs = run(model, TYPE, layered((0, 0), (6, 0), slant=slant), layered((6, 0), (6, 5), slant=slant), {"tool": "join_walls", "ids": ["new-2", "new-3"], "join": "mitre"})
                self.assertTrue(core._ChangeSet(model).wall_form(cs.refs["new-2"])["ends"])
                self.up_and_back(model, cs.refs["new-2"], least=0.8)
                self.up_and_back(model, cs.refs["new-3"], least=0.8)


def collections(items):
    out = {}
    for e in items:
        out[e.is_a()] = out.get(e.is_a(), 0) + 1
    return out


if __name__ == "__main__":
    unittest.main()
