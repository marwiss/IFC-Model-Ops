# SPDX-License-Identifier: AGPL-3.0-or-later
# ifc-model-ops, https://github.com/marwiss/ifc-model-ops: the MCP server. Licensed under AGPL-3.0-or-later with the additional
# terms of section 7 in README.md.
"""The operations of ifc-model-ops as an MCP server over standard input and output (since 1.40.0), for local AI agents.

    ifc-model-ops-mcp        or        python -m ifc_model_ops_mcp

JSON-RPC 2.0, one message per line, the methods of the Model Context Protocol a tool server needs: initialize,
notifications/initialized, ping, tools/list and tools/call. Written with the standard library alone. The tools:

    list_operations {}                                  the catalogue's operations
    describe_operation {name}                           one operation's schema, limits and examples
    open_model {path}                                   an .ifc file opened in a session; returns its id
    preview_changeset {session, steps, changeset_id, libraries}
                                                        the steps applied to a copy: per step what they did, findings, summary
    apply_changeset {session, steps, changeset_id, libraries}
                                                        the same, applied to the session's model (all steps or none)
    save_model {session, path}                          the session's model written to an .ifc file
    model_facts {session}                               the facts of the session's model (the core's facts)
    find_elements {session, ifc_class, name, storey, type_name, limit, offset}
                                                        the elements by class, name, storey and type
    read_element {session, id}                          one element's attributes, properties, quantities and relationships
    list_rooms {session, storey, contents, limit, offset}
                                                        the rooms with their area and height, and what lies in them
    suspect_classes {session, rules, limit}             what in the model seems to have the wrong class, and the steps that would change it
    close_model {session}                               the session closed

Files are read and written only at the paths the caller gives, and only .ifc files; the server never uses the network. A tool
that fails returns isError with {"error": {code, message, step, field, hint}} (ifc_model_ops_cli.error) as its structured
content, and a refused change set all its errors as "errors" and the steps the core applied before it as "steps_done"; a call of an unknown tool or method is a JSON-RPC error with that object as its data.
"""

import contextlib
import json
import os
import sys
import uuid

import ifc_model_ops as core
import ifc_model_ops_cli as agent

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_SESSIONS = 16

_STEPS = {"type": "array", "items": {"type": "object"},
          "description": "The change set: a list of steps, each {\"tool\": <operation>, ...its arguments} as describe_operation gives "
                         "its schema. A ref new-n names what an earlier step of the same change set created."}
_CHANGESET_ID = {"type": ["string", "null"],
                 "description": "Optional: derive the new GlobalIds from this id, so that a preview and an apply with the same id give "
                                "the same GlobalIds. An id applied to a model once cannot be applied to it again."}
_SESSION = {"type": "string", "description": "The session id that open_model returned."}
_LIBRARIES = {"type": ["object", "null"], "additionalProperties": {"type": "string"}, "propertyNames": {"pattern": "\\S"},
              "description": "Optional: the .ifc files on this computer that steps take types and elements of (append_type, update_type, "
                             "lift_type, append_element), as {name: path}; a step names one in its library."}
_PATH = {"type": "string", "description": "The path of an .ifc file on this computer."}
_LIMIT = {"type": ["integer", "null"], "minimum": 0, "maximum": core.READ_MOST, "description": "Optional: the most listed (50); more counts the rest."}
_OFFSET = {"type": ["integer", "null"], "minimum": 0, "description": "Optional: how many to pass over first."}


def _some(text):
    return {"type": ["string", "null"], "description": text}


