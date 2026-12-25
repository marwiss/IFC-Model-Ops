# SPDX-License-Identifier: AGPL-3.0-or-later
"""A piece of wall that closes an opening, or that is sawn out for one: fill_wall_opening (P-2546, 1.129.0, catalogue 1.111.0)."""
import importlib.util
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
import ifcopenshell.api.material  # noqa: E402
import ifcopenshell.util.element as el  # noqa: E402
from test_core import rule_errors  # noqa: E402
from test_geometry import made, measure, opening, quantities, wall  # noqa: E402

SCHEMAS = ("IFC4", "IFC4X3_ADD2")
TYPE = {"tool": "define_type", "kind": "wall", "name": "Y1", "layers": [
    {"material": "Plaster", "category": "gypsum", "thickness": 0.05}, {"material": "Brick", "category": "brick", "thickness": 0.15}]}
WINDOW = {"fill": "window", "offset": 1, "width": 1.2, "height": 1.0, "sill": 0.9}


def fill(i="new-2", status="NEW", **more):
    return dict({"tool": "fill_wall_opening", "id": i, "status": status}, **more)


def box(e):
    """The extent of an element's body in the world, rounded: (x0, x1, y0, y1, z0, z1)."""
    pts = measure(e)[1]
    return tuple(round(f(p[k] for p in pts), 4) + 0.0 for k in range(3) for f in (min, max))


def pieces(model):
    return [e for e in model.by_type("IfcWall") if e.FillsVoids]


def said(e, prop, inherit=True):
    value = (el.get_psets(e, psets_only=True, should_inherit=inherit).get("Pset_WallCommon") or {}).get(prop)
    return value[0] if isinstance(value, list) else value


