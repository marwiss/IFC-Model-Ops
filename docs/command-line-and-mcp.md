# Command line and MCP server

Version: comes with 1.40.0. Scripts and local AI agents can use the operations without a browser, through a command line and an
MCP server. Both are installed with the package (`ifc_model_ops_cli.py` and `ifc_model_ops_mcp.py` beside the core) and need
IfcOpenShell only to open, change and write models. They read and write only the files whose paths they are given, and never use
the network.

The command line, `ifc-model-ops` (or `python -m ifc_model_ops_cli`):

    ifc-model-ops ops [--json]                       the catalogue's operations: name, effect and since
    ifc-model-ops describe create_wall               an operation's schema, limits and examples, as JSON
    ifc-model-ops check steps.json                   the steps against the catalogue's schemas and limits, without a model
    ifc-model-ops apply in.ifc steps.json -o out.ifc [--changeset-id ID] [--dry-run] [--library [NAME=]types.ifc]...
    ifc-model-ops merge base.ifc other.ifc... -o out.ifc [--guid-conflict new|base|other] [--placement map|origin] [--units same|convert]
                       [--merge-named all|materials,material_sets,types,classifications]

A steps file is a JSON list of steps, each `{"tool": <operation>, ...its arguments}` as in a change set, or an object with that
list as `steps` and optionally a `changeset_id`. `apply` checks the steps against the catalogue, applies them with the core and
prints JSON: per step what it created (with the ref and the GlobalId), changed and deleted, the classes it made and the schema
findings on its elements; `after_steps` for the work after the steps (joins, quantities); `refs`, each ref's GlobalId; `summary`,
the classes and counts created, changed and deleted; the core's `notes`; and the findings of the schema check of the whole model.
`--dry-run` applies in memory and writes nothing. With `--changeset-id` the new GlobalIds are derived from the id, so that a
replay gives the same ones and a change set applied once is refused the second time. `--library` opens an .ifc file that steps take
types and elements of (`append_type`, `update_type`, `lift_type`, `append_element`), under NAME or the file's name without .ifc, which
a step gives in `library` (1.78.0); the file is only read. `merge` merges the files with
`merge_models` ([version notes](history.md)), the first as the base and the others in their order, writes the result and prints the report as JSON with
`ok` and `output`. The exit code is 0 when all went well, 1 when the catalogue or the core refused a step or the models, and 2 for
a usage or file error. `--version` and `--help` show the attribution.

The MCP server, `ifc-model-ops-mcp` (or `python -m ifc_model_ops_mcp`), speaks JSON-RPC 2.0 over standard input and output, one
message per line (initialize, notifications/initialized, ping, tools/list, tools/call), and is written with the standard library
alone. Its tools:

- `list_operations` and `describe_operation {name}`: the catalogue.
- `open_model {path}`: an .ifc file opened in a session; returns the session id, the schema and the storeys.
- `preview_changeset {session, steps, changeset_id, libraries}`: the steps applied to a copy of the model, reported as `apply` reports
  them; the model stays as it was. `libraries` is {name: path} of the .ifc files that steps name in `library` (1.78.0).
- `apply_changeset {session, steps, changeset_id, libraries}`: the same applied to the session's model, all steps or, when one is refused,
  none.
- `save_model {session, path}`: the model written to an .ifc file; `model_facts {session}`: the core's `facts`;
  `close_model {session}`.

`open_model` and `save_model` refuse a path that does not end in `.ifc`. An MCP client starts the server as a command, for
example with Claude Code `claude mcp add ifc-model-ops -- ifc-model-ops-mcp` where the package is installed, or without
installing it with the `uv run` line of the [README](../README.md#ai-agents-mcp).

Errors, in both, are objects `{code, message, step, field, hint}`. `code` is one of `validation_error`, `unknown_operation`,
`limit_exceeded` (a limit of the catalogue, named in the hint), `not_found`, `model_error`, `already_applied`, `invalid_path`,
`file_error`, `usage_error`, `unknown_session`, `unknown_tool` and `internal_error`; `step` counts the steps from 1, as the core's
messages do; `field` is the JSON path of the argument at fault when it is known, such as `steps[1].storey` (the index from 0, as
JSON paths count); `hint` says what to do. The core's message is kept as it is. In the MCP server a tool that fails returns
`isError` with `{"error": …}` (and, for a refused change set, every `errors` and the `steps_done` before it); an unknown tool or
method is a JSON-RPC error with the object as its `data`.