TOOLS = [
    {"name": "list_operations", "description": "List the operations of the ifc-model-ops catalogue: name, effect, since and summary.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "describe_operation", "description": "One operation of the catalogue: its description, the JSON schema of a step, its limits and examples.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"], "additionalProperties": False}},
    {"name": "open_model", "description": "Open an IFC file in a new session and return the session id, the schema and the storeys.",
     "inputSchema": {"type": "object", "properties": {"path": _PATH}, "required": ["path"], "additionalProperties": False}},
    {"name": "preview_changeset", "description": "Apply steps to a copy of the session's model and report per step what it created (with refs "
                                                 "and GlobalIds), changed and deleted, the schema findings and a summary; the model stays as it was.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "steps": _STEPS, "changeset_id": _CHANGESET_ID, "libraries": _LIBRARIES},
                     "required": ["session", "steps"], "additionalProperties": False}},
    {"name": "apply_changeset", "description": "Apply steps to the session's model, all of them or, when one is refused, none, and report as "
                                               "preview_changeset does. save_model writes the result.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "steps": _STEPS, "changeset_id": _CHANGESET_ID, "libraries": _LIBRARIES},
                     "required": ["session", "steps"], "additionalProperties": False}},
    {"name": "save_model", "description": "Write the session's model to an .ifc file.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "path": _PATH}, "required": ["session", "path"],
                     "additionalProperties": False}},
    {"name": "model_facts", "description": "The facts of the session's model: classes and counts, storeys, grid, elements with storey, type, "
                                           "material, quantities and properties, types, materials, spaces, openings, classification and place.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION}, "required": ["session"], "additionalProperties": False}},
    {"name": "find_elements", "description": "Find elements in the session's model by class (with its subclasses; IfcElement when not given, and also IfcSpace, IfcWallType "
                                             "and other classes with a GlobalId), by a part of the name, by storey and by a part of the type's name. Answers the count, how many of "
                                             "each class, and id, global_id, class, name, storey and type of the first ones; limit and offset give the next.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "ifc_class": _some("Optional: an IFC class, such as IfcDoor."), "name": _some("Optional: a part of the name."),
                                                      "storey": _some("Optional: the whole name of a storey."), "type_name": _some("Optional: a part of the type's name."), "limit": _LIMIT, "offset": _OFFSET},
                     "required": ["session"], "additionalProperties": False}},
    {"name": "read_element", "description": "Read one element, type, room or storey of the session's model: its attributes, storey, type, materials, classifications, its own and its "
                                            "type's property sets, its quantities (metres), and its relationships: what it is in and part of, its parts, contents, openings, what fills "
                                            "them, groups, connected elements and the rooms it bounds.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "id": {"type": ["integer", "string"], "description": "Its STEP id or GlobalId."}}, "required": ["session", "id"],
                     "additionalProperties": False}},
    {"name": "list_rooms", "description": "The rooms (IfcSpace) of the session's model, by storey: name, long name, area in m2 and height in m. With contents also what lies in each room, by "
                                          "class: what the file places there, and what has the middle of its shape there, which takes longer.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION, "storey": _some("Optional: the whole name of a storey."), "contents": {"type": ["boolean", "null"]}, "limit": _LIMIT, "offset": _OFFSET},
                     "required": ["session"], "additionalProperties": False}},
    {"name": "suspect_classes", "description": "What in the session's model seems to have the wrong IFC class, by shape, place, relationships and names, such "
                                               "as a door leaf drawn as a proxy, a slab that stands or walls that close round no IfcSpace. Each finding is a "
                                               "suspicion with its reason, certainty and the class proposed; steps are the change_class steps that would make "
                                               "the change. Nothing is changed. Look at each finding, and drop the ids that are right from the steps.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION,
                                                      "rules": {"type": ["array", "null"], "items": {"type": "string", "enum": list(core.SUSPECT_RULES)}, "description": "Optional: only these rules."},
                                                      "limit": {"type": ["integer", "null"], "minimum": 0, "maximum": 1000, "description": "Optional: the most findings given (100); more counts the rest."}},
                     "required": ["session"], "additionalProperties": False}},
    {"name": "close_model", "description": "Close a session; what was not saved is lost.",
     "inputSchema": {"type": "object", "properties": {"session": _SESSION}, "required": ["session"], "additionalProperties": False}},
]


class ToolError(Exception):
    """A tool call that fails with a structured error."""

    def __init__(self, err, **extra):
        super().__init__(err["message"])
        self.error, self.extra = err, extra