class WallPiecesTest(unittest.TestCase):
    def sound(self, model, places=4):
        """The model follows the schema's rules, and each piece's body has the volume its base quantities say and nothing the core finds."""
        self.assertEqual(rule_errors(model), [])
        for p in pieces(model):
            self.assertAlmostEqual(measure(p)[0], quantities(p)["NetVolume"], places)

    def step(self, model, *ops):
        cs = core.ChangeSet(model)
        cs.apply(list(ops))
        cs.finish()
        return cs

    def refused(self, steps, text, schema="IFC4X3_ADD2"):
        with self.assertRaises(core.ModelOpsError) as caught:
            made(steps, schema)
        self.assertIn(text, str(caught.exception))

    def test_an_infill_and_a_cut_out(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([dict(TYPE), wall([0, 0], [5, 0], name="V", thickness=None, type="new-1", load_bearing=True), opening("new-2", **WINDOW), opening("new-2", offset=3, width=0.9, height=2.1, sill=0, fill="door"),
                                  {"tool": "set_status", "ids": ["new-3"], "status": "DEMOLISH"}, fill("new-3"), {"tool": "set_status", "ids": ["new-4"], "status": "NEW"}, fill("new-4", "DEMOLISH")], schema)
                cs.finish()
                self.sound(model)
                self.assertEqual(cs.findings(), ([], 0))
                host, new, cut = (cs.refs[k] for k in ("new-2", "new-5", "new-6"))
                self.assertEqual((new.is_a(), new.Name, cut.Name), ("IfcWall", "Infill", "Cut-out"))
                self.assertEqual((box(new), box(cut)), ((1.0, 2.2, -0.1, 0.1, 0.9, 1.9), (3.0, 3.9, -0.1, 0.1, 0.0, 2.1)), "through the wall and no further")
                self.assertEqual([r.RelatingOpeningElement for r in new.FillsVoids], [cs.refs["new-3"].FillsVoids[0].RelatingOpeningElement])
                self.assertEqual((said(new, "Status"), said(cut, "Status"), said(host, "Status")), ("NEW", "DEMOLISH", None))
                self.assertEqual((said(host, "LoadBearing"), said(cut, "LoadBearing"), said(new, "LoadBearing")), (True, True, None), "nobody said that the infill carries")
                self.assertEqual((el.get_type(new), el.get_type(cut), el.get_container(new)), (el.get_type(host),) * 2 + (el.get_container(host),))
                usage = el.get_material(new)
                self.assertEqual((usage.is_a(), usage.ForLayerSet, usage.OffsetFromReferenceLine), ("IfcMaterialLayerSetUsage", el.get_material(host).ForLayerSet, el.get_material(host).OffsetFromReferenceLine))
                q = quantities(host)
                self.assertAlmostEqual(q["NetSideArea"], 15 - 1.2 - 1.89, 6, "the wall's own are as without the pieces")
                q = quantities(new)
                self.assertEqual([round(q[k], 6) for k in ("Length", "Width", "Height", "GrossSideArea", "NetSideArea", "GrossVolume")], [1.2, 0.2, 1.0, 1.2, 1.2, 0.24])

    def test_what_the_wall_says_goes_for_the_piece(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([wall([0, 0], [5, 0], partition=True, status="EXISTING"), opening("new-1", **WINDOW)], schema)
                cs.finish()
                host, window = cs.refs["new-1"], cs.refs["new-2"]
                self.step(model, {"tool": "set_properties", "ids": [host.GlobalId], "pset": "Pset_WallCommon", "properties": {"IsExternal": True}},
                          {"tool": "set_classification", "ids": [host.GlobalId], "system": "Own", "code": "A1", "name": "Wall"})
                ifcopenshell.api.material.assign_material(model, products=[host], type="IfcMaterial", material=model.createIfcMaterial("Brick"))
                got = self.step(model, fill(window.GlobalId, name="Closed", load_bearing=False))
                p = got.refs["new-1"]
                self.assertEqual((p.Name, p.PredefinedType, said(p, "IsExternal"), said(p, "Status"), said(p, "LoadBearing")), ("Closed", "PARTITIONING", True, "NEW", False))
                self.assertEqual(el.get_material(p), el.get_material(host))
                self.assertEqual([r.RelatingClassification for r in p.HasAssociations if r.is_a("IfcRelAssociatesClassification")],
                                 [r.RelatingClassification for r in host.HasAssociations if r.is_a("IfcRelAssociatesClassification")])
                self.sound(model)

    def test_another_type_is_centred(self):
        model, cs = made([dict(TYPE), wall([0, 0], [5, 0], thickness=0.3), opening("new-2", **WINDOW), fill("new-3", type="new-1")])
        cs.finish()
        self.assertEqual(box(cs.refs["new-4"])[2:4], (-0.1, 0.1))
        self.sound(model)
        self.step(model, {"tool": "edit_element", "id": cs.refs["new-2"].GlobalId, "thickness": 0.4})
        self.assertEqual(box(cs.refs["new-4"])[2:4], (-0.1, 0.1), "it keeps its own layers")

    def test_round_curved_and_leaning(self):
        for schema in SCHEMAS:
            for what, w in (("straight", {}), ("curved", {"through": [2.5, 1]}), ("curved the other way", {"through": [2.5, -1]}), ("leaning", {"slant": 10})):
                for shape in ({"diameter": 0.8, "width": None, "height": None}, {}):
                    with self.subTest((schema, what, shape)):
                        model, cs = made([wall([0, 0], [5, 0], **w), opening("new-1", offset=1.5, sill=1, **shape)], schema)
                        cs.finish()
                        host = cs.refs["new-1"]
                        whole, cut = measure(host)[0], quantities(host)
                        got = self.step(model, fill(cs.refs["new-2"].GlobalId))
                        p = got.refs["new-1"]
                        self.assertEqual(rule_errors(model), [])
                        self.assertAlmostEqual(quantities(p)["NetVolume"], cut["GrossVolume"] - cut["NetVolume"], 5, "just what the opening takes")
                        self.assertAlmostEqual(measure(p)[0], quantities(p)["NetVolume"], 2 if shape else 3)
                        self.assertAlmostEqual(measure(host)[0], whole, 6)

    def test_it_follows(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made([dict(TYPE), wall([0, 0], [5, 0]), opening("new-2", **WINDOW), fill("new-3")], schema)
                cs.finish()
                host, window, p = (cs.refs[k].GlobalId for k in ("new-2", "new-3", "new-4"))
                piece = model.by_guid(p)
                self.step(model, {"tool": "edit_element", "id": window, "offset": 2, "width": 1, "height": 1.5, "sill": 0.5})
                self.assertEqual(box(piece), (2.0, 3.0, -0.1, 0.1, 0.5, 2.0))
                self.sound(model)
                self.step(model, {"tool": "edit_element", "id": p, "offset": 1})
                self.assertEqual((box(piece)[:2], box(model.by_guid(window))[:2]), ((1.0, 2.0),) * 2, "the piece's place is the opening's")
                self.step(model, {"tool": "edit_element", "id": host, "thickness": 0.4})
                self.assertEqual(box(piece)[2:4], (-0.2, 0.2))
                self.step(model, {"tool": "transform_elements", "ids": [host], "dx": 0, "dy": 1, "dz": 0})
                self.assertEqual(box(piece), (1.0, 2.0, 0.8, 1.2, 0.5, 2.0))
                self.step(model, {"tool": "mirror_elements", "ids": [host], "start": [2.5, 0], "end": [2.5, 1]})
                self.assertEqual(box(piece), (3.0, 4.0, 0.8, 1.2, 0.5, 2.0))
                self.step(model, {"tool": "rotate_elements", "ids": [host], "angle": 90, "about": [0, 1]})
                self.assertEqual(box(piece), (-0.2, 0.2, 4.0, 5.0, 0.5, 2.0))
                self.sound(model)
                got = self.step(model, wall([0, 8], [4, 8], thickness=0.1), {"tool": "move_opening", "id": window, "wall_id": "new-1", "offset": 0.5})
                self.assertEqual(box(piece), (0.5, 1.5, 7.95, 8.05, 0.5, 2.0))
                self.step(model, {"tool": "edit_element", "id": got.refs["new-1"].GlobalId, "through": [2, 9]})
                self.assertEqual(len(model.by_guid(p).FillsVoids), 1)
                self.sound(model, 3)  # the kernel draws an arc as chords

    def test_the_walls_new_type(self):
        model, cs = made([dict(TYPE), dict(TYPE, name="Y2", layers=[{"material": "Brick", "category": "brick", "thickness": 0.3}]), dict(TYPE, name="Y3", layers=[{"material": "Brick", "category": "brick", "thickness": 0.12}]),
                          wall([0, 0], [5, 0], thickness=None, type="new-1"), opening("new-4", **WINDOW), fill("new-5"), fill("new-5", "DEMOLISH", type="new-3")])
        cs.finish()
        types = [cs.refs["new-%d" % i].GlobalId for i in (1, 2, 3)]
        host, new, other = (cs.refs[k].GlobalId for k in ("new-4", "new-6", "new-7"))
        self.step(model, {"tool": "change_type", "ids": [host], "type": types[1]})
        self.assertEqual([el.get_type(model.by_guid(i)).GlobalId for i in (host, new, other)], [types[1], types[1], types[2]])
        self.assertEqual([box(model.by_guid(i))[2:4] for i in (host, new, other)], [(-0.15, 0.15), (-0.15, 0.15), (-0.06, 0.06)])
        self.sound(model)
        self.step(model, {"tool": "change_type", "ids": [new], "type": types[2]})
        self.assertEqual((el.get_type(model.by_guid(new)).GlobalId, box(model.by_guid(new))[2:4], box(model.by_guid(host))[2:4]), (types[2], (-0.06, 0.06), (-0.15, 0.15)))
        self.step(model, {"tool": "edit_type", "id": types[2], "layers": [{"material": "Brick", "category": "brick", "thickness": 0.2}]})
        self.assertEqual([box(model.by_guid(i))[2:4] for i in (new, other)], [(-0.1, 0.1)] * 2)
        self.sound(model)

    def test_copies(self):
        model, cs = made([wall([0, 0], [5, 0]), opening("new-1", **WINDOW), fill()])
        cs.finish()
        host, window, piece = (cs.refs[k].GlobalId for k in ("new-1", "new-2", "new-3"))
        self.step(model, {"tool": "copy_elements", "ids": [host], "dx": 0, "dy": 3, "dz": 0})
        self.assertEqual(sorted(box(p)[2] for p in pieces(model)), [-0.1, 2.9], "a copy of the wall has it")
        self.sound(model)
        got = self.step(model, {"tool": "copy_elements", "ids": [window], "dx": 2, "dy": 0, "dz": 0}, fill("new-1", "DEMOLISH"))
        self.assertEqual((len(pieces(model)), box(got.refs["new-2"])[:2]), (3, (3.0, 4.2)), "a copy of the window has only the one made in it")
        self.step(model, {"tool": "edit_element", "id": host, "end": [9, 0]}, {"tool": "copy_elements", "ids": [piece], "dx": 5, "dy": 0, "dz": 0})
        self.assertEqual(len(pieces(model)), 4)
        self.sound(model)

    def test_swapped_flipped_and_deleted(self):
        model, cs = made([wall([0, 0], [5, 0]), opening("new-1", **WINDOW), fill()])
        cs.finish()
        window, piece = (cs.refs[k].GlobalId for k in ("new-2", "new-3"))
        self.step(model, {"tool": "flip_fill", "ids": [window], "flip": "hand"}, {"tool": "flip_fill", "ids": [model.by_type("IfcOpeningElement")[0].GlobalId], "flip": "both"})
        self.step(model, {"tool": "swap_fill", "id": window, "fill": "door", "width": 0.9})
        self.assertEqual(box(model.by_guid(piece)), box(model.by_guid(window))[:2] + (-0.1, 0.1) + box(model.by_guid(window))[4:])
        self.sound(model)
        self.step(model, {"tool": "delete_elements", "ids": [piece], "confirm": True})
        self.assertEqual((pieces(model), len(model.by_type("IfcOpeningElement")), len(model.by_type("IfcDoor"))), ([], 1, 1), "the piece alone")
        for what, left in (("IfcDoor", 1), ("IfcOpeningElement", 0)):
            with self.subTest(what):
                hole = model.by_type("IfcOpeningElement")[0].GlobalId
                self.step(model, fill(hole), fill(hole, "DEMOLISH"), {"tool": "delete_elements", "ids": [model.by_type(what)[0].GlobalId], "confirm": True})
                self.assertEqual((pieces(model), len(model.by_type("IfcOpeningElement"))), ([], left))
                self.assertEqual(rule_errors(model), [])

    ROOM = [wall([0, 0], [5, 0]), wall([5, 0], [5, 4]), wall([5, 4], [0, 4]), wall([0, 4], [0, 0])]

    def test_it_is_no_wall_of_the_room(self):
        for schema in SCHEMAS:
            with self.subTest(schema):
                model, cs = made(self.ROOM + [opening("new-1", **WINDOW), {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"index": 1, "name": "R"}]}], schema)
                cs.finish()
                space, window = model.by_type("IfcSpace")[0], cs.refs["new-5"]
                bounds = lambda level=False: sorted(b.RelatedBuildingElement.id() for b in space.BoundedBy if core._ChangeSet.is_second(b) == level and b.RelatedBuildingElement.is_a() in ("IfcWall", "IfcWindow", "IfcOpeningElement"))  # noqa: E731
                walls = [cs.refs["new-%d" % i].id() for i in (1, 2, 3, 4)]
                before, area = {p.id(): quantities(p) for p in model.by_type("IfcWall")}, quantities(space)
                self.assertEqual(bounds(), sorted(walls + [window.id()]))
                got = self.step(model, fill(window.GlobalId))
                piece = got.refs["new-1"]
                self.assertEqual(bounds(), sorted(walls + [window.id()]), "the window stays")
                self.assertEqual((said(piece, "IsExternal"), len(model.by_type("IfcRelConnectsPathElements"))), (True, 4))
                self.step(model, {"tool": "set_status", "ids": [window.GlobalId], "status": "DEMOLISH"})
                self.assertEqual(bounds(), sorted(walls + [piece.id()]), "the piece bounds the room in the finished house")
                self.assertEqual(({i: quantities(model.by_id(i)) for i in before}, quantities(space)), (before, area))
                self.step(model, {"tool": "compute_space_boundaries", "spaces": None, "level": 2})
                self.assertEqual((bounds(), bounds(True)), (sorted(walls + [piece.id()]),) * 2)
                self.assertTrue(all(b.ParentBoundary is not None for b in space.BoundedBy if b.RelatedBuildingElement == piece))
                self.step(model, {"tool": "edit_element", "id": model.by_id(walls[0]).GlobalId, "start": [0, -1], "end": [5, -1], "follow": True})
                self.assertEqual(bounds(), sorted(walls + [piece.id()]), "also when the wall moves")
                got = self.step(model, opening(piece.GlobalId, offset=0.2, width=0.6, height=0.6, sill=0.1, fill="window"))
                self.assertEqual(bounds(), sorted(walls + [piece.id(), got.refs["new-1"].id()]), "with the smaller window in the piece")
                self.assertAlmostEqual(quantities(piece)["NetSideArea"], 1.2 - 0.36, 6)
                self.sound(model)
                self.step(model, {"tool": "delete_elements", "ids": [piece.GlobalId], "confirm": True})
                self.assertEqual((bounds(), len(model.by_type("IfcWindow"))), (sorted(walls + [window.id()]), 1))
                self.assertEqual(rule_errors(model), [])

    def test_the_openings_status(self):
        def has(o):
            return ((el.get_psets(o, psets_only=True).get("Pset_OpeningElementCommon") or {}).get("Status") or [None])[0]

        def of(cs, ref):
            return cs.refs[ref].FillsVoids[0].RelatingOpeningElement
        for schema in SCHEMAS:
            with self.subTest(schema):
                # A new window in a wall that stands: its piece is sawn out, and its opening is new.
                model, cs = made([wall([0, 0], [9, 0]), opening("new-1", **WINDOW), fill("new-2", "DEMOLISH")], schema)
                cs.finish()
                self.assertEqual(has(of(cs, "new-2")), "NEW")
                self.assertTrue([n for n in cs.notes if "had no status and got NEW" in n])
                self.sound(model)
                # A window moved: a copy of it where it goes, and the place it leaves closed, all in one change set.
                model, cs = made([wall([0, 0], [9, 0]), opening("new-1", **WINDOW), {"tool": "copy_elements", "ids": ["new-2"], "dx": 4, "dy": 0, "dz": 0},
                                  {"tool": "set_status", "ids": ["new-3"], "status": "NEW"}, fill("new-3", "DEMOLISH"), {"tool": "set_status", "ids": ["new-2"], "status": "DEMOLISH"}, fill("new-2")], schema)
                cs.finish()
                self.assertEqual((has(of(cs, "new-2")), has(of(cs, "new-3"))), ("DEMOLISH", "NEW"))
                self.assertEqual(cs.findings(), ([], 0))
                self.sound(model)
                # One with a status of its own keeps it: told when it disagrees, and silent when it does not.
                for own, told in (("EXISTING", True), ("DEMOLISH", False)):
                    model, cs = made([wall([0, 0], [9, 0]), opening("new-1"), {"tool": "set_status", "ids": ["new-2"], "status": own}, fill("new-2")], schema)
                    cs.finish()
                    self.assertEqual((has(cs.refs["new-2"]), bool([n for n in cs.notes if "keeps its status EXISTING" in n]), bool([n for n in cs.notes if "had no status" in n])), (own, told, False))
                    self.sound(model)

    def test_refusals(self):
        base = [wall([0, 0], [5, 0])]
        self.refused(base + [opening("new-1", depth=0.05), fill()], "is a recess")
        self.refused([{"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2},
                      {"tool": "create_slab_opening", "slab_id": "new-1", "at": [1, 1], "width": 1, "length": 1}, fill()], "closes an opening in a wall")
        self.refused(base + [opening("new-1"), fill()], "IFC2X3", "IFC2X3")
        self.refused(base + [opening("new-1"), fill(), fill()], "holds a piece of wall with the status NEW already")
        self.refused(base + [fill("new-1")], "is in no opening")
        self.refused(base + [opening("new-1"), fill(status="EXISTING")], "status")


if __name__ == "__main__":
    unittest.main()
