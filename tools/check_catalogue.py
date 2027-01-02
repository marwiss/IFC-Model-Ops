# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check model-ops.json, the catalogue of operations: its structure, and every example against its schemas.

Usage, from the repository's root: python -I tools/check_catalogue.py [catalogue]
Prints each problem and exits 1, or exits 0 when the catalogue is clean. Python 3.11 or later, standard library only.
"""

import json
import math
import os
import re
import sys
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parent.parent / "model-ops.json"

TOP = ("catalogue", "form", "ifcopenshell", "conventions", "limits", "enums", "errors", "operations", "tools", "reads")
CONVENTIONS = ("length", "angle", "coordinates", "ids", "guid_pattern", "ref_pattern", "additive", "examples", "reads")
LIMIT = ("value", "unit", "applies", "where")
ENUM = ("values", "where")
ERRORS = ("form", "codes")
ERROR_FORM = ("code", "message", "step", "field", "hint")  # the fields of an error, in their order
ERROR_CODE = ("raised", "hint")
RAISED = ("check", "apply", "merge", "host")  # by the check of steps, by the core applying them, by a merge, or by the command line and MCP server
OPERATION = ("name", "since", "effect", "ref", "server", "summary", "description", "operation", "tool", "limits", "examples")
EXAMPLE = ("tool", "operation")
TOOL = ("name", "summary", "description", "tool")
READ = ("name", "since", "effect", "takes", "summary", "description", "tool", "returns", "examples")  # what changes nothing
TAKES_OF = ("model", "versions")  # an open model, or two versions of a file
HOSTS_OWN = ("dataset", "note", "tool", "arguments", "args", "session", "model")  # what a host adds to the arguments itself
UNITS = ("m", "deg", "count", "characters", "ratio")
APPLIES = ("validator", "core", "both")
EFFECTS = ("create", "change", "delete", "project")
REFS = ("one", "per_item", "none")
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
TYPES = ("object", "array", "string", "number", "integer", "boolean", "null")
# The JSON Schema keywords the catalogue may use (validate() knows them all), and the annotations it may carry.
KEYWORDS = ("type", "const", "enum", "properties", "required", "additionalProperties", "items", "minItems", "maxItems",
            "minimum", "maximum", "exclusiveMinimum", "maxLength", "pattern", "minProperties", "propertyNames")
ANNOTATIONS = ("description", "x-enum")


def load(path):
    """The catalogue at path; a ValueError for a duplicate key or a number JSON does not have (NaN, Infinity)."""
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate key %r" % key)
            out[key] = value
        return out

    def constant(name):
        raise ValueError("%s is not JSON" % name)
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs, parse_constant=constant)


# ---- a validator for the keywords of KEYWORDS (draft 2020-12 semantics) ----------------------------------------------

def kind(value):
    """The JSON type of a value: null, boolean, number, string, array or object (None for anything else)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return None


def is_type(value, name):
    """Whether a value is of a JSON Schema type; an integer is a number without a fraction (2.0 too), never a boolean."""
    if name == "integer":
        return kind(value) == "number" and (isinstance(value, int) or (math.isfinite(value) and float(value).is_integer()))
    return kind(value) == name


def same(a, b):
    """Equality as JSON sees it: true is not 1, and 1 is 1.0."""
    if kind(a) != kind(b):
        return False
    if kind(a) == "array":
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if kind(a) == "object":
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def ecma(pattern):
    """A JSON Schema (ECMA-262) pattern for Python's re: '$' outside a class is the end of the text, never before a last newline."""
    out, i, in_class = [], 0, False
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            out.append(pattern[i:i + 2])
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
        elif c == "$":
            c = r"\Z"
        out.append(c)
        i += 1
    return re.compile("".join(out))


