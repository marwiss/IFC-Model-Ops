# SPDX-License-Identifier: AGPL-3.0-or-later
"""The parametric form of a door or window type divided into frame, leaf or sash, glass, handle and threshold, and taken back (P-2641, 1.137.0)."""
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
import ifcopenshell.validate  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_framing import box, measure  # noqa: E402
from test_parts import wall  # noqa: E402
from test_shapes import house, run  # noqa: E402
from test_stairs import refused  # noqa: E402

DOOR = {"tool": "define_type", "kind": "door", "name": "D", "layers": [], "width": 0.9, "height": 2.1, "lining_depth": 0.08, "lining_thickness": 0.06, "material": "Pine", "material_category": "wood"}
WINDOW = {"tool": "define_type", "kind": "window", "name": "W", "layers": [], "width": 1.2, "height": 1.4, "lining_depth": 0.1, "material": "Pine", "material_category": "wood"}
NAMES = {"door": ["Frame", "Leaf", "Handle", "Threshold"], "window": ["Frame", "Sash", "Glass"]}

LIGHT = dict(DOOR, height=2.6, transom_offset=2.1)
CASED = dict(DOOR, casing_thickness=0.08)
TWO_LEAVES = dict(DOOR, operation="DOUBLE_DOOR_SINGLE_SWING", width=1.6)


def _n(e):
    return e.Name


def named(define):
    """The names of the parts a type of such a step is divided into."""
    out = [n for n in NAMES[define["kind"]] if n != "Threshold" or define.get("threshold_thickness") != 0]
    out += ["Sash", "Glass"] if define.get("transom_offset") else []
    out += ["Casing 1", "Casing 2"] if define.get("casing_thickness") else []
    panes = {"D": 2, "T": 3}.get(define.get("partitioning", "S")[0]) or (2 if define.get("operation", "").startswith("DOUBLE_DOOR") else 1)
    return out if panes == 1 else [x for n in out for x in ([n + " %d" % (k + 1) for k in range(panes)] if n in ("Leaf", "Handle", "Sash", "Glass") else [n])]


def hole(offset, **more):
    return dict({"tool": "create_opening", "wall_id": "new-1", "offset": offset, "type": "new-2"}, **more)


def model_of(define, schema="IFC4X3", unit="METRE", count=2):
    model = house(schema)
    if unit != "METRE":  # so that what is made is drawn in millimetres, not converted
        next(u for u in model.by_type("IfcUnitAssignment")[0].Units if getattr(u, "UnitType", None) == "LENGTHUNIT").Prefix = "MILLI"
    later = {k: define[k] for k in ("lining_thickness", "frame_depth") if k in define}  # what define_type has no field for
    first = {k: v for k, v in define.items() if k not in later}
    run(model, wall((0, 0), (8, 0)), first, *([dict(later, tool="edit_fill_type", type="new-2")] if later else []), *(hole(1 + 2 * i, side="right" if i else "left", **({"sill": 0.9} if define["kind"] == "window" else {})) for i in range(count)))
    cls = "IfcDoor" if define["kind"] == "door" else "IfcWindow"
    return model, model.by_type(cls + "Type")[0], list(model.by_type(cls))


def split(model, t, **more):
    return run(model, dict({"tool": "fill_to_parts", "type": t.GlobalId}, **more))


def back(model, t, **more):
    return run(model, dict({"tool": "parts_to_fill", "type": t.GlobalId}, **more))


def parts(e):
    return core.ChangeSet.own_parts(e)


def drawn(t):
    """The items of a type's body as numbers, in metres."""
    s = ifcopenshell.util.unit.calculate_unit_scale(t.file)
    return [(core.ChangeSet.solid_numbers(i)[0], [round(v * s, 6) + 0.0 for v in core.ChangeSet.solid_numbers(i)[1]]) for i in t.RepresentationMaps[0].MappedRepresentation.Items]


def outer(found):
    return [round(min(b[0][k] for b in found), 4) for k in range(3)] + [round(max(b[1][k] for b in found), 4) for k in range(3)]


