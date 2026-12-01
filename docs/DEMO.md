# 90-second demo

Rehearse twice. Keep the console at 2× and a drone selected before the judges
arrive. Everything is local; no network is needed beyond `gg` itself.

## Pre-flight (5 minutes before)

```bash
# engine
cd services && gg --modules ./core --runtime python --port 8080 --httpPort 8081 \
  --mcpBaseClass argus_core.FusionEngine
# policy
gg --modules ./policy --runtime nodejs --port 8090 --httpPort 8091 \
  --mcpBaseClass index.PolicyService
# console
npm --prefix ../web run dev
```

- Open the console, press `reset`, select a drone.
- Keep `http://localhost:8080` (Vision) in a second tab — it lists the public
  method surface.
- Keep `.cursor/mcp.json` loaded if you plan to show the agent.
- Screen recorder running as a fallback.

## Script

1. **Frame** — "Twelve kilometres of airspace around IGI. Three sensors: two RF
   direction finders and a radar. Everything you see is one public method
   surface, called from three places."
2. **Picture** — let the sweep run. "Four contacts. This one is a bird: no
   radio, low and slow. These three are drones: they transmit DroneID, so we
   have bearings."
3. **Pilot fix** — click TRK-02. "We don't just see the drone. Two DF nodes
   intersect its control link: the pilot is here, plus or minus 122 metres."
4. **Threat** — let it cross 1.5 km. "Policy service, different language,
   different process, calls the engine over the same Graft. It raises THREAT-2
   and refuses to act alone."
5. **Human gate** — press `deny`. "Audit entry, hash-chained to the previous
   one. The operator cannot skip the gate."
6. **Graftcode proof** — open DevTools → Network. "Zero fetch, zero XHR to a
   backend. Only WebSocket frames. There is no `/api` anywhere in the repo."
7. **Agent** — in Cursor: *"list the picture and explain the closest drone"*.
   The agent calls `tracks` and `explain` over MCP. "Same methods, no tool
   definitions — the gateway exposes them."
8. **Close** — "One engine, three callers, two languages, zero endpoints.
   Moving the engine into the Node process is a config value, not a rewrite."

## Q&A anchors

- *Is the data real?* Radar and bearings are simulated because the RF front end
  is hardware; fusion, triangulation, policy, audit and the integration are
  real. Swapping the simulator for an SDR touches one file.
- *Accuracy?* ≈90 m at 4 km with 1.1° bearing noise; the uncertainty circle is
  derived from the least-squares residual, not hard-coded.
- *Why a second language?* Policy and audit have a different change cadence
  and owner; Graftcode lets them be a separate runtime without an HTTP contract.
- *Monolith?* Set `GraftConfig.host` to `inmemory` and the engine loads in the
  Node process — same call sites.

## Failure drills

- Gateway dies: `reset`, restart, console reconnects on next poll.
- Wi-Fi down: everything still runs on localhost; only the agent demo needs
  the model.
- Judges want to click: hand over the mouse, the track table is the safest
  surface.
