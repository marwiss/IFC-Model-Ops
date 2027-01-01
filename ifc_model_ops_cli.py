# SPDX-License-Identifier: AGPL-3.0-or-later
# ifc-model-ops, https://github.com/marwiss/IFC-Model-Ops: the command line. Licensed under AGPL-3.0-or-later with the additional
# terms of section 7 in README.md.
"""The operations of ifc-model-ops without a browser, for scripts and local AI agents (since 1.40.0).

    ifc-model-ops ops [--json]                         the catalogue's operations: name, effect, since
    ifc-model-ops describe <operation>                 one operation's schema, limits and examples, as JSON
    ifc-model-ops check <steps.json>                   the steps against the catalogue's schemas and limits, without a model
    ifc-model-ops apply <in.ifc> <steps.json> -o <out.ifc> [--changeset-id ID] [--dry-run] [--library [NAME=]<types.ifc>]...
                                                       a change set applied, with what each step created, changed and deleted
    ifc-model-ops ops --reads [--json]                 what only reads, under the names the catalogue gives it
    ifc-model-ops find_elements <in.ifc> [--class C] [--name TEXT] [--storey S] [--type TEXT] [--limit N] [--offset N]
                                                       the elements by class, name, storey and type
    ifc-model-ops read_element <in.ifc> <id>           one element's attributes, properties, quantities, relationships and place
    ifc-model-ops list_rooms <in.ifc> [--storey S] [--contents] [--limit N] [--offset N]
                                                       the rooms with area, height and outline, and what lies in them
    ifc-model-ops suspect_classes <in.ifc> [--rule R]... [--limit N]
                                                       what seems to have the wrong class
    ifc-model-ops read_library_information <in.ifc>               what a library's file says of itself: version, date, publisher, address, license
    ifc-model-ops read_flat_sources <in.ifc> [--library [NAME=]<source.ifc>]...   whether the files that flats were fetched from have changed since
    ifc-model-ops compare_versions <a.ifc> <b.ifc> [--by-guid] [--whole | --part] [--entries N]
                                                       what differs between two versions of a file
    ifc-model-ops merge <base.ifc> <other.ifc>... -o <out.ifc> [--guid-conflict new|base|other] [--placement map|origin] [--units same|convert]
                       [--merge-named all|<kind>,...]
                                                       models merged into one file (merge_models), with its report

The first four of these are also find, read, rooms and suspects, the names they had before 1.146.0.
A steps file is a JSON list of steps (each {"tool": <operation>, ...its arguments}), or an object with that list as "steps" and
optionally "changeset_id". A step that takes something of another file (append_type, update_type, lift_type, append_element, append_flat) names
it in library: the NAME of a --library, or the file's name without .ifc. Results and errors are JSON on standard output. Exit codes: 0 ok, 1 steps refused (by the catalogue's
schemas or by the core) or models the core does not merge, 2 usage or file errors.

Errors are objects {code, message, step, field, hint}: code a stable text (ERROR_CODES), step the step's number counted from 1
(as the core counts them) or null, field the JSON path of the argument at fault when it is known (``steps[2].start``: the index
counted from 0, as JSON paths count) or null, and hint what to do. The helpers here (check_steps, run_changeset, error_from) are
shared with the MCP server, ifc_model_ops_mcp.
"""

import argparse
import json
import math
import os
import re
import sys

import ifc_model_ops as core

SURFACE_VERSION = "1.40.0"  # the version of ifc-model-ops the command line and the MCP server came with
ATTRIBUTION = "Uses ifc-model-ops, https://github.com/marwiss/IFC-Model-Ops, licensed under AGPL-3.0-or-later."

# The JSON Schema keywords whose failure is a limit of the catalogue when the schema's value is the value of one of its limits.
LIMIT_KEYWORDS = ("maxItems", "maxLength", "maximum")


def error(code, message, step=None, field=None, hint=None):
    """A structured error: {code, message, step, field, hint}."""
    return {"code": code, "message": str(message), "step": step, "field": field, "hint": hint or ERROR_CODES.get(code)}


# ---- the catalogue -----------------------------------------------------------------------------------------------------------
_CATALOGUE = []


def catalogue():
    """The catalogue (model-ops.json), read once."""
    if not _CATALOGUE:
        _CATALOGUE.append(core.catalogue())
    return _CATALOGUE[0]


# The stable error codes, and the hint each gets when the error itself gives none better (the catalogue's errors, 1.62.0).
ERROR_CODES = {code: e["hint"] for code, e in catalogue()["errors"]["codes"].items()}


def operations(cat=None):
    """The catalogue's operations by name."""
    return {op["name"]: op for op in (cat or catalogue())["operations"]}


def list_operations(cat=None):
    """The operations as [{name, effect, since, summary}], in the catalogue's order."""
    return [{"name": op["name"], "effect": op["effect"], "since": op["since"], "summary": op["summary"]}
            for op in (cat or catalogue())["operations"]]