def validate(schema, value, where="$"):
    """The problems of a value against a schema, as 'where: what' texts; empty when it is valid."""
    out = []
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(is_type(value, t) for t in types):
            return ["%s: %s is not %s" % (where, kind(value), " or ".join(types))]
    if "const" in schema and not same(value, schema["const"]):
        out.append("%s: is not %s" % (where, json.dumps(schema["const"])))
    if "enum" in schema and not any(same(value, v) for v in schema["enum"]):
        out.append("%s: %s is not one of the enum's values" % (where, json.dumps(value, ensure_ascii=False)))
    if kind(value) == "number":
        if "minimum" in schema and value < schema["minimum"]:
            out.append("%s: %s is less than %s" % (where, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            out.append("%s: %s is more than %s" % (where, value, schema["maximum"]))
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            out.append("%s: %s is not more than %s" % (where, value, schema["exclusiveMinimum"]))
    if kind(value) == "string":
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append("%s: longer than %d characters" % (where, schema["maxLength"]))
        if "pattern" in schema and not ecma(schema["pattern"]).search(value):
            out.append("%s: does not match %s" % (where, schema["pattern"]))
    if kind(value) == "array":
        if "minItems" in schema and len(value) < schema["minItems"]:
            out.append("%s: fewer than %d items" % (where, schema["minItems"]))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append("%s: more than %d items" % (where, schema["maxItems"]))
        if "items" in schema:
            for i, item in enumerate(value):
                out += validate(schema["items"], item, "%s[%d]" % (where, i))
    if kind(value) == "object":
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                out.append("%s: %s is required" % (where, key))
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            out.append("%s: fewer than %d properties" % (where, schema["minProperties"]))
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if "propertyNames" in schema:
                out += ["%s: name %s" % (where, p.split(": ", 1)[1]) for p in validate(schema["propertyNames"], key, where)]
            if key in props:
                out += validate(props[key], item, "%s.%s" % (where, key))
            elif extra is False:
                out.append("%s: %s is not a field of it" % (where, key))
            elif isinstance(extra, dict):
                out += validate(extra, item, "%s.%s" % (where, key))
    return out


# ---- the catalogue's structure ---------------------------------------------------------------------------------------

def keys(obj, expected, where):
    """Problems unless obj is an object with exactly the expected keys in that order."""
    if not isinstance(obj, dict):
        return ["%s: must be an object" % where]
    if tuple(obj) == tuple(expected):
        return []
    missing = [k for k in expected if k not in obj]
    extra = [k for k in obj if k not in expected]
    if missing or extra:
        said = (["missing " + ", ".join(missing)] if missing else []) + (["unknown " + ", ".join(extra)] if extra else [])
        return ["%s: %s" % (where, "; ".join(said))]
    return ["%s: keys must come in the order %s" % (where, ", ".join(expected))]


def text(value, where, one_line=False):
    """Problems unless value is a text that is not blank (and, with one_line, has no line break)."""
    if not isinstance(value, str) or not value.strip():
        return ["%s: must be a non-empty text" % where]
    return ["%s: must be one line" % where] if one_line and "\n" in value else []


def check_schema(schema, where, enums):
    """Problems of a schema itself: only KEYWORDS and ANNOTATIONS, known types, patterns that compile, and an x-enum that names an
    enum of the catalogue whose values (with null where the field may be null) are the schema's enum."""
    if not isinstance(schema, dict):
        return ["%s: a schema must be an object" % where]
    out = ["%s: unsupported keyword %s" % (where, k) for k in schema if k not in KEYWORDS + ANNOTATIONS]
    types = schema.get("type", [])
    for t in types if isinstance(types, list) else [types]:
        if not isinstance(t, str) or t not in TYPES:
            out.append("%s: unknown type %r" % (where, t))
    if "pattern" in schema:
        try:
            ecma(schema["pattern"])
        except (re.error, TypeError) as exc:
            out.append("%s: pattern does not compile (%s)" % (where, exc))
    if "x-enum" in schema:
        named = enums.get(schema["x-enum"]) if isinstance(enums.get(schema["x-enum"]), dict) else None
        if named is None:
            out.append("%s: x-enum %r is not an enum of the catalogue" % (where, schema["x-enum"]))
        elif not same([v for v in schema.get("enum", []) if v is not None], named.get("values")):
            out.append("%s: enum differs from the catalogue's enum %s" % (where, schema["x-enum"]))
    props = schema.get("properties") or {}
    out += ["%s: requires %s, which is not among its properties" % (where, k) for k in schema.get("required", ()) if props and k not in props]
    for name, sub in props.items():
        out += check_schema(sub, "%s.%s" % (where, name), enums)
    for key in ("items", "propertyNames") + (("additionalProperties",) if isinstance(schema.get("additionalProperties"), dict) else ()):
        if key in schema:
            out += check_schema(schema[key], "%s/%s" % (where, key), enums)
    return out


def check_operation(op, i, limits, enums):
    where = "operations[%d]" % i
    out = keys(op, OPERATION, where)
    if out:
        return out
    name = op["name"]
    where = "operation %s" % name
    if not isinstance(name, str) or not SNAKE.match(name):
        out.append("%s: name must be snake_case" % where)
    if not isinstance(op["since"], str) or not SEMVER.match(op["since"]):
        out.append("%s: since must be a version such as 1.0.0" % where)
    if op["effect"] not in EFFECTS:
        out.append("%s: effect must be one of %s" % (where, ", ".join(EFFECTS)))
    if op["ref"] not in REFS:
        out.append("%s: ref must be one of %s" % (where, ", ".join(REFS)))
    elif op["ref"] != "none" and op["effect"] != "create":
        out.append("%s: only an operation that creates gives refs" % where)
    if not isinstance(op["server"], bool):
        out.append("%s: server must be true or false" % where)
    out += text(op["summary"], where + ": summary", one_line=True) + text(op["description"], where + ": description")
    schema = op["operation"]
    out += check_schema(schema, where + ": operation", enums)
    if isinstance(schema, dict):
        if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
            out.append("%s: operation must be of type object with additionalProperties false" % where)
        if not same((schema.get("properties") or {}).get("tool"), {"const": name}) or "tool" not in schema.get("required", ()):
            out.append('%s: operation must require tool, {"const": "%s"}' % (where, name))
    out += check_schema(op["tool"], where + ": tool", enums)
    if not isinstance(op["limits"], list) or len(set(map(str, op["limits"]))) != len(op["limits"]):
        out.append("%s: limits must be a list of names without repeats" % where)
    else:
        out += ["%s: limit %s is not in the catalogue's limits" % (where, x) for x in op["limits"] if x not in limits]
    if not isinstance(op["examples"], list) or not op["examples"]:
        return out + ["%s: needs at least one example" % where]
    for j, example in enumerate(op["examples"]):
        at = "%s: examples[%d]" % (where, j)
        bad = keys(example, EXAMPLE, at)
        if bad:
            out += bad
            continue
        out += validate(op["tool"], example["tool"], at + ".tool") if isinstance(op["tool"], dict) else []
        out += validate(schema, example["operation"], at + ".operation") if isinstance(schema, dict) else []
    return out


# ---- the refs of the examples (conventions.examples) ------------------------------------------------------------------

REF = re.compile(r"^new-([1-9][0-9]*)$")
# The fields that name an element, as the examples use them.
NAMING = ("outlet", "type", "id", "ids", "wall_id", "slab_id", "to", "by", "part_of", "whole", "element", "port", "other", "origin_port", "realizing_element")
# The operations that repair or rearrange a file another program made: their examples speak of that file, not of the change set's model.
OTHER_MODEL = ("attach_fill", "rebase_coordinates", "merge_storeys", "edit_storey", "adopt_guids", "renew_guids", "remove_representation", "rebuild_as_extrusion", "merge_stacked",
               "repair_geometry", "move_spatial")
# What a ref names, by the operation that made it; every other operation that gives refs makes elements.
MAKES = {"create_type": "type", "define_type": "type", "append_type": "type", "lift_type": "type", "define_type_from_element": "type", "create_building": "building", "copy_building": "building",
         "create_terrain": "terrain", "create_property_line": "annotation", "create_drawing": "annotation", "create_phase": "phase",
         "create_site": "site", "create_grid": "grid", "create_dimension": "annotation", "create_line": "annotation", "create_annotation": "annotation", "create_surface_feature": "element", "create_pavement": "element", "split_along": "element", "array_along": "element", "create_surface_layer": "element", "create_spatial": "spatial",
         "create_group": "group", "create_port": "port", "create_work_schedule": "schedule", "copy_work_schedule": "schedule", "create_task": "phase",
         "create_cost_schedule": "cost_schedule", "create_cost_item": "cost_item", "create_context": "context",
         "create_work_calendar": "calendar", "create_alignment": "alignment",
         "create_structural_model": "structural_model", "create_structural_connection": "node", "create_structural_member": "member",
         "create_load_group": "load_group", "create_structural_load": "load", "create_resource": "resource", "create_objective": "objective",
         "add_classification": "classification", "create_action_request": "request", "create_project_order": "order"}
# The kinds a ref may name, by field, and by operation and field where the operation takes fewer or more.
TAKES = {"type": ("type",)}
TAKES_BY_OPERATION = {("move_origin", "id"): ("element", "type"), ("cut_terrain", "id"): ("terrain",), ("grade_terrain", "id"): ("terrain",), ("grade_terrain", "alignment"): ("alignment",), ("copy_building", "id"): ("building",), ("create_existing_building", "building"): ("building",), ("set_reference_designation", "designations.id"): ("type", "element", "terrain", "building"),
                      ("update_drawing", "id"): ("annotation",), ("remove_drawing", "id"): ("annotation",),
                      ("create_phase", "sequence_after"): ("phase",), ("assign_phase", "phase"): ("phase",), ("remove_phase", "id"): ("phase",),
                      ("edit_type", "id"): ("type",), ("create_building", "site"): ("site", "spatial"), ("create_grid", "container"): ("site", "building", "spatial"),
                      ("create_grid", "storeys"): (), ("edit_grid", "grid"): ("grid",),
                      ("create_dimension", "container"): ("site", "building", "spatial"),
                      ("create_spatial", "parent"): ("site", "building", "spatial"), ("create_surface_feature", "element"): ("element",), ("edit_surface_feature", "id"): ("element",), ("edit_sections", "id"): ("element",), ("edit_surface_layer", "id"): ("element",), ("create_line", "element"): ("site", "building", "spatial", "element", "alignment"), ("create_annotation", "element"): ("site", "building", "spatial", "element", "alignment"),
                      ("set_group", "ids"): ("element", "terrain", "spatial", "port"), ("add_to_assembly", "whole"): ("element",),
                      ("create_group", "ids"): ("element", "terrain", "spatial", "group", "port"), ("create_group", "parent"): ("group",),
                      ("create_group", "spatial"): ("site", "building", "spatial"), ("create_group", "origin_port"): ("port",),
                      ("create_port", "element"): ("element",), ("connect_ports", "port"): ("port",), ("create_run", "from_port"): ("port",), ("create_run", "to_port"): ("port",), ("connect_ports", "other"): ("port",),
                      ("connect_ports", "realizing_element"): ("element",), ("edit_port", "port"): ("port",), ("set_port_sizes", "ids"): ("element", "port"), ("change_group_class", "ids"): ("group",),
                      **{(op, "ids"): ("element", "terrain", "spatial", "group", "building", "site", "storey") for op in ("create_action_request", "create_project_order")},
                      ("create_project_order", "requests"): ("request",), ("create_project_order", "tasks"): ("phase",),
                      ("create_task", "schedule"): ("schedule",), ("create_task", "parent"): ("phase",), ("create_task", "after"): ("phase",),
                      ("set_task_time", "task"): ("phase",), ("link_tasks", "from"): ("phase",), ("link_tasks", "to"): ("phase",),
                      ("edit_property_line", "id"): ("annotation",), ("create_property_line", "boundary"): ("annotation",), ("edit_property_line", "boundary"): ("annotation",),
                      ("copy_work_schedule", "schedule"): ("schedule",), ("move_task", "schedule"): ("schedule",),
                      ("move_task", "task"): ("phase",), ("move_task", "parent"): ("phase",), ("move_task", "before"): ("phase",), ("edit_cost_item", "parent"): ("cost_item",),
                      ("edit_cost_item", "before"): ("cost_item",), ("edit_cost_item", "schedule"): ("cost_schedule",),
                      ("create_cost_item", "schedule"): ("cost_schedule",), ("create_cost_item", "parent"): ("cost_item",), ("assign_cost", "item"): ("cost_item",),
                      ("edit_cost_item", "item"): ("cost_item",), ("remove_cost_item", "item"): ("cost_item",), ("edit_work_calendar", "calendar"): ("calendar",),
                      ("assign_work_calendar", "calendar"): ("calendar",), ("assign_work_calendar", "ids"): ("schedule", "phase"),
                      ("edit_alignment", "id"): ("alignment",), ("set_stationing", "id"): ("alignment",), ("set_line_events", "id"): ("alignment",), ("place_along", "alignment"): ("alignment",), ("array_along", "alignment"): ("alignment",),
                      ("create_element", "shape.alignment.id"): ("alignment",), ("compute_space_boundaries", "spaces"): ("spatial",),
                      ("create_context", "parent"): ("context",),
                      **{(op, "model"): ("structural_model",) for op in ("create_structural_connection", "create_structural_member", "create_load_group")},
                      ("create_structural_model", "building"): ("building",), ("create_structural_connection", "members"): ("member",),
                      ("create_load_group", "groups.id"): ("load_group",), ("edit_structural_item", "groups.id"): ("load_group",),
                      ("create_structural_load", "on"): ("node", "member"), ("create_structural_load", "group"): ("load_group",),
                      ("edit_structural_item", "id"): ("structural_model", "node", "member", "load_group", "load"), ("edit_structural_item", "group"): ("load_group",),
                      ("create_resource", "parent"): ("resource",), ("edit_resource", "resource"): ("resource",), ("assign_resource", "resource"): ("resource",),
                      **{(op, "tasks"): ("phase",) for op in ("create_resource", "assign_resource")},
                      **{(op, "objective"): ("objective",) for op in ("edit_objective", "assign_objective", "remove_objective")},
                      **{(op, "ids"): ("element", "type", "terrain", "phase", "spatial", "group", "building", "site", "storey") for op in ("create_objective", "assign_objective")},
                      ("set_service_life", "ids"): ("element", "type", "terrain"), ("set_performance_history", "ids"): ("building", "element"), ("set_measured_air_flow", "readings.id"): ("element",),
                      ("assign_phase", "ids"): ("element", "terrain", "spatial", "group"),
                      ("set_constituents", "ids"): ("element", "type"), ("set_shape_aspect", "id"): ("element", "type"), ("set_clearance", "id"): ("element",),
                      ("assign_cost", "ids"): ("element", "terrain", "phase", "spatial"), ("assign_actor", "ids"): ("element", "terrain", "phase", "spatial", "group", "building", "site", "storey")}
ELEMENTS = ("element", "terrain")
# The operations whose refs may name anything a ref names: set_entity_attributes changes any instance and refers to any.
TAKES_ANY = ("set_entity_attributes",)


GUID = re.compile(r"^[0-9A-Za-z_$]{22}$")


def in_change_set(operation):
    """Whether an example is of the examples' change set: not one that names an element of another model by its GlobalId or
    STEP id or repairs one (OTHER_MODEL), takes a type from a library, or makes rooms (create_spaces needs walls that close). A name, as copy_building's id may
    be, is the change set's."""
    o = operation
    swept = (o["shape"].get("alignment") if isinstance(o.get("shape"), dict) else None) or {}
    named = [o.get(k) for k in NAMING if k != "ids"] + list(o.get("ids") or []) + list(o.get("segments") or []) + list(o.get("spaces") or []) + [swept.get("id")] + [i.get("id") for i in (o.get("items") or []) + (o.get("readings") or []) if isinstance(i, dict)]
    foreign = [n for n in named if isinstance(n, int) or (isinstance(n, str) and GUID.match(n) and not REF.match(n))]
    return not (o.get("tool") == "create_spaces" or o.get("tool") in OTHER_MODEL or o.get("library") is not None or foreign)


def refs_made(operation, ref):
    """How many refs an example of the change set gives, by its operation's ref (one, per_item or none)."""
    if ref == "one":
        return 1
    if ref != "per_item":
        return 0
    o = operation
    if o.get("tool") == "create_spaces":
        return len(o.get("rooms") or [])
    if o.get("tool") == "array_along":
        return (o.get("count") or 1) - 1
    if o.get("tool") == "create_run":  # a segment for each stretch, a bend where it turns, and the two ports at its ends
        ways = [[y - x for x, y in zip(a + [0] * (3 - len(a)), b + [0] * (3 - len(b)))] for a, b in zip(o.get("path") or [], (o.get("path") or [])[1:])]
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model-ops.json"), encoding="utf-8") as f:
            least = json.load(f)["limits"]["min_bend_angle"]["value"]
        cosine = lambda d, e: sum(x * y for x, y in zip(d, e)) / (math.hypot(*d) * math.hypot(*e))  # noqa: E731
        return 2 + len(ways) + sum(cosine(d, e) <= math.cos(math.radians(least)) for d, e in zip(ways, ways[1:]))
    if o.get("tool") == "split_along":
        return len(o.get("at") or [])
    if o.get("tool") == "create_elements":
        return 0 if o.get("operation") == "connect_ports" else len(o.get("items") or [])
    return len(o.get("ids") or []) * (o["count"] - 1 if isinstance(o.get("count"), int) else 1) * (len(o.get("storeys") or []) or 1)


def refs_named(value, path=()):
    """The refs in an example's operation, each with the field that names it (designations.id for a list of objects)."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from refs_named(v, path + (k,))
    elif isinstance(value, list):
        for v in value:
            yield from refs_named(v, path)
    elif isinstance(value, str) and REF.match(value):
        yield ".".join(path), value


def check_refs(ops):
    """The examples of the change set in the catalogue's order: each ref names what an earlier example made, of a kind its field
    takes, and not what an example deleted."""
    out, made, deleted = [], [], set()
    for op in ops:
        if not isinstance(op, dict) or not isinstance(op.get("examples"), list):
            continue
        for j, example in enumerate(op["examples"]):
            o = example.get("operation") if isinstance(example, dict) else None
            if not isinstance(o, dict) or not in_change_set(o):
                continue
            at = "operation %s: examples[%d]" % (op.get("name"), j)
            for field, ref in refs_named(o):
                n = int(REF.match(ref).group(1))
                takes = TAKES_BY_OPERATION.get((op.get("name"), field), TAKES.get(field, ELEMENTS))  # () takes no ref at all
                if op.get("name") in TAKES_ANY:
                    takes = tuple(sorted(set(MAKES.values()) | set(ELEMENTS)))
                if n > len(made):
                    out.append("%s: %s %s names nothing; the examples before it give new-1 to new-%d" % (at, field, ref, len(made)))
                elif ref in deleted:
                    out.append("%s: %s %s names what an earlier example deleted" % (at, field, ref))
                elif made[n - 1][1] not in takes:
                    out.append("%s: %s %s names what %s made, of kind %s, not %s" % (at, field, ref, made[n - 1][0], made[n - 1][1], " or ".join(takes) or "anything a ref can name"))
            if o.get("tool") == "delete_elements":
                deleted |= {r for r in o.get("ids") or [] if isinstance(r, str)}
            made += [(op.get("name"), MAKES.get(op.get("name"), "element"))] * refs_made(o, op.get("ref"))
            if o.get("tool") == "create_run":
                made[-2:] = [(op.get("name"), "port")] * 2
    return out


def check_strict(schema, where):
    """Problems unless every object of a schema that names its fields refuses others, and with a list of those that are always there."""
    out = []
    if isinstance(schema, dict):
        if "properties" in schema and (schema.get("additionalProperties") is not False or "required" not in schema):
            out.append("%s: needs required, and additionalProperties false" % where)
        for name, sub in (schema.get("properties") or {}).items():
            out += check_strict(sub, "%s.%s" % (where, name))
        for key in ("items", "additionalProperties"):
            out += check_strict(schema.get(key), "%s/%s" % (where, key))
    return out


def check_read(read, i, enums):
    """The problems of one of reads: marked as reading, strict schemas of its arguments (each required, with null where it has a default) and
    of its answer, and examples that fit the first."""
    where = "reads[%d]" % i
    out = keys(read, READ, where)
    if out:
        return out
    where = "read %s" % read["name"]
    if not isinstance(read["name"], str) or not SNAKE.match(read["name"]):
        out.append("%s: name must be snake_case" % where)
    if not isinstance(read["since"], str) or not SEMVER.match(read["since"]):
        out.append("%s: since must be a version such as 1.0.0" % where)
    if read["effect"] != "read":
        out.append("%s: effect must be read" % where)
    if read["takes"] not in TAKES_OF:
        out.append("%s: takes must be one of %s" % (where, ", ".join(TAKES_OF)))
    out += text(read["summary"], where + ": summary", one_line=True) + text(read["description"], where + ": description")
    for part in ("tool", "returns"):
        schema = read[part]
        out += check_schema(schema, "%s: %s" % (where, part), enums) + check_strict(schema, "%s: %s" % (where, part))
        if not isinstance(schema, dict) or schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
            return out + ["%s: %s must be of type object with properties" % (where, part)]
    given = read["tool"]["properties"]
    out += ["%s: tool must require %s, with null where it has a default" % (where, k) for k in given if k not in read["tool"].get("required", ())]
    out += ["%s: the name %s is left to the hosts" % (where, k) for k in given if k in HOSTS_OWN]
    if not isinstance(read["examples"], list) or not read["examples"]:
        return out + ["%s: needs at least one example" % where]
    for j, example in enumerate(read["examples"]):
        at = "%s: examples[%d]" % (where, j)
        out += keys(example, ("tool",), at) or validate(read["tool"], example["tool"], at + ".tool")
    return out


def check(catalogue):
    """Every problem of a catalogue (as load() gives it), as texts; empty when it is clean."""
    out = keys(catalogue, TOP, "catalogue")
    if out:
        return out
    if not isinstance(catalogue["catalogue"], str) or not SEMVER.match(catalogue["catalogue"]):
        out.append("catalogue: its version must be such as 1.0.0")
    if not isinstance(catalogue["form"], str) or not re.match(r"^[a-z][a-z0-9-]*/[1-9][0-9]*$", catalogue["form"]):
        out.append("form: must be a name and a number, such as dataspatium-tools/1")
    tested = catalogue["ifcopenshell"].get("tested") if isinstance(catalogue["ifcopenshell"], dict) else None
    out += keys(catalogue["ifcopenshell"], ("tested",), "ifcopenshell")
    if not isinstance(tested, list) or not tested or not all(isinstance(v, str) and v for v in tested):
        out.append("ifcopenshell: tested must list the versions")
    conv = catalogue["conventions"]
    out += keys(conv, CONVENTIONS, "conventions")
    if isinstance(conv, dict):
        out += [p for k in CONVENTIONS if k in conv for p in text(conv[k], "conventions." + k, one_line=True)]
        for k in ("guid_pattern", "ref_pattern"):
            try:
                ecma(str(conv.get(k)))
            except re.error:
                out.append("conventions.%s: does not compile" % k)
    limits, enums = catalogue["limits"], catalogue["enums"]
    if not isinstance(limits, dict) or not isinstance(enums, dict):
        return out + ["limits and enums must be objects"]
    for name, limit in limits.items():
        where = "limit " + name
        out += ["%s: name must be snake_case" % where] if not SNAKE.match(name) else []
        bad = keys(limit, LIMIT, where)
        if bad:
            out += bad
            continue
        if kind(limit["value"]) != "number":
            out.append("%s: value must be a number" % where)
        if limit["unit"] not in UNITS:
            out.append("%s: unit must be one of %s" % (where, ", ".join(UNITS)))
        if limit["applies"] not in APPLIES:
            out.append("%s: applies must be one of %s" % (where, ", ".join(APPLIES)))
        out += text(limit["where"], where + ": where", one_line=True)
    for name, enum in enums.items():
        where = "enum " + name
        out += ["%s: name must be snake_case" % where] if not SNAKE.match(name) else []
        bad = keys(enum, ENUM, where)
        if bad:
            out += bad
            continue
        values = enum["values"]
        if not isinstance(values, list) or not values or any(same(a, b) for i, a in enumerate(values) for b in values[:i]):
            out.append("%s: values must be a list without repeats" % where)
        out += text(enum["where"], where + ": where", one_line=True)
    errors = catalogue["errors"]
    bad = keys(errors, ERRORS, "errors") or keys(errors["form"], ERROR_FORM, "errors.form")
    out += bad
    if not bad:
        out += [p for k, v in errors["form"].items() for p in text(v, "errors.form." + k, one_line=True)]
        if not isinstance(errors["codes"], dict) or not errors["codes"]:
            return out + ["errors.codes must be a non-empty object"]
        for code, e in errors["codes"].items():
            where = "error " + code
            out += ["%s: code must be snake_case" % where] if not SNAKE.match(code) else []
            wrong = keys(e, ERROR_CODE, where)
            out += wrong or (text(e["hint"], where + ": hint", one_line=True) + ([] if e["raised"] in RAISED else ["%s: raised must be one of %s" % (where, ", ".join(RAISED))]))
    ops, tools, reads = catalogue["operations"], catalogue["tools"], catalogue["reads"]
    if not isinstance(ops, list) or not ops or not isinstance(tools, list) or not isinstance(reads, list):
        return out + ["operations must be a non-empty list, and tools and reads lists"]
    for i, op in enumerate(ops):
        out += check_operation(op, i, limits, enums)
    out += check_refs(ops)
    for i, tool in enumerate(tools):
        where = "tools[%d]" % i
        bad = keys(tool, TOOL, where)
        if bad:
            out += bad
            continue
        where = "tool %s" % tool["name"]
        out += ["%s: name must be snake_case" % where] if not isinstance(tool["name"], str) or not SNAKE.match(tool["name"]) else []
        out += text(tool["summary"], where + ": summary", one_line=True) + text(tool["description"], where + ": description")
        out += check_schema(tool["tool"], where + ": tool", enums)
    for i, read in enumerate(reads):
        out += check_read(read, i, enums)
    names = [x.get("name") for x in ops + tools + reads if isinstance(x, dict)]
    out += ["name %s is used twice among operations, tools and reads" % n for n in sorted({str(n) for n in names if names.count(n) > 1})]
    return out


def main(argv):
    path = Path(argv[0]) if argv else CATALOGUE
    try:
        catalogue = load(path)
    except (OSError, ValueError) as exc:
        print("%s: %s" % (path, exc))
        return 1
    problems = check(catalogue)
    for p in problems:
        print(p)
    if problems:
        return 1
    ops = catalogue["operations"]
    print("%s: clean (operations %d, other tools %d, reads %d, examples %d)" % (path.name, len(ops), len(catalogue["tools"]), len(catalogue["reads"]), sum(len(o["examples"]) for o in ops + catalogue["reads"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