class FillPartsTest(unittest.TestCase):
    def valid(self, model):
        self.assertEqual(rule_errors(model), [])
        log = ifcopenshell.validate.json_logger()
        ifcopenshell.validate.validate(model, log)
        self.assertEqual([x["message"] for x in log.statements], [])

    def test_there_and_back(self):
        for define in (DOOR, WINDOW, dict(DOOR, operation="SINGLE_SWING_RIGHT", threshold_thickness=0), dict(DOOR, operation="DOUBLE_SWING_LEFT"), dict(WINDOW, frame_depth=0.05),
                       LIGHT, CASED, TWO_LEAVES, dict(WINDOW, partitioning="DOUBLE_PANEL_VERTICAL"), dict(WINDOW, partitioning="TRIPLE_PANEL_LEFT", lining_thickness=0.08)):
            for schema, unit in (("IFC4", "METRE"), ("IFC4X3", "MILLIMETRE")):
                with self.subTest(define["kind"], operation=define.get("operation"), schema=schema):
                    model, t, fills = model_of(define, schema, unit)
                    before, boxes, volume = drawn(t), [outer([box(f)]) for f in fills], measure(fills[0])[0]
                    who, count = [(f.GlobalId, f.FillsVoids[0].RelatingOpeningElement.GlobalId) for f in fills], len(list(model))
                    names = named(define)
                    facts = core.ChangeSet(model).fill_split_facts(t.GlobalId)
                    self.assertEqual((facts["to"], facts["occurrences"], sorted(facts["parts"]), facts["lost"]), ("parts", 2, sorted(names), []))
                    self.assertEqual(len(list(model)), count, "a question writes nothing")
                    split(model, t)
                    self.valid(model)
                    self.assertEqual((t.RepresentationMaps, sorted(h.Name for h in parts(t))), (None, sorted(names)))
                    for f, b in zip(fills, boxes):
                        self.assertIsNone(f.Representation)
                        self.assertEqual(sorted(p.Name for p in parts(f)), sorted(names))
                        self.assertEqual(outer([box(p) for p in parts(f)]), b, "nothing moved")
                    self.assertAlmostEqual(sum(measure(p)[0] for p in parts(fills[0])), volume, 6)
                    for h in parts(t):
                        x = el.get_type(h)
                        self.assertEqual((x.PredefinedType, x.ElementType), ("USERDEFINED", h.Name.rstrip(" 123")))
                        self.assertEqual(getattr(el.get_material(x), "Name", None), None if h.Name.startswith(("Glass", "Handle")) else "Pine")
                        low = [min(c) for c in zip(*core.ChangeSet(model).solids_box(x.RepresentationMaps[0].MappedRepresentation.Items))]
                        self.assertTrue(max(map(abs, low)) < 1e-6, "drawn from its own corner")
                    facts = core.ChangeSet(model).fill_split_facts(t.GlobalId)
                    self.assertEqual((facts["to"], facts["lost"], facts["stay"]), ("one", [], 0))
                    back(model, t)
                    self.valid(model)
                    self.assertEqual(drawn(t), before)
                    self.assertEqual([outer([box(f)]) for f in fills], boxes)
                    self.assertEqual([(f.GlobalId, f.FillsVoids[0].RelatingOpeningElement.GlobalId) for f in fills], who)
                    self.assertEqual([x for c in ("IfcBuildingElementPart", "IfcPlate", "IfcDiscreteAccessory", "IfcBuildingElementPartType", "IfcPlateType", "IfcDiscreteAccessoryType", "IfcRelDefinesByObject")
                                      for x in model.by_type(c)], [])
                    self.assertEqual(len(list(model)), count, "nothing is left of them")

    def test_new_ones_of_it(self):
        """A door made after its type is divided has its parts, and one made after it is taken back the body."""
        model, t, _ = model_of(DOOR)
        w = model.by_type("IfcWall")[0].GlobalId
        split(model, t)
        run(model, dict(hole(5), wall_id=w, type=t.GlobalId))
        new = model.by_type("IfcDoor")[-1]
        self.assertEqual(sorted(p.Name for p in parts(new)), sorted(NAMES["door"]))
        back(model, t)
        run(model, dict(hole(7), wall_id=w, type=t.GlobalId))
        self.assertTrue(all(d.Representation is not None and not parts(d) for d in model.by_type("IfcDoor")))
        self.valid(model)

    def test_a_type_without_occurrences(self):
        for define in (DOOR, WINDOW):
            model, t, _ = model_of(define, count=0)
            before = drawn(t)
            split(model, t)
            back(model, t)
            self.assertEqual(drawn(t), before)
            self.valid(model)

    def test_materials_and_colours(self):
        """A constituent goes to the part of its name; a colour of the type's glass and of one window of its own come through and back."""
        model, t, (one, two) = model_of(WINDOW)
        rel = next(r for r in t.HasAssociations if r.is_a("IfcRelAssociatesMaterial"))
        rel.RelatingMaterial = model.create_entity("IfcMaterialConstituentSet", Name="Window", MaterialConstituents=[
            model.create_entity("IfcMaterialConstituent", Name=n, Material=model.create_entity("IfcMaterial", Name=m)) for n, m in (("Lining", "Oak"), ("Framing", "Aluminium"), ("Glazing", "Float glass"))])
        for m in [m for m in model.by_type("IfcMaterial") if m.Name == "Pine" and not model.get_total_inverses(m)]:
            model.remove(m)
        styles = [model.create_entity("IfcSurfaceStyle", Name=n, Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, *c), 0.0)])
                  for n, c in (("Clear", (0.8, 0.9, 1.0)), ("Red", (1.0, 0.0, 0.0)))]
        glass = t.RepresentationMaps[0].MappedRepresentation.Items[-1]
        model.create_entity("IfcStyledItem", Item=glass, Styles=[styles[0]])
        model.create_entity("IfcStyledItem", Item=two.Representation.Representations[0].Items[0], Styles=[styles[1]])
        split(model, t)
        self.assertEqual({h.Name: el.get_material(el.get_type(h)).Name for h in parts(t)}, {"Frame": "Oak", "Sash": "Aluminium", "Glass": "Float glass"})
        look = lambda e: [s.Name for r in e.Representation.Representations for i in r.Items for x in i.StyledByItem for s in x.Styles]  # noqa: E731
        self.assertEqual([look(p) for p in parts(one)], [[], [], []])
        self.assertEqual([look(p) for p in parts(two)], [["Red"]] * 3)
        pane = next(el.get_type(h) for h in parts(t) if h.Name == "Glass")
        self.assertEqual([s.Name for i in pane.RepresentationMaps[0].MappedRepresentation.Items for x in i.StyledByItem for s in x.Styles], ["Clear"])
        self.valid(model)
        back(model, t)
        self.assertEqual(([s.Name for x in t.RepresentationMaps[0].MappedRepresentation.Items[-1].StyledByItem for s in x.Styles], look(one), look(two)), (["Clear"], [], ["Red"]))
        self.valid(model)

    def test_the_plan_symbol_stays(self):
        """The symbol belongs to the door or window as a whole: its type's, mapped by each, also by one made while the type is parts."""
        for define in (DOOR, WINDOW):
            with self.subTest(define["kind"]):
                model, t, fills = model_of(define)
                run(model, {"tool": "create_plan_symbols"})
                cs = core.ChangeSet(model)
                points = lambda: cs.symbol_points(cs.plan_reps(t)[0])  # noqa: E731
                kinds = lambda e: [r.RepresentationIdentifier for r in e.Representation.Representations]  # noqa: E731
                before, was, count = points(), kinds(fills[0]), len(list(model))
                split(model, t)
                self.valid(model)
                self.assertEqual((points(), [kinds(f) for f in fills], len(t.RepresentationMaps)), (before, [["Annotation"]] * 2, 1))
                self.assertEqual([len(parts(f)) for f in fills], [len(NAMES[define["kind"]])] * 2)
                w = model.by_type("IfcWall")[0].GlobalId
                run(model, dict(hole(5), wall_id=w, type=t.GlobalId))
                new = model.by_type(fills[0].is_a())[-1]
                self.assertEqual((kinds(new), len(parts(new))), (["Annotation"], len(NAMES[define["kind"]])))
                self.valid(model)
                run(model, {"tool": "delete_elements", "ids": [new.FillsVoids[0].RelatingOpeningElement.GlobalId], "confirm": True})
                back(model, t)
                self.valid(model)
                self.assertEqual((points(), kinds(fills[0]), len(list(model))), (before, was, count))
        split(model, t)
        run(model, {"tool": "create_plan_symbols", "remove": True})
        self.assertEqual([f.Representation for f in fills], [None, None])
        run(model, {"tool": "create_plan_symbols"})
        self.assertEqual((points(), [kinds(f) for f in fills]), (before, [["Annotation"]] * 2))
        self.valid(model)

    def test_panes_alike_are_of_one_type(self):
        """The two halves of a window have the same sash and the same glass, of one type each, and one with a colour of its own is a type for itself."""
        model, t, _ = model_of(dict(WINDOW, partitioning="DOUBLE_PANEL_VERTICAL"))
        split(model, t)
        kinds = lambda: sorted(_n(x) for h in parts(t) for x in [el.get_type(h)])  # noqa: E731
        self.assertEqual(kinds(), ["W frame", "W glass", "W glass", "W sash", "W sash"])
        back(model, t)
        style = model.create_entity("IfcSurfaceStyle", Name="Clear", Side="BOTH", Styles=[model.create_entity("IfcSurfaceStyleShading", model.create_entity("IfcColourRgb", None, 0.8, 0.9, 1.0), 0.0)])
        model.create_entity("IfcStyledItem", Item=t.RepresentationMaps[0].MappedRepresentation.Items[-1], Styles=[style])
        split(model, t)
        self.assertEqual(kinds(), ["W frame", "W glass", "W glass 2", "W sash", "W sash"])
        back(model, t)
        self.assertEqual([len(i.StyledByItem) for i in t.RepresentationMaps[0].MappedRepresentation.Items], [0] * 7 + [1])
        self.valid(model)

    def test_a_casing_on_the_walls_face(self):
        """The casing on the wall's own face stays there in parts and back, and a wall of another thickness is told of."""
        model, t, (one, _) = model_of(CASED)
        before, b = drawn(t), outer([box(one)])
        self.assertLess(b[1], -0.1, "out of the wall's far face, not the lining's")
        split(model, t)
        run(model, wall((0, 5), (8, 5), thickness=0.3), {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "type": t.GlobalId})
        self.assertEqual(outer([box(p) for p in parts(one)]), b)
        thin = run(model, {"tool": "edit_element", "id": model.by_type("IfcWall")[0].GlobalId, "thickness": 0.3})
        self.assertTrue([n for n in thin.notes if "stands as for a wall 0.2 m thick" in n], thin.notes)
        run(model, {"tool": "edit_element", "id": model.by_type("IfcWall")[0].GlobalId, "thickness": 0.2})
        back(model, t)
        self.assertEqual((drawn(t), outer([box(one)])), (before, b))
        self.valid(model)

    def test_a_material_for_what_it_says(self):
        """One material is the frame's and the leaf's, and a note says which parts it does not answer for."""
        model, t, _ = model_of(DOOR)
        self.assertTrue([n for n in split(model, t).notes if n.endswith("does not say what its handle is of, so that part has none")])
        model, t, _ = model_of(LIGHT)
        self.assertTrue([n for n in split(model, t).notes if n.endswith("does not say what its handle and glass are of, so those parts have none")])

    def test_a_panel_as_deep_as_its_lining(self):
        """Refused in words where the lining reaches in front of the panel, before anything is written, and drawn where it does not."""
        for define in (DOOR, WINDOW):
            model, t, _ = model_of({k: v for k, v in define.items() if k != "lining_thickness"}, count=1)
            before, flush = model.to_string(), {"tool": "edit_fill_type", "type": t.GlobalId, "frame_depth": define["lining_depth"]}
            refused(self, model, "frame_depth must be less than the lining's depth (%g m) when lining_thickness is more than 0.025 m" % define["lining_depth"], flush)
            self.assertEqual(model.to_string(), before)
            run(model, dict(flush, lining_thickness=0.025))
            self.valid(model)
        model, t, _ = model_of(dict(LIGHT, lining_thickness=0.02, transom_thickness=0.02))
        refused(self, model, "when transom_thickness is more than", {"tool": "edit_fill_type", "type": t.GlobalId, "frame_depth": 0.08, "transom_thickness": 0.06})

    def test_sashes_beside_a_mullion(self):
        """The sashes on both sides of a mullion do not lie in each other, however thick the lining is, and the mullion is stated as wide as it is drawn."""
        for thick, wide in ((0.05, 0.05), (0.08, 0.11)):
            model, t, _ = model_of(dict(WINDOW, partitioning="DOUBLE_PANEL_VERTICAL", lining_thickness=thick), "IFC4", count=1)
            items = t.RepresentationMaps[0].MappedRepresentation.Items
            left, right = (core.ChangeSet(model).solids_box([items[k]]) for k in (2, 6))
            self.assertLessEqual(left[1][0], right[0][0] + 1e-9)
            self.assertAlmostEqual(next(p for p in t.HasPropertySets if p.is_a("IfcWindowLiningProperties")).MullionThickness, wide)

    def test_the_parts_go_with_their_wall(self):
        """What fills an opening goes with it or with its wall, and so do its parts, of a type that was divided and of one that was drawn as parts."""
        for target in ("IfcWall", "IfcOpeningElement"):
            model, t, _ = model_of(DOOR, count=1)
            split(model, t)
            run(model, {"tool": "delete_elements", "ids": [model.by_type(target)[0].GlobalId], "confirm": True})
            self.assertEqual([x for x in model.by_type("IfcElement") if not x.is_a("IfcWall") and x not in parts(t)], [], target)
            self.valid(model)

    def test_the_other_hand(self):
        """A door of parts is not mirrored into a type without parts: flipping its hand is refused, and a mirrored wall says that its doors keep theirs."""
        model, t, (one, _) = model_of(DOOR)
        split(model, t)
        refused(self, model, "states a hand and has a shape the app cannot mirror", {"tool": "flip_fill", "ids": [one.GlobalId], "flip": "hand"})
        cs = run(model, {"tool": "mirror_elements", "ids": [model.by_type("IfcWall")[0].GlobalId], "start": [0, 3], "end": [8, 3]})
        self.assertTrue([n for n in cs.notes if "made of parts keep their types" in n], cs.notes)
        self.assertEqual((len(model.by_type("IfcDoorType")), len(parts(one))), (1, 4))
        self.valid(model)

    def test_what_would_be_lost(self):
        model, t, (one, two) = model_of(DOOR)
        split(model, t)
        leaf, handle = (next(p for p in parts(one) if p.Name == n) for n in ("Leaf", "Handle"))
        run(model, {"tool": "set_properties", "ids": [leaf.GlobalId], "pset": "Pset_ManufacturerOccurrence", "properties": {"SerialNumber": "7"}},
            {"tool": "transform_elements", "ids": [handle.GlobalId], "dx": 0, "dy": 0, "dz": 0.1})
        lost = core.ChangeSet(model).fill_split_facts(t.GlobalId)["lost"]
        self.assertEqual(len(lost), 2, lost)
        before = model.to_string()
        refused(self, model, "cannot say this of its parts", {"tool": "parts_to_fill", "type": t.GlobalId})
        self.assertEqual(model.to_string(), before)
        cs = back(model, t, lose=True)
        self.assertTrue([n for n in cs.notes if "lost with the parts" in n and "'Handle'" in n and "'Leaf'" in n], cs.notes)
        self.assertFalse(parts(one) or parts(two))
        self.valid(model)

    def test_a_lock_of_one_door_and_one_of_the_type(self):
        """A part that only one door has stays its part; one that the type was given is lost with the type's parts, when it may be."""
        model, t, (one, two) = model_of(DOOR)
        split(model, t)
        lock = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcDiscreteAccessory", "name": "Lock", "at": [1.8, 0], "z": 1, "shape": {"profile": "rectangle", "x": 0.03, "y": 0.03, "depth": 0.1}}
        run(model, lock, {"tool": "add_to_assembly", "whole": one.GlobalId, "ids": ["new-1"]})
        self.assertEqual((core.ChangeSet(model).fill_split_facts(t.GlobalId)["stay"], len(parts(one))), (1, 5))
        run(model, {"tool": "update_type_from_element", "id": one.GlobalId})
        self.assertEqual([len(parts(x)) for x in (t, one, two)], [5, 5, 5])
        self.assertEqual(core.ChangeSet(model).fill_split_facts(t.GlobalId)["lost"], ["the part 'Lock' of the type"])
        back(model, t, lose=True)
        self.valid(model)

    def test_refusals(self):
        for words, define in (("only a door whose leaves swing", dict(DOOR, operation="SLIDING_TO_LEFT")), ("only a door whose leaves swing", dict(DOOR, operation="DOUBLE_DOOR_SLIDING", width=1.6))):
            model, t, _ = model_of(define, count=1)
            before = model.to_string()
            refused(self, model, words, {"tool": "fill_to_parts", "type": t.GlobalId})
            self.assertEqual(model.to_string(), before)
        model, t, (one, _) = model_of(DOOR)
        refused(self, model, "is not made of parts", {"tool": "parts_to_fill", "type": t.GlobalId})
        refused(self, model, "must name a door or window type", {"tool": "fill_to_parts", "type": model.by_type("IfcWall")[0].GlobalId})
        item = t.RepresentationMaps[0].MappedRepresentation.Items[2]
        was, item.Depth = item.Depth, item.Depth - 0.1
        refused(self, model, "is not the one its lining", {"tool": "fill_to_parts", "type": t.GlobalId})
        item.Depth = was
        split(model, t)
        refused(self, model, "is made of parts already", {"tool": "fill_to_parts", "type": t.GlobalId})
        refused(self, model, "take it back to one with parts_to_fill", {"tool": "edit_fill_type", "type": t.GlobalId, "lining_depth": 0.1})
        self.valid(model)
        old = house("IFC2X3")
        run(old, {k: v for k, v in DOOR.items() if k not in ("lining_thickness", "material_category")})
        refused(self, old, "needs IFC4 or later", {"tool": "fill_to_parts", "type": old.by_type("IfcDoorStyle")[0].GlobalId})


if __name__ == "__main__":
    unittest.main()