def list_reads(cat=None):
    """What the core answers without changing a model, as list_operations gives the operations (1.146.0)."""
    return list_operations({"operations": (cat or catalogue())["reads"]})


def describe_operation(name, cat=None):
    """One operation as the catalogue gives it, with its limits' values, or one of its reads, with the schemas of its arguments and of its
    answer; None for an unknown name."""
    cat = cat or catalogue()
    read = next((r for r in cat.get("reads", ()) if r["name"] == name), None)
    if read is not None:
        return {**{k: read[k] for k in ("name", "since", "effect", "takes", "summary", "description")}, "schema": read["tool"], "returns": read["returns"],
                "examples": [e["tool"] for e in read["examples"]]}
    op = operations(cat).get(name)
    if op is None:
        return None
    limits = {k: cat["limits"][k] for k in op["limits"] if k in cat["limits"]}
    return {"name": op["name"], "since": op["since"], "effect": op["effect"], "ref": op["ref"], "server": op["server"],
            "summary": op["summary"], "description": op["description"], "schema": op["operation"], "limits": limits,
            "examples": [e["operation"] for e in op["examples"]], "conventions": cat["conventions"]}


# ---- checking steps against the catalogue (the keywords tools/check_catalogue.py knows, draft 2020-12 semantics) -------------
def _kind(value):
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


def _is_type(value, name):
    if name == "integer":
        return _kind(value) == "number" and (isinstance(value, int) or (math.isfinite(value) and float(value).is_integer()))
    return _kind(value) == name


def _same(a, b):
    if _kind(a) != _kind(b):
        return False
    if _kind(a) == "array":
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if _kind(a) == "object":
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return a == b


def _pattern(pattern):
    """A JSON Schema (ECMA-262) pattern for Python's re: '$' outside a class is the end of the text."""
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


def schema_problems(schema, value, where):
    """The problems of a value against a schema, as (path, keyword, limit value or None, message)."""
    out = []
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(_is_type(value, t) for t in types):
            return [(where, "type", None, "%s is %s, not %s" % (where, _kind(value) or type(value).__name__, " or ".join(types)))]
    if "const" in schema and not _same(value, schema["const"]):
        out.append((where, "const", None, "%s is not %s" % (where, json.dumps(schema["const"]))))
    if "enum" in schema and not any(_same(value, v) for v in schema["enum"]):
        shown = [v for v in schema["enum"] if v is not None]
        out.append((where, "enum", None, "%s: %s is not one of %s" % (where, json.dumps(value, ensure_ascii=False),
                                                                      ", ".join(json.dumps(v, ensure_ascii=False) for v in shown[:30]))))
    if _kind(value) == "number":
        if "minimum" in schema and value < schema["minimum"]:
            out.append((where, "minimum", None, "%s: %s is less than %s" % (where, value, schema["minimum"])))
        if "maximum" in schema and value > schema["maximum"]:
            out.append((where, "maximum", schema["maximum"], "%s: %s is more than %s" % (where, value, schema["maximum"])))
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            out.append((where, "exclusiveMinimum", None, "%s: %s is not more than %s" % (where, value, schema["exclusiveMinimum"])))
    if _kind(value) == "string":
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append((where, "maxLength", schema["maxLength"], "%s is longer than %d characters" % (where, schema["maxLength"])))
        if "pattern" in schema and not _pattern(schema["pattern"]).search(value):
            out.append((where, "pattern", None, "%s does not match %s" % (where, schema["pattern"])))
    if _kind(value) == "array":
        if "minItems" in schema and len(value) < schema["minItems"]:
            out.append((where, "minItems", None, "%s has fewer than %d items" % (where, schema["minItems"])))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append((where, "maxItems", schema["maxItems"], "%s has more than %d items" % (where, schema["maxItems"])))
        if "items" in schema:
            for i, item in enumerate(value):
                out += schema_problems(schema["items"], item, "%s[%d]" % (where, i))
    if _kind(value) == "object":
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                out.append(("%s.%s" % (where, key), "required", None, "%s.%s is required" % (where, key)))
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            out.append((where, "minProperties", None, "%s has fewer than %d properties" % (where, schema["minProperties"])))
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if "propertyNames" in schema:
                out += [(w, k, lim, "%s: the name %r: %s" % (where, key, m)) for w, k, lim, m in schema_problems(schema["propertyNames"], key, where)]
            if key in props:
                out += schema_problems(props[key], item, "%s.%s" % (where, key))
            elif extra is False:
                out.append(("%s.%s" % (where, key), "additionalProperties", None, "%s.%s is not a field of it" % (where, key)))
            elif isinstance(extra, dict):
                out += schema_problems(extra, item, "%s.%s" % (where, key))
    return out


