export interface BranchPick {
  id: number;
  name: string;
  restaurant: string;
  restaurant_id: number;
  role: string;
  demo: boolean;
}
export interface User {
  id: number;
  name: string;
  demo: boolean;
  branches: BranchPick[];
}
export interface Table {
  id: number;
  label: string;
  capacity: number;
  status: string;
  x: number;
  y: number;
  w: number;
  h: number;
  section: string;
  waiter: string | null;
  waiter_id: number | null;
  occupied_since: string | null;
  last_service_at: string | null;
  attention: boolean;
  camera_offline: boolean;
}
export interface Staff {
  id: number;
  name: string;
  role: string;
  section: string;
}
export interface QueueItem {
  id: number;
  name: string;
  party: number;
  status: string;
  created_at: string;
  suggestions: { tables: number[]; capacity: number }[];
}
export interface Task {
  id: number;
  title: string;
  status: string;
  kind: string;
  table_id: number | null;
  assignee_id: number | null;
  due_at: string | null;
}
export interface Alert {
  id: number;
  title: string;
  detail: string;
  status: string;
  priority: string;
  created_at: string;
}
export interface Camera {
  id: number;
  name: string;
  online: boolean;
  active: boolean;
  confidence: number;
  enter_seconds: number;
  exit_seconds: number;
}
export interface Reservation {
  id: number;
  name: string;
  table_id: number;
  party: number;
  starts_at: string;
  ends_at: string;
}
export interface Snapshot {
  branch: {
    id: number;
    name: string;
    queue_key?: string;
    restaurant_queue_key?: string;
    timezone: string;
    service_minutes: number;
    queue_minutes: number;
    default_dining_minutes: number;
  };
  restaurant: {
    id: number;
    name: string;
    demo: boolean;
    average_spend: number;
    retention_days: number;
  };
  role: string;
  tables: Table[];
  queue: QueueItem[];
  tasks: Task[];
  alerts: Alert[];
  staff: Staff[];
  cameras: Camera[];
  reservations: Reservation[];
  activity: {
    id: number;
    action: string;
    detail: string;
    created_at: string;
  }[];
  metrics: {
    total: number;
    available: number;
    occupied: number;
    cleaning: number;
    waiting: number;
    waiting_guests: number;
    avg_wait: number | null;
    avg_dining: number | null;
    turnover: number | null;
    alerts: number;
    tasks: number;
    revenue: number | null;
  };
}
export interface Analytics {
  branch: string;
  hourly: {
    hour: string;
    sessions: number;
    guests: number;
    occupied_hours: number;
  }[];
  daily: { date: string; guests: number; sessions: number }[];
  customers: number;
  sessions: number;
  peak: string | null;
  dining: number | null;
  reset: number | null;
  wait: number | null;
  abandoned: number;
  abandoned_guests: number;
  completed_tasks: number;
  service_alerts: number;
  turnover: number | null;
  revenue: number | null;
  opportunity: number | null;
  opportunity_assumption: string;
  recommendations: string[];
  comparison?: Analytics[];
  combined?: Pick<Analytics, "customers" | "sessions" | "abandoned" | "completed_tasks">;
}
