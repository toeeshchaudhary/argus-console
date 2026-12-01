# Architecture

```mermaid
flowchart LR
  subgraph B["Browser"]
    UI["React console<br/>radar · dossier · audit"]
  end
  subgraph N["Node process · :8090"]
    PS["PolicyService<br/>zones · human gate · audit chain"]
  end
  subgraph P["Python process · :8080"]
    FE["FusionEngine<br/>association · Kalman · pilot fix"]
  end
  AG["AI agent<br/>(Cursor / Claude)"]

  UI -- "Graft ws" --> FE
  UI -- "Graft ws" --> PS
  PS -- "Graft ws" --> FE
  AG -- "MCP" --> FE
  AG -- "MCP" --> PS
```

No process exposes an HTTP route. The Graft packages installed from each
gateway's registry are the clients; the MCP endpoints are generated from the
same public surface.

## One call, three processes

`PolicyService.assess(trackId)` in the browser becomes:

1. browser → policy gateway: `assess` (Graft, ws)
2. policy process → engine gateway: `snapshot()` (Graft, ws) — parse JSON, find track
3. policy process → engine gateway: `explain(trackId)` (Graft, ws)
4. policy returns an `Assessment` JSON string to the browser

Four hops, two languages, zero controllers. The engine sees one public method
surface; it does not know or care which caller is which.

## State

- The engine keeps the picture in process memory, mutated by `tick(dt)`.
- The policy service keeps proposals and the audit log in process memory.
- Both are reset by `reset()` (the console's reset button calls both).
- The audit log is append-only and hash chained:
  `hash = sha256(prevHash + id + track + action + decision + operator + at)`.

## Why the JSON convenience methods

The generated model wrappers expose fields lazily (each field read is a call),
which is fine for a dossier and wrong for 5 Hz rendering. `snapshot()` returns
the whole picture as one JSON string; `assessJson` / `auditTrailJson` do the
same for policy. The typed methods remain the public, MCP-visible contract.

## Extension points

- Replace `scenario.py` with an SDR/RF front end: the engine surface does not change.
- Swap the policy service for a rules engine in another language: the browser
  only needs the new Graft installed.
- Set `GraftConfig.host` to `inmemory` to run the engine inside the Node process
  (modular monolith) without touching call sites.
