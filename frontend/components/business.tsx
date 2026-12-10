"use client";

import { useEffect, useState, type FormEvent, type PointerEvent } from "react";
import {
  Camera as CameraIcon,
  Download,
  Radio,
  Send,
  Sparkles,
} from "lucide-react";
import { api, currency, minutes } from "@/lib/api";
import type { Analytics, Camera, Snapshot } from "@/lib/types";
import { Empty, ErrorBox, Field } from "./common";
import { Metric, VolumeChart } from "./dashboard";
import { Button } from "./ui/button";
import { dataFrom, type Mutate } from "./workflows";

type Plan = {
  id: string;
  name: string;
  price: number | null;
  description: string;
};

export function AnalyticsView({ base }: { base: string }) {
  const [period, setPeriod] = useState("week"),
    [range, setRange] = useState({ start: "", end: "" }),
    [analytics, setAnalytics] = useState<Analytics | null>(null),
    [error, setError] = useState("");
  const query =
    "?" +
    new URLSearchParams({ period, ...(range.start && range.end ? range : {}) });
  useEffect(() => {
    let live = true;
    api<Analytics>(base + "/analytics" + query)
      .then((value) => {
        if (live) {
          setAnalytics(value);
          setError("");
        }
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [base, query]);
  const a = analytics;
  return (
    <>
      <ErrorBox message={error} />
      <div className="controls" style={{ marginBottom: 12 }}>
        <select
          aria-label="Date range"
          value={period}
          onChange={(e) => {
            setPeriod(e.target.value);
            setRange({ start: "", end: "" });
          }}
        >
          <option value="day">Today</option>
          <option value="week">Last 7 days</option>
          <option value="month">Last 30 days</option>
        </select>
        <input
          aria-label="Start date"
          type="date"
          value={range.start}
          onChange={(e) => setRange({ ...range, start: e.target.value })}
        />
        <input
          aria-label="End date"
          type="date"
          value={range.end}
          onChange={(e) => setRange({ ...range, end: e.target.value })}
        />
        <Button asChild variant="outline">
          <a href={"/api" + base + "/analytics.csv" + query}>
            <Download size={15} />
            Export CSV
          </a>
        </Button>
      </div>
      {!a ? (
        <div className="notice">Loading analytics…</div>
      ) : (
        <>
          <div className="summary-grid">
            <Metric title="Known guests" value={a.customers} />
            <Metric title="Peak seating hour" value={a.peak || "—"} />
            <Metric title="Average dining time" value={minutes(a.dining)} />
            <Metric title="Average reset time" value={minutes(a.reset)} />
            <Metric title="Average seated-party wait" value={minutes(a.wait)} />
            <Metric title="Queue cancellations" value={a.abandoned} />
            <Metric title="Turnover per table" value={a.turnover ?? "—"} />
            <Metric title="Service attention alerts" value={a.service_alerts} />
          </div>
          <div className="chart-grid">
            <section className="panel">
              <div className="panel-head">
                <h2>Occupied table-hours by hour</h2>
              </div>
              <VolumeChart records={a} mode="occupancy" />
            </section>
            <section className="panel">
              <div className="panel-head">
                <h2>Daily known guest volume</h2>
              </div>
              <VolumeChart records={a} mode="day" />
            </section>
          </div>
          <div className="chart-grid">
            <section className="panel report-text">
              <h2>Revenue opportunity</h2>
              <div className="detail-grid">
                <div>
                  <small>Recorded revenue</small>
                  <strong>{currency(a.revenue)}</strong>
                </div>
                <div>
                  <small>Estimated opportunity</small>
                  <strong>{currency(a.opportunity)}</strong>
                </div>
              </div>
              <p className="muted">{a.opportunity_assumption}</p>
              <p className="muted">
                {a.abandoned_guests} guests in cancelled parties ·{" "}
                {minutes(a.reset)} average reset time
              </p>
            </section>
            <section className="panel report-text">
              <h2>Branch comparison</h2>
              {a.combined && (
                <p className="muted">
                  All authorised branches · {a.combined.customers} known guests · {a.combined.sessions} seating starts
                </p>
              )}
              {a.comparison?.map((row) => (
                <div key={row.branch} className="list-row">
                  <div className="grow">{row.branch}</div>
                  <span className="tag">{row.customers} guests</span>
                  <span className="tag">{minutes(row.wait)} wait</span>
                </div>
              ))}
            </section>
          </div>
        </>
      )}
    </>
  );
}

export function ReportsView({ base }: { base: string }) {
  const [result, setResult] = useState<{
    current: { period: string; starts_at: string; values: Analytics }[];
    archive: { period: string; starts_at: string; values: Analytics }[];
  } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<NonNullable<typeof result>>(base + "/reports")
      .then(setResult)
      .catch((e) => setError(e.message));
  }, [base]);
  return (
    <>
      <ErrorBox message={error} />
      {!result ? (
        <div className="notice">Loading reports…</div>
      ) : (
        <div className="cards two-col">
          {[...result.current, ...result.archive].map((report, index) => (
            <section key={index} className="panel report-text">
              <h2>
                {report.period === "day" ? "Daily" : "Weekly"} management report
              </h2>
              <p className="muted">
                {index < 2
                  ? "Current period"
                  : "Archived · " +
                    new Date(report.starts_at).toLocaleDateString()}
              </p>
              <div className="detail-grid">
                <div>
                  <small>Known guests</small>
                  <strong>{report.values.customers}</strong>
                </div>
                <div>
                  <small>Peak seating hour</small>
                  <strong>{report.values.peak || "—"}</strong>
                </div>
                <div>
                  <small>Average wait</small>
                  <strong>{minutes(report.values.wait)}</strong>
                </div>
                <div>
                  <small>Seating starts</small>
                  <strong>{report.values.sessions}</strong>
                </div>
                <div>
                  <small>Tasks completed</small>
                  <strong>{report.values.completed_tasks}</strong>
                </div>
                <div>
                  <small>Service attention alerts</small>
                  <strong>{report.values.service_alerts}</strong>
                </div>
                <div>
                  <small>Estimated opportunity</small>
                  <strong>{currency(report.values.opportunity)}</strong>
                </div>
              </div>
              <ul>
                {report.values.recommendations.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </>
  );
}

const prompts = [
  "Which hours are busiest?",
  "Which tables have the longest reset times?",
  "Why did waiting times increase yesterday?",
  "How can I improve table turnover?",
];
export function AssistantView({ base }: { base: string }) {
  const [question, setQuestion] = useState(""),
    [entries, setEntries] = useState<
      { question: string; answer: string; source: string }[]
    >([]),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function ask(value: string) {
    if (busy || value.trim().length < 3) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<{ answer: string; source: string }>(
        base + "/assistant",
        { question: value },
      );
      setEntries((previous) => [...previous, { question: value, ...result }]);
      setQuestion("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel report-text">
      <div className="inline">
        <span className="metric-icon blue">
          <Sparkles size={16} />
        </span>
        <div>
          <h2>Ask DinePilot</h2>
          <p className="muted">Answers use authorised branch records.</p>
        </div>
      </div>
      <div className="inline">
        {prompts.map((prompt) => (
          <Button
            key={prompt}
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => void ask(prompt)}
          >
            {prompt}
          </Button>
        ))}
      </div>
      <ErrorBox message={error} />
      {entries.map((entry, index) => (
        <div className="panel form-panel stack" key={index}>
          <strong>{entry.question}</strong>
          <p style={{ whiteSpace: "pre-wrap" }}>{entry.answer}</p>
          <small>{entry.source}</small>
        </div>
      ))}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
      >
        <Field label="Question">
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={500}
            rows={3}
          />
        </Field>
        <div>
          <Button disabled={busy || question.trim().length < 3}>
            <Send size={14} />
            {busy ? "Checking branch records…" : "Ask assistant"}
          </Button>
        </div>
      </form>
    </section>
  );
}

export function SettingsView({
  s,
  base,
  mutate,
  busy,
  open,
}: {
  s: Snapshot;
  base: string;
  mutate: Mutate;
  busy: boolean;
  open: (kind: string) => void;
}) {
  const owner = ["owner", "platform_admin"].includes(s.role);
  const [plans, setPlans] = useState<Plan[]>([]),
    [subscription, setSubscription] = useState<{
      plan: string;
      status: string;
    } | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    if (owner) {
      Promise.all([
        api<Plan[]>("/plans"),
        api<{ plan: string; status: string }>(base + "/subscription"),
      ])
        .then(([p, sub]) => {
          setPlans(p);
          setSubscription(sub);
        })
        .catch((e) => setError(e.message));
    }
  }, [base, owner]);
  return (
    <div className="cards two-col">
      <section className="panel form-panel">
        <h2>Operating preferences</h2>
        <form
          className="stack"
          onSubmit={(event) => {
            const data = dataFrom(event);
            void mutate(
              "/settings",
              {
                service_minutes: Number(data.get("service")),
                queue_minutes: Number(data.get("queue")),
                default_dining_minutes: Number(data.get("duration")),
                timezone: data.get("timezone"),
                average_spend: Number(data.get("spend")) * 100,
                retention_days: Number(data.get("retention")),
              },
              "PATCH",
            );
          }}
        >
          <Field label="Staff attention threshold (minutes)">
            <input
              name="service"
              type="number"
              min="1"
              max="120"
              defaultValue={s.branch.service_minutes}
              required
            />
          </Field>
          <Field label="Queue alert threshold (minutes)">
            <input
              name="queue"
              type="number"
              min="1"
              max="300"
              defaultValue={s.branch.queue_minutes}
              required
            />
          </Field>
          <Field label="Reservation look-ahead (minutes)">
            <input
              name="duration"
              type="number"
              min="5"
              max="360"
              defaultValue={s.branch.default_dining_minutes}
              required
            />
          </Field>
          <Field label="Branch time zone">
            <input
              name="timezone"
              defaultValue={s.branch.timezone}
              placeholder="Asia/Kolkata"
              required
            />
          </Field>
          <Field label="Average customer spend (₹)">
            <input
              disabled={!owner}
              name="spend"
              type="number"
              min="0"
              defaultValue={s.restaurant.average_spend / 100}
            />
          </Field>
          <Field label="Guest data retention (days)">
            <input
              disabled={!owner}
              name="retention"
              type="number"
              min="7"
              max="730"
              defaultValue={s.restaurant.retention_days}
            />
          </Field>
          {!owner && (
            <input
              type="hidden"
              name="retention"
              value={s.restaurant.retention_days}
            />
          )}
          <div className="inline">
            <Button disabled={busy}>Save preferences</Button>
            {owner && (
              <Button
                type="button"
                variant="outline"
                onClick={() => open("add-branch")}
              >
                Add branch
              </Button>
            )}
          </div>
        </form>
      </section>
      <section className="panel form-panel stack">
        <h2>Privacy and subscription</h2>
        <p className="muted">
          Disclose camera analytics near entrances and in your privacy notice.
          Explain person-presence detection, local video processing and
          operational event retention.
        </p>
        {owner && subscription && (
          <form
            className="stack"
            onSubmit={(e) => {
              const form = dataFrom(e);
              const plan = String(form.get("plan"));
              void mutate("/subscription", { plan }, "PATCH").then((ok) => {
                if (ok) setSubscription({ ...subscription, plan });
              });
            }}
          >
            <Field label={"Subscription plan · " + subscription.status}>
              <select name="plan" defaultValue={subscription.plan}>
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ·{" "}
                    {p.price
                      ? "₹" + p.price.toLocaleString("en-IN") + "/month"
                      : "Custom"}
                  </option>
                ))}
              </select>
            </Field>
            <Button disabled={busy}>Save plan preference</Button>
            <small>Checkout is disabled in this build.</small>
          </form>
        )}
        <ErrorBox message={error} />
      </section>
    </div>
  );
}

type Region = {
  id: number;
  table_id: number;
  polygon: [number, number][];
  present: boolean | null;
};
type Config = {
  id: number;
  name: string;
  regions: Region[];
  agent_token?: string;
};
export function CamerasView({
  s,
  base,
  onRefresh,
}: {
  s: Snapshot;
  base: string;
  onRefresh: () => Promise<void>;
}) {
  const [selected, setSelected] = useState<Camera | null>(null),
    [config, setConfig] = useState<Config | null>(null),
    [points, setPoints] = useState<[number, number][]>([]),
    [table, setTable] = useState(""),
    [video, setVideo] = useState(""),
    [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [test, setTest] = useState("");
  const active = s.cameras.find((c) => c.id === selected?.id);
  useEffect(
    () => () => {
      if (video) URL.revokeObjectURL(video);
    },
    [video],
  );
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function addPoint(e: PointerEvent<SVGSVGElement>) {
    if (points.length >= 30 || active?.active) return;
    const box = e.currentTarget.getBoundingClientRect();
    setPoints([
      ...points,
      [(e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height],
    ]);
  }
  if (s.restaurant.demo)
    return (
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Camera connections</h2>
            <p>Demo activity comes from the simulator.</p>
          </div>
          <CameraIcon size={20} />
        </div>
        <Empty>Camera setup is available in an onboarded restaurant.</Empty>
      </section>
    );
  return (
    <>
      <ErrorBox message={error} />
      <div className="cards two-col">
        <section className="panel form-panel stack">
          <h2>Camera connections</h2>
          <form
            className="stack"
            onSubmit={(event) => {
              const data = dataFrom(event);
              void run(async () => {
                const c = await api<Config>(base + "/cameras", {
                  name: data.get("name"),
                });
                setConfig(c);
                setSelected({ id: c.id, name: c.name } as Camera);
                setPoints([]);
                await onRefresh();
              });
            }}
          >
            <Field label="Camera name">
              <input name="name" required placeholder="Dining room camera" />
            </Field>
            <Button disabled={busy}>
              <CameraIcon size={15} />
              Register camera
            </Button>
          </form>
          {s.cameras.map((c) => (
            <button
              key={c.id}
              className="action-card panel"
              onClick={() =>
                void run(async () => {
                  setSelected(c);
                  setConfig(await api<Config>(base + "/cameras/" + c.id));
                  setPoints([]);
                  setTest("");
                })
              }
            >
              <strong>{c.name}</strong>
              <span className={"tag " + (c.online ? "green" : "yellow")}>
                <Radio size={13} />
                {c.online ? "Online" : "Offline"}
              </span>
            </button>
          ))}
          {config?.agent_token && (
            <div className="stack">
              <strong>Local agent token · shown once</strong>
              <div className="secret">{config.agent_token}</div>
              <p className="muted">
                Save it in the agent environment. Keep the RTSP URL and
                credentials on the restaurant device.
              </p>
            </div>
          )}
          {active && (
            <form
              key={active.id + ":" + active.active}
              className="stack"
              onSubmit={(event) => {
                const data = dataFrom(event);
                void run(async () => {
                  const updated = await api<Config>(
                    base + "/cameras/" + active.id,
                    {
                      name: active.name,
                      confidence: Number(data.get("confidence")),
                      enter_seconds: Number(data.get("enter")),
                      exit_seconds: Number(data.get("exit")),
                      active: data.has("active"),
                    },
                    "PATCH",
                  );
                  setConfig({ ...updated, agent_token: config?.agent_token });
                  await onRefresh();
                });
              }}
            >
              <Field label="Detection confidence">
                <input
                  type="number"
                  name="confidence"
                  defaultValue={active.confidence}
                  min=".1"
                  max="1"
                  step=".01"
                  required
                />
              </Field>
              <div className="two">
                <Field label="Entry delay (seconds)">
                  <input
                    type="number"
                    name="enter"
                    min="2"
                    max="300"
                    defaultValue={active.enter_seconds}
                    required
                  />
                </Field>
                <Field label="Exit delay (seconds)">
                  <input
                    type="number"
                    name="exit"
                    min="10"
                    max="1800"
                    defaultValue={active.exit_seconds}
                    required
                  />
                </Field>
              </div>
              <label className="check">
                <input
                  type="checkbox"
                  name="active"
                  defaultChecked={active.active}
                />
                Apply live occupancy observations
              </label>
              <Button disabled={busy}>Save camera settings</Button>
            </form>
          )}
        </section>
        <section className="panel form-panel stack">
          <h2>Calibrate and test a camera</h2>
          <p className="muted">
            Choose a local clip, pause on a clear frame, and click around a
            seating region. Video stays in your browser unless you explicitly
            submit it for an evaluation.
          </p>
          <Field label="Recorded calibration video">
            <input
              type="file"
              accept="video/*"
              onChange={(e) => {
                const clip = e.target.files?.[0];
                setFile(clip || null);
                setVideo(clip ? URL.createObjectURL(clip) : "");
                setPoints([]);
                setTest("");
              }}
            />
          </Field>
          <div className="video-stage">
            {video && <video src={video} muted controls />}
            <svg
              aria-label="Polygon calibration canvas"
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              onPointerDown={addPoint}
              style={{
                pointerEvents: video && active ? "auto" : "none",
                clipPath: "inset(0 0 32px 0)",
              }}
            >
              {config?.regions.map((r) => (
                <polygon
                  key={r.id}
                  points={r.polygon
                    .map((p) => p.map((n) => n * 100).join(","))
                    .join(" ")}
                  fill="#39d7a525"
                  stroke="#39d7a5"
                  strokeWidth=".5"
                />
              ))}
              <polygon
                points={points
                  .map((p) => p.map((n) => n * 100).join(","))
                  .join(" ")}
                fill="#4d83ff40"
                stroke="#4d83ff"
                strokeWidth=".6"
              />
              {points.map(([x, y], i) => (
                <circle
                  key={i}
                  cx={x * 100}
                  cy={y * 100}
                  r=".9"
                  fill="#81a7ff"
                />
              ))}
            </svg>
          </div>
          <Field label="Assign region to table">
            <select value={table} onChange={(e) => setTable(e.target.value)}>
              <option value="">Choose table</option>
              {s.tables.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </Field>
          <div className="inline">
            <Button
              variant="outline"
              onClick={() => setPoints(points.slice(0, -1))}
              disabled={!points.length}
            >
              Undo point
            </Button>
            <Button
              disabled={
                busy || !active || active.active || !table || points.length < 3
              }
              onClick={() =>
                void run(async () => {
                  const updated = await api<Config>(
                    base + "/cameras/" + active?.id + "/regions",
                    { table_id: +table, polygon: points },
                    "PUT",
                  );
                  setConfig({ ...updated, agent_token: config?.agent_token });
                  setPoints([]);
                })
              }
            >
              Save polygon
            </Button>
          </div>
          <Button
            variant="outline"
            disabled={busy || !active || !file || !config?.regions.length}
            onClick={() =>
              void run(async () => {
                const form = new FormData();
                form.append("clip", file!);
                const result = await fetch(
                  "/api" + base + "/cameras/" + active?.id + "/evaluate",
                  { method: "POST", body: form },
                );
                const value = await result.json();
                if (!result.ok)
                  throw new Error(value.detail || "Evaluation failed");
                setTest(
                  value.sampled +
                    " sampled frames · " +
                    value.detected +
                    " with a person in a configured region. Compare with what you see in the clip.",
                );
              })
            }
          >
            {busy ? "Working…" : "Evaluate uploaded clip"}
          </Button>
          {test && <div className="notice">{test}</div>}
        </section>
      </div>
    </>
  );
}
