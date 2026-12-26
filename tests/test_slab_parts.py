# SPDX-License-Identifier: AGPL-3.0-or-later
"""Slabs of layers, of floors and of roofs, built up in parts and taken back to layers, 1.138.0."""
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
from test_layer_parts import collections, material, parts  # noqa: E402
from test_shapes import SCHEMAS, house, quantity, run  # noqa: E402
from test_stairs import refused  # noqa: E402

LAYERS = [("Oak", 0.022), ("Chipboard", 0.022), ("Mineral wool", 0.22), ("Gypsum", 0.013)]
THICK = sum(t for _, t in LAYERS)
TYPE = {"tool": "define_type", "kind": "slab", "name": "MB1", "layers": [{"material": m, "thickness": t} for m, t in LAYERS]}
ROOF_TYPE = {"tool": "define_type", "kind": "roof", "name": "YT1", "layers": [{"material": m, "thickness": t} for m, t in reversed(LAYERS)]}
FRAME = {"layer": 3, "as": "frame", "fill": True, "material": "C24", "material_category": "wood"}
RULES = [{"layer": 1, "as": "cladding"}, {"layer": 2, "as": "sheet", "width": 1.2}, FRAME, {"layer": 4, "as": "cladding"}]
ROOF_RULES = RULES  # a roof's slabs have the layers of its type from below, the innermost first
FLOOR = [[0, 0], [6, 0], [6, 4], [0, 4]]
ELL = [[0, 0], [6, 0], [6, 2], [3, 2], [3, 5], [0, 5]]
HOLE = {"tool": "create_slab_opening", "slab_id": "new-2", "at": [2, 1], "width": 1.5, "length": 1}


def slab(outline=FLOOR, **more):
    return dict({"tool": "create_slab", "storey": "Plan 1", "outline": outline, "thickness": None, "type": "new-1", "name": "B"}, **more)


def state(e):
    """What a slab is that has to come back: its solid, usage, openings, representations and quantities, in metres."""
    s = ifcopenshell.util.unit.calculate_unit_scale(e.file)
    rep = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
    solid = rep.Items[0]
    usage = el.get_material(e, should_inherit=False)
    usage = (usage.is_a(), usage.ForLayerSet.id(), usage.LayerSetDirection, usage.DirectionSense, round(usage.OffsetFromReferenceLine * s, 6))
    reps = [(r.RepresentationIdentifier, r.RepresentationType, r.ContextOfItems.ContextIdentifier, [i.id() for i in r.Items]) for r in e.Representation.Representations]
    numbers = {k: round(v, 5) for k, v in el.get_psets(e, qtos_only=True).get("Qto_SlabBaseQuantities", {}).items() if k != "id"}
    return e.GlobalId, solid.get_info(recursive=True), usage, reps, [r.RelatedOpeningElement.GlobalId for r in e.HasOpenings], numbers, round(measure(e)[0], 6)


