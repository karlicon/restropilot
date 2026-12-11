"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  Bell,
  Check,
  Clock3,
  Copy,
  ExternalLink,
  Plus,
  QrCode,
  Sparkles,
} from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { age, api, minutes, roleLabels, statusLabels } from "@/lib/api";
import type { Alert, Snapshot, Table } from "@/lib/types";
import { Empty, ErrorBox, Field, Modal } from "./common";
import { Button } from "./ui/button";

export type Mutate = (
  path: string,
  body: unknown,
  method?: string,
) => Promise<boolean>;
export type OpenDialog = (id: string) => void;
export const dataFrom = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  return new FormData(event.currentTarget);
};
const string = (data: FormData, key: string) => String(data.get(key) || "");
const number = (data: FormData, key: string) => Number(data.get(key));

export function QueueView({
  s,
  time,
  open,
  mutate,
  busy,
}: {
  s: Snapshot;
  time: number;
  open: OpenDialog;
  mutate: Mutate;
  busy: boolean;
}) {
  const [choices, setChoices] = useState<Record<number, number>>({});
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Current queue</h2>
          <p>
            {s.metrics.waiting_guests} guests waiting ·{" "}
            {minutes(s.metrics.avg_wait)} average current wait
          </p>
        </div>
        <div className="section-actions">
          <Button
            variant="outline"
            size="sm"
            onClick={() => open("queue-link")}
          >
            <QrCode size={14} /> QR link
          </Button>
          <Button size="sm" onClick={() => open("add-party")}>
            <Plus size={14} /> Add party
          </Button>
        </div>
      </div>
      {!s.queue.length && (
        <Empty>
          Guests can join through your QR link, or you can add a party here.
        </Empty>
      )}
      <div className="list">
        {s.queue.map((item, index) => {
          const selected = choices[item.id] ?? 0;
          const option = item.suggestions[selected];
          return (
            <div key={item.id} className="list-row action-card">
              <span className="ordinal">{index + 1}</span>
              <div className="grow">
                <strong>{item.name}</strong>
                <small>
                  {item.party} guests · {age(item.created_at, time)} min ·{" "}
                  {item.status === "ready" ? "Table ready" : "Waiting"}
                </small>
              </div>
              <div className="row-actions">
                {item.suggestions.length > 0 && (
                  <select
                    aria-label={"Table for " + item.name}
                    value={selected}
                    onChange={(event) =>
                      setChoices({ ...choices, [item.id]: +event.target.value })
                    }
                    style={{ width: "auto" }}
                  >
                    {item.suggestions.map((suggestion, idx) => (
                      <option key={idx} value={idx}>
                        {suggestion.tables
                          .map((id) => s.tables.find((t) => t.id === id)?.label)
                          .join(" + ")}{" "}
                        ({suggestion.capacity} seats)
                      </option>
                    ))}
                  </select>
                )}
                {item.status === "waiting" && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy || !option}
                    onClick={() =>
                      void mutate(
                        "/queue/" + item.id,
                        { status: "ready" },
                        "PATCH",
                      )
                    }
                  >
                    Mark ready
                  </Button>
                )}
                <Button
                  size="sm"
                  disabled={busy || !option}
                  onClick={() =>
                    void mutate(
                      "/queue/" + item.id,
                      { status: "seated", tables: option.tables },
                      "PATCH",
                    )
                  }
                >
                  Seat party
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() =>
                    void mutate(
                      "/queue/" + item.id,
                      { status: "cancelled" },
                      "PATCH",
                    )
                  }
                >
                  Cancel
                </Button>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export function TaskView({
  s,
  time,
  manager,
  open,
  mutate,
  busy,
}: {
  s: Snapshot;
  time: number;
  manager: boolean;
  open: OpenDialog;
  mutate: Mutate;
  busy: boolean;
}) {
  const [showCompleted, setShowCompleted] = useState(false);
  const visible = s.tasks.filter((t) => showCompleted || t.status !== "done");
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{manager ? "Branch tasks" : "My tasks"}</h2>
          <p>
            {s.tasks.filter((t) => t.status !== "done").length} pending
            assignments
          </p>
        </div>
        <div className="section-actions">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowCompleted(!showCompleted)}
          >
            {showCompleted ? "Hide completed" : "Show completed"}
          </Button>
          {manager && (
            <Button size="sm" onClick={() => open("add-task")}>
              <Plus size={14} /> Task
            </Button>
          )}
        </div>
      </div>
      {!visible.length && <Empty>No tasks to display.</Empty>}
      <div className="list">
        {visible.map((task) => (
          <div key={task.id} className="list-row action-card">
            <span
              className={
                "metric-icon " + (task.kind === "cleaning" ? "yellow" : "blue")
              }
            >
              {task.kind === "cleaning" ? (
                <Sparkles size={15} />
              ) : (
                <Check size={15} />
              )}
            </span>
            <div className="grow">
              <strong>{task.title}</strong>
              <small>
                {s.staff.find((p) => p.id === task.assignee_id)?.name ||
                  "Unassigned"}{" "}
                · {task.status.replace("_", " ")}
                {task.status !== "done" && task.due_at ? (
                  <span>
                    {" "}
                    ·{" "}
                    {+new Date(task.due_at) < time
                      ? "Overdue"
                      : "Due " +
                        new Date(task.due_at).toLocaleTimeString([], {
                          hour: "numeric",
                          minute: "2-digit",
                        })}
                  </span>
                ) : null}
              </small>
            </div>
            <div className="row-actions">
              {task.status === "open" && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={() =>
                    void mutate(
                      "/tasks/" + task.id,
                      { status: "in_progress" },
                      "PATCH",
                    )
                  }
                >
                  Accept
                </Button>
              )}
              {task.status !== "done" && (
                <Button
                  size="sm"
                  disabled={busy}
                  onClick={() =>
                    void mutate(
                      "/tasks/" + task.id,
                      { status: "done" },
                      "PATCH",
                    )
                  }
                >
                  Complete
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function AlertsView({
  s,
  time,
  mutate,
  busy,
  manager,
  onBranch,
}: {
  s: Snapshot;
  time: number;
  mutate: Mutate;
  busy: boolean;
  manager: boolean;
  onBranch: (id: number) => void;
}) {
  const [history, setHistory] = useState(false);
  const [all, setAll] = useState(false);
  const [central, setCentral] = useState<
    (Alert & { branch: string; branch_id: number })[]
  >([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!all) return;
    let active = true;
    const refresh = () =>
      api<typeof central>("/branches/" + s.branch.id + "/alerts/central")
        .then((result) => {
          if (active) {
            setCentral(result);
            setError("");
          }
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    void refresh();
    const interval = window.setInterval(() => void refresh(), 12000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [all, s.branch.id, s.activity[0]?.id]);
  const alerts = s.alerts.filter(
    (alert) => history || alert.status !== "resolved",
  );
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{all ? "Restaurant alerts" : "Branch alerts"}</h2>
          <p>{all ? central.length : s.metrics.alerts} active</p>
        </div>
        <div className="section-actions">
          {manager && (
            <Button size="sm" variant="outline" onClick={() => setAll(!all)}>
              {all ? "This branch" : "All branches"}
            </Button>
          )}
          {!all && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setHistory(!history)}
            >
              {history ? "Hide resolved" : "Show resolved"}
            </Button>
          )}
        </div>
      </div>
      {all ? (
        <div className="list">
          <ErrorBox message={error} />
          {!central.length && (
            <Empty>No active alerts across your branches.</Empty>
          )}
          {central.map((item) => (
            <div key={item.id} className="list-row">
              <div className="grow">
                <strong>{item.title}</strong>
                <small>
                  {item.branch} · {item.detail}
                </small>
              </div>
              <span className={"tag " + item.priority}>{item.priority}</span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  if (s.branch.id === item.branch_id) setAll(false);
                  else onBranch(item.branch_id);
                }}
              >
                View branch
              </Button>
            </div>
          ))}
        </div>
      ) : (
        <>
          {!alerts.length && <Empty>No alerts for this filter.</Empty>}
          <div className="list">
            {alerts.map((alert) => (
              <div key={alert.id} className="list-row action-card">
                <span className="metric-icon orange">
                  <Bell size={15} />
                </span>
                <div className="grow">
                  <strong>{alert.title}</strong>
                  <small>
                    {alert.detail} · {age(alert.created_at, time)} min ago
                  </small>
                </div>
                <span className={"tag " + alert.priority}>
                  {alert.priority}
                </span>
                <div className="row-actions">
                  {alert.status === "open" && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() =>
                        void mutate(
                          "/alerts/" + alert.id,
                          { status: "acknowledged" },
                          "PATCH",
                        )
                      }
                    >
                      Acknowledge
                    </Button>
                  )}
                  {alert.status !== "resolved" && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() =>
                        void mutate(
                          "/alerts/" + alert.id,
                          { status: "resolved" },
                          "PATCH",
                        )
                      }
                    >
                      Resolve
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

export function StaffView({ s, open }: { s: Snapshot; open: OpenDialog }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Branch staff</h2>
          <p>Sections and current workload</p>
        </div>
        {!s.restaurant.demo && (
          <Button size="sm" onClick={() => open("add-staff")}>
            <Plus size={14} /> Add staff
          </Button>
        )}
      </div>
      {!s.staff.length && (
        <Empty>No staff have been assigned to this branch.</Empty>
      )}
      <div className="list">
        {s.staff.map((person) => (
          <div key={person.id} className="list-row">
            <span className="avatar">
              {person.name
                .split(" ")
                .map((name) => name[0])
                .slice(0, 2)
                .join("")}
            </span>
            <div className="grow">
              <strong>{person.name}</strong>
              <small>
                {roleLabels[person.role]} · {person.section || "No section"}
              </small>
            </div>
            <span className="tag">
              {s.tables.filter((t) => t.waiter_id === person.id).length} tables
            </span>
            <span className="tag">
              {
                s.tasks.filter(
                  (t) => t.assignee_id === person.id && t.status !== "done",
                ).length
              }{" "}
              open
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

export function ReservationsView({
  s,
  open,
}: {
  s: Snapshot;
  open: OpenDialog;
}) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Upcoming reservations</h2>
          <p>Future bookings are considered when suggesting tables.</p>
        </div>
        <Button size="sm" onClick={() => open("add-reservation")}>
          <Plus size={14} /> Reservation
        </Button>
      </div>
      {!s.reservations.length && <Empty>No upcoming reservations.</Empty>}
      <div className="list">
        {s.reservations.map((item) => (
          <div className="list-row" key={item.id}>
            <div className="grow">
              <strong>{item.name}</strong>
              <small>
                {item.party} guests ·{" "}
                {s.tables.find((t) => t.id === item.table_id)?.label}
              </small>
            </div>
            <span className="tag">
              <Clock3 size={12} />
              {new Date(item.starts_at).toLocaleString()}
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

const actionTitles: Record<string, string> = {
  arrive: "Seat party",
  depart: "Record departure",
  clean: "Confirm clean and ready",
  service: "Log staff interaction",
  reserve: "Reserve this table",
  release: "Release table",
  unknown: "Mark unknown",
};
const allowed: Record<string, string[]> = {
  available: ["arrive", "reserve", "unknown"],
  occupied: ["depart", "service"],
  cleaning: ["clean"],
  reserved: ["arrive", "release", "unknown"],
  unknown: ["arrive", "release"],
};

export function TableDrawer({
  s,
  table,
  time,
  onClose,
  mutate,
  busy,
  children,
}: {
  s: Snapshot;
  table: Table;
  time: number;
  onClose: () => void;
  mutate: Mutate;
  busy: boolean;
  children?: React.ReactNode;
}) {
  const [party, setParty] = useState(Math.min(2, table.capacity));
  const [prediction, setPrediction] = useState<string>("");
  const [payment, setPayment] = useState("");
  useEffect(() => {
    if (!table.occupied_since) return;
    let active = true;
    api<{ range: number[] | null; confidence: string }>(
      "/branches/" + s.branch.id + "/tables/" + table.id + "/prediction",
    )
      .then((p) => {
        if (active)
          setPrediction(
            p.range
              ? p.range.join("–") + " min · " + p.confidence + " confidence"
              : "Insufficient comparable dining history",
          );
      })
      .catch(() => {
        if (active) setPrediction("Estimate temporarily unavailable");
      });
    return () => {
      active = false;
    };
  }, [s.branch.id, table.id, table.occupied_since]);
  const manager = ["platform_admin", "owner", "manager"].includes(s.role),
    front = manager || s.role === "receptionist";
  const filtered = (allowed[table.status] || []).filter(
    (action) =>
      manager ||
      ((action === "arrive" || action === "reserve" || action === "release") &&
        front) ||
      (action === "depart" && (front || s.role === "waiter")) ||
      (action === "service" && s.role === "waiter") ||
      (action === "clean" && s.role === "cleaner"),
  );
  const visual = table.attention ? "attention" : table.status;
  return (
    <Modal title={"Table " + table.label} onClose={onClose} drawer>
      {children}
      {table.camera_offline && (
        <div className="notice">
          Camera offline · Last known table status below.
        </div>
      )}
      <span className={"tag status " + visual}>
        <i className="dot" />
        {statusLabels[visual]}
      </span>
      <div className="detail-grid">
        <div>
          <small>Seating capacity</small>
          <strong>{table.capacity} guests</strong>
        </div>
        <div>
          <small>Section</small>
          <strong>{table.section}</strong>
        </div>
        <div>
          <small>Occupancy timer</small>
          <strong>{minutes(age(table.occupied_since, time))}</strong>
        </div>
        <div>
          <small>Last staff interaction</small>
          <strong>
            {table.last_service_at
              ? minutes(age(table.last_service_at, time)) + " ago"
              : "Not recorded"}
          </strong>
        </div>
      </div>
      <div className="stack">
        <Field label="Assigned waiter">
          {manager ? (
            <select
              value={table.waiter_id || ""}
              disabled={busy}
              onChange={(e) =>
                void mutate(
                  "/tables/" + table.id + "/waiter",
                  { staff_id: +e.target.value || null },
                  "PATCH",
                )
              }
            >
              <option value="">Unassigned</option>
              {s.staff
                .filter((p) => p.role === "waiter")
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
            </select>
          ) : (
            <span>{table.waiter || "Unassigned"}</span>
          )}
        </Field>
        {table.occupied_since && (
          <div className="notice">
            <strong>Estimated availability</strong>
            <p>{prediction || "Calculating…"}</p>
          </div>
        )}
        {filtered.includes("arrive") && (
          <Field label="Party size">
            <input
              type="number"
              min={1}
              max={table.capacity}
              value={party}
              onChange={(e) => setParty(+e.target.value)}
            />
          </Field>
        )}
        {manager && table.status === "occupied" && (
          <form
            className="stack"
            onSubmit={async (event) => {
              event.preventDefault();
              if (
                await mutate("/orders", {
                  table_id: table.id,
                  amount_minor: Math.round(+payment * 100),
                })
              )
                setPayment("");
            }}
          >
            <Field label="Record an already-paid bill (₹)">
              <input
                type="number"
                value={payment}
                onChange={(event) => setPayment(event.target.value)}
                min=".01"
                step=".01"
                max="1000000"
                required
              />
            </Field>
            <Button size="sm" variant="outline" disabled={busy || !payment}>
              Record payment
            </Button>
          </form>
        )}
        {filtered.map((action) => (
          <Button
            key={action}
            variant={
              ["arrive", "clean", "service"].includes(action)
                ? "default"
                : "outline"
            }
            disabled={
              busy ||
              (action === "arrive" && (party < 1 || party > table.capacity))
            }
            onClick={() =>
              void mutate("/tables/" + table.id + "/action", {
                action,
                party: action === "arrive" ? party : null,
              })
            }
          >
            {actionTitles[action]}
          </Button>
        ))}
      </div>
    </Modal>
  );
}

export function WorkflowDialog({
  kind,
  s,
  close,
  mutate,
  busy,
  onBranch,
  error,
}: {
  kind: string;
  s: Snapshot;
  close: () => void;
  mutate: Mutate;
  busy: boolean;
  onBranch: () => void;
  error: string;
}) {
  const titles: Record<string, string> = {
    "add-table": "Add table",
    "add-party": "Add a waiting party",
    "add-task": "Create staff task",
    "add-branch": "Add branch",
    "add-staff": "Add staff member",
    "add-reservation": "Add reservation",
    "queue-link": "Guest waitlist QR",
    simulate: "Simulate an event",
  };
  const [event, setEvent] = useState("arrive");
  const [copied, setCopied] = useState(false);
  const [allBranches,setAllBranches]=useState(false);
  const link =
    s.branch.queue_key && typeof window !== "undefined"
      ? window.location.origin + (allBranches ? "/waitlist/"+s.branch.restaurant_queue_key : "/guest/"+s.branch.queue_key)
      : "";
  const filter = s.tables.filter((t) => allowed[t.status]?.includes(event));
  async function submit(form: FormEvent<HTMLFormElement>) {
    const data = dataFrom(form);
    let ok = false;
    switch (kind) {
      case "add-table":
        ok = await mutate("/tables", {
          label: string(data, "label"),
          capacity: number(data, "capacity"),
          section: string(data, "section"),
          combine_group: string(data, "group") || null,
        });
        break;
      case "add-party":
        ok = await mutate("/queue", {
          name: string(data, "name"),
          party: number(data, "party"),
        });
        break;
      case "add-task":
        ok = await mutate("/tasks", {
          title: string(data, "title"),
          assignee_id: number(data, "assignee") || null,
          minutes: number(data, "minutes"),
        });
        break;
      case "add-staff":
        ok = await mutate("/staff", {
          name: string(data, "name"),
          email: string(data, "email"),
          password: string(data, "password"),
          role: string(data, "role"),
          section: string(data, "section"),
        });
        break;
      case "add-branch":
        ok = await mutate("/branches", { name: string(data, "name") });
        if (ok) onBranch();
        break;
      case "add-reservation":
        ok = await mutate("/reservations", {
          table_id: number(data, "table"),
          name: string(data, "name"),
          party: number(data, "party"),
          starts_at: new Date(string(data, "start")).toISOString(),
          ends_at: new Date(string(data, "end")).toISOString(),
        });
        break;
      case "simulate":
        if (event === "queue")
          ok = await mutate("/queue", {
            name: string(data, "name") || "Simulated party",
            party: number(data, "party"),
          });
        else if (event === "cancel")
          ok = await mutate(
            "/queue/" + number(data, "ticket"),
            { status: "cancelled" },
            "PATCH",
          );
        else
          ok = await mutate("/tables/" + number(data, "table") + "/action", {
            action: event,
            source: "demo",
            party: event === "arrive" ? number(data, "party") : null,
          });
        break;
    }
    if (ok) close();
  }
  const name = (placeholder: string) => (
    <Field label={placeholder}>
      <input name="name" required maxLength={100} />
    </Field>
  );
  const party = (
    <Field label="Party size">
      <input
        name="party"
        type="number"
        min="1"
        max="100"
        defaultValue="2"
        required
      />
    </Field>
  );
  return (
    <Modal title={titles[kind] || kind} onClose={close}>
      <ErrorBox message={error} />
      {kind === "queue-link" ? (
        <div className="stack">
          <p className="muted">
            Guests can scan this code to join the waiting list for{" "}
            {allBranches?s.restaurant.name:s.branch.name}.
          </p>
          <Field label="QR destination"><select value={allBranches?"restaurant":"branch"} onChange={e=>setAllBranches(e.target.value==="restaurant")}><option value="branch">This branch</option><option value="restaurant">Restaurant branch selection</option></select></Field>
          <div className="queue-qr">
            <QRCodeSVG value={link} size={170} title="Guest waitlist link" />
          </div>
          <input readOnly aria-label="Guest waitlist URL" value={link} />
          <div className="inline">
            <Button
              variant="outline"
              onClick={() =>
                void navigator.clipboard
                  .writeText(link)
                  .then(() => setCopied(true))
                  .catch(() => setCopied(false))
              }
            >
              <Copy size={14} />
              {copied ? "Copied" : "Copy link"}
            </Button>
            <Button asChild>
              <a href={link} target="_blank" rel="noreferrer">
                <ExternalLink size={14} />
                Open guest page
              </a>
            </Button>
          </div>
        </div>
      ) : (
        <form className="stack" onSubmit={submit}>
          {kind === "add-table" && (
            <>
              <div className="two">
                <Field label="Table number">
                  <input
                    name="label"
                    required
                    maxLength={100}
                    placeholder="T01"
                  />
                </Field>
                <Field label="Capacity">
                  <input
                    name="capacity"
                    type="number"
                    min="1"
                    max="100"
                    defaultValue={4}
                    required
                  />
                </Field>
              </div>
              <Field label="Section">
                <input name="section" defaultValue="Main dining" required />
              </Field>
              <Field label="Combination group (optional)">
                <input
                  name="group"
                  placeholder="Use the same value for combinable tables"
                />
              </Field>
            </>
          )}
          {kind === "add-party" && (
            <>
              {name("Name or nickname")}
              {party}
            </>
          )}
          {kind === "add-branch" && name("Branch name")}
          {kind === "add-task" && (
            <>
              <Field label="Task title">
                <input name="title" required maxLength={100} />
              </Field>
              <Field label="Assign to">
                <select name="assignee">
                  <option value="">Unassigned</option>
                  {s.staff.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Due in minutes">
                <input
                  type="number"
                  name="minutes"
                  min="1"
                  max="10080"
                  defaultValue="30"
                  required
                />
              </Field>
            </>
          )}
          {kind === "add-staff" && (
            <>
              {name("Full name")}
              <Field label="Email">
                <input name="email" type="email" required />
              </Field>
              <Field label="Initial password">
                <input
                  name="password"
                  type="password"
                  minLength={10}
                  required
                  autoComplete="new-password"
                />
              </Field>
              <Field label="Role">
                <select name="role">
                  {["manager", "waiter", "cleaner", "receptionist"].map(
                    (role) => (
                      <option key={role} value={role}>
                        {roleLabels[role]}
                      </option>
                    ),
                  )}
                </select>
              </Field>
              <Field label="Section">
                <input name="section" />
              </Field>
            </>
          )}
          {kind === "add-reservation" && (
            <>
              {name("Reservation name")}
              {party}
              <Field label="Table">
                <select name="table" required>
                  {s.tables.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label} · {t.capacity} seats
                    </option>
                  ))}
                </select>
              </Field>
              <div className="two">
                <Field label="Starts">
                  <input name="start" type="datetime-local" required />
                </Field>
                <Field label="Ends">
                  <input name="end" type="datetime-local" required />
                </Field>
              </div>
            </>
          )}
          {kind === "simulate" && (
            <>
              <div className="notice">
                Events are simulated in this demo restaurant.
              </div>
              <Field label="Event">
                <select
                  value={event}
                  onChange={(e) => setEvent(e.target.value)}
                >
                  <option value="arrive">Customer arrival</option>
                  <option value="depart">Customer departure</option>
                  <option value="clean">Table cleaning</option>
                  <option value="service">Staff interaction</option>
                  <option value="reserve">New reservation</option>
                  <option value="queue">Join waiting list</option>
                  <option value="cancel">Queue cancellation</option>
                </select>
              </Field>
              {event === "queue" ? (
                <>
                  <Field label="Simulated party name">
                    <input name="name" placeholder="Simulated party" />
                  </Field>
                  {party}
                </>
              ) : event === "cancel" ? (
                <Field label="Waiting party">
                  <select name="ticket" required>
                    <option value="">Select party</option>
                    {s.queue.map((q) => (
                      <option key={q.id} value={q.id}>
                        {q.name} · {q.party} guests
                      </option>
                    ))}
                  </select>
                </Field>
              ) : (
                <>
                  <Field label="Table">
                    <select name="table" key={event} required>
                      <option value="">Select table</option>
                      {filter.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.label} · {t.capacity} seats
                        </option>
                      ))}
                    </select>
                  </Field>
                  {event === "arrive" && party}
                </>
              )}
            </>
          )}
          <div className="inline">
            <Button variant="outline" type="button" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy}>
              {kind === "simulate" ? "Run simulation" : "Save"}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
