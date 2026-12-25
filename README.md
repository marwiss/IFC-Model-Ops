# ifc-model-ops

Build and change IFC models (building information models in the open standard IFC) by listing the steps: a storey, a wall, a door,
the rooms. One catalogue names the operations, and one Python core carries them out with
[IfcOpenShell](https://ifcopenshell.org/). Use it from Python, from the command line, or let an AI agent use it through MCP.

Version 1.141.0 has 197 operations (catalogue 1.119.0). The core uses no network, and writes what the IFC standard prescribes.

## Install

You need Python 3.11 or later and [Git](https://git-scm.com/). In an empty folder, on Windows (Command Prompt):

```bat
python -m venv .venv
.venv\Scripts\activate
```

On Linux and Mac:

```sh
python3 -m venv .venv
source .venv/bin/activate
```

Then, on all three:

```sh
python -m pip install ifcopenshell
python -m pip install "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.141.0"
```

In a project that uses uv: `uv add ifcopenshell "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.141.0"`.

## A small house in Python

Save the steps as `steps.json`. Lengths are in metres, and `new-1` is the first element the steps make:

```json
[
  {"tool": "create_storeys_and_grid", "storeys": [{"name": "Ground floor", "elevation": 0}], "grid": null},
  {"tool": "create_wall", "storey": "Ground floor", "start": [0, 0], "end": [6, 0], "thickness": 0.3, "height": 2.7, "name": "South wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [6, 0], "end": [6, 4], "thickness": 0.3, "height": 2.7, "name": "East wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [6, 4], "end": [0, 4], "thickness": 0.3, "height": 2.7, "name": "North wall"},
  {"tool": "create_wall", "storey": "Ground floor", "start": [0, 4], "end": [0, 0], "thickness": 0.3, "height": 2.7, "name": "West wall"},
  {"tool": "create_opening", "wall_id": "new-1", "offset": 1, "width": 1, "height": 2.1, "sill": 0, "fill": "door", "name": "Front door"},
  {"tool": "create_spaces", "storey": "Ground floor", "rooms": null, "height": null, "default_name": "Room {n}"}
]
```

Save this as `house.py`, and run `python house.py`:

```python
import json
import ifc_model_ops

model = ifc_model_ops.new_model(project="My first house")
model.write("start.ifc")

with open("steps.json", encoding="utf-8") as file:
    steps = json.load(file)
changes = ifc_model_ops.ChangeSet(model)
changes.apply(steps)

for item in changes.created:
    print(item["ifc_class"], item["name"])
faults, _ = changes.findings()
print("Schema faults:", faults)
model.write("house.ifc")
```

It lists four walls, a door and a room, finds no schema faults, and writes `start.ifc` (empty) and `house.ifc`, which any IFC viewer
opens.

## Command line

The same steps without Python code:

```sh
ifc-model-ops ops
ifc-model-ops describe create_wall
ifc-model-ops check steps.json
ifc-model-ops apply start.ifc steps.json -o house2.ifc
```

`ops` lists the operations, `describe` gives the arguments and examples of one, `check` tries the steps without a model, and
`apply` reports as JSON what each step did.

## AI agents (MCP)

`ifc-model-ops-mcp` is an MCP server over standard input and output. An MCP client starts it as a command; with
[uv](https://docs.astral.sh/uv/) nothing has to be installed first:

```sh
uv run --with ifcopenshell --with "ifc-model-ops @ git+https://github.com/marwiss/ifc-model-ops@v1.141.0" ifc-model-ops-mcp
```

The agent opens a model, looks operations up, previews its steps on a copy, applies them and saves. The server reads and writes only
the `.ifc` files it is told to.

## More

- [Command line and MCP server](docs/command-line-and-mcp.md): every command, tool and error.
- [Version notes](docs/history.md): what each operation does in IFC, version by version.
- [Checking the core](docs/development.md) and the [conformance cases](conformance/README.md).
- Found a fault? Open an [issue](https://github.com/marwiss/ifc-model-ops/issues) with the version, the steps and the model in a
  ZIP file. Issues written by AI are welcome when they say so.

## Who uses it

- [Dataspatium](https://github.com/marwiss/Dataspatium), an app in the browser, runs a copy of the core in Pyodide: its buttons,
  drawing tools and AI assistant all make steps of the catalogue.
- [Dataregium](https://github.com/marwiss/Dataregium), an OpenCDE server, installs this package and applies the same steps on the
  server.

## Licence

ifc-model-ops is licensed under the GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)), with the additional terms
below, given under section 7 of that licence. They are part of the licence of every copy and must be kept with it.

### Attribution (section 7 b)

Every work that contains ifc-model-ops or a part of it, modified or not, must show its users this attribution
([NOTICE](NOTICE)):

> Uses ifc-model-ops, https://github.com/marwiss/ifc-model-ops, licensed under AGPL-3.0-or-later.

- The link must be one that the user can follow or copy.
- The attribution must be shown where the users of the work read about it: in an About or credits view, on a licence page, in the
  Appropriate Legal Notices of an interactive user interface (section 0 of the licence), or, for a command-line program, in the
  output of its version or help option. A notice only in source code, in a repository or in files that the users do not see is not
  enough.
- A modified version also says that it is modified.

### Dataspatium

The copyright holder also lets [Dataspatium](https://github.com/marwiss/Dataspatium) use its copy of ifc-model-ops under
Dataspatium's own licence. The attribution above applies to Dataspatium as well.

IfcOpenShell, which the core uses, is a separate library under the LGPL-3.0 and is not part of this repository.
