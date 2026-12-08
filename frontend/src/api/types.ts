export type LevelName = "low" | "moderate" | "high" | "severe" | "no_travel";
export type Component = "wind" | "rain" | "snow";
export type SafetyStatus = "clear" | "acceptable" | "caution" | "dangerous" | "no_travel" | "unverified";

export interface Checkpoint {
  mile: number;
  lat: number;
  lon: number;
  eta: string; // ISO-8601 with offset
  wind_mph: number | null;
  rain_in_hr: number | null;
  snow_in_hr: number | null;
  level: number; // 0..4
  level_name: LevelName | "unknown"; // "unknown" = no forecast for this checkpoint
  components: Partial<Record<Component, LevelName>>;
  escalated_by_load: boolean;
  forecast_available: boolean;
}

export interface RouteSummary {
  distance_mi: number;
  duration_s: number;
  depart: string;
  eta: string;
  miles_by_level: Record<LevelName, number>;
  unknown_miles: number; // miles with no forecast; never counted as safe
  severe_miles: number;
  high_miles: number;
  avg_risk: number;
  safety_status: SafetyStatus;
  has_no_travel: boolean;
  forecast_complete: boolean;
}

export interface Route {
  id: string;
  label: string;
  summary: RouteSummary;
  geometry: { type: "LineString"; coordinates: [number, number][] }; // [lon, lat]
  checkpoints: Checkpoint[];
}

export interface LatLon {
  lat: number;
  lon: number;
}

export interface ResolvedPlace extends LatLon {
  label: string | null;
}

export interface AnalyzeResponse {
  origin: ResolvedPlace;
  destination: ResolvedPlace;
  recommended_route_id: string | null;
  ranked_route_ids: string[];
  explanation: string;
  delay_or_avoid: boolean;
  warnings: string[];
  settings: { interval_mi: number; truck_duration_factor: number; load_weight_lb: number };
  routes: Route[];
  heatmap_points: LatLon[];
}

export interface HeatmapResponse {
  base_time: string;
  hours: number[];
  times: string[];
  points: { lat: number; lon: number; scores: (number | null)[] }[];
}

/** A place name (geocoded by the backend) or exact coordinates. */
export type PlaceInput = string | LatLon;

export interface AnalyzeRequest {
  origin: PlaceInput;
  destination: PlaceInput;
  departure_time: string; // ISO-8601
  load_weight: number; // pounds
  checkpoint_interval: number; // miles: 10 | 25 | 50
}

export interface GeocodeResult extends LatLon {
  label: string;
}

export interface RulesResponse {
  levels: string[];
  conditions: { key: string; label: string; unit: string; bands: string[] }[];
  load_rules: string[];
  ranking: string[];
  combination: string;
  edge_note: string;
}