def wall_problems(step, at, item=False):
    """What create_wall's schema leaves open for the sake of like: a wall that is not like another gives its height, and a step
    of its own, which is no item of create_elements, names storey, thickness and name too, though they may be null."""
    if step.get("like") is not None:
        return []
    out = [("%s.%s" % (at, k), "required", None, "%s.%s is required" % (at, k))
           for k in ("storey", "thickness", "height", "name") if k not in step and (k == "height" or not item)]
    if "height" in step and step["height"] is None:
        out.append(("%s.height" % at, "type", None, "%s.height is null, not number: only a wall like another may leave it out" % at))
    return out


def item_problems(ops, step, at):
    """The problems of create_elements' items, each with the common fields a step of the operation the step repeats: a required
    field that may be null and that neither gives is null."""
    schema = ops[step["operation"]]["operation"]
    nullable = {k: None for k in schema.get("required", ()) if k != "tool" and "null" in (schema["properties"][k].get("type") or ())}
    out = []
    for i, item in enumerate(step["items"]):
        whole, where = {**nullable, **(step.get("common") or {}), **item, "tool": step["operation"]}, "%s.items[%d]" % (at, i)
        out += schema_problems(schema, whole, where)
        if step["operation"] == "create_wall":
            out += wall_problems(whole, where, True)
    return out


def check_steps(steps, cat=None):
    """The errors of a change set's steps against the catalogue, without a model: a list of steps, at most max_steps of them,
    each an operation of the catalogue whose arguments its schema takes. Empty when the steps may be applied."""
    cat = cat or catalogue()
    if not isinstance(steps, list):
        return [error("validation_error", "the change set must be a list of steps", field="steps")]
    out = []
    max_steps = cat["limits"].get("max_steps", {}).get("value")
    if max_steps is not None and len(steps) > max_steps:
        out.append(error("limit_exceeded", "the change set has %d steps; at most %d" % (len(steps), max_steps), field="steps",
                         hint="The catalogue's limit max_steps is %d: split the change set." % max_steps))
    ops = operations(cat)
    limit_values = {}
    for name, limit in cat["limits"].items():
        limit_values.setdefault(limit["value"], []).append(name)
    for i, step in enumerate(steps):
        at = "steps[%d]" % i
        if not isinstance(step, dict):
            out.append(error("validation_error", "%s is %s, not an object" % (at, _kind(step)), step=i + 1, field=at))
            continue
        name = step.get("tool")
        op = ops.get(name) if isinstance(name, str) else None
        if op is None:
            out.append(error("unknown_operation", "%s.tool: %s is not an operation of the catalogue" % (at, json.dumps(name)),
                             step=i + 1, field=at + ".tool"))
            continue
        problems = list(schema_problems(op["operation"], step, at))
        if name == "create_elements" and not problems:
            problems = item_problems(ops, step, at)
        if name == "create_wall":
            problems += wall_problems(step, at)
        for path, keyword, limit, message in problems:
            named = [n for n in limit_values.get(limit, ()) if n in op["limits"]] if keyword in LIMIT_KEYWORDS else []
            if named:
                out.append(error("limit_exceeded", message, step=i + 1, field=path,
                                 hint="The catalogue's limit %s is %s: split the step, or shorten the value." % (named[0], limit)))
            else:
                out.append(error("validation_error", message, step=i + 1, field=path,
                                 hint="See the schema of %s: ifc-model-ops describe %s, or describe_operation." % (name, name)))
    return out


# ---- the core's errors as structured ones --------------------------------------------------------------------------------
_STEP = re.compile(r"^step (\d+)(?: \(([A-Za-z0-9_]+)\))?: (.*)$", re.S)
_NOT_FOUND = re.compile(r"^(no (element|storey|building|library) (with|named)\b|the model has no (material|profile|storey|approval|reference|\w+ named)\b"
                        r"|library %s has no type\b)" % r"'[^']*'", re.S)
_LIMIT = re.compile(r"^(at most \d+ \w+ in one step|an? \w+ has at most \d+|the topology reads at most)", re.S)
_FIELD = re.compile(r"^([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*)\b")
_QUOTED = re.compile(r"""'([^']*)'|"([^"]*)"|(?<=id )(\d+)""")


def _value_path(value, target, where):
    """The JSON path of the first place in value that holds target (compared as text), or None."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "tool":
                continue
            found = _value_path(v, target, "%s.%s" % (where, k))
            if found:
                return found
    elif isinstance(value, list):
        for i, v in enumerate(value):
            found = _value_path(v, target, "%s[%d]" % (where, i))
            if found:
                return found
    elif value is not None and not isinstance(value, bool) and str(value) == target:
        return where
    return None


def error_from(exc, steps=None):
    """A structured error for an exception the core raised while applying steps (ModelOpsError, or anything else as
    internal_error). The core's message is kept as it is; the code, the step and the field are read from it."""
    if not isinstance(exc, core.ModelOpsError):
        return error("internal_error", "%s: %s" % (type(exc).__name__, exc))
    message = str(exc)
    m = _STEP.match(message)
    step, rest = (int(m.group(1)), m.group(3)) if m else (None, message)
    args = steps[step - 1] if step and isinstance(steps, list) and 0 < step <= len(steps) and isinstance(steps[step - 1], dict) else None
    at = "steps[%d]" % (step - 1) if step else None
    field = None
    if getattr(exc, "global_id", None):
        code = "already_applied"
    elif rest.startswith("unknown operation"):
        code, field = "unknown_operation", (at + ".tool" if at else None)
    elif _NOT_FOUND.match(rest):
        code = "not_found"
        if args is not None:
            for q in _QUOTED.finditer(rest):
                field = _value_path(args, next(g for g in q.groups() if g is not None), at)
                if field:
                    break
    elif _LIMIT.match(rest):
        code = "limit_exceeded"
    else:
        code = "model_error"
    if field is None and args is not None:
        f = _FIELD.match(rest)
        if f and f.group(1).split(".")[0] in args and f.group(1).split(".")[0] != "tool":
            field = "%s.%s" % (at, f.group(1))
    return error(code, message, step=step, field=field)


