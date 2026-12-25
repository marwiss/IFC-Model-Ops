# SPDX-License-Identifier: AGPL-3.0-or-later
"""Elements that another program wrote without an ObjectPlacement (1.128.0; Dataspatium's P-2501), which IFC allows: an assembly whose parts have
their own places, or a wall. A step that needs the place refuses it in words with nothing changed; no step falls over it.

    uv run --no-project --with ifcopenshell --with pytest python -I -m unittest tests.test_no_placement
"""
import importlib.util
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ifc_model_ops as core  # noqa: E402
if importlib.util.find_spec("ifcopenshell") is None:
    raise unittest.SkipTest("needs IfcOpenShell")
import ifcopenshell  # noqa: E402
from test_shapes import house, run  # noqa: E402


def wall(name, y, x=0):
    return {"tool": "create_wall", "storey": "Plan 1", "start": [x, y], "end": [x + 6, y], "thickness": 0.2, "height": 2.6, "name": name}


def model_of(schema):
    """(the model as text, {name: GlobalId}): an assembly of two walls, one with a door, a wall, a wall in line with it, a slab with a hole and a stair."""
    model = house(schema)
    cs = run(model, wall("A", 0), wall("B", 5), wall("C", 10), wall("D", 10, 6),
             {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "sill": 0, "width": 0.9, "height": 2.1, "fill": "door", "name": "Door"},
             {"tool": "create_opening", "wall_id": "new-3", "offset": 1, "sill": 0, "width": 0.9, "height": 2.1, "fill": "door", "name": "Door C"},
             {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 20], [6, 20], [6, 24], [0, 24]], "thickness": 0.2, "name": "S"},
             {"tool": "create_slab_opening", "slab_id": "new-7", "at": [1, 21], "width": 1, "length": 1},
             {"tool": "create_assembly", "ids": ["new-1", "new-2"], "name": "W", "storey": "Plan 1"})
    ids = {k: cs.refs["new-%d" % i].GlobalId for k, i in (("A", 1), ("B", 2), ("C", 3), ("D", 4), ("Door", 5), ("S", 7), ("W", 9))}
    return model.to_string(), ids


def steps(e, i):
    """Steps that take the element e, by its GlobalId."""
    whole = {"tool": "create_assembly", "name": "Two", "storey": "Plan 1"}
    return [{"tool": "transform_elements", "ids": [e], "dx": 1, "dy": 0, "dz": 0}, {"tool": "rotate_elements", "ids": [e], "angle": 30, "about": [0, 0]},
            {"tool": "mirror_elements", "ids": [e], "start": [0, 30], "end": [1, 30]}, {"tool": "copy_elements", "ids": [e], "dx": 0, "dy": 40, "dz": 0},
            {"tool": "copy_elements", "ids": [e], "dx": 0, "dy": 40, "dz": 0, "angle": 90, "about": [0, 0]}, {"tool": "array_elements", "ids": [e], "count": 3, "dx": 0, "dy": 40, "dz": 0},
            {"tool": "remove_from_assembly", "ids": [e]}, {"tool": "add_to_assembly", "whole": i["W"], "ids": [e]}, {"tool": "add_to_assembly", "whole": e, "ids": [i["C"]]},
            {"tool": "release_assemblies", "ids": [e]}, {"tool": "remove_assembly", "ids": [e]}, dict(whole, ids=[e, i["D"]]), {"tool": "nest_elements", "ids": [e], "host": i["D"]},
            {"tool": "nest_elements", "ids": [i["D"]], "host": e}, {"tool": "edit_storey", "storey": "Plan 1", "elevation": 0.5, "contents": "move"},
            {"tool": "edit_storey", "storey": "Plan 1", "elevation": 0.5, "contents": "stay"}, {"tool": "edit_element", "id": e, "name": "Other"}, {"tool": "edit_element", "id": e, "thickness": 0.3},
            {"tool": "edit_element", "id": e, "height": 3}, {"tool": "change_class", "ids": [e], "ifc_class": "IfcBuildingElementProxy"}, {"tool": "compute_quantities", "ids": [e]},
            {"tool": "delete_elements", "ids": [e], "confirm": True}, {"tool": "extend_walls", "ids": [e], "to": i["S"]},
            {"tool": "extend_walls", "ids": [i["C"]], "to": e}, {"tool": "split_wall", "id": e, "at": 3}, {"tool": "merge_walls", "ids": [i["D"], e]}, {"tool": "join_walls", "ids": [e, i["D"]], "join": "mitre"},
            {"tool": "split_slab", "id": e, "line": [[3, 19], [3, 25]]}, {"tool": "create_opening", "wall_id": e, "offset": 3, "sill": 1, "width": 1, "height": 1, "fill": "window"},
            {"tool": "create_slab_opening", "slab_id": e, "at": [3, 21], "width": 1, "length": 1}, {"tool": "clip_elements", "ids": [e], "by": i["S"], "keep": "below"},
            {"tool": "clip_elements", "ids": [i["C"]], "by": e, "keep": "below"}, {"tool": "create_coverings", "ids": [e], "predefined_type": "CLADDING", "thickness": 0.05},
            {"tool": "create_footings", "ids": [e], "width": 0.6, "depth": 0.3}, {"tool": "align_walls", "ids": [e], "to": i["D"], "side": "left"}, {"tool": "align_walls", "ids": [i["D"]], "to": e, "side": "left"},
            {"tool": "create_line", "name": "L", "points": [[0, 0, 0], [1, 0, 0]], "element": e}, {"tool": "rebuild_as_extrusion", "ids": [e]}, {"tool": "repair_geometry", "ids": [e]},
            {"tool": "create_port", "element": e, "at": [0, 0, 0]}, {"tool": "define_type_from_element", "id": e, "name": "T"}, {"tool": "set_clearance", "id": e, "box": {"x": 1, "y": 1, "depth": 1}},
            {"tool": "create_spaces"}, {"tool": "copy_building"}, {"tool": "rebase_coordinates", "point": [100, 100, 0], "confirm": True}]


