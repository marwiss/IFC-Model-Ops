# SPDX-License-Identifier: AGPL-3.0-or-later
"""A flat of another file fetched with its rooms, and whether its source has changed (append_flat, read_flat_sources; Dataspatium's P-3340, 1.179.0)."""
import collections
import unittest

from test_framing import box
from test_shapes import SCHEMAS, core, el, house, rule_errors, run
import ifcopenshell.util.unit


def wall(name, start, end, **more):
    return dict({"tool": "create_wall", "storey": "Plan 1", "name": name, "start": start, "end": end, "thickness": 0.2, "height": 2.7}, **more)


def hole(wall_id, offset, name, fill="door", width=0.9):
    return {"tool": "create_opening", "wall_id": wall_id, "offset": offset, "width": width, "height": 2.0 if fill == "door" else 1.2, "sill": 0 if fill == "door" else 0.8, "fill": fill, "name": name}


#: A storey with a flat of two rooms, A and B (the zone Flat), and a neighbour N. The front and the corridor's wall go on past the flat.
STEPS = [wall("Front", [0, 0], [12, 0]), wall("Corridor", [12, 6], [0, 6]), wall("Gable", [0, 6], [0, 0]), wall("Party", [6, 0], [6, 6]), wall("Far", [12, 0], [12, 6]),
         wall("Inner", [3, 0], [3, 6], thickness=0.1), hole("new-6", 2, "Inner door"), hole("new-2", 10, "Entrance"), hole("new-1", 4, "Window B", "window"), hole("new-1", 9, "Window N", "window"),
         {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [12, 0], [12, 6], [0, 6]], "thickness": 0.2, "name": "Slab"},
         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcSanitaryTerminal", "name": "Basin", "at": [1, 1], "shape": {"profile": "rectangle", "x": 0.5, "y": 0.4, "depth": 0.8}},
         {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcFurniture", "name": "Table N", "at": [8, 3], "shape": {"profile": "rectangle", "x": 1, "y": 1, "depth": 0.8}},
         {"tool": "create_spaces", "storey": "Plan 1", "rooms": [{"at": [1, 3], "name": "A"}, {"at": [4, 3], "name": "B"}, {"at": [8, 3], "name": "N"}]}]
ZONE = {"tool": "set_group", "kind": "zone", "name": "Flat", "ids": ["new-14", "new-15"]}


def source(schema="IFC4X3_ADD2", *more):
    model = house(schema)
    steps = [dict(x, ifc_class="IfcFurnishingElement" if x["ifc_class"] == "IfcFurniture" else "IfcFlowTerminal") if schema == "IFC2X3" and "ifc_class" in x else x for x in STEPS]
    run(model, *steps, ZONE, *more)
    return model


def fetch(model, lib, *steps, finish=True, before=(), **more):
    cs = core.ChangeSet(model, libraries={"House": {"file": lib, "name": "House"}})
    cs.apply(list(before) + [dict({"tool": "append_flat", "library": "House", "rooms": ["Flat"], "at": [0, 0]}, **dict(more, **x)) for x in steps or ({},)])
    if finish:
        cs.finish()
    return cs


def named(model, cls):
    return collections.Counter(x.Name for x in model.by_type(cls))


def state(model, lib):
    return core.read_flat_sources(model, {"House": {"file": lib}})


class FlatTest(unittest.TestCase):
    def sound(self, model):
        self.assertEqual(rule_errors(model), [])
        guids = [x.GlobalId for x in model.by_type("IfcRoot")]
        self.assertEqual(len(guids), len(set(guids)))

    def test_into_an_empty_storey(self):
        """Everything of the flat comes, in every schema, the long walls cut at its corners, and nothing of the neighbour."""
        for schema in SCHEMAS:
            with self.subTest(schema):
                lib, model = source(schema), house(schema)
                was = lib.to_string()
                cs = fetch(model, lib, at=[20, 10])
                self.assertEqual(lib.to_string(), was, "the file it came from is as it was")
                self.assertEqual(named(model, "IfcWall"), {"Front": 1, "Corridor": 1, "Gable": 1, "Party": 1, "Inner": 1}, cs.notes)
                self.assertEqual((named(model, "IfcDoor"), named(model, "IfcWindow")), ({"Inner door": 1, "Entrance": 1}, {"Window B": 1}))
                self.assertEqual((named(model, "IfcSpace"), len(model.by_type("IfcSlab"))), ({"A": 1, "B": 1}, 0))
                by = {x.Name: x for x in model.by_type("IfcProduct")}
                self.assertEqual(box(by["Front"]), ((19.8, 9.8, 0), (26, 10, 2.7)), "cut at the middle of the party wall, which it meets")
                self.assertEqual(box(by["A"])[0], (20, 10, 0))
                self.assertEqual([cs.refs[k].is_a() for k in ("new-1", "new-2", "new-3")], ["IfcElementAssembly", "IfcSpace", "IfcSpace"])
                self.assertEqual({x.Name for x in cs.direct_parts(cs.refs["new-1"])}, {"Inner", "Basin"})
                zone = model.by_type("IfcZone")[0]
                self.assertEqual((zone.Name, {x.Name for r in zone.IsGroupedBy for x in r.RelatedObjects}), ("Flat", {"A", "B"}))
                self.assertEqual(len([b for b in model.by_type("IfcRelSpaceBoundary") if b.RelatingSpace.Name == "A"]) > 4, True)
                self.sound(model)


if __name__ == "__main__":
    unittest.main()