# ---- models and change sets ----------------------------------------------------------------------------------------------
def ifc_path(path, must_exist):
    """The path as given when it names an .ifc file (an existing one when must_exist), else a structured error."""
    if not isinstance(path, str) or not path.strip():
        return None, error("invalid_path", "the path must be a non-empty text", field="path")
    if not path.lower().endswith(".ifc"):
        return None, error("invalid_path", "%s is not an .ifc file" % path, field="path")
    if must_exist and not os.path.isfile(path):
        return None, error("file_error", "there is no file %s" % path, field="path")
    if not must_exist:
        folder = os.path.dirname(os.path.abspath(path))
        if not os.path.isdir(folder):
            return None, error("file_error", "there is no folder %s" % folder, field="path")
        if os.path.isdir(path):
            return None, error("file_error", "%s is a folder" % path, field="path")
    return path, None


# A surrogate pair in \X2\ (an emoji in UTF-16), and what a search for one must step over: a doubled backslash, \S\ with its
# character, \P with its page and \X4\.
_SPF_PAIR = rb"\\X2\\(?:[0-9A-Fa-f]{4})*?[Dd][89ABab][0-9A-Fa-f]{2}[Dd][C-Fc-f][0-9A-Fa-f]{2}"
_SPF_STEP = rb"\\\\|\\S\\.|\\P[A-I]\\|\\X4\\[0-9A-Fa-f]*\\X0\\|\\X2\\((?:[0-9A-Fa-f]{4})*)\\X0\\"


def spf_coded(text):
    """Characters as ISO 10303-21 writes them: \\X2\\ in UTF-16, or \\X4\\ with eight digits each when one is outside the first plane."""
    if any(ord(c) > 0xFFFF for c in text):
        return b"\\X4\\" + text.encode("utf-32-be").hex().upper().encode("ascii") + b"\\X0\\"
    return b"\\X2\\" + text.encode("utf-16-be").hex().upper().encode("ascii") + b"\\X0\\"


def spf_pairs(data):
    """The bytes with every \\X2\\ that holds a surrogate pair as \\X4\\, which IfcOpenShell reads where it leaves the pair out without
    a word; the same bytes, looked through once, when there is none."""
    if b"\\X2\\" not in data or not re.search(_SPF_PAIR, data):
        return data

    def wide(m):
        try:
            text = bytes.fromhex((m.group(1) or b"").decode("ascii")).decode("utf-16-be")
        except UnicodeDecodeError:
            return m.group()  # half a pair: no character, left as it is
        return spf_coded(text) if any(ord(c) > 0xFFFF for c in text) else m.group()

    return re.sub(_SPF_STEP, wide, data, flags=re.S)


def spf_ascii(data):
    """A STEP file's bytes with every character written straight into it, in UTF-8 or Windows-1252, as ISO 10303-21 writes it
    (\\X2\\...\\X0\\, \\X4\\...\\X0\\): IfcOpenShell leaves such characters out without a word, so that an a with a ring was gone from every
    name once the model was changed. An emoji the file has as a surrogate pair in \\X2\\ goes in \\X4\\ (spf_pairs). A file that
    needs neither comes back as it is."""
    if data.isascii():
        return spf_pairs(data)

    def coded(m):
        try:
            text = m.group().decode("utf-8")
        except UnicodeDecodeError:
            text = "".join(bytes([b]).decode("cp1252", "ignore") or chr(b) for b in m.group())
        return spf_coded(text)

    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return re.sub(rb"[\x80-\xff]+", coded, spf_pairs(data))


def open_model(path):
    """(model, None) for an .ifc file, its STEP ids held (the core's id guard), or (None, error)."""
    path, err = ifc_path(path, True)
    if err:
        return None, err
    try:
        import ifcopenshell
        with open(path, "rb") as fh:
            data = fh.read()
        ready = spf_ascii(data)
        model = ifcopenshell.open(path) if ready is data else ifcopenshell.file.from_string(ready.decode("ascii"))
    except Exception as exc:
        return None, error("file_error", "%s could not be read as IFC: %s" % (path, exc), field="path")
    core._ifc_hold_ids(model)
    return model, None


