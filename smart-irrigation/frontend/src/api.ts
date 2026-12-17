// Typed client for the FastAPI backend.

export type Metric =
  | "soil_moisture"
  | "soil_temperature"
  | "air_temperature"
  | "air_humidity"
  | "ec"
  | "water_flow"
  | "water_pressure";

export interface RecommendationSummary {
  id: number;
  created_at: string;
  status: string;
  urgency: "none" | "soon" | "now" | "critical" | "hold";
  should_irrigate: boolean;
  volume_l: number;
  duration_min: number;
  depletion_pct: number;
  etc_mm: number;
  daily_requirement_l: number;
  hours_until_irrigation: number | null;
  confidence: string;
}

export interface IrrigationEvent {
  id: number;
  zone_id: number;
  recommendation_id: number | null;
  source: string;
  status: string;
  requested_at: string;
  started_at: string | null;
  ended_at: string | null;
  planned_duration_min: number;
  planned_volume_l: number | null;
  actual_volume_l: number | null;
  moisture_before: number | null;
  moisture_after: number | null;
  note: string | null;
}

export interface ZoneCard {
  id: number;
  name: string;
  crop: string | null;
  variety: string | null;
  days_after_planting: number | null;
  stage: string | null;
  area_m2: number;
  automation_mode: "manual" | "approval" | "auto";
  latest: Partial<Record<Metric, number | null>>;
  field_capacity_pct: number;
  wilting_point_pct: number;
  valve_state: string | null;
  active_event: IrrigationEvent | null;
  water_today_l: number;
  recommendation: RecommendationSummary | null;
  open_alerts: number;
}

export interface Overview {
  generated_at: string;
  open_alerts: number;
  critical_alerts: number;
  farms: {
    id: number;
    name: string;
    region: string | null;
    greenhouses: {
      id: number;
      name: string;
      area_m2: number;
      latest: { air_temperature: number | null; air_humidity: number | null };
      zones: ZoneCard[];
    }[];
  }[];
}

export interface RecommendationDetail {
  id: number;
  zone_id: number;
  created_at: string;
  should_irrigate: boolean;
  urgency: RecommendationSummary["urgency"];
  volume_l: number;
  duration_min: number;
  gross_mm: number;
  etc_mm: number;
  daily_requirement_l: number;
  depletion_pct: number;
  confidence: string;
  status: string;
  decided_at: string | null;
  decided_by: string | null;
  details: {
    stage: string;
    kc: number;
    et0_mm: number;
    etc_mm: number;
    root_depth_m: number;
    taw_mm: number;
    raw_mm: number;
    depletion_mm: number;
    total_volume_l: number;
    pulses: number;
    leaching_fraction: number;
    vpd_kpa: number | null;
    hours_until_irrigation: number | null;
    reasons: string[];
    warnings: string[];
  };
}

export interface ZoneSummary extends ZoneCard {
  greenhouse: { id: number; name: string; latest: { air_temperature: number | null; air_humidity: number | null } };
  recommendation_detail: RecommendationDetail | null;
}

export interface Zone {
  id: number;
  greenhouse_id: number;
  name: string;
  field_capacity: number;
  wilting_point: number;
  trigger_depletion_pct: number;
  automation_mode: ZoneCard["automation_mode"];
  pressure_min_bar: number;
  pressure_max_bar: number;
  emitter_count: number;
  emitter_flow_lph: number;
}

export interface Point {
  t: string;
  v: number;
  min: number | null;
  max: number | null;
}

export interface Alert {
  id: number;
  greenhouse_id: number | null;
  zone_id: number | null;
  sensor_id: number | null;
  kind: string;
  severity: "info" | "warning" | "critical";
  message: string;
  details: Record<string, unknown>;
  created_at: string;
  last_seen_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface Schedule {
  id: number;
  zone_id: number;
  start_time: string;
  duration_min: number;
  weekdays: string;
  enabled: boolean;
  last_run_on: string | null;
}

export interface WaterAnalytics {
  days: number;
  rows: {
    date: string;
    zone_id: number;
    zone: string | null;
    applied_l: number;
    required_l: number | null;
    irrigations: number;
    coverage_pct: number | null;
  }[];
  total_applied_l: number;
  total_required_l: number;
  excess_l: number;
}

const TOKEN = import.meta.env.VITE_API_TOKEN as string | undefined;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (TOKEN) headers["Authorization"] = `Bearer ${TOKEN}`;
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  overview: () => request<Overview>("GET", "/api/overview"),
  zone: (id: number) => request<Zone>("GET", `/api/zones/${id}`),
  zoneSummary: (id: number) => request<ZoneSummary>("GET", `/api/zones/${id}/summary`),
  updateZone: (id: number, body: Partial<Zone>) => request<Zone>("PATCH", `/api/zones/${id}`, body),
  timeseries: (metric: Metric, scope: { zone_id?: number; greenhouse_id?: number }, hours: number, bucket: number) => {
    const q = new URLSearchParams({ metric, hours: String(hours), bucket_min: String(bucket) });
    if (scope.zone_id) q.set("zone_id", String(scope.zone_id));
    if (scope.greenhouse_id) q.set("greenhouse_id", String(scope.greenhouse_id));
    return request<Point[]>("GET", `/api/timeseries?${q}`);
  },
  computeRecommendation: (zoneId: number) =>
    request<RecommendationDetail>("POST", `/api/zones/${zoneId}/recommendations`),
  approve: (recId: number, duration_min?: number) =>
    request<IrrigationEvent>("POST", `/api/recommendations/${recId}/approve`, { decided_by: "dashboard", duration_min }),
  reject: (recId: number) => request("POST", `/api/recommendations/${recId}/reject`, { decided_by: "dashboard" }),
  irrigate: (zoneId: number, duration_min: number) =>
    request<IrrigationEvent>("POST", `/api/zones/${zoneId}/irrigate`, { duration_min }),
  stop: (zoneId: number) => request("POST", `/api/zones/${zoneId}/stop`),
  events: (zoneId: number) => request<IrrigationEvent[]>("GET", `/api/zones/${zoneId}/events?limit=20`),
  schedules: (zoneId: number) => request<Schedule[]>("GET", `/api/zones/${zoneId}/schedules`),
  createSchedule: (zoneId: number, body: Omit<Schedule, "id" | "zone_id" | "last_run_on">) =>
    request<Schedule>("POST", `/api/zones/${zoneId}/schedules`, body),
  deleteSchedule: (id: number) => request("DELETE", `/api/schedules/${id}`),
  alerts: (status: "open" | "resolved" | "all" = "open", zoneId?: number) =>
    request<Alert[]>("GET", `/api/alerts?status=${status}${zoneId ? `&zone_id=${zoneId}` : ""}`),
  acknowledge: (id: number) => request<Alert>("POST", `/api/alerts/${id}/acknowledge`),
  resolve: (id: number) => request<Alert>("POST", `/api/alerts/${id}/resolve`),
  water: (days: number) => request<WaterAnalytics>("GET", `/api/analytics/water?days=${days}`),
};
