// SPDX-License-Identifier: AGPL-3.0-or-later
// The core's tests with the IfcOpenShell of the browser: 0.9.1 for WebAssembly in Pyodide, here under Node. PyPI has no 0.9.1.
//   npm install --no-save pyodide@0.29.5 && node tools/browser_suite.mjs tests/test_versions.py tests/test_units.py
// The wheels are pinned by their SHA-256; they are the ones that Dataspatium runs.
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { loadPyodide } from 'pyodide';

const WHEELS = [
  ['https://files.pythonhosted.org/packages/82/3d/14ce75ef66813643812f3093ab17e46d3a206942ce7376d31ec2d36229e7/lark-1.3.1-py3-none-any.whl', 'c629b661023a014c37da873b4ff58a817398d12635d3bbb2c5a03be7fe5d1e12'],
  ['https://files.pythonhosted.org/packages/15/aa/0aca39a37d3c7eb941ba736ede56d689e7be91cab5d9ca846bde3999eba6/isodate-0.7.2-py3-none-any.whl', '28009937d8031054830160fce6d409ed342816b543597cece116d966c6d99e15'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', 'c6471ffda789e534a3a86291071726b72170d97cb5ecb6e67559dfe5546e54b0'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_parse_schema_ifc2x3-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', 'b189566c4cae71540161e14ec3ff5d7132e0fd4c161c4b9da2479cb13a15edc8'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_geometry_mapping_ifc2x3-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', '67ceeb6195dc53003801716bc19a6b562f832ffe1e4f5302ffaeb8dd2c246ff8'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_parse_schema_ifc4-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', 'a996cf0041c366b0ddc407406c94c7f0ea9c2ba0ddae05e58aa2b62c97bea3fd'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_geometry_mapping_ifc4-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', '833ff774a80fcdc45121a35b2f31252b740a633a233602eac4b95b0b540492e4'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_parse_schema_ifc4x3_add2-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', 'cafc3e719c5e88c13669c8d7ea24157a2c9236885e113be6b260323711d25d76'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_geometry_mapping_ifc4x3_add2-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', '18a27e8ec69910f8f04d8b54780d940bad1dc8bf62eb2907a0df2017a221d910'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_pure_python-0.9.1%2Ba963c38-py3-none-any.whl', '31241f65e0b92274fb0e7d7972af6ab8d1a590169d2e7ae79768d9e314307771'],
  ['https://ifcopenshell.github.io/wasm-wheels/modular/0.9.1%2Ba963c38/ifcopenshell_geometry_kernel_opencascade-0.9.1%2Ba963c38-cp313-cp313-pyemscripten_2025_0_wasm32.whl', '5a6e4d66420b9ffe0dbffba1c36999fe714de79d565927d6468575e925ec3046'],
  ['https://files.pythonhosted.org/packages/1a/21/e7e4abca9ef3fe1802f058ec90ccbfbb393113f81c03e07c877f24686be2/ifc5d-0.9.0-py3-none-any.whl', '9db47904f3211fe24d8fdfc9632e9e457ec2938ca45ef8a44fa8b8db325566d1'],
];
const py = await loadPyodide({ env: { HOME: '/home/pyodide', VARIANTS: process.env.VARIANTS || '' } });
const quiet = { messageCallback: () => {} };
await py.loadPackage(['numpy', 'shapely', 'python-dateutil', 'pyparsing', 'typing-extensions', 'pytest', 'sqlite3', 'micropip'], quiet);
mkdirSync('.wheels', { recursive: true });
for (const [url, sum] of WHEELS) {
  const got = await fetch(url);
  if (!got.ok) throw new Error(`${got.status} ${url}`);
  const bytes = Buffer.from(await got.arrayBuffer());
  if (createHash('sha256').update(bytes).digest('hex') !== sum) throw new Error('another file than the pinned one: ' + url);
  const file = resolve('.wheels', decodeURIComponent(url.split('/').pop())).replaceAll('\\', '/');
  writeFileSync(file, bytes);
  await py.loadPackage(file, quiet); // one at a time and in order: they link against each other
}
py.mountNodeFS('/core', resolve('.'));
py.globals.set('ARGS', py.toPy(['-q', '-p', 'no:cacheprovider', '--durations=15', ...process.argv.slice(2)]));
const code = await py.runPythonAsync(`
import os, sys
os.chdir("/core")
sys.path.insert(0, "/core")
import ifcopenshell, pytest
print("IfcOpenShell 0.9.1+a963c38, Python", sys.version.split()[0], flush=True)
# Once a shape has failed 0.9.1 writes "#0=" before each row of a header, which nobody can read again. The host takes it away, as Dataspatium does.
def readable(f):
    def to_string(self, *a, **k):
        head, data, rest = f(self, *a, **k).partition("\\nDATA;")
        return head.replace("\\n#0=", "\\n") + data + rest
    return to_string
ifcopenshell.file.to_string = readable(ifcopenshell.file.to_string)
# A browser starts no other program: what a test asks of the command line is left out, and what it asked before that is tried.
import subprocess, unittest
def no_program(*a, **k):
    raise unittest.SkipTest("no other programs in a browser")
subprocess.Popen = subprocess.run = no_program
int(pytest.main(list(ARGS)))
`);
process.exit(code);