def save_model(model, path):
    """Write a model to an .ifc file, with the core's STEP id guard where the model needs one; the model stays open and held.
    None, or a structured error."""
    path, err = ifc_path(path, False)
    if err:
        return err
    held = dict(core._ifc_ids.get(id(model)) or {})
    core._ifc_keep_guard(model)
    try:
        model.write(path)
    except Exception as exc:
        return error("file_error", "%s could not be written: %s" % (path, exc), field="path")
    finally:
        core._ifc_hold_ids(model, known=held.get("high", 0))
    return None


def open_libraries(paths):
    """(libraries as ChangeSet takes them, None) for the .ifc files of paths, a dict from the name steps give (library) to the path, or
    (None, error). They are only read; no address is known of them, so none is written as their Location (1.78.0)."""
    out = {}
    for name, path in (paths or {}).items():
        model, err = open_model(path)
        if err:
            return None, dict(err, field="libraries.%s" % name)
        out[name] = {"file": model, "name": name}
    return out, None


def library_paths(given):
    """(paths by name, None) of --library's values, each NAME=PATH or a path, whose name is then the file's without .ifc; or (None, error)."""
    out = {}
    for text in given or ():
        name, eq, path = text.partition("=")
        if not eq or "/" in name or "\\" in name:  # an equals sign further in is the path's own
            name, path = os.path.splitext(os.path.basename(text))[0], text
        name = name.strip()
        if not name or name in out:
            return None, error("usage_error", "two libraries are named %s: give one as NAME=PATH" % name if name else "%s gives no name before =" % text, field="library")
        out[name] = path
    return out, None


def copy_model(model):
    """A copy of a model with the same STEP ids, and its id history held as the model's is."""
    import ifcopenshell
    copy = ifcopenshell.file.from_string(model.to_string())
    state = core._ifc_ids.get(id(model))
    if state is not None:
        core._ifc_ids[id(copy)] = dict(state)
    return copy


def adopt(old, new):
    """Hand the id history of a model to the copy that replaces it."""
    state = core._ifc_ids.pop(id(old), None)
    if state is not None:
        core._ifc_ids[id(new)] = state


def read_steps(data):
    """(steps, changeset_id) from a steps file's JSON: a list of steps, or {"steps": [...], "changeset_id": ...}."""
    if isinstance(data, dict) and "steps" in data:
        return data["steps"], data.get("changeset_id")
    return data, None


def _element(model, i, known):
    rec = known.get(i)
    try:
        e = model.by_id(i)
    except Exception:
        e = None
    if e is not None:
        return {"id": i, "global_id": getattr(e, "GlobalId", None), "ifc_class": e.is_a(), "name": core._ifc_text(getattr(e, "Name", None))}
    if rec is not None:
        return {"id": i, "global_id": rec.get("guid"), "ifc_class": rec.get("ifc_class"), "name": rec.get("name")}
    return {"id": i, "global_id": None, "ifc_class": None, "name": None}


def run_changeset(model, steps, changeset_id=None, findings_limit=50, cat=None, libraries=None, written=None):
    """Apply steps to a model (in place), with the libraries of open_libraries, and report: {ok, steps: [per step: step, tool, created (with ref and GlobalId),
    changed, deleted, made, instances, findings], after_steps, refs, summary: {created, changed, deleted: {class: count}},
    notes, findings, finding_errors, guid_changes: [{id, guid_was, ifc_class, guid}], the objects of the model that are gone or have
    another GlobalId after all the steps, global_ids, volumes_along: the volumes the file states wrongly along an alignment (the core's
    volumes_along)}, or {ok: false, errors, steps_done} when the catalogue or the core refuses a
    step; the model may then be changed in part, so apply to a copy when it must stay whole."""
    problems = check_steps(steps, cat)
    if problems:
        return {"ok": False, "errors": problems, "steps_done": 0}
    try:
        cs = core.ChangeSet(model, changeset_id=changeset_id, libraries=libraries or {}, written=written)
    except core.ModelOpsError as exc:
        return {"ok": False, "errors": [error("validation_error", str(exc), field="changeset_id")], "steps_done": 0}
    try:
        cs.apply(steps)
    except Exception as exc:
        return {"ok": False, "errors": [error_from(exc, steps)], "steps_done": cs.steps_done}
    known = {r["id"]: r for r in cs.created + cs.deleted}
    known.update({i: r for i, r in cs.changed.items() if i not in known})
    findings, finding_errors = cs.findings(limit=findings_limit)
    summary = {"created": {}, "changed": {}, "deleted": {}}
    records = []
    made_refs = {r["id"]: r.get("ref") for r in cs.created}
    for rec in cs.step_log:
        out = {"step": rec["step"], "tool": rec["tool"], "made": rec["made"], "instances": rec["instances"]}
        for key in ("created", "changed", "deleted"):
            items = [_element(model, i, known) for i in rec[key]]
            if key == "created":
                for item in items:
                    item["ref"] = made_refs.get(item["id"])
            out[key] = items
            for item in items:
                c = item["ifc_class"] or "unknown"
                summary[key][c] = summary[key].get(c, 0) + 1
        ids = {x["id"] for key in ("created", "changed") for x in out[key]}
        out["findings"] = [f for f in findings if f.get("id") in ids]
        records.append(out)
    summary = {k: dict(sorted(v.items())) for k, v in summary.items()}
    refs = {}
    for k, e in cs.refs.items():
        try:
            i = int(e.id())
        except Exception:
            i = 0
        refs[k] = _element(model, i, known)["global_id"] if i else None
    return {"ok": True, "steps": [r for r in records if r["step"] != 0], "after_steps": next((r for r in records if r["step"] == 0), None),
            "refs": refs, "summary": summary, "notes": list(cs.notes), "findings": findings, "finding_errors": finding_errors,
            "guid_changes": list(cs.guid_changes), "global_ids": cs.global_ids() if changeset_id is not None else None,
            "named": cs.named,
            "volumes_along": core.volumes_along(model)}


