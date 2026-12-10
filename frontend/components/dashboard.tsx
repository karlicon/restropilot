"use client";

import {
  useEffect,
  useRef,
  useState,
  type PointerEvent,
  type ReactNode,
} from "react";
import {
  Activity,
  ArrowRight,
  Armchair,
  Bell,
  ChartNoAxesCombined,
  Clock3,
  Grip,
  LayoutGrid,
  Pencil,
  Plus,
  Sparkles,
  Users,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { age, currency, minutes, statusLabels } from "@/lib/api";
import type { Analytics, Snapshot, Table } from "@/lib/types";
import { Empty } from "./common";
import { Button } from "./ui/button";

const colors: Record<string, string> = {
  Total: "blue",
  Available: "green",
  Occupied: "red",
  Cleaning: "yellow",
  Waiting: "blue",
  Alerts: "orange",
  Tasks: "blue",
};
export function Metric({
  title,
  value,
  caption,
  icon,
}: {
  title: string;
  value: ReactNode;
  caption?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="metric">
      <div className="metric-label">
        {title}
        {icon && (
          <span
            className={"metric-icon " + (colors[title.split(" ")[0]] || "blue")}
          >
            {icon}
          </span>
        )}
      </div>
      <div className="metric-value">{value}</div>
      {caption && <div className="metric-caption">{caption}</div>}
    </div>
  );
}

type Geometry = Pick<Table, "x" | "y" | "w" | "h">;
type Drag = {
  id: number;
  startX: number;
  startY: number;
  width: number;
  height: number;
  original: Geometry;
  resize: boolean;
  current: Geometry;
};
export function Floor({
  tables,
  time,
  canEdit,
  onTable,
  onAdd,
  onLayout,
  selected,
  expanded = false,
}: {
  tables: Table[];
  time: number;
  canEdit: boolean;
  onTable: (table: Table) => void;
  onAdd: () => void;
  onLayout: (id: number, layout: Geometry) => Promise<boolean>;
  selected?: number;
  expanded?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [changes, setChanges] = useState<Record<number, Geometry>>({});
  const map = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);

  function start(event: PointerEvent<HTMLButtonElement>, table: Table) {
    if (!editing || !map.current) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const { width, height } = map.current.getBoundingClientRect();
    const original = changes[table.id] || {
      x: table.x,
      y: table.y,
      w: table.w,
      h: table.h,
    };
    drag.current = {
      id: table.id,
      startX: event.clientX,
      startY: event.clientY,
      width,
      height,
      original,
      current: original,
      resize: (event.target as HTMLElement).classList.contains("resize-handle"),
    };
  }
  function move(event: PointerEvent<HTMLButtonElement>) {
    const item = drag.current;
    if (!item) return;
    const dx = ((event.clientX - item.startX) / item.width) * 100,
      dy = ((event.clientY - item.startY) / item.height) * 100;
    const { x, y, w, h } = item.original;
    const clamp = (value: number, min: number, max: number) =>
      Math.max(min, Math.min(max, value));
    item.current = item.resize
      ? { x, y, w: clamp(w + dx, 7, 100 - x), h: clamp(h + dy, 7, 100 - y) }
      : { x: clamp(x + dx, 0, 100 - w), y: clamp(y + dy, 0, 100 - h), w, h };
    setChanges((previous) => ({ ...previous, [item.id]: item.current }));
  }
  async function finish(save: boolean) {
    const item = drag.current;
    drag.current = null;
    if (!item) return;
    if (save && item.current !== item.original)
      await onLayout(item.id, item.current);
    setChanges((previous) => {
      const next = { ...previous };
      delete next[item.id];
      return next;
    });
  }
  return (
    <section className="panel floor-panel">
      <div className="panel-head">
        <div>
          <h2>{expanded ? "Floor plan" : "Live floor plan"}</h2>
          <p>
            {editing
              ? "Drag a table or pull its lower-right corner to resize."
              : "Table status and staff interactions"}
          </p>
        </div>
        <div className="section-actions">
          {canEdit && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setEditing(!editing)}
              >
                {editing ? <Grip size={13} /> : <Pencil size={13} />}{" "}
                {editing ? "Done" : "Edit layout"}
              </Button>
              <Button
                variant="ghost"
                size="icon"
                onClick={onAdd}
                aria-label="Add table"
              >
                <Plus size={17} />
              </Button>
            </>
          )}
        </div>
      </div>
      {!tables.length ? (
        <Empty>Add a table to start mapping your floor.</Empty>
      ) : (
        <div className="floor-wrap">
          <div className="floor" ref={map}>
            <div className="room-label">Dining room</div>
            <div className="room-label right">{tables.length} tables</div>
            <div className="floor-entry">Entry</div>
            {tables.map((table) => {
              const geometry = changes[table.id] || table;
              const visual = table.camera_offline
                ? "unknown"
                : table.attention
                  ? "attention"
                  : table.status;
              const duration = age(table.occupied_since, time);
              return (
                <button
                  key={table.id}
                  aria-label={table.label + " · " + statusLabels[visual]}
                  className={
                    "floor-table " +
                    visual +
                    (editing ? " editing" : "") +
                    (selected === table.id ? " selected" : "")
                  }
                  style={{
                    left: geometry.x + "%",
                    top: geometry.y + "%",
                    width: geometry.w + "%",
                    height: geometry.h + "%",
                  }}
                  onClick={() => {
                    if (!editing) onTable(table);
                  }}
                  onPointerDown={(event) => start(event, table)}
                  onPointerMove={move}
                  onPointerUp={() => void finish(true)}
                  onPointerCancel={() => void finish(false)}
                >
                  <strong>{table.label}</strong>
                  <span>
                    {table.capacity} seats
                    {duration !== null ? " · " + duration + "m" : ""}
                  </span>
                  {editing && <span className="resize-handle" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <div className="legend">
        {Object.entries(statusLabels).map(([key, label]) => (
          <span key={key}>
            <i className={"dot " + key} />
            {label}
          </span>
        ))}
      </div>
    </section>
  );
}

export function VolumeChart({
  records,
  mode = "hour",
}: {
  records: Analytics | null;
  mode?: "hour" | "day" | "occupancy";
}) {
  const data =
    mode === "day"
      ? records?.daily.map((row) => ({ label: row.date, value: row.guests }))
      : records?.hourly.map((row) => ({
          label: row.hour,
          value: mode === "occupancy" ? row.occupied_hours : row.sessions,
        }));
  if (!data?.some((row) => row.value > 0))
    return <Empty>Seating activity appears as you record arrivals.</Empty>;
  return (
    <div className="chart-body">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <AreaChart
          data={data}
          margin={{ top: 12, right: 15, left: -18, bottom: 0 }}
        >
          <defs>
            <linearGradient id={"chart-" + mode} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#4d83ff" stopOpacity={0.34} />
              <stop offset="100%" stopColor="#4d83ff" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid
            stroke="var(--line)"
            vertical={false}
            strokeDasharray="3 4"
          />
          <XAxis
            dataKey="label"
            tick={{ fill: "var(--dim)", fontSize: 10 }}
            tickLine={false}
            axisLine={false}
            minTickGap={20}
          />
          <YAxis
            allowDecimals={mode === "occupancy"}
            tick={{ fill: "var(--dim)", fontSize: 10 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              background: "var(--surface)",
              border: "1px solid var(--line)",
              borderRadius: 8,
              color: "var(--text)",
            }}
            itemStyle={{ color: "var(--blue)" }}
          />
          <Area
            name={
              mode === "hour"
                ? "Seating starts"
                : mode === "day"
                  ? "Known guests"
                  : "Occupied table-hours"
            }
            type="monotone"
            dataKey="value"
            stroke="#6492ff"
            strokeWidth={2}
            fill={"url(#chart-" + mode + ")"}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Dashboard({
  snapshot: s,
  time,
  analytics,
  go,
  floor,
}: {
  snapshot: Snapshot;
  time: number;
  analytics: Analytics | null;
  go: (view: string) => void;
  floor: ReactNode;
}) {
  const m = s.metrics;
  const front = ["owner", "manager", "platform_admin", "receptionist"].includes(
    s.role,
  );
  return (
    <>
      <div className="metric-grid">
        <Metric
          title="Total tables"
          value={m.total}
          caption="Across this branch"
          icon={<LayoutGrid size={16} />}
        />
        <Metric
          title="Available tables"
          value={m.available}
          caption="Ready to seat"
          icon={<Armchair size={16} />}
        />
        <Metric
          title="Occupied tables"
          value={m.occupied}
          caption={
            m.total
              ? Math.round((m.occupied / m.total) * 100) + "% of floor capacity"
              : "No tables configured"
          }
          icon={<Activity size={16} />}
        />
        <Metric
          title="Needs cleaning"
          value={m.cleaning}
          caption="Awaiting staff confirmation"
          icon={<Sparkles size={16} />}
        />
        <Metric
          title="Waiting parties"
          value={m.waiting}
          caption={m.waiting_guests + " guests in queue"}
          icon={<Users size={16} />}
        />
      </div>
      <div className="dashboard-grid">
        {floor}
        <section className="panel queue-dashboard">
          <div className="panel-head">
            <div>
              <h2>{front ? "Waiting list" : "My tasks"}</h2>
              <p>
                {front
                  ? "Parties awaiting a table"
                  : "Your current assignments"}
              </p>
            </div>
            <span className="metric-icon blue">
              {front ? <Users size={15} /> : <Bell size={15} />}
            </span>
          </div>
          {front ? (
            <>
              <div className="list">
                {s.queue.slice(0, 4).map((party, index) => (
                  <div className="list-row" key={party.id}>
                    <span className="ordinal">{index + 1}</span>
                    <div className="grow">
                      <strong>{party.name}</strong>
                      <small>{party.party} guests</small>
                    </div>
                    <span className="tag">
                      <Clock3 size={11} />
                      {age(party.created_at, time)}m
                    </span>
                  </div>
                ))}
              </div>
              {!s.queue.length && <Empty>The queue is clear.</Empty>}
              <div className="queue-summary">
                <span>Average current wait</span>
                <strong>{minutes(m.avg_wait)}</strong>
              </div>
              <div className="list-footer">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => go("Waiting list")}
                >
                  View waiting list <ArrowRight size={13} />
                </Button>
              </div>
            </>
          ) : (
            <>
              <div className="list">
                {s.tasks
                  .filter((t) => t.status !== "done")
                  .slice(0, 4)
                  .map((task) => (
                    <div className="list-row" key={task.id}>
                      <div className="grow">{task.title}</div>
                      <span className="tag">
                        {task.status.replace("_", " ")}
                      </span>
                    </div>
                  ))}
              </div>
              <div className="list-footer">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => go("Staff tasks")}
                >
                  View tasks <ArrowRight size={13} />
                </Button>
              </div>
            </>
          )}
        </section>
      </div>
      <div className="dashboard-grid">
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Seating activity</h2>
              <p>Hourly seating starts · last 7 days</p>
            </div>
            <span className="metric-icon blue">
              <ChartNoAxesCombined size={16} />
            </span>
          </div>
          <VolumeChart records={analytics} />
        </section>
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Recent activity</h2>
              <p>Operational events at this branch</p>
            </div>
            <span className="metric-icon green">
              <Activity size={16} />
            </span>
          </div>
          {s.activity.length ? (
            <div className="list">
              {s.activity.slice(0, 4).map((event) => (
                <div className="list-row" key={event.id}>
                  <i className="dot blue" />
                  <div className="grow">
                    <strong>{event.action}</strong>
                    <small>{event.detail}</small>
                  </div>
                  <small>{age(event.created_at, time)}m ago</small>
                </div>
              ))}
            </div>
          ) : (
            <Empty>No activity recorded yet.</Empty>
          )}
        </section>
      </div>
      <div className="summary-grid">
        <Metric
          title="Average dining time"
          value={minutes(m.avg_dining)}
          caption="Completed sessions today"
        />
        <Metric
          title="Table turnover"
          value={m.turnover ?? "—"}
          caption="Completed sessions per table today"
        />
        <Metric
          title="Active alerts"
          value={m.alerts}
          caption={m.tasks + " pending staff tasks"}
        />
        <Metric
          title="Daily revenue"
          value={currency(m.revenue)}
          caption={
            m.revenue === null
              ? "No billing data for today"
              : "Recorded payments today"
          }
        />
      </div>
    </>
  );
}

export function useClock() {
  const [time, setTime] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setTime(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return time;
}
