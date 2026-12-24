# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests that the core keeps the catalogue's bounds by itself (P-403, 1.126.0): each number, count and value list that the schema of an
operation bounds is tried just outside its bound, in the place where the catalogue's examples give the field, without any validator before
the core. The step is then refused; what the core takes all the same is TAKEN, with the reason.

    uv run --no-project --with ifcopenshell --with ifc5d --with pytest python -I -m unittest discover -s tests
"""
import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
import ifc_model_ops as core  # noqa: E402

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None
MOST = 2000  # a longer list than this is not made here
EMPTY = "an empty list is the same as none given, and the step names others"
TWICE = "a value named twice counts once, and there are no more values than the bound"
TAKEN = {
    ("create_structural_member", "end_release", "maxItems"): TWICE,
    ("remove_properties", "profiles", "minItems"): EMPTY,
    ("set_constituents", "ids", "minItems"): EMPTY,
    ("set_properties", "materials", "minItems"): EMPTY,
    ("set_properties", "profiles", "minItems"): EMPTY,
    ("set_task_time", "recurrence.days", "maxItems"): TWICE,
    ("set_task_time", "recurrence.months", "maxItems"): TWICE,
    ("set_task_time", "recurrence.weekdays", "maxItems"): TWICE,
}


def outside(schema, value):
    """[(the bound, a value just outside it)] of a field that has the value."""
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    step = 1 if isinstance(value, int) and "number" not in (schema.get("type") if isinstance(schema.get("type"), list) else [schema.get("type")]) else 0.001
    if number and "minimum" in schema:
        yield "minimum", schema["minimum"] - step
    if number and "exclusiveMinimum" in schema:
        yield "exclusiveMinimum", schema["exclusiveMinimum"]
    if number and "maximum" in schema:
        yield "maximum", schema["maximum"] + step
    if isinstance(value, str) and "enum" in schema:
        yield "enum", "no such value"
    if isinstance(value, list) and value and schema.get("maxItems", MOST) < MOST:
        yield "maxItems", [copy.deepcopy(value[i % len(value)]) for i in range(schema["maxItems"] + 1)]
    if isinstance(value, list) and value and schema.get("minItems", 0) > 0:
        yield "minItems", value[:schema["minItems"] - 1]


def places(schema, value, path=()):
    """(path, schema, value) of every field of a step, the first item standing for a list's."""
    if isinstance(value, dict):
        for key, inner in (schema.get("properties") or {}).items():
            if key in value and key != "tool" and value[key] is not None:
                yield path + (key,), inner, value[key]
                yield from places(inner, value[key], path + (key,))
    elif isinstance(value, list) and value and isinstance(schema.get("items"), dict):
        yield path + (0,), schema["items"], value[0]
        yield from places(schema["items"], value[0], path + (0,))


def put(op, path, x):
    out = copy.deepcopy(op)
    inner = out
    for key in path[:-1]:
        inner = inner[key]
    inner[path[-1]] = x
    return out


@unittest.skipUnless(HAS_IFCOPENSHELL, "needs IfcOpenShell")
class BoundsTest(unittest.TestCase):
    maxDiff = None

    def test_every_bound_is_kept(self):
        import ifcopenshell
        import test_core
        catalogue = json.loads((ROOT / "model-ops.json").read_text(encoding="utf-8"))
        schemas = {o["name"]: o["operation"] for o in catalogue["operations"]}
        model = test_core.base_model()
        cs = core.ChangeSet(model)
        tried, taken = set(), {}
        for op in test_core.examples():
            name, todo = op["tool"], []
            for path, schema, value in places(schemas[name], op):
                shown = ".".join("[]" if isinstance(k, int) else k for k in path)
                for bound, x in outside(schema, value):
                    if (name, shown, bound) not in tried:
                        tried.add((name, shown, bound))
                        todo.append((shown, bound, put(op, path, x), x))
            if todo:
                refs = {}
                for key, e in cs.refs.items():
                    try:
                        refs[key] = model.by_id(e.id()).id()
                    except RuntimeError:
                        pass  # an earlier step took it away
                text = model.to_string()
                m = None
                for shown, bound, step, x in todo:
                    m = m or ifcopenshell.file.from_string(text)
                    other = core.ChangeSet(m, changeset_id="probe")
                    other.n_created = cs.n_created
                    other.refs.update({k: m.by_id(i) for k, i in refs.items()})
                    try:
                        other.apply([step])
                        taken[(name, shown, bound)] = x if not isinstance(x, list) else "%d items" % len(x)
                        m = None
                    except core.ModelOpsError:
                        if m.to_string() != text:
                            m = None
            cs.apply([op])
        self.assertGreater(len(tried), 500)
        self.assertEqual({k: v for k, v in taken.items() if k not in TAKEN}, {}, "taken outside the catalogue's bound: refuse them")
        self.assertEqual(sorted(set(TAKEN) - set(taken)), [], "refused now: take them out of TAKEN")


if __name__ == "__main__":
    unittest.main()