def compare_files(a, b, **asked):
    """compare_versions of two .ifc files by their paths, or of bytes: (its answer, None), or (None, error) (1.146.0)."""
    for field, source in (("a", a), ("b", b)):
        if not isinstance(source, bytes):
            _, err = ifc_path(source, True)
            if err:
                return None, dict(err, field=field)
    try:
        return core.compare_versions(a, b, **{k: v for k, v in asked.items() if v is not None}), None
    except core.ModelOpsError as exc:
        return None, error("model_error", str(exc))
    except Exception as exc:
        return None, error("file_error", "the files could not be compared: %s" % exc)


def merge_files(base, others, output, guid_conflict="new", placement="map", named=False, units="same"):
    """Merge IFC files into one with the core's merge_models and write it: ({ok, output, base, others, ...the report}, exit code),
    or ({ok: false, errors}, 1) when the core refuses the models and ({ok: false, errors}, 2) for a file error."""
    _, err = ifc_path(output, False)
    if err:
        err["field"] = "output"
        return {"ok": False, "errors": [err]}, 2
    models = []
    for field, path in [("base", base)] + [("others[%d]" % n, p) for n, p in enumerate(others)]:
        model, err = open_model(path)
        if err:
            err["field"] = field
            return {"ok": False, "errors": [err]}, 2
        models.append(model)
    try:
        merged, report = core.merge_models(models[0], models[1:], guid_conflict=guid_conflict, placement=placement, named=named, units=units)
    except core.ModelOpsError as exc:
        found = getattr(exc, "report", None) or {}
        code = getattr(exc, "code", None)
        if code:  # the catalogue's hint, which names no surface's way of saying it, with this one's flag
            hint = ERROR_CODES[code] + (" Origin to origin is --placement origin." if code.startswith("georef_") else " That is --units convert." if code == "units" else "")
        else:
            hint = "Convert the models to the base's schema and units first, or choose another --guid-conflict."
        return {"ok": False, "errors": [error(code or "model_error", str(exc), hint=hint)], "issues": found.get("issues")}, 1
    err = save_model(merged, output)
    if err:
        err["field"] = "output"
        return {"ok": False, "errors": [err]}, 2
    return {"ok": True, "output": output, "base": base, "others": list(others), **report}, 0


# ---- the command line ------------------------------------------------------------------------------------------------------
def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def loads(text):
    """JSON as JSON has it: NaN and Infinity are refused (a ValueError), as they are not JSON."""
    def constant(name):
        raise ValueError("%s is not JSON" % name)
    return json.loads(text, parse_constant=constant)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return loads(f.read()), None
    except OSError as exc:
        return None, error("file_error", "%s could not be read: %s" % (path, exc.strerror or exc), field="steps_file")
    except ValueError as exc:
        return None, error("file_error", "%s is not JSON: %s" % (path, exc), field="steps_file", hint="Write the steps as a JSON list.")


