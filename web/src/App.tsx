import { useCallback, useEffect, useRef, useState } from "react";
import { FusionEngine, GraftConfig } from "@graft/pypi-argus-core";
import { PolicyService, GraftConfig as PolicyConfig } from "@graft/npm-argus-policy";
import type { Assessment, AuditEvent, Snapshot, Track } from "./types";

GraftConfig.host = `ws://${location.hostname}:8080/ws`;
PolicyConfig.host = `ws://${location.hostname}:8090/ws`;

const AIRPORT = { lat: 28.5562, lon: 77.1 };
const M_PER_DEG_LAT = 110540;
const mPerDegLon = 111320 * Math.cos((AIRPORT.lat * Math.PI) / 180);

function toXY(lat: number, lon: number, w: number, h: number, spanM: number) {
  const x = ((lon - AIRPORT.lon) * mPerDegLon * w) / spanM + w / 2;
  const y = h / 2 - ((lat - AIRPORT.lat) * M_PER_DEG_LAT * h) / spanM;
  return [x, y] as const;
}

const COLORS: Record<string, string> = { drone: "#f0a04b", bird: "#7fd1c8", unknown: "#9aa3ad", static: "#6f7681" };

export default function App() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [assess, setAssess] = useState<Assessment | null>(null);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [trace, setTrace] = useState<string[]>([]);
  const [calls, setCalls] = useState(0);
  const [latency, setLatency] = useState(0);
  const [speed, setSpeed] = useState(2);
  const [live, setLive] = useState(true);
  const [copilot, setCopilot] = useState("");
  const [busy, setBusy] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const sweep = useRef(0);
  const inFlight = useRef(false);

  const log = useCallback((line: string) => {
    setTrace((t) => [`${new Date().toLocaleTimeString("en-IN", { hour12: false })}  ${line}`, ...t].slice(0, 40));
    setCalls((c) => c + 1);
  }, []);

  const poll = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    const t0 = performance.now();
    try {
      await FusionEngine.tick(0.15 * speed);
      log(`tick(${(0.15 * speed).toFixed(2)})`);
      const raw = await FusionEngine.snapshot();
      log("snapshot()");
      setLatency(Math.round(performance.now() - t0));
      setSnap(JSON.parse(raw) as Snapshot);
    } catch (err) {
      log(`ERR ${(err as Error).message.slice(0, 60)}`);
    } finally {
      inFlight.current = false;
    }
  }, [speed, log]);

  useEffect(() => {
    FusionEngine.reset("airport").then(() => log("reset(airport)"));
    const id = setInterval(() => {
      if (live) poll();
    }, 420);
    return () => clearInterval(id);
  }, [live, poll, log]);

  const refreshAudit = useCallback(async () => {
    try {
      setAudit(JSON.parse(await PolicyService.auditTrailJson()) as AuditEvent[]);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    refreshAudit();
    const id = setInterval(refreshAudit, 4000);
    return () => clearInterval(id);
  }, [refreshAudit]);

  useEffect(() => {
    if (!selected) {
      setAssess(null);
      setCopilot("");
      return;
    }
    let dead = false;
    const run = async () => {
      try {
        const raw = await PolicyService.assessJson(selected);
        log(`policy.assess(${selected})`);
        if (!dead) setAssess(JSON.parse(raw) as Assessment);
        const ex = await FusionEngine.explain(selected);
        log(`engine.explain(${selected})`);
        const text = typeof ex === "string" ? ex : JSON.stringify(ex);
        if (!dead) setCopilot(text);
      } catch {
        /* track may be gone */
      }
    };
    run();
    const id = setInterval(run, 2500);
    return () => {
      dead = true;
      clearInterval(id);
    };
  }, [selected, log]);

  const act = async (action: string) => {
    if (!selected || busy) return;
    setBusy(true);
    try {
      const p = JSON.parse(await PolicyService.requestActionJson(selected, action));
      log(`policy.requestAction(${selected}, ${action})`);
      const ev = JSON.parse(await PolicyService.approveJson(p.id, "OPS-1"));
      log(`policy.approve(${p.id}) → ${ev.decision}`);
      await refreshAudit();
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let raf = 0;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
        canvas.width = w * dpr;
        canvas.height = h * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const spanM = 19000;
      const [cx, cy] = toXY(AIRPORT.lat, AIRPORT.lon, w, h, spanM);

      const bg = ctx.createRadialGradient(cx, cy, 20, cx, cy, w * 0.7);
      bg.addColorStop(0, "#10161b");
      bg.addColorStop(1, "#070a0c");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);

      ctx.strokeStyle = "#1b242b";
      ctx.lineWidth = 1;
      for (let r = 2000; r <= 10000; r += 2000) {
        ctx.beginPath();
        ctx.arc(cx, cy, (r * w) / spanM, 0, Math.PI * 2);
        ctx.stroke();
        ctx.fillStyle = "#3c4a54";
        ctx.font = "10px ui-monospace, monospace";
        ctx.fillText(`${r / 1000}km`, cx + 4, cy - (r * w) / spanM - 3);
      }
      ctx.strokeStyle = "#141c22";
      for (let a = 0; a < 360; a += 30) {
        const rad = (a * Math.PI) / 180;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(cx + Math.cos(rad) * w, cy + Math.sin(rad) * w);
        ctx.stroke();
      }

      // runway 09/27 and 11/29 (schematic)
      ctx.strokeStyle = "#2b3a44";
      ctx.lineWidth = 5;
      const r1 = toXY(28.5562, 77.0884, w, h, spanM);
      const r2 = toXY(28.5562, 77.1116, w, h, spanM);
      ctx.beginPath();
      ctx.moveTo(r1[0], r1[1]);
      ctx.lineTo(r2[0], r2[1]);
      ctx.stroke();
      ctx.strokeStyle = "#243139";
      const r3 = toXY(28.5489, 77.0996, w, h, spanM);
      const r4 = toXY(28.5635, 77.1004, w, h, spanM);
      ctx.beginPath();
      ctx.moveTo(r3[0], r3[1]);
      ctx.lineTo(r4[0], r4[1]);
      ctx.stroke();

      // sweep
      sweep.current = (sweep.current + 0.012) % (Math.PI * 2);
      const grad = ctx.createConicGradient?.(sweep.current, cx, cy);
      if (grad) {
        grad.addColorStop(0, "rgba(240,160,75,0.20)");
        grad.addColorStop(0.08, "rgba(240,160,75,0)");
        grad.addColorStop(1, "rgba(240,160,75,0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(cx, cy, w * 0.75, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.strokeStyle = "rgba(240,160,75,0.55)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(sweep.current) * w * 0.7, cy + Math.sin(sweep.current) * w * 0.7);
      ctx.stroke();

      (snap?.tracks ?? []).forEach((t, i) => {
        const [x, y] = toXY(t.lat, t.lon, w, h, spanM);
        const isSel = t.id === selected;
        const color = COLORS[t.classification] ?? COLORS.unknown;
        const hdg = ((t.heading_deg - 90) * Math.PI) / 180;
        const len = 14 + Math.min(t.speed_mps, 25);

        ctx.strokeStyle = color;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + Math.cos(hdg) * len, y + Math.sin(hdg) * len);
        ctx.stroke();

        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(x, y, isSel ? 6 : 4, 0, Math.PI * 2);
        ctx.fill();
        if (isSel) {
          ctx.strokeStyle = "#fff";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(x, y, 12, 0, Math.PI * 2);
          ctx.stroke();
        }

        if (t.pilot_radius_m < 4000) {
          const [px, py] = toXY(t.pilot_lat, t.pilot_lon, w, h, spanM);
          ctx.strokeStyle = "rgba(127,209,200,0.55)";
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.lineTo(px, py);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.beginPath();
          ctx.arc(px, py, (t.pilot_radius_m * w) / spanM, 0, Math.PI * 2);
          ctx.stroke();
          ctx.fillStyle = "#7fd1c8";
          ctx.fillRect(px - 3, py - 3, 6, 6);
        }

        ctx.fillStyle = isSel ? "#ffffff" : "#9aa3ad";
        ctx.font = "11px ui-monospace, monospace";
        const lx = x + (i % 2 === 0 ? 10 : -62);
        const ly = y + (i % 3 === 0 ? -9 : 15);
        ctx.fillText(`${t.id} · ${Math.round(t.alt_m)}m`, lx, ly);
      });

      ctx.fillStyle = "#4c5a64";
      ctx.font = "10px ui-monospace, monospace";
      ctx.fillText("IGI · DEL", cx + 8, cy + 14);

      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [snap, selected]);

  const tracks: Track[] = snap?.tracks ?? [];

  return (
    <div className="app">
      <header className="bar">
        <div className="brand">
          ARGUS<span className="dot" /> <small>airspace picture</small>
        </div>
        <div className="chips">
          <span className="chip live">● LIVE</span>
          <span className="chip">sensors 3/3</span>
          <span className="chip">tracks {tracks.length}</span>
          <span className="chip">returns {snap?.detections ?? 0}</span>
          <span className="chip">ws {latency}ms</span>
          <span className="chip">graft calls {calls}</span>
          <span className="chip ok">0 REST</span>
        </div>
        <div className="controls">
          <button onClick={() => setSpeed((s) => (s >= 4 ? 1 : s * 2))}>{speed}×</button>
          <button onClick={() => setLive((v) => !v)}>{live ? "pause" : "resume"}</button>
          <button
            onClick={async () => {
              await FusionEngine.reset("airport");
              await PolicyService.reset();
              setSelected(null);
              setAudit([]);
              log("reset all");
            }}
          >
            reset
          </button>
        </div>
      </header>

      <main className="main">
        <section className="field">
          <canvas ref={canvasRef} className="canvas" onClick={() => setSelected(null)} />
          <div className="legend">
            <span><i style={{ background: COLORS.drone }} /> drone</span>
            <span><i style={{ background: COLORS.bird }} /> bird</span>
            <span><i style={{ background: COLORS.unknown }} /> unknown</span>
            <span className="pilot">◇ pilot fix</span>
          </div>
        </section>

        <aside className="rail">
          <div className="panel">
            <h2>Dossier</h2>
            {!selected && <p className="muted">select a track on the picture</p>}
            {selected && (
              <>
                <div className="ident">
                  <strong>{selected}</strong>
                  <span className={`badge lvl${assess?.level ?? 1}`}>{assess?.label ?? "…"}</span>
                </div>
                <dl>
                  <dt>zone</dt><dd>{assess?.zone ?? "—"}</dd>
                  <dt>range</dt><dd>{assess?.distanceKm?.toFixed(2) ?? "—"} km</dd>
                  <dt>class</dt><dd>{assess?.classification ?? "—"}</dd>
                  <dt>human gate</dt><dd>{assess?.requiresHuman ? "required" : "no"}</dd>
                </dl>
                <p className="rationale">{copilot || "…"}</p>
                <div className="actions">
                  <button disabled={busy} onClick={() => act("track")}>track</button>
                  <button disabled={busy} onClick={() => act("notify")}>notify</button>
                  <button className="deny" disabled={busy} onClick={() => act("deny")}>deny</button>
                </div>
                <p className="hint">approve happens on click · hash-chained audit</p>
              </>
            )}
          </div>

          <div className="panel audit">
            <h2>Audit chain</h2>
            {audit.length === 0 && <p className="muted">no decisions yet</p>}
            {audit.map((e) => (
              <div className="event" key={e.id}>
                <span className="ev-id">{e.id}</span>
                <span>{e.trackId} · {e.action}</span>
                <span className="muted">{e.operator} · {new Date(e.at).toLocaleTimeString("en-IN", { hour12: false })}</span>
                <code>{e.hash.slice(0, 16)}…</code>
              </div>
            ))}
          </div>
        </aside>
      </main>

      <footer className="table">
        <div className="tr head">
          <span>id</span><span>class</span><span>conf</span><span>alt</span><span>speed</span><span>range</span><span>pilot σ</span><span>status</span>
        </div>
        {tracks.map((t) => (
          <div key={t.id} className={`tr ${t.id === selected ? "sel" : ""}`} onClick={() => setSelected(t.id)}>
            <span>{t.id}</span>
            <span style={{ color: COLORS[t.classification] }}>{t.classification}</span>
            <span>{(t.confidence * 100).toFixed(0)}%</span>
            <span>{Math.round(t.alt_m)} m</span>
            <span>{t.speed_mps.toFixed(1)} m/s</span>
            <span>{(t.distance_to_airport_m / 1000).toFixed(2)} km</span>
            <span>{t.pilot_radius_m < 4000 ? `±${Math.round(t.pilot_radius_m)} m` : "—"}</span>
            <span>{t.status}</span>
          </div>
        ))}
      </footer>

      <div className="trace">
        {trace.slice(0, 4).map((line, i) => <span key={i}>{line}</span>)}
      </div>
    </div>
  );
}