class SlabPartsTest(unittest.TestCase):
    def built(self, schema="IFC4", *more, rules=RULES, ops=None, unit=None):
        model = house(schema)
        if unit:
            run(model, {"tool": "set_units", "length": unit, "convert": True})
        cs = run(model, *(ops or [TYPE, slab(), HOLE]))
        guid = cs.refs["new-2"].GlobalId
        before, errors = state(model.by_guid(guid)), rule_errors(model)
        cs = run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": rules}, *more)
        return model, model.by_guid(guid), cs, before, errors

    def test_falls_toward_drains(self):
        """Each layer of a slab that falls toward its drains follows its top, as thick as the type says, and the slab comes back as it was; joists and strips are refused (1.155.0)."""
        rules = [{"layer": 1, "as": "membrane"}, {"layer": 2, "as": "sheet"}, {"layer": 3, "as": "insulation"}, {"layer": 4, "as": "cladding"}]
        for schema in SCHEMAS:
            for drains, holes, unit in (([[1.5, 2], [4.5, 2]], None, None), ([[3, 1]], [[[4, 2.5], [5, 2.5], [5, 3.5], [4, 3.5]]], "mm")):
                with self.subTest(schema, unit=unit):
                    falls = {"drains": drains, "fall": 1.5, "underside": "parallel"}
                    model = house(schema)
                    if unit:
                        run(model, {"tool": "set_units", "length": unit, "convert": True})
                    guid = run(model, TYPE, slab(falls=falls), *([] if holes else [HOLE])).refs["new-2"].GlobalId
                    if holes:  # in the profile itself, as another program may draw them
                        cs, rep = core.ChangeSet(model), next(r for r in model.by_guid(guid).Representation.Representations if r.RepresentationIdentifier == "Body")
                        rep.Items = [cs.fall_solid(falls, FLOOR, THICK, holes)[0]]
                        run(model, {"tool": "edit_element", "id": guid, "name": "Deck"})  # measured anew
                    before, errors = state(model.by_guid(guid)), rule_errors(model)
                    run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": rules})
                    e = model.by_guid(guid)
                    volume, net = before[-1], before[-1] / THICK
                    self.assertEqual(rule_errors(model), errors)
                    self.assertEqual(len(parts(e)), 4)
                    for p in parts(e):
                        thick = dict(LAYERS)[material(p)]
                        self.assertAlmostEqual(measure(p)[0], net * thick, 5, material(p))
                        if not p.is_a("IfcBuildingElementPart"):
                            values = core._ChangeSet(model).built_quantities(p)[1]
                            self.assertAlmostEqual(values["Width"][1], thick, 6)
                            self.assertAlmostEqual(values["NetArea"][1], net, 4)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), volume, 5)
                    self.assertAlmostEqual(max(box(p)[1][2] for p in parts(e)), 0.0, 6)
                    kept = model.to_string()
                    self.back(model, e, before, errors)
                    model = ifcopenshell.file.from_string(kept)
                    e = model.by_guid(e.GlobalId)
                    run(model, {"tool": "transform_elements", "ids": [parts(e)[1].GlobalId], "dx": 0.01, "dy": 0})
                    refused(self, model, "would be lost", {"tool": "parts_to_layers", "ids": [e.GlobalId]})
        model = house("IFC4")
        guid = run(model, TYPE, slab(falls={"drains": [[3, 2]], "fall": 1.5, "underside": "parallel"})).refs["new-2"].GlobalId
        refused(self, model, "falls toward drains, so its layers bend", {"tool": "layers_to_parts", "ids": [guid], "layers": RULES})
        refused(self, model, "falls toward drains, so its layers bend", {"tool": "layers_to_parts", "ids": [guid], "layers": [FRAME]})

    def test_falls_over_a_level_underside(self):
        """The layer with taper takes up the fall: those over it follow the top, those under it are level, together they are the slab, and it comes back as it was (P-2954, 1.156.0)."""
        falls = {"drains": [[1.5, 2], [4.5, 2]], "fall": 1.5, "underside": "level"}
        for schema in SCHEMAS:
            for holes, unit, taper in ((None, None, 3), ([[[4, 2.5], [5, 2.5], [5, 3.5], [4, 3.5]]], "mm", 3), (None, "mm", 3)):
                with self.subTest(schema, unit=unit, holes=bool(holes)):
                    model = house(schema)
                    if unit:
                        run(model, {"tool": "set_units", "length": unit, "convert": True})
                    cs = run(model, TYPE, slab(falls=falls), *([] if holes else [HOLE]))
                    guid = cs.refs["new-2"].GlobalId
                    self.assertTrue(any("no layer set usage" in n for n in cs.notes), cs.notes)
                    if holes:
                        cs, rep = core.ChangeSet(model), next(r for r in model.by_guid(guid).Representation.Representations if r.RepresentationIdentifier == "Body")
                        rep.Items = [cs.fall_solid(falls, FLOOR, THICK, holes)[0]]
                        run(model, {"tool": "edit_element", "id": guid, "name": "Deck"})
                    e = model.by_guid(guid)
                    self.assertIsNone(el.get_material(e, should_inherit=False))
                    before, errors = self.uneven(e), rule_errors(model)
                    rules = [{"layer": 1, "as": "membrane"}, {"layer": 2, "as": "sheet"}, {"layer": taper, "as": "sheet", "taper": True}, {"layer": 4, "as": "cladding"}]
                    run(model, {"tool": "layers_to_parts", "ids": [guid], "layers": rules})
                    e = model.by_guid(guid)
                    self.assertEqual(rule_errors(model), errors)
                    self.assertEqual(len(parts(e)), 4)
                    net = 24 - (1.0 if holes else 1.5)
                    for p in parts(e):
                        name, volume, values = material(p), measure(p)[0], core._ChangeSet(model).built_quantities(p)[1]
                        self.assertAlmostEqual(values["NetArea"][1], net, 4, name)
                        low, high = box(p)
                        if name == "Mineral wool":
                            self.assertLess(volume, net * 0.22 - 0.1)
                            self.assertNotIn("Width", values)
                            self.assertAlmostEqual(values["NetVolume"][1], volume, 4)
                            self.assertAlmostEqual(low[2], -THICK + 0.013, 6)
                            self.assertAlmostEqual(high[2], -0.044, 6)
                            continue
                        self.assertAlmostEqual(volume, net * dict(LAYERS)[name], 5, name)
                        self.assertAlmostEqual(values["Width"][1], dict(LAYERS)[name], 6)
                        if name == "Gypsum":
                            self.assertAlmostEqual(high[2] - low[2], 0.013, 6)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), before[-1], 5)
                    kept = model.to_string()
                    run(model, {"tool": "parts_to_layers", "ids": [guid]})
                    self.assertEqual(before, self.uneven(model.by_guid(guid)))
                    self.assertEqual((parts(model.by_guid(guid)), rule_errors(model)), ([], errors))
                    model = ifcopenshell.file.from_string(kept)
                    run(model, {"tool": "transform_elements", "ids": [next(p for p in parts(model.by_guid(guid)) if material(p) == "Mineral wool").GlobalId], "dx": 0, "dy": 0, "dz": -0.005})
                    refused(self, model, "would be lost", {"tool": "parts_to_layers", "ids": [guid]})

    def uneven(self, e):
        rep = next(r for r in e.Representation.Representations if r.RepresentationIdentifier == "Body")
        return e.GlobalId, rep.Items[0].get_info(recursive=True), rep.RepresentationType, el.get_material(e, should_inherit=False), [r.RelatedOpeningElement.GlobalId for r in e.HasOpenings], round(measure(e)[0], 6)

    def test_a_level_underside_and_its_type(self):
        """Which layer takes up the fall has to be said, and must be thick enough; the usage goes and comes with the form (P-2954, 1.156.0)."""
        level, model = {"drains": [[3, 2]], "fall": 1.5, "underside": "level"}, house("IFC4")
        guid = run(model, TYPE, slab(falls=level)).refs["new-2"].GlobalId
        whole = [{"layer": n, "as": "solid"} for n in (1, 2, 3, 4)]
        build = lambda rules, of=guid: {"tool": "layers_to_parts", "ids": [of], "layers": rules}  # noqa: E731
        refused(self, model, "only that, taper true", build(whole))
        refused(self, model, "only that, taper true", build([dict(r, taper=r["layer"] in (2, 3)) for r in whole]))
        refused(self, model, "cannot take up the fall", build([dict(r, taper=r["layer"] == 1) for r in whole]))
        refused(self, model, "its layers bend", build([dict(FRAME, taper=True)]))
        usage = lambda: el.get_material(model.by_guid(guid), should_inherit=False)  # noqa: E731
        run(model, {"tool": "edit_element", "id": guid, "falls": dict(level, underside="parallel")})
        self.assertEqual(usage().is_a(), "IfcMaterialLayerSetUsage")
        refused(self, model, "taper goes with a slab", build([dict(r, taper=r["layer"] == 3) for r in whole]))
        run(model, {"tool": "edit_element", "id": guid, "falls": level})
        self.assertIsNone(usage())
        self.assertIsNotNone(el.get_type(model.by_guid(guid)))
        run(model, {"tool": "edit_element", "id": guid, "level": True})
        self.assertEqual(usage().is_a(), "IfcMaterialLayerSetUsage")
        self.assertEqual(rule_errors(model), [])

    def back(self, model, e, before, errors):
        guid = e.GlobalId
        run(model, {"tool": "parts_to_layers", "ids": [guid]})
        self.assertEqual(before, state(model.by_guid(guid)))
        self.assertEqual(parts(model.by_guid(guid)), [])
        self.assertEqual(rule_errors(model), errors)

    def test_there_and_back(self):
        for schema in SCHEMAS:
            for unit in (None, "mm"):
                with self.subTest(schema, unit=unit):
                    model, e, _, before, errors = self.built(schema, unit=unit)
                    names = {r.RepresentationIdentifier for r in e.Representation.Representations}
                    self.assertEqual(names, {"Reference", "FootPrint"})
                    self.assertIsNone(el.get_material(e, should_inherit=False))
                    self.assertEqual({k: v for k, v in before[5].items() if "Volume" not in k},
                                     {k: round(v, 5) for k, v in el.get_psets(e, qtos_only=True)["Qto_SlabBaseQuantities"].items() if k != "id"})
                    self.assertEqual(rule_errors(model), errors)
                    net = 24 - 1.5
                    per = {}
                    for p in parts(e):
                        per[material(p)] = per.get(material(p), 0.0) + measure(p)[0]
                    for name, thick in LAYERS:
                        self.assertAlmostEqual(per[name] + (per["C24"] if name == "Mineral wool" else 0.0), net * thick, 4, name)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), before[6], 4)
                    self.back(model, e, before, errors)

    def test_what_the_parts_are(self):
        model, e, cs, _, _ = self.built()
        joists = parts(e, "IfcBeam")
        self.assertEqual({(p.PredefinedType, material(p)) for p in joists}, {("JOIST", "C24")})
        # joists across the shorter side at 0.6 m; two along its short edges, two rims, two trimmers and two headers round the hole
        self.assertEqual(collections_by_name(joists), {"Edge joist": 2, "Rim joist": 2, "Trimmer": 2, "Header": 2, "Joist": 9 + 2})
        self.assertEqual(sorted((p.PredefinedType, p.Name) for p in parts(e, "IfcCovering")), [("CEILING", "Gypsum"), ("FLOORING", "Oak")])
        self.assertEqual(sorted(p.Name for p in parts(e, "IfcPlate")), ["Chipboard 1", "Chipboard 2", "Chipboard 3", "Chipboard 4"])
        self.assertEqual([p.PredefinedType for p in parts(e, "IfcBuildingElementPart")], ["INSULATION"])
        top = max(z for p in parts(e) for *_, z in measure(p)[1])
        oak = next(p for p in parts(e) if material(p) == "Oak")
        self.assertAlmostEqual(max(v[2] for v in measure(oak)[1]), top, 6)  # the first layer is uppermost
        for p in joists + parts(e, "IfcPlate"):
            self.assertAlmostEqual(quantity(p, "NetVolume"), measure(p)[0], 6, p.Name)
        whole = next(p for p in joists if p.Name == "Trimmer")
        self.assertAlmostEqual(quantity(whole, "Length"), 4 - 2 * 0.045, 6)
        self.assertAlmostEqual(quantity(oak, "NetArea"), 22.5, 6)
        self.assertAlmostEqual(quantity(e, "NetArea"), 22.5, 6)
        self.assertIsNone(quantity(e, "NetVolume"))
        self.assertTrue(any("is built up in" in n and "parts_to_layers takes it back" in n for n in cs.notes))
        copy, told = core.to_view(model)[:2]
        self.assertAlmostEqual(sum(measure(p)[0] for p in parts(copy.by_guid(e.GlobalId))), 22.5 * THICK, 4)
        self.assertIsNone(quantity(copy.by_guid(e.GlobalId), "NetVolume"))
        if importlib.util.find_spec("ifc5d"):  # what measures needs it; the rest does not
            run(model, {"tool": "compute_quantities", "ids": [e.id()] + [p.id() for p in parts(e)]})
            self.assertAlmostEqual(quantity(oak, "NetArea"), 22.5, 6)
            self.assertIsNone(quantity(e, "NetVolume"))
        # no two members lie in each other
        areas = [measure(p)[0] for p in joists]
        fill = measure(parts(e, "IfcBuildingElementPart")[0])[0]
        self.assertAlmostEqual(sum(areas) + fill, 22.5 * 0.22, 4)

    def test_measured_whole_or_by_its_parts(self):
        if not importlib.util.find_spec("ifc5d"):
            self.skipTest("measuring needs ifc5d")
        import ifcopenshell.api.aggregate
        model = house("IFC4")
        run(model, slab(type=None, thickness=0.2), slab([[0, 0], [1, 0], [1, 1], [0, 1]], type=None, thickness=0.2, name="part"))
        whole, part = model.by_type("IfcSlab")
        ifcopenshell.api.aggregate.assign_object(model, products=[part], relating_object=whole)
        facade = {"tool": "create_element", "ifc_class": "IfcCurtainWall", "name": "F1", "curtain": {"start": [1, 12], "end": [1, 18], "height": 3, "base": 0.5, "bays": 3, "rows": 2}}
        run(model, facade, {"tool": "compute_quantities", "ids": None})
        self.assertAlmostEqual(quantity(whole, "NetVolume"), 24 * 0.2, 6)  # it has a body of its own beside its part
        self.assertAlmostEqual(quantity(part, "NetVolume"), 0.2, 6)
        front = model.by_type("IfcCurtainWall")[0]
        self.assertIsNone(quantity(front, "NetVolume"))
        self.assertTrue(all(quantity(p, "NetVolume") for p in parts(front, "IfcMember")))

    def test_shapes_and_directions(self):
        cases = {"inner corner": ([TYPE, slab(ELL)], RULES), "turned": ([TYPE, slab([[0, 0], [4, 3], [1, 7], [-3, 4]])], RULES), "skewed": ([TYPE, slab([[0, 0], [6, 0], [7, 4], [0, 3]])], RULES),
                 "other way": ([TYPE, slab()], [dict(FRAME, direction=0), {"layer": 2, "as": "sheet"}]),
                 "round hole": ([TYPE, slab(), {"tool": "create_slab_opening", "slab_id": "new-2", "at": [3, 2.1], "diameter": 0.8}], RULES),  # not touching the joint between two sheets, which the geometry kernel leaves uncut
                 "recess": ([TYPE, slab(), dict(HOLE, depth=0.1)], RULES),
                 "sloping": ([TYPE, slab(slope={"direction": 90, "angle": 10}), HOLE], RULES),
                 "curved": ([TYPE, slab([[0, 0], [4, 0], [4, 4, 2, 6], [0, 4]])], [{"layer": 3, "as": "insulation"}])}
        for schema in SCHEMAS:
            for name, (ops, rules) in cases.items():
                with self.subTest(schema, case=name):
                    model, e, _, before, errors = self.built(schema, ops=ops, rules=rules)
                    self.assertEqual(rule_errors(model), errors)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), before[6], 4)
                    for p in parts(e, "IfcBeam") + parts(e, "IfcMember") + parts(e, "IfcPlate"):
                        if name != "sloping" or not p.is_a("IfcPlate"):
                            self.assertAlmostEqual(quantity(p, "NetVolume"), measure(p)[0], 4 if name == "round hole" else 5, p.Name)  # the kernel measures a circle by its chords
                    if name == "other way":
                        self.assertAlmostEqual(max(quantity(p, "Length") for p in parts(e, "IfcBeam") if p.Name == "Joist"), 6 - 2 * 0.045, 6)
                    self.back(model, e, before, errors)

    def test_a_roof(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model = house(schema)
                run(model, ROOF_TYPE, {"tool": "create_roof", "storey": "Plan 1", "shape": "gable", "outline": [[0, 0], [8, 0], [8, 6], [0, 6]], "pitch": 30, "overhang": 0.4, "thickness": None, "base": 3, "type": "new-1"})
                roof = model.by_type("IfcRoof")[0]
                refused(self, model, "has its layers in its slabs", {"tool": "layers_to_parts", "ids": [roof.GlobalId], "layers": ROOF_RULES})
                slabs = [x.GlobalId for x in model.by_type("IfcSlab")]
                self.assertEqual(len(slabs), 2)
                before, errors = [state(model.by_guid(g)) for g in slabs], rule_errors(model)
                run(model, {"tool": "layers_to_parts", "ids": slabs, "layers": ROOF_RULES})
                self.assertEqual(rule_errors(model), errors)
                for g, was in zip(slabs, before):
                    e = model.by_guid(g)
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(e)), was[6], 4)
                    self.assertIn("Rafter", {p.Name for p in parts(e, "IfcMember")})
                    if schema != "IFC2X3":
                        self.assertEqual({p.PredefinedType for p in parts(e, "IfcCovering")}, {"CEILING", "ROOFING"})
                refused(self, model, "take it back to layers with parts_to_layers", {"tool": "edit_element", "id": roof.GlobalId, "pitch": 40})
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "base": 3.5})
                run(model, {"tool": "edit_element", "id": roof.GlobalId, "base": 3})
                run(model, {"tool": "parts_to_layers", "ids": slabs})
                self.assertEqual(before, [state(model.by_guid(g)) for g in slabs])

    def test_moved_and_copied_whole(self):
        model, e, _, _, _ = self.built()
        n, was = len(parts(e)), box(parts(e, "IfcPlate")[0])
        run(model, {"tool": "transform_elements", "ids": [e.GlobalId], "dx": 1, "dy": 2}, {"tool": "copy_elements", "ids": [e.GlobalId], "dx": 0, "dy": 9})
        self.assertAlmostEqual(box(parts(e, "IfcPlate")[0])[0][1], was[0][1] + 2, 6)
        copy = next(x for x in model.by_type("IfcSlab") if x != e)
        self.assertEqual(len(parts(copy)), n)
        run(model, {"tool": "parts_to_layers", "ids": [copy.GlobalId, e.GlobalId]})
        self.assertEqual(state(copy)[5:], state(e)[5:])

    def test_the_room_over_it_keeps_its_floor(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                sides = [([0, 0], [6, 0]), ([6, 0], [6, 4]), ([6, 4], [0, 4]), ([0, 4], [0, 0])]
                walls = [{"tool": "create_wall", "storey": "Plan 1", "start": a, "end": b, "thickness": 0.2, "height": 2.7, "name": "W"} for a, b in sides]
                model, e, _, _, _ = self.built(schema, ops=[TYPE, slab([[-0.1, -0.1], [6.1, -0.1], [6.1, 4.1], [-0.1, 4.1]])] + walls)
                run(model, {"tool": "create_spaces", "storey": "Plan 1"})
                room = model.by_type("IfcSpace")[0]
                self.assertIn(e, [b.RelatedBuildingElement for b in room.BoundedBy])
                self.assertFalse({p.id() for p in parts(e)} & {b.RelatedBuildingElement.id() for b in room.BoundedBy if b.RelatedBuildingElement is not None})

    def test_what_would_be_lost_is_told_first(self):
        model, e, _, _, _ = self.built()
        back = {"tool": "parts_to_layers", "ids": [e.GlobalId]}
        joist = next(p for p in parts(e, "IfcBeam") if p.Name == "Joist")
        run(model, {"tool": "transform_elements", "ids": [joist.GlobalId], "dx": 0.05, "dy": 0})
        refused(self, model, "is not as the rules lay it", back)
        run(model, {"tool": "transform_elements", "ids": [joist.GlobalId], "dx": -0.05, "dy": 0})
        oak = next(p for p in parts(e) if material(p) == "Oak")
        run(model, {"tool": "set_properties", "ids": [oak.GlobalId], "pset": "Pset_CoveringCommon", "properties": {"FireRating": "EI 30"}})
        refused(self, model, "properties (Pset_CoveringCommon) of", back)
        cs = run(model, dict(back, lose=True))
        self.assertTrue(any(n.startswith("lost with the parts: ") for n in cs.notes))
        self.assertEqual(parts(e), [])

    def test_refused_and_what_is_not(self):
        model, e, _, _, _ = self.built()
        opening = e.HasOpenings[0].RelatedOpeningElement
        g = e.GlobalId
        for op in ({"tool": "edit_element", "id": g, "outline": FLOOR}, {"tool": "edit_element", "id": g, "slope": {"direction": 0, "angle": 5}}, dict(HOLE, slab_id=g, at=[0.5, 0.5], width=0.5),
                   {"tool": "edit_element", "id": opening.GlobalId, "outline": [[2, 1], [3, 1], [3, 2]]}, {"tool": "transform_elements", "ids": [opening.GlobalId], "dx": 0.1, "dy": 0},
                   {"tool": "edit_type", "id": el.get_type(e).GlobalId, "layers": [{"material": "Oak", "thickness": 0.2}]}, {"tool": "change_type", "ids": [g], "type": el.get_type(e).GlobalId},
                   {"tool": "split_slab", "id": g, "line": [[3, -1], [3, 9]]}, {"tool": "mirror_elements", "ids": [g], "start": [0, 0], "end": [0, 1]}):
            with self.subTest(op["tool"]):
                refused(self, model, "take it back to layers with parts_to_layers", op)
        up = lambda ids, rules=RULES: {"tool": "layers_to_parts", "ids": ids, "layers": rules}  # noqa: E731
        refused(self, model, "is built up in parts already", up([g]))
        run(model, {"tool": "edit_element", "id": g, "name": "Floor", "top": 0.1}, {"tool": "set_properties", "ids": [g], "pset": "Pset_SlabCommon", "properties": {"FireRating": "REI 60"}})
        self.assertEqual(e.Name, "Floor")
        model = house("IFC4")
        cs = run(model, TYPE, slab(), slab(thickness=0.2, type=None), slab([[0, 0], [4, 0], [4, 4, 2, 6], [0, 4]]), slab(slope={"direction": 90, "angle": 10}))
        at = lambda n: cs.refs["new-%d" % n].GlobalId  # noqa: E731
        refused(self, model, "has no layers through it", up([at(3)]))
        refused(self, model, "has a curved edge", up([at(4)]))
        refused(self, model, "slopes, and its rafters run up", up([at(5)], [dict(FRAME, direction=0)]))
        refused(self, model, "goes with a wall's studs", up([at(2)], [dict(FRAME, top_plates=2)]))
        refused(self, model, "layer 6", up([at(2)], [{"layer": 6, "as": "none"}]))
        refused(self, model, "is no wall or slab that layers_to_parts built up", {"tool": "parts_to_layers", "ids": [at(2)]})


def collections_by_name(items):
    out = {}
    for e in items:
        out[e.Name] = out.get(e.Name, 0) + 1
    return out


if __name__ == "__main__":
    unittest.main()