def parser():
    p = argparse.ArgumentParser(prog="ifc-model-ops", description="The operations of ifc-model-ops on IFC files, from the command line.",
                                epilog=ATTRIBUTION)
    p.add_argument("--version", action="version", version="ifc-model-ops %s (catalogue form %s). %s" % (core.__version__, core.FORM, ATTRIBUTION))
    sub = p.add_subparsers(dest="command", required=True)
    o = sub.add_parser("ops", help="list the catalogue's operations", epilog=ATTRIBUTION)
    o.add_argument("--reads", action="store_true", help="what only reads a model, instead of the operations")
    o.add_argument("--json", action="store_true", help="print JSON instead of a table")
    d = sub.add_parser("describe", help="print the schema and examples of an operation, or of what only reads", epilog=ATTRIBUTION)
    d.add_argument("operation")
    c = sub.add_parser("check", help="check steps against the catalogue without a model", epilog=ATTRIBUTION)
    c.add_argument("steps", help="a JSON file of steps")
    a = sub.add_parser("apply", help="apply steps to an IFC file", epilog=ATTRIBUTION)
    a.add_argument("model", help="the IFC file to read")
    a.add_argument("steps", help="a JSON file of steps")
    a.add_argument("-o", "--output", help="the IFC file to write (required unless --dry-run)")
    a.add_argument("--changeset-id", help="derive the new GlobalIds from this id, so that a replay gives the same ones")
    a.add_argument("--dry-run", action="store_true", help="apply in memory and report, without writing")
    a.add_argument("--library", action="append", metavar="[NAME=]FILE",
                   help="an IFC file that steps take types and elements of, by the name they give in library (the file's name without "
                        ".ifc unless NAME= says another); may be given more than once")
    f = sub.add_parser("find_elements", aliases=["find"], help="find the elements of an IFC file by class, name, storey and type", epilog=ATTRIBUTION)
    f.add_argument("model", help="the IFC file to read")
    f.add_argument("--class", "--ifc-class", dest="ifc_class", metavar="CLASS", help="an IFC class with its subclasses, such as IfcDoor, IfcSpace or IfcWallType (IfcElement)")
    f.add_argument("--name", help="a part of the name")
    f.add_argument("--storey", help="the whole name of a storey")
    f.add_argument("--type", "--type-name", dest="type_name", help="a part of the type's name")
    e = sub.add_parser("read_element", aliases=["read"], help="print what an IFC file says of one element: attributes, properties, quantities, relationships and place", epilog=ATTRIBUTION)
    e.add_argument("model", help="the IFC file to read")
    e.add_argument("id", help="the element's STEP id or GlobalId")
    r = sub.add_parser("list_rooms", aliases=["rooms"], help="list the rooms of an IFC file", epilog=ATTRIBUTION)
    r.add_argument("model", help="the IFC file to read")
    r.add_argument("--storey", help="the whole name of a storey")
    r.add_argument("--contents", action="store_true", help="also what lies in each room, which reads the shapes")
    for listed in (f, r):
        listed.add_argument("--limit", type=int, default=50, metavar="N", help="the most listed (50, at most %d); the rest are counted in more" % core.READ_MOST)
        listed.add_argument("--offset", type=int, default=0, metavar="N", help="how many to pass over first")
    q = sub.add_parser("suspect_classes", aliases=["suspects"], help="list what in an IFC file seems to have the wrong class", epilog=ATTRIBUTION)
    q.add_argument("model", help="the IFC file to read")
    q.add_argument("--rule", "--rules", dest="rule", action="append", choices=list(core.SUSPECT_RULES), help="only this rule; may be given more than once")
    q.add_argument("--limit", type=int, default=200, metavar="N", help="the most findings printed (200); the rest are counted in more")
    w = sub.add_parser("read_library_information", help="say what a library's file says of itself: version, date, publisher, address, license", epilog=ATTRIBUTION)
    w.add_argument("model", help="the IFC file to read")
    k = sub.add_parser("read_flat_sources", help="say whether the files that flats were fetched from have changed since", epilog=ATTRIBUTION)
    k.add_argument("model", help="the IFC file to read")
    k.add_argument("--library", "--libraries", dest="library", action="append", metavar="[NAME=]FILE", help="a file that flats came from, as it is now, by the name append_flat gave it; may be given more than once")
    v = sub.add_parser("compare_versions", help="say what differs between two versions of an IFC file", epilog=ATTRIBUTION)
    v.add_argument("a", help="the earlier version, an IFC file")
    v.add_argument("b", help="the later version, an IFC file")
    v.add_argument("--by-guid", action="store_true", help="compare by GlobalId alone, without STEP ids")
    how = v.add_mutually_exclusive_group()
    how.add_argument("--whole", action="store_true", default=None, help="always read the whole files")
    how.add_argument("--part", dest="whole", action="store_false", help="read only what the changed rows concern, however much that is")
    v.add_argument("--entries", type=int, default=core.VERSION_ENTRIES, metavar="N", help="the most elements each list names (%d)" % core.VERSION_ENTRIES)
    m = sub.add_parser("merge", help="merge IFC models into one file", epilog=ATTRIBUTION)
    m.add_argument("base", help="the IFC file whose project, units and contexts the merged file keeps")
    m.add_argument("others", nargs="+", help="the IFC files merged into it, in this order")
    m.add_argument("-o", "--output", required=True, help="the IFC file to write")
    m.add_argument("--guid-conflict", choices=core.MERGE_CHOICES, default="new",
                   help="a GlobalId both have with other content: new gives the other's a new GlobalId (the default), base keeps "
                        "the base's, other puts the other's in its place")
    m.add_argument("--placement", choices=core.MERGE_PLACEMENTS, default="map",
                   help="map lays each model where its map conversion puts it in the base (the default; origin to origin when none has "
                        "one), origin lays them origin to origin whatever they say")
    m.add_argument("--units", choices=core.MERGE_UNIT_CHOICES, default="same",
                   help="same refuses a model whose units differ from the base's (the default), convert converts it to them")
    m.add_argument("--merge-named", type=merge_kinds, default=False, metavar="KINDS",
                   help="also merge what is the same by name and whole content: all, or some of %s with commas between (nothing "
                        "unless given); the same name with other content is kept twice and reported" % ", ".join(core.MERGE_NAMED))
    return p