class Server:
    """The sessions and the handling of one JSON-RPC message at a time."""

    def __init__(self):
        self.sessions = {}  # id -> {"model", "path"}

    # -- the tools
    def session(self, args):
        sid = args.get("session")
        s = self.sessions.get(sid) if isinstance(sid, str) else None
        if s is None:
            raise ToolError(agent.error("unknown_session", "there is no open session %s" % json.dumps(sid), field="session"))
        return s

    def tool_list_operations(self, args):
        return {"operations": agent.list_operations()}

    def tool_describe_operation(self, args):
        found = agent.describe_operation(args.get("name"))
        if found is None:
            raise ToolError(agent.error("unknown_operation", "%s is not an operation of the catalogue" % json.dumps(args.get("name")), field="name"))
        return found

    def tool_open_model(self, args):
        if len(self.sessions) >= MAX_SESSIONS:
            raise ToolError(agent.error("limit_exceeded", "at most %d models are open at once" % MAX_SESSIONS, field="path",
                                        hint="Close a session with close_model."))
        model, err = agent.open_model(args.get("path"))
        if err:
            raise ToolError(err)
        sid = uuid.uuid4().hex[:12]
        self.sessions[sid] = {"model": model, "path": args["path"]}
        return {"session": sid, "path": args["path"], "schema": model.schema,
                "storeys": [s.Name for s in model.by_type("IfcBuildingStorey")], "elements": len(model.by_type("IfcElement"))}

    @staticmethod
    def libraries(s, paths):
        """The libraries of a call, as ChangeSet takes them; a file stays open in the session until it is written anew or not named."""
        kept, found = s.get("libraries", {}), {}
        for name, path in (paths or {}).items():
            try:
                stamp = (path, os.stat(path).st_mtime_ns)
            except (OSError, ValueError):
                stamp = None
            if stamp is not None and name in kept and kept[name][0] == stamp:
                found[name] = kept[name]
                continue
            opened, err = agent.open_libraries({name: path})
            if err:
                raise ToolError(err)
            found[name] = (stamp, opened[name])
        for name, (_, lib) in kept.items():
            if name not in found or found[name][1] is not lib:
                core._ifc_ids.pop(id(lib["file"]), None)
        s["libraries"] = found
        return {name: lib for name, (_, lib) in found.items()}

    def run(self, args, keep):
        s = self.session(args)
        steps = args.get("steps")
        libraries = self.libraries(s, args.get("libraries"))
        problems = agent.check_steps(steps)
        if problems:  # refused before the model is copied
            raise ToolError(problems[0], errors=problems, steps_done=0)
        copy = agent.copy_model(s["model"])
        try:
            result = agent.run_changeset(copy, steps, changeset_id=args.get("changeset_id"), libraries=libraries)
        except Exception:
            core._ifc_ids.pop(id(copy), None)
            raise
        if not result["ok"]:
            core._ifc_ids.pop(id(copy), None)
            raise ToolError(result["errors"][0], errors=result["errors"], steps_done=result["steps_done"])
        if keep:
            agent.adopt(s["model"], copy)
            s["model"] = copy
        else:
            core._ifc_ids.pop(id(copy), None)
        return {"applied": keep, **{k: v for k, v in result.items() if k != "ok"}}

    def tool_preview_changeset(self, args):
        return self.run(args, False)

    def tool_apply_changeset(self, args):
        return self.run(args, True)

    def tool_save_model(self, args):
        s = self.session(args)
        err = agent.save_model(s["model"], args.get("path"))
        if err:
            raise ToolError(err)
        return {"session": args["session"], "path": args["path"]}

    def tool_model_facts(self, args):
        return core.facts(self.session(args)["model"])

    def read(self, fn, args, *names):
        """One of the core's reading functions with the arguments given; what it refuses is the caller's to mend."""
        given = {k: args[k] for k in names if args.get(k) is not None}
        try:
            return fn(self.session(args)["model"], **given)
        except core.ModelOpsError as exc:
            raise ToolError(agent.error("model_error", str(exc)))

    def tool_find_elements(self, args):
        return self.read(core.find_elements, args, "ifc_class", "name", "storey", "type_name", "limit", "offset")

    def tool_read_element(self, args):
        return self.read(lambda model, id: core.read_element(model, id), args, "id")

    def tool_list_rooms(self, args):
        return self.read(core.list_rooms, args, "storey", "contents", "limit", "offset")

    def tool_suspect_classes(self, args):
        limit = args.get("limit")
        return core.suspect_classes(self.session(args)["model"], limit=100 if limit is None else limit, rules=args.get("rules"))

    def tool_close_model(self, args):
        s = self.session(args)
        self.libraries(s, None)
        core._ifc_ids.pop(id(s["model"]), None)
        del self.sessions[args["session"]]
        return {"session": args["session"], "closed": True}

    # -- the protocol
    def call_tool(self, params):
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = getattr(self, "tool_" + name, None) if isinstance(name, str) and any(t["name"] == name for t in TOOLS) else None
        if fn is None:
            raise RpcError(-32602, "unknown tool %s" % json.dumps(name), agent.error("unknown_tool", "unknown tool %s" % json.dumps(name), field="name"))
        if not isinstance(args, dict):
            return self.tool_result(agent.error("validation_error", "arguments must be an object", field="arguments"), True)
        schema = next(t["inputSchema"] for t in TOOLS if t["name"] == name)
        problems = agent.schema_problems(schema, args, "arguments")
        if problems:
            path, _, _, message = problems[0]
            return self.tool_result(agent.error("validation_error", message, field=path[len("arguments."):] if path.startswith("arguments.") else None,
                                                hint="See the tool's inputSchema in tools/list."), True)
        try:
            with contextlib.redirect_stdout(sys.stderr):  # nothing but JSON-RPC may reach standard output
                return self.tool_result(fn(args), False)
        except ToolError as exc:
            return self.tool_result(exc.error, True, exc.extra)
        except Exception as exc:
            return self.tool_result(agent.error("internal_error", "%s: %s" % (type(exc).__name__, exc)), True)

    @staticmethod
    def tool_result(value, is_error, extra=None):
        content = {"error": value, **(extra or {})} if is_error else value
        return {"content": [{"type": "text", "text": json.dumps(content, ensure_ascii=False)}], "structuredContent": content, "isError": is_error}

    def handle(self, message):
        """The response to one JSON-RPC message, or None for a notification."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return response(message.get("id") if isinstance(message, dict) else None, error=(-32600, "invalid request"))
        mid, method, params = message.get("id"), message["method"], message.get("params") or {}
        notification = "id" not in message
        try:
            if not isinstance(params, dict):
                raise RpcError(-32602, "params must be an object")
            if method == "initialize":
                asked = params.get("protocolVersion")
                result = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "ifc-model-ops", "title": "ifc-model-ops", "version": core.__version__},
                          "instructions": "Build and change IFC models with the operations of the ifc-model-ops catalogue: open_model, "
                                          "find_elements, read_element and list_rooms to read it, "
                                          "describe_operation for a step's schema, preview_changeset, apply_changeset, save_model. "
                                          + agent.ATTRIBUTION}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self.call_tool(params)
            elif method.startswith("notifications/"):
                return None
            else:
                raise RpcError(-32601, "method not found: %s" % method)
        except RpcError as exc:
            return None if notification else response(mid, error=(exc.code, exc.message, exc.data))
        return None if notification else response(mid, result=result)


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def response(mid, result=None, error=None):
    if error is not None:
        err = {"code": error[0], "message": error[1]}
        if len(error) > 2 and error[2] is not None:
            err["data"] = error[2]
        return {"jsonrpc": "2.0", "id": mid, "error": err}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None):
    """Read JSON-RPC messages from stdin, one per line, and write the responses to stdout, until stdin ends."""
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    server = Server()
    for raw in stdin:
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else raw.strip()
        if not line:
            continue
        try:
            message = agent.loads(line)
        except ValueError:
            out = response(None, error=(-32700, "parse error"))
        else:
            if isinstance(message, list):
                out = response(None, error=(-32600, "batches are not supported"))
            else:
                out = server.handle(message)
        if out is not None:
            data = json.dumps(out, ensure_ascii=False) + "\n"
            stdout.write(data.encode("utf-8") if not hasattr(stdout, "encoding") else data)
            stdout.flush()


def main(argv=None):
    """The MCP server's entry point."""
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help", "--version"):
        print("ifc-model-ops-mcp %s: the operations of ifc-model-ops as an MCP server over standard input and output.\n%s"
              % (core.__version__, agent.ATTRIBUTION))
        return 0
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
