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
    role: Role;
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
  role: Role;
  greenhouse: { id: number; name: string; latest: { air_temperature: number | null; air_humidity: number | null } };
  recommendation_detail: RecommendationDetail | null;
}

export interface Zone {
  id: number;
  greenhouse_id: number;
  name: string;
  crop_profile_id: number | null;
  planting_date: string | null;
  area_m2: number;
  plant_count: number;
  soil_type: string;
  field_capacity: number;
  wilting_point: number;
  wetted_fraction: number;
  trigger_depletion_pct: number;
  max_pulse_min: number;
  automation_mode: ZoneCard["automation_mode"];
  pressure_min_bar: number;
  pressure_max_bar: number;
  emitter_count: number;
  emitter_flow_lph: number;
  application_efficiency: number;
  max_daily_volume_l: number | null;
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

export type Role = "owner" | "manager" | "viewer";

export interface Me {
  id: number;
  email: string;
  name: string;
  is_admin: boolean;
  active: boolean;
  language: "fr" | "ar" | "en";
  phone: string | null;
  notify_channels: ("sms" | "whatsapp")[];
  notify_min_severity: "info" | "warning" | "critical";
  notify_approvals: boolean;
  created_at: string;
  last_login_at: string | null;
  farms: { id: number; name: string; role: Role }[];
}

export interface Member {
  user_id: number;
  email: string;
  name: string;
  role: Role;
  phone: string | null;
  active: boolean;
}

export interface DeviceKey {
  id: number;
  farm_id: number;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  key?: string;
}

export interface NotificationMsg {
  id: number;
  topic: string;
  channel: string;
  to: string;
  body: string;
  status: "pending" | "sent" | "failed" | "skipped";
  attempts: number;
  error: string | null;
  created_at: string;
  sent_at: string | null;
}

export interface CropProfile {
  id: number;
  crop: string;
  variety: string;
}

export const canWrite = (role: Role | undefined | null) => role === "owner" || role === "manager";

// ---- session ---------------------------------------------------------------

const TOKEN_KEY = "oepp.token";
let token: string | null = localStorage.getItem(TOKEN_KEY);
let onUnauthorized: () => void = () => {};
let language = "fr";

export const session = {
  get token() {
    return token;
  },
  set(t: string | null) {
    token = t;
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  },
  onUnauthorized(fn: () => void) {
    onUnauthorized = fn;
  },
  setLanguage(l: string) {
    language = l;
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Accept-Language": language };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join("; ") : JSON.stringify(j.detail ?? j);
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && token && !path.startsWith("/api/auth/login")) onUnauthorized();
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Download a CSV export with the session token (a plain link would not carry it). */
export async function download(path: string, filename: string) {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${token}`, "Accept-Language": language } });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const api = {
  login: (email: string, password: string) => request<{ token: string; user: Me }>("POST", "/api/auth/login", { email, password }),
  me: () => request<Me>("GET", "/api/auth/me"),
  updateMe: (body: Partial<Pick<Me, "name" | "language" | "phone" | "notify_channels" | "notify_min_severity" | "notify_approvals">>) =>
    request<Me>("PATCH", "/api/auth/me", body),
  changePassword: (current_password: string, new_password: string) =>
    request<{ token: string; user: Me }>("POST", "/api/auth/password", { current_password, new_password }),
  logoutAll: () => request<void>("POST", "/api/auth/logout-all"),
  testNotification: () => request<NotificationMsg[]>("POST", "/api/auth/test-notification"),
  notifications: () => request<NotificationMsg[]>("GET", "/api/auth/notifications?limit=20"),
  members: (farmId: number) => request<Member[]>("GET", `/api/farms/${farmId}/members`),
  addMember: (farmId: number, body: { email: string; role: Role; name?: string; password?: string }) =>
    request<Member>("POST", `/api/farms/${farmId}/members`, body),
  setRole: (farmId: number, userId: number, role: Role) =>
    request<Member>("PATCH", `/api/farms/${farmId}/members/${userId}`, { role }),
  removeMember: (farmId: number, userId: number) => request<void>("DELETE", `/api/farms/${farmId}/members/${userId}`),
  deviceKeys: (farmId: number) => request<DeviceKey[]>("GET", `/api/farms/${farmId}/device-keys`),
  createDeviceKey: (farmId: number, name: string) => request<DeviceKey>("POST", `/api/farms/${farmId}/device-keys`, { name }),
  revokeDeviceKey: (farmId: number, id: number) => request<DeviceKey>("DELETE", `/api/farms/${farmId}/device-keys/${id}`),
  cropProfiles: () => request<CropProfile[]>("GET", "/api/crop-profiles"),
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
    request<IrrigationEvent>("POST", `/api/recommendations/${recId}/approve`, { duration_min }),
  reject: (recId: number) => request("POST", `/api/recommendations/${recId}/reject`, {}),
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