class NoPlacementTest(unittest.TestCase):
    maxDiff = None

    def test_no_step_falls_over_it(self):
        fell = {}
        for schema in ("IFC2X3", "IFC4X3_ADD2"):
            text, ids = model_of(schema)
            for name in ("W", "A", "C", "S", "Door"):
                was = ifcopenshell.file.from_string(text)
                was.by_guid(ids[name]).ObjectPlacement = None
                was = was.to_string()
                for step in steps(ids[name], ids):
                    model = ifcopenshell.file.from_string(was)
                    if step["tool"] == "copy_building":
                        step = dict(step, id=model.by_type("IfcBuilding")[0].GlobalId, name="Other", at=[60, 0])
                    try:
                        core.ChangeSet(model).apply([step])
                    except core.ModelOpsError as exc:
                        if re.search(r"\b[A-Z]\w*Error: ", str(exc)):
                            fell.setdefault((step["tool"], name), str(exc)[:200])
                        self.assertNotIn("takes no field", str(exc))
        self.assertEqual(fell, {})

    def test_a_sloping_slab(self):
        model = house("IFC4")
        cs = run(model, {"tool": "create_slab", "storey": "Plan 1", "outline": [[0, 0], [6, 0], [6, 4], [0, 4]], "thickness": 0.2,
                         "slope": {"direction": 0, "angle": 10, "rise": None, "at": None}})
        e = cs.refs["new-1"]
        e.ObjectPlacement = None
        with self.assertRaisesRegex(core.ModelOpsError, "no local placement to mirror"):
            run(model, {"tool": "mirror_elements", "ids": [e.GlobalId], "start": [0, 9], "end": [1, 9]})

    def test_an_assembly_of_a_library(self):
        for schema in ("IFC2X3", "IFC4", "IFC4X3_ADD2"):
            for gone in ("W", "B"):
                with self.subTest(schema=schema, gone=gone):
                    text, ids = model_of(schema)
                    lib, model = ifcopenshell.file.from_string(text), house(schema)
                    lib.by_guid(ids[gone]).ObjectPlacement = None
                    before = model.to_string()
                    cs = core.ChangeSet(model, libraries={"Lib": {"file": lib, "name": "Lib", "uri": "https://example.com/lib.ifc"}})
                    with self.assertRaisesRegex(core.ModelOpsError, "%r in the library has no placement" % gone):
                        cs.apply([{"tool": "append_element", "library": "Lib", "element": "W", "at": [0, 0]}])
                    self.assertEqual(model.to_string(), before)


if __name__ == "__main__":
    unittest.main()
