# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests that no field is passed over in silence (1.67.0, P-403): a field that a step gives a value and the operation does without is
named in a note. Every field a catalogue example leaves out is given the value another example of the same operation has, and the step is
then refused, makes another model, or says so; what is left is SAME, with the reason why nothing should change.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import copy
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
import ifc_model_ops as core  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
STOREY = {"tool": "create_storeys_and_grid", "storeys": [{"name": "Plan 1", "elevation": 0}], "grid": None}
# The value given is the one the step would have had without it, or the one the model has already.
SAME = {
    ("create_element", "storey"): "a part's whole lies on it; another one is refused",
    ("create_element", "z"): "0 is the default",
    ("create_element", "rotation"): "0 is the default",
    ("create_spatial", "elevation"): "its parent's, which it takes when left out",
    ("create_spatial", "rotation"): "0 is the default",
    ("create_task", "schedule"): "its parent's; another one is refused",
    ("create_cost_item", "schedule"): "its parent's; another one is refused",
    ("set_material", "density"): "the material has it already",
    ("set_material", "resource"): "the material has it already",
    ("set_site", "vertical_datum"): "the CRS's own",
    ("set_site", "site_name"): "the site has it already",
    ("cut_terrain", "keep"): "it lies outside the cut",
    ("remove_psets", "materials"): "the material has no such set",
    ("remove_psets", "ids"): "the element has no such set",
    ("edit_type", "predefined_type"): "the type has it already",
    ("set_task_time", "start"): "the task has it already",
    ("set_units", "currency"): "the project has it already",
    ("set_units", "angle"): "the project has it already",
    ("set_units", "convert"): "false is the default",
    ("set_constituents", "name"): "the set has it already",
    ("set_constituents", "ids"): "the elements have the set already",
    ("create_coverings", "top"): "the wall's own top",
    ("create_property_line", "land_id"): "the site has it already",
    ("update_drawing", "sheet"): "the drawing is on it already",
    ("update_drawing", "target_scale"): "the drawing has it already",
    ("create_plan_symbols", "replace"): "there is no other program's symbol to replace",
    ("edit_alignment", "start_height"): "the alignment has it already",
}
GUID = re.compile(r"'[0-3][0-9A-Za-z_$]{21}'")


def leaves(value, path=()):
    for key, x in value.items():
        if key == "tool" and not path:
            continue
        yield path + (key,), x
        if isinstance(x, dict):
            yield from leaves(x, path + (key,))


def at(value, path):
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def put(value, path, x):
    out = copy.deepcopy(value)
    at(out, path[:-1])[path[-1]] = x
    return out


def in_order(m):
    return "(" + ",".join(sorted(m.group(1).split(","))) + ")"


def text_of(model):
    """The model without what differs between two runs: the owner history, the GlobalIds and the order IfcOpenShell gives a relationship's elements."""
    lines = (re.sub(r"\((#\d+(?:,#\d+)+)\)", in_order, line) if "=IFCREL" in line else re.sub(r"=IFCOWNERHISTORY\(.*", "=OWNERHISTORY", line) for line in model.to_string().split("\n") if not line.startswith("FILE_"))
    return GUID.sub("GUID", "\n".join(lines))


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class IgnoredTest(unittest.TestCase):
    def test_every_field_counts_or_is_named(self):
        import ifcopenshell
        import test_core
        steps, given = test_core.examples(), {}
        for op in steps:
            for path, x in leaves(op):
                if x is not None and x != [] and path not in given.setdefault(op["tool"], {}):
                    given[op["tool"]][path] = x
        model = test_core.base_model()
        cs = core.ChangeSet(model)

        def trial(text, refs, op):
            m = ifcopenshell.file.from_string(text)
            other = core.ChangeSet(m, changeset_id="probe")  # the same GlobalIds in both, so that nothing sorted by them differs
            other.n_created = cs.n_created
            other.refs.update({k: m.by_id(i) for k, i in refs.items()})
            try:
                other.apply([op])
            except core.ModelOpsError as exc:
                return None, str(exc)
            return text_of(m), list(other.notes)
        tried, silent, probes = set(), set(), 0
        for op in steps:
            name, has, todo = op["tool"], tuple(sorted(k for k in op if op[k] is not None)), []
            for path, x in given.get(name, {}).items():
                if at(op, path) in (None, []) and (len(path) == 1 or isinstance(at(op, path[:-1]), dict)) and (name, path, has) not in tried:
                    tried.add((name, path, has))
                    todo.append((path, x))
            if todo:
                refs = {}
                for key, e in cs.refs.items():
                    try:
                        refs[key] = model.by_id(e.id()).id()
                    except RuntimeError:
                        pass  # an earlier step took it away
                text = model.to_string()
                plain = trial(text, refs, op)
                self.assertIsNotNone(plain[0], "%s: %s" % (name, plain[1]))
                for path, x in todo:
                    probes += 1
                    if trial(text, refs, put(op, path, x)) == plain:
                        silent.add((name, ".".join(path)))
            cs.apply([op])
        self.assertGreater(probes, 400)
        self.assertEqual(sorted(silent - set(SAME)), [], "passed over without a word: let the operation use, refuse or name them")
        self.assertEqual(sorted(set(SAME) - silent), [], "no longer passed over: take them out of SAME")

    def noted(self, *steps):
        import test_core
        cs = core.ChangeSet(test_core.base_model("IFC4"))
        cs.apply([STOREY, *steps])
        return [n for n in cs.notes if "not used here" in n]

    def test_notes(self):
        plate = {"tool": "create_element", "storey": "Plan 1", "ifc_class": "IfcPlate", "at": None, "rotation": 0, "shape": {"profile": "polygon", "outline": [[1, 1], [3, 1], [3, 2]], "depth": 0.02}}
        self.assertEqual(self.noted(plate), [], "null and 0 say nothing")
        self.assertEqual(self.noted({**plate, "at": [5, 5], "rotation": 90}), ["create_element: at and rotation given but not used here: a polygon's outline lies in the storey's plane as it is"])
        self.assertEqual(self.noted({**plate, "shape": {**plate["shape"], "radius": 0.5}}), ["create_element: shape.radius given but not used here"])
        self.assertEqual(self.noted({"tool": "create_elements", "operation": "create_element", "common": {**{k: v for k, v in plate.items() if k != "tool"}, "part_names": {"panel": "P"}}, "items": [{"name": "A"}, {"name": "B"}]}),
                         ["create_element: part_names given but not used here"], "said once")
        kind = {"tool": "define_type", "kind": "wall", "name": "W", "layers": [{"material": "Wood", "thickness": 0.1}], "width": 1, "height": 2}
        self.assertEqual(self.noted(kind), ["define_type: width, height given but not used here"])
        site = {"tool": "set_site", "latitude": 59, "longitude": 18, "rotation": 30}
        self.assertEqual(self.noted(site), ["set_site: rotation given but not used here: it turns the model on the map, which needs a crs"])


if __name__ == "__main__":
    unittest.main()
