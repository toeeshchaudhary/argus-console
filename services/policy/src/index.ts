/**
 * ARGUS policy + audit service.
 *
 * Owns the rules the operator cannot skip: protected-zone evaluation,
 * human-gated actions and an append-only hash-chained audit log.
 * Calls the Python fusion engine through an installed Graft - no HTTP client.
 */
// @ts-ignore node builtin, no @types/node in this project
import { createHash } from "node:crypto";
import { FusionEngine, GraftConfig } from "@graft/pypi-argus-core";

const env = (globalThis as any).process?.env ?? {};
GraftConfig.host = env.ARGUS_CORE_HOST ?? "ws://localhost:8080/ws";

const AIRPORT = { lat: 28.5562, lon: 77.1 };

interface TrackRow {
  id: string;
  lat: number;
  lon: number;
  classification: string;
  distance_to_airport_m: number;
  confidence: number;
}

interface Snapshot {
  t_s: number;
  tracks: TrackRow[];
}

export class Assessment {
  trackId = "";
  level = 1;
  label = "MONITOR";
  zone = "OUTER";
  distanceKm = 0;
  classification = "";
  recommendedAction = "track";
  requiresHuman = false;
  rationale = "";
}

export class Proposal {
  id = "";
  trackId = "";
  action = "";
  status = "pending";
  createdAt = 0;
  operator = "";
  decidedAt = 0;
}

export class AuditEvent {
  seq = 0;
  id = "";
  trackId = "";
  action = "";
  operator = "";
  decision = "";
  at = 0;
  hash = "";
  prevHash = "";
}

const proposals = new Map<string, Proposal>();
const audit: AuditEvent[] = [];
let seq = 0;
let counter = 0;

function haversineKm(aLat: number, aLon: number, bLat: number, bLon: number): number {
  const R = 6371;
  const dLat = ((bLat - aLat) * Math.PI) / 180;
  const dLon = ((bLon - aLon) * Math.PI) / 180;
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((aLat * Math.PI) / 180) * Math.cos((bLat * Math.PI) / 180) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
}

function appendAudit(proposal: Proposal, decision: string, operator: string): AuditEvent {
  const ev = new AuditEvent();
  seq += 1;
  ev.seq = seq;
  ev.id = "EV-" + String(seq).padStart(4, "0");
  ev.trackId = proposal.trackId;
  ev.action = proposal.action;
  ev.operator = operator;
  ev.decision = decision;
  ev.at = Date.now();
  ev.prevHash = audit.length ? audit[audit.length - 1].hash : "GENESIS";
  ev.hash = createHash("sha256")
    .update(ev.prevHash + ev.id + ev.trackId + ev.action + ev.decision + ev.operator + ev.at)
    .digest("hex");
  audit.push(ev);
  return ev;
}

export class PolicyService {
  static async assess(trackId: string): Promise<Assessment> {
    const out = new Assessment();
    out.trackId = trackId;
    const snap = JSON.parse(await FusionEngine.snapshot()) as Snapshot;
    const track = snap.tracks.find((t) => t.id === trackId);
    if (!track) {
      out.rationale = `${trackId} is not in the current picture.`;
      return out;
    }
    const km = haversineKm(AIRPORT.lat, AIRPORT.lon, track.lat, track.lon);
    let level = km < 1.5 ? 3 : km < 4 ? 2 : 1;
    if (track.classification === "bird") level = Math.max(1, level - 1);
    out.level = level;
    out.distanceKm = Math.round(km * 1000) / 1000;
    out.classification = track.classification;
    out.zone = km < 1.5 ? "RUNWAY" : km < 4 ? "INNER" : km < 8 ? "MIDDLE" : "OUTER";
    out.label = level >= 3 ? "RESPOND" : level === 2 ? "RAISE" : "MONITOR";
    out.recommendedAction = level >= 3 ? "deny" : level === 2 ? "notify" : "track";
    out.requiresHuman = level >= 2;
    out.rationale = await FusionEngine.explain(trackId);
    return out;
  }

  static async requestAction(trackId: string, action: string): Promise<Proposal> {
    const p = new Proposal();
    p.trackId = trackId;
    p.action = action;
    if (!["deny", "notify", "track"].includes(action)) {
      p.status = "rejected";
      return p;
    }
    counter += 1;
    p.id = "ACT-" + String(counter).padStart(3, "0");
    p.createdAt = Date.now();
    proposals.set(p.id, p);
    return p;
  }

  static async approve(proposalId: string, operator: string): Promise<AuditEvent> {
    const p = proposals.get(proposalId);
    if (!p) {
      const miss = new AuditEvent();
      miss.id = proposalId;
      miss.decision = "NOT_FOUND";
      miss.operator = operator;
      miss.at = Date.now();
      return miss;
    }
    p.status = "approved";
    p.operator = operator;
    p.decidedAt = Date.now();
    return appendAudit(p, "APPROVED", operator || "operator");
  }

  static async auditTrail(): Promise<AuditEvent[]> {
    return audit.slice().reverse();
  }

  static async pendingCount(): Promise<number> {
    let n = 0;
    for (const p of proposals.values()) if (p.status === "pending") n += 1;
    return n;
  }

  static async reset(): Promise<string> {
    proposals.clear();
    audit.length = 0;
    seq = 0;
    counter = 0;
    return "policy reset";
  }

  // JSON variants: the generated model wrapper exposes fields lazily, so UI
  // callers use these to get plain objects in one round-trip.
  static async assessJson(trackId: string): Promise<string> {
    return JSON.stringify(await PolicyService.assess(trackId));
  }

  static async requestActionJson(trackId: string, action: string): Promise<string> {
    return JSON.stringify(await PolicyService.requestAction(trackId, action));
  }

  static async approveJson(proposalId: string, operator: string): Promise<string> {
    return JSON.stringify(await PolicyService.approve(proposalId, operator));
  }

  static async auditTrailJson(): Promise<string> {
    return JSON.stringify(await PolicyService.auditTrail());
  }
}
