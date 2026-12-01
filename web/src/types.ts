export interface Track {
  id: string;
  lat: number;
  lon: number;
  alt_m: number;
  speed_mps: number;
  heading_deg: number;
  confidence: number;
  classification: string;
  status: string;
  age_s: number;
  hits: number;
  pilot_lat: number;
  pilot_lon: number;
  pilot_radius_m: number;
  distance_to_airport_m: number;
}

export interface Snapshot {
  t_s: number;
  scenario: string;
  detections: number;
  uptime_s: number;
  tracks: Track[];
}

export interface Assessment {
  trackId: string;
  level: number;
  label: string;
  zone: string;
  distanceKm: number;
  classification: string;
  recommendedAction: string;
  requiresHuman: boolean;
  rationale: string;
}

export interface AuditEvent {
  seq: number;
  id: string;
  trackId: string;
  action: string;
  operator: string;
  decision: string;
  at: number;
  hash: string;
  prevHash: string;
}
