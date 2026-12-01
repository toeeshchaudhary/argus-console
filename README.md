# ARGUS — airspace picture without APIs

Counter-UAS operator console for a single airfield. Drones, birds and unknown
contacts arrive as radar returns and direction-finder bearings; the system
fuses them into tracks, triangulates **where the pilot is standing**, applies
protected-zone policy and records every human decision in a hash-chained audit
log.

Built for the *Build Without APIs* hackathon. There is not a single REST
endpoint, controller, DTO or OpenAPI file in this repository. The browser, the
policy service and any AI agent all call the same Python methods directly
through Graftcode Grafts.

![console](docs-screenshot.png)

## Why this shape

| Layer | Language | Owns | How it is reached |
| --- | --- | --- | --- |
| Fusion engine | Python | association, Kalman filtering, pilot triangulation | Graft hosted by `gg` (port 8080) |
| Policy + audit | TypeScript | geo-fence rules, human gate, hash-chained log | Graft hosted by `gg` (port 8090), calls the engine |
| Console | React + Vite | radar picture, dossier, actions | calls **both** services from the browser |
| Agent | MCP | the same public surface, auto-exposed | MCP endpoints on both gateways |

Three callers, one method surface. The policy service is a separate process in
a different language: the browser's `policy.assess()` call makes the Node
service call `engine.snapshot()` and `engine.explain()` in turn. No HTTP
client is written anywhere — the Graft packages are the clients.

## What the demo shows

1. Live radar, three sensor nodes, four contacts, 5 Hz picture.
2. Click a drone: pilot fix appears with an uncertainty circle (DroneID-style
   DF bearings from two nodes, least-squares intersection).
3. The contact crosses into the inner ring: policy raises THREAT-2 and demands
   a human decision.
4. Operator denies / notifies: an audit event is appended, with `prevHash`
   pointing at the previous entry.
5. An MCP agent can drive the same engine: list the picture, explain a track,
   file a proposal.

## Repository layout

```
services/core/      Python fusion engine + simulator + tests
services/policy/    TypeScript policy and audit service
web/                React console (Vite)
scripts/            helper scripts (graft install, GMA patch, MCP probe)
docs/DEMO.md        90-second demo script
```

## Setup

Requirements: Python 3.10+, Node 20+, Graftcode Gateway (`gg` / `gg.exe`) on
`PATH`.

Quick path, once dependencies are installed:

```bash
bash scripts/dev.sh     # engine, grafts, policy, console
```

Manual steps below if you want to see each stage.

```bash
# 1. install the gateway (Windows)
iwr https://grft.dev/get | iex

# 2. dependencies
python -m venv .venv && . .venv/Scripts/activate     # Windows
pip install -e services/core
npm --prefix services/policy install
npm --prefix web install

# 3. start the engine gateway (keep it running)
cd services
gg --modules ./core --runtime python --port 8080 --httpPort 8081 \
   --mcpBaseClass argus_core.FusionEngine

# 4. install the generated Graft, build and start the policy gateway
bash ../scripts/install-grafts.sh        # reads the registry URL from the log
npm --prefix policy run build
gg --modules ./policy --runtime nodejs --port 8090 --httpPort 8091 \
   --mcpBaseClass index.PolicyService

# 5. run the console
npm --prefix ../web run dev
```

`scripts/install-grafts.sh` copies the per-run registry URL out of the gateway
log and installs `@graft/pypi-argus-core` and `@graft/npm-argus-policy`. The
URL changes on every gateway start, so re-run it after a restart.

### Python 3.14 note

The bundled module analyzer calls `typing.get_type_hints()` without module
globals and dies with `NameError: OptExcInfo` on fresh modules. Run
`python scripts/patch-gma.py services` once after `gg` has extracted
`.graftcode`, then restart the gateway. Idempotent.

### Gateway gotchas learned the hard way

- Run `gg` from the parent directory (`--modules ./core`), never with the
  module directory as cwd: otherwise `.graftcode` lands inside the module and
  the analyzer exports hundreds of runtime types, including `builtins.dict`,
  which the JS generator rejects with HTTP 422.
- Never reuse a module-level constant name across two modules (for example
  `BASE_LAT` in both `geo.py` and `argus_core.py`): the generator dies with
  HTTP 500. Namespace them.
- Public surface stays on primitives, strings, dataclasses and arrays of
  models. Tuples become `unknown<>`, `dict` fields fail packaging.
- Generated model wrappers expose fields lazily. The console polls
  `snapshot()` (one JSON string) instead of reading fifteen fields per track.

## MCP

Both gateways expose every public method as an MCP tool automatically:

```bash
python scripts/mcp-probe.py 8080 explain     # engine: 18 tools
python scripts/mcp-probe.py 8090 assessJson  # policy: 10 tools
```

Cursor config (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "argus-engine": { "url": "http://localhost:8080/mcp" },
    "argus-policy": { "url": "http://localhost:8090/mcp" }
  }
}
```

Claude Desktop needs the `mcp-remote` stdio bridge.

## Tests

```bash
python services/core/tests/test_core.py     # 11 tests
python services/core/tests/smoke.py         # 25 s scenario, pilot error report
bash scripts/health.sh                      # demo-day readiness (ports, MCP, tests)
```

Covers geodesy, bearing intersection, association, bird/drone classification,
pilot-fix accuracy (≈90 m at 4 km), prediction and reset.

## What is simulated and what is real

The radar, RF bearings and pilot positions come from a deterministic
simulator, because the RF front end is a separate hardware BOM. Everything
downstream is real: association, filtering, triangulation, geo-fencing, the
human gate, the audit chain and the integration layer. Point an SDR at the
gateway later and only `scenario.py` changes.

## Secrets

No keys are committed. Project keys (when used) live in `.env` and are passed
to `gg` with `--projectKey env:GC_PROJECT_KEY`. Registry URLs are public and
per-run, but are also kept out of git.