def merge_kinds(text):
    """--merge-named: all, or kinds of core.MERGE_NAMED with commas between."""
    kinds = [k.strip() for k in text.split(",") if k.strip()]
    if kinds == ["all"]:
        return "all"
    wrong = [k for k in kinds if k not in core.MERGE_NAMED]
    if wrong or not kinds:
        raise argparse.ArgumentTypeError("%r is not all or some of %s" % (text, ", ".join(core.MERGE_NAMED)))
    return kinds


def main(argv=None):
    """The command line; returns the exit code (0 ok, 1 steps refused or models not merged, 2 usage or file errors)."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = parser().parse_args(argv)
    if args.command == "ops":
        ops = list_reads() if args.reads else list_operations()
        if args.json:
            _print(ops)
        else:
            width = max(len(o["name"]) for o in ops)
            for o in ops:
                print("%-*s  %-7s  %s" % (width, o["name"], o["effect"], o["since"]))
        return 0
    if args.command == "describe":
        found = describe_operation(args.operation)
        if found is None:
            _print({"ok": False, "errors": [error("unknown_operation", "%s is not an operation of the catalogue" % args.operation, field="operation")]})
            return 2
        _print(found)
        return 0
    if args.command == "merge":
        result, code = merge_files(args.base, args.others, args.output, args.guid_conflict, args.placement, args.merge_named, args.units)
        _print(result)
        return code
    if args.command == "compare_versions":
        found, err = compare_files(args.a, args.b, by_guid=args.by_guid, whole=args.whole, entries=max(0, args.entries))
        _print({"ok": False, "errors": [err]} if err else {"ok": True, **found})
        return 2 if err else 0
    asked = {"find": "find_elements", "read": "read_element", "rooms": "list_rooms", "suspects": "suspect_classes"}.get(args.command, args.command)
    if asked in ("find_elements", "read_element", "list_rooms", "suspect_classes", "read_library_information", "read_flat_sources"):
        model, err = open_model(args.model)
        if err:
            err["field"] = "model"
            _print({"ok": False, "errors": [err]})
            return 2
        try:
            if asked == "find_elements":
                found = core.find_elements(model, args.ifc_class, args.name, args.storey, args.type_name, args.limit, args.offset)
            elif asked == "read_element":
                found = core.read_element(model, args.id)
            elif asked == "list_rooms":
                found = core.list_rooms(model, args.storey, args.contents, args.limit, args.offset)
            elif asked == "read_library_information":
                found = core.read_library_information(model)
            elif asked == "read_flat_sources":
                paths, err = library_paths(args.library)
                libraries, err = (None, err) if err else open_libraries(paths)
                if err:
                    _print({"ok": False, "errors": [err]})
                    return 2
                found = core.read_flat_sources(model, libraries)
            else:
                found = core.suspect_classes(model, limit=max(0, args.limit), rules=args.rule)
        except core.ModelOpsError as exc:
            _print({"ok": False, "errors": [error("model_error", str(exc))]})
            return 2
        _print({"ok": True, **found})
        return 0
    data, err = _read_json(args.steps)
    if err:
        _print({"ok": False, "errors": [err]})
        return 2
    steps, changeset_id = read_steps(data)
    if args.command == "check":
        problems = check_steps(steps)
        _print({"ok": not problems, "steps": len(steps) if isinstance(steps, list) else 0, "errors": problems})
        return 1 if problems else 0
    # apply
    changeset_id = args.changeset_id if args.changeset_id is not None else changeset_id
    if not args.dry_run:
        if not args.output:
            _print({"ok": False, "errors": [error("usage_error", "apply needs -o <out.ifc>, or --dry-run", field="output")]})
            return 2
        _, err = ifc_path(args.output, False)
        if err:
            err["field"] = "output"
            _print({"ok": False, "errors": [err]})
            return 2
    paths, err = library_paths(args.library)
    libraries, err = (None, err) if err else open_libraries(paths)
    if err:
        _print({"ok": False, "errors": [err]})
        return 2
    model, err = open_model(args.model)
    if err:
        err["field"] = "model"
        _print({"ok": False, "errors": [err]})
        return 2
    result = run_changeset(model, steps, changeset_id=changeset_id, libraries=libraries, written=data.get("written") if isinstance(data, dict) else None)
    result = {"ok": result.pop("ok"), "dry_run": bool(args.dry_run), "output": None, **result}
    if not result["ok"]:
        _print(result)
        return 1
    if not args.dry_run:
        err = save_model(model, args.output)
        if err:
            err["field"] = "output"
            _print({"ok": False, "dry_run": False, "output": None, "errors": [err]})
            return 2
        result["output"] = args.output
    _print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
