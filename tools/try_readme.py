# SPDX-License-Identifier: AGPL-3.0-or-later
"""Do what the README says, from nothing: its own code blocks, in order, in an empty folder, with the shell it names (Command
Prompt on Windows, bash elsewhere), and then the MCP server as the README starts it, driven by the public MCP client for Python.

    python tools/try_readme.py [--ref COMMIT]

--ref installs that commit of the repository instead of the version's tag, for a version that has no tag yet. Uses the network
(PyPI and GitHub), and leaves nothing behind.
"""

import argparse
import asyncio
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
MADE = {"IfcWall": 4, "IfcDoor": 1, "IfcSpace": 1}


def blocks(text):
    """The README's fenced blocks, as [(language, content)]."""
    return re.findall(r"^```(\w+)\n(.*?)^```$", text, re.M | re.S)


def parts(text):
    """The README's blocks by what they are: {steps, house, install, commands, server}."""
    found = blocks(text)
    shell = [content for language, content in found if language == "sh"]
    unix, install, commands, server = shell
    first = next(content for language, content in found if language == "bat") if WINDOWS else unix
    return {"steps": next(c for lang, c in found if lang == "json"), "house": next(c for lang, c in found if lang == "python"),
            "install": first + install, "commands": commands, "server": server.strip()}


def shell(commands, folder):
    """Run lines as a person types them, in one shell that stops at the first that fails; what they print."""
    lines = [line for line in commands.splitlines() if line.strip()]
    if WINDOWS:
        script = folder / "typed.cmd"
        script.write_text("@echo off\n" + "".join("call %s || exit /b 1\n" % line for line in lines), encoding="utf-8")
        run = ["cmd", "/d", "/c", str(script)]
    else:
        run = ["bash", "-e", "-c", "\n".join(lines)]
    print("\n".join("> " + line for line in lines), flush=True)
    done = subprocess.run(run, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    print(done.stdout[-3000:], flush=True)
    if done.returncode:
        raise SystemExit("the README's lines failed with exit code %d" % done.returncode)
    return done.stdout


async def talk(command, folder, steps):
    """One conversation with the MCP server that the command starts; the summary of what the steps created."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def call(session, tool, /, **arguments):
        result = await session.call_tool(tool, arguments)
        said = json.loads(result.content[0].text)
        if "error" in said:
            raise SystemExit("%s: %s" % (tool, said["error"]))
        return said

    words = shlex.split(command)
    async with stdio_client(StdioServerParameters(command=words[0], args=words[1:], cwd=str(folder), env=dict(os.environ))) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("tools:", ", ".join(t.name for t in (await session.list_tools()).tools))
            await call(session, "describe_operation", name="create_wall")
            opened = await call(session, "open_model", path=str(folder / "start.ifc"))
            await call(session, "preview_changeset", session=opened["session"], steps=steps)
            applied = await call(session, "apply_changeset", session=opened["session"], steps=steps)
            await call(session, "save_model", session=opened["session"], path=str(folder / "house3.ifc"))
            return applied["summary"]["created"]


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ref")
    p.add_argument("--talk", metavar="FOLDER", help=argparse.SUPPRESS)  # the second half, in an environment with the MCP client
    args = p.parse_args()
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    if args.ref:
        text = re.sub(r"((?i:ifc-model-ops)@)v\d[\d.]*\d", lambda m: m.group(1) + args.ref, text)
    part = parts(text)
    if args.talk:
        made = asyncio.run(talk(part["server"], Path(args.talk), json.loads(part["steps"])))
        assert {k: made.get(k) for k in MADE} == MADE, made
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name) / "try"
        folder.mkdir()
        (folder / "steps.json").write_text(part["steps"], encoding="utf-8")
        (folder / "house.py").write_text(part["house"], encoding="utf-8")
        shell(part["install"], folder)
        activate = "\n".join(line for line in part["install"].splitlines() if "activate" in line) + "\n"
        printed = shell(activate + "python house.py\n", folder)
        for ifc_class, count in MADE.items():
            assert printed.count(ifc_class + " ") == count, (ifc_class, printed)
        assert "Schema faults: []" in printed, printed
        printed = shell(activate + part["commands"], folder)
        assert '"ok": true' in printed
        assert (folder / "house.ifc").is_file() and (folder / "house2.ifc").is_file()

        client = Path(name) / "client"
        subprocess.run([sys.executable, "-m", "venv", str(client)], check=True)
        bin_dir = client / ("Scripts" if WINDOWS else "bin")
        python = bin_dir / ("python.exe" if WINDOWS else "python")
        subprocess.run([str(python), "-m", "pip", "install", "-q", "mcp", "uv"], check=True)
        env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        ref = ["--ref", args.ref] if args.ref else []
        print("> " + part["server"], flush=True)
        subprocess.run([str(python), str(Path(__file__).resolve()), "--talk", str(folder), *ref], check=True, env=env)
        assert (folder / "house3.ifc").is_file()
    print("Everything the README says works here.")


if __name__ == "__main__":
    main()
