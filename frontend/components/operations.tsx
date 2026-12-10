"use client";

import {
  Activity,
  Bell,
  Bot,
  CalendarDays,
  Camera,
  ChartNoAxesCombined,
  ChevronRight,
  ClipboardList,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sun,
  Table2,
  Users,
  UsersRound,
  Volume2,
  VolumeX,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, roleLabels } from "@/lib/api";
import type { Analytics, Snapshot, Table, User } from "@/lib/types";
import { Brand } from "./brand";
import {
  AnalyticsView,
  AssistantView,
  CamerasView,
  ReportsView,
  SettingsView,
} from "./business";
import { ErrorBox, Field } from "./common";
import { Dashboard, Floor, useClock } from "./dashboard";
import { Button } from "./ui/button";
import {
  AlertsView,
  QueueView,
  ReservationsView,
  StaffView,
  TableDrawer,
  TaskView,
  WorkflowDialog,
  dataFrom,
} from "./workflows";

const nav = [
  { label: "Overview", icon: LayoutDashboard, access: "all" },
  { label: "Floor plan", icon: Table2, access: "all" },
  { label: "Waiting list", icon: UsersRound, access: "front" },
  { label: "Staff tasks", icon: ClipboardList, access: "all" },
  { label: "Alerts", icon: Bell, access: "all" },
  { label: "Reservations", icon: CalendarDays, access: "front" },
  { label: "Cameras", icon: Camera, access: "manager" },
  { label: "Analytics", icon: ChartNoAxesCombined, access: "manager" },
  { label: "Reports", icon: Activity, access: "manager" },
  { label: "AI assistant", icon: Bot, access: "manager" },
  { label: "Staff", icon: Users, access: "manager" },
  { label: "Settings", icon: Settings, access: "manager" },
];

const descriptions: Record<string, string> = {
  "Floor plan": "Table status, seating and service at a glance.",
  "Waiting list": "Manage arrivals and approve table recommendations.",
  "Staff tasks": "Assign and complete operational work.",
  Alerts: "Review issues that need your team’s attention.",
  Reservations: "Manage upcoming bookings for this branch.",
  Cameras: "Set up local person detection and table regions.",
  Analytics: "Explore performance across your restaurant.",
  Reports: "Daily and weekly operating summaries.",
  "AI assistant": "Ask questions about your restaurant’s recorded activity.",
  Staff: "Manage branch access and section workload.",
  Settings: "Configure branch operations, privacy and plan preferences.",
};

export function Operations({ demo = false }: { demo?: boolean }) {
  const [user, setUser] = useState<User | null>(null),
    [branch, setBranch] = useState<number | null>(null),
    [s, setSnapshot] = useState<Snapshot | null>(null),
    [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [view, setView] = useState("Overview"),
    [dialog, setDialog] = useState(""),
    [tableId, setTableId] = useState<number | null>(null);
  const [error, setError] = useState(""),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [live, setLive] = useState(false),
    [collapsed, setCollapsed] = useState(false),
    [mobile, setMobile] = useState(false),
    [light, setLight] = useState(false),
    [sound, setSound] = useState(false),
    [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const time = useClock(),
    alertCount = useRef<number | null>(null),
    audio = useRef<AudioContext | null>(null);
  const activeBranch = useRef<number | null>(null);
  const snapshotRequest = useRef(0);
  const base = branch === null ? "" : "/branches/" + branch;
  const selected = s?.tables.find((t) => t.id === tableId);
  const manager =
      !!s && ["owner", "manager", "platform_admin"].includes(s.role),
    front = manager || s?.role === "receptionist";
  const allowed = useMemo(
    () =>
      nav.filter(
        (item) =>
          item.access === "all" ||
          (item.access === "front" && front) ||
          (item.access === "manager" && manager),
      ),
    [front, manager],
  );

  const loadUser = useCallback(async () => {
    const value = await api<User>("/me");
    setUser(value);
    setBranch((previous) => {
      const next = value.branches.some((b) => b.id === previous)
        ? previous
        : (value.branches[0]?.id ?? null);
      activeBranch.current = next;
      return next;
    });
    return value;
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    async function initialize() {
      try {
        if (demo) await api("/demo", {});
        if (active) await loadUser();
      } catch (e) {
        if (!active) return;
        if (!demo && (e as { status?: number }).status === 401) {
          window.location.replace("/login");
          return;
        }
        setError((e as Error).message);
      } finally {
        if (active) setLoading(false);
      }
    }
    void initialize();
    const theme = localStorage.getItem("dinepilot-theme");
    if (theme === "light") {
      setLight(true);
      document.documentElement.dataset.theme = "light";
    }
    return () => {
      active = false;
    };
  }, [demo, loadUser, retry]);

  const refresh = useCallback(async () => {
    if (branch === null) return;
    const id = ++snapshotRequest.current;
    const snapshot = await api<Snapshot>(base + "/snapshot");
    if (activeBranch.current !== branch || id !== snapshotRequest.current)
      return;
    setSnapshot(snapshot);
  }, [base, branch]);

  useEffect(() => {
    if (!base) return;
    let active = true,
      socket: WebSocket | undefined,
      reconnect: number | undefined;
    const refreshSafe = () =>
      void refresh().catch((e) => {
        if (active) setError(e.message);
      });
    function connect() {
      if (!active) return;
      socket = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/api" +
          base +
          "/live",
      );
      socket.onopen = () => {
        if (active) setLive(true);
      };
      socket.onmessage = refreshSafe;
      socket.onclose = () => {
        if (active) {
          setLive(false);
          reconnect = window.setTimeout(connect, 4000);
        }
      };
      socket.onerror = () => socket?.close();
    }
    refreshSafe();
    connect();
    const poll = window.setInterval(refreshSafe, 12000);
    return () => {
      active = false;
      setLive(false);
      socket?.close();
      window.clearInterval(poll);
      window.clearTimeout(reconnect);
    };
  }, [base, refresh]);

  useEffect(() => {
    if (!base || !manager) return;
    let active = true;
    api<Analytics>(base + "/analytics")
      .then((result) => {
        if (active) setAnalytics(result);
      })
      .catch(() => {
        if (active) setAnalytics(null);
      });
    return () => {
      active = false;
    };
  }, [base, manager, s?.activity[0]?.id]);

  useEffect(() => {
    if (!s) return;
    if (
      sound &&
      alertCount.current !== null &&
      s.metrics.alerts > alertCount.current &&
      audio.current
    ) {
      const context = audio.current,
        oscillator = context.createOscillator(),
        gain = context.createGain();
      oscillator.frequency.value = 660;
      gain.gain.setValueAtTime(0.08, context.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.25);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start();
      oscillator.stop(context.currentTime + 0.26);
    }
    alertCount.current = s.metrics.alerts;
  }, [s, sound]);

  useEffect(() => {
    if (!saved) return;
    const timer = window.setTimeout(() => setSaved(false), 2200);
    return () => window.clearTimeout(timer);
  }, [saved]);

  async function mutate(path: string, body: unknown, method?: string) {
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await api(base + path, body, method);
      await refresh();
      setSaved(true);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  function changeBranch(id: number) {
    setError("");
    setSnapshot(null);
    setAnalytics(null);
    setDialog("");
    setTableId(null);
    setView("Overview");
    alertCount.current = null;
    activeBranch.current = id;
    setBranch(id);
  }
  function go(label: string) {
    setView(label);
    setMobile(false);
    setError("");
  }
  async function signOut() {
    try {
      await api("/auth/logout", {});
      location.href = "/";
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function changeDemoRole(role: string) {
    setBusy(true);
    setError("");
    try {
      await api("/demo/role", { role });
      window.location.href = "/demo";
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  function toggleSound() {
    if (!sound) {
      try {
        audio.current ??= new AudioContext();
        void audio.current.resume();
      } catch {
        return;
      }
    }
    setSound(!sound);
  }
  function toggleTheme() {
    const next = !light;
    setLight(next);
    document.documentElement.dataset.theme = next ? "light" : "dark";
    localStorage.setItem("dinepilot-theme", next ? "light" : "dark");
  }

  if (!user || (!branch && !user.branches.length))
    return (
      <main className="auth-page">
        <Brand />
        <div className="panel auth-card">
          <h1>
            {loading
              ? "Opening your workspace…"
              : user
                ? "Set up your restaurant"
                : demo
                  ? "Interactive demo"
                  : "Workspace unavailable"}
          </h1>
          <ErrorBox message={error} />
          {user ? (
            <form
              className="stack"
              onSubmit={async (event) => {
                const form = dataFrom(event);
                setBusy(true);
                setError("");
                try {
                  const result = await api<{ id: number }>("/onboard", {
                    name: form.get("name"),
                    branch: form.get("branch"),
                  });
                  await loadUser();
                  changeBranch(result.id);
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Field label="Restaurant name">
                <input name="name" maxLength={100} required />
              </Field>
              <Field label="First branch">
                <input name="branch" maxLength={100} required />
              </Field>
              <Button disabled={busy}>Create workspace</Button>
            </form>
          ) : (
            !loading && (
              <div className="inline">
                <Button onClick={() => setRetry(retry + 1)}>Retry</Button>
                <Button asChild variant="outline">
                  <Link href="/login">Sign in</Link>
                </Button>
              </div>
            )
          )}
        </div>
      </main>
    );

  const current = user.branches.find((b) => b.id === branch);
  const floor = s && (
    <Floor
      key={s.branch.id + view}
      tables={s.tables}
      time={time}
      selected={tableId ?? undefined}
      canEdit={manager}
      onTable={(t: Table) => {
        setError("");
        setTableId(t.id);
      }}
      onAdd={() => setDialog("add-table")}
      onLayout={(id, geometry) =>
        mutate("/tables/" + id + "/layout", geometry, "PATCH")
      }
      expanded={view === "Floor plan"}
    />
  );
  const role = current?.role || "owner";
  return (
    <div className={"shell" + (collapsed ? " collapsed" : "")}>
      {mobile && (
        <button
          className="mobile-shade"
          aria-label="Close navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={"sidebar" + (mobile ? " open" : "")}>
        <Link className="brand" href="/" aria-label="DinePilot AI home">
          <Brand link={false} />
        </Link>
        <nav className="side-nav" aria-label="Workspace">
          <div className="nav-caption hide-collapsed">Operations</div>
          {allowed
            .filter((item) => nav.indexOf(item) < 7)
            .map(({ label, icon: Icon }) => (
              <button
                title={label}
                aria-label={label}
                aria-current={view === label ? "page" : undefined}
                key={label}
                className={view === label ? "active" : ""}
                onClick={() => go(label)}
              >
                <Icon size={17} />
                <span className="hide-collapsed">{label}</span>
                {label === "Alerts" && !!s?.metrics.alerts && (
                  <span className="nav-count hide-collapsed">
                    {s.metrics.alerts}
                  </span>
                )}
              </button>
            ))}
          {manager && (
            <div className="nav-caption hide-collapsed">Management</div>
          )}
          {allowed
            .filter((item) => nav.indexOf(item) >= 7)
            .map(({ label, icon: Icon }) => (
              <button
                title={label}
                aria-label={label}
                aria-current={view === label ? "page" : undefined}
                key={label}
                className={view === label ? "active" : ""}
                onClick={() => go(label)}
              >
                <Icon size={17} />
                <span className="hide-collapsed">{label}</span>
              </button>
            ))}
        </nav>
        <div className="side-bottom">
          <div className="account">
            <span className="avatar">
              {user.name
                .split(" ")
                .slice(0, 2)
                .map((n) => n[0])
                .join("")}
            </span>
            <div className="account-text hide-collapsed">
              <strong>{user.name}</strong>
              <small>{roleLabels[role]}</small>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="hide-collapsed"
              onClick={() => void signOut()}
              aria-label="Sign out"
            >
              <LogOut size={15} />
            </Button>
          </div>
        </div>
      </aside>
      <div>
        <header className="topbar">
          <div className="top-title">
            <Button
              variant="ghost"
              size="icon"
              className="mobile-menu"
              onClick={() => setMobile(!mobile)}
              aria-label="Open navigation"
            >
              <Menu size={20} />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="desktop-menu"
              onClick={() => setCollapsed(!collapsed)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <PanelLeftOpen size={17} />
              ) : (
                <PanelLeftClose size={17} />
              )}
            </Button>
            <div className="breadcrumb">
              <span className="crumb-root">
                {current?.restaurant || "Restaurant"}
              </span>
              <ChevronRight className="crumb-icon" size={13} />
              <strong>{view}</strong>
            </div>
          </div>
          <div className="toolbar">
            <select
              className="branch-picker"
              aria-label="Select branch"
              value={branch || ""}
              onChange={(e) => changeBranch(+e.target.value)}
            >
              {user.branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleSound}
              aria-label={sound ? "Mute alert sounds" : "Enable alert sounds"}
            >
              {sound ? <Volume2 size={17} /> : <VolumeX size={17} />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              aria-label={light ? "Dark mode" : "Light mode"}
            >
              {light ? <Moon size={17} /> : <Sun size={17} />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => go("Alerts")}
              aria-label="Open notifications"
            >
              <Bell size={18} />
            </Button>
          </div>
        </header>
        <main className="content">
          {current?.demo && (
            <div className="demo-banner">
              <div>
                <FlaskConical size={16} />
                <strong>Demo mode</strong>
                <span className="demo-description">· Simulated restaurant</span>
              </div>
              <div className="demo-actions">
                <select
                  aria-label="Preview demo role"
                  value={role}
                  disabled={busy}
                  onChange={(event) => void changeDemoRole(event.target.value)}
                >
                  {[
                    "owner",
                    "manager",
                    "waiter",
                    "cleaner",
                    "receptionist",
                  ].map((roleOption) => (
                    <option value={roleOption} key={roleOption}>
                      {roleLabels[roleOption]}
                    </option>
                  ))}
                </select>
                {manager && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setError("");
                      setDialog("simulate");
                    }}
                  >
                    <FlaskConical size={13} />
                    Simulate event
                  </Button>
                )}
              </div>
            </div>
          )}
          <div className="heading">
            <div>
              <h1>{view === "Overview" ? "Operations overview" : view}</h1>
              <p>
                {view === "Overview"
                  ? `Live service and floor activity for ${current?.name || "this branch"}.`
                  : descriptions[view]}
              </p>
            </div>
            <div className="inline">
              <span className={"live" + (live ? "" : " offline")}>
                {live ? "Live" : "Polling"}
              </span>
              {saved && (
                <span role="status" className="tag">
                  Saved
                </span>
              )}
            </div>
          </div>
          {!dialog && !selected && <ErrorBox message={error} />}
          {!s ? (
            <div className="notice" role="status">
              Loading branch data…
            </div>
          ) : (
            <>
              {view === "Overview" && (
                <Dashboard
                  snapshot={s}
                  time={time}
                  analytics={analytics}
                  go={go}
                  floor={floor}
                />
              )}
              {view === "Floor plan" && floor}
              {view === "Waiting list" && front && (
                <QueueView
                  s={s}
                  time={time}
                  open={setDialog}
                  mutate={mutate}
                  busy={busy}
                />
              )}
              {view === "Staff tasks" && (
                <TaskView
                  s={s}
                  time={time}
                  manager={manager}
                  open={setDialog}
                  mutate={mutate}
                  busy={busy}
                />
              )}
              {view === "Alerts" && (
                <AlertsView
                  s={s}
                  time={time}
                  mutate={mutate}
                  busy={busy}
                  manager={manager}
                  onBranch={changeBranch}
                />
              )}
              {view === "Reservations" && front && (
                <ReservationsView s={s} open={setDialog} />
              )}
              {view === "Staff" && manager && (
                <StaffView s={s} open={setDialog} />
              )}
              {view === "Cameras" && manager && (
                <CamerasView key={base} s={s} base={base} onRefresh={refresh} />
              )}
              {view === "Analytics" && manager && (
                <AnalyticsView key={base} base={base} />
              )}
              {view === "Reports" && manager && (
                <ReportsView key={base} base={base} />
              )}
              {view === "AI assistant" && manager && (
                <AssistantView key={base} base={base} />
              )}
              {view === "Settings" && manager && (
                <SettingsView
                  key={base}
                  s={s}
                  base={base}
                  mutate={mutate}
                  busy={busy}
                  open={setDialog}
                />
              )}
              {selected && (
                <TableDrawer
                  key={selected.id}
                  s={s}
                  table={selected}
                  time={time}
                  onClose={() => {
                    setTableId(null);
                    setError("");
                  }}
                  mutate={mutate}
                  busy={busy}
                >
                  <ErrorBox message={error} />
                </TableDrawer>
              )}
              {dialog && (
                <WorkflowDialog
                  kind={dialog}
                  s={s}
                  close={() => {
                    setError("");
                    setDialog("");
                  }}
                  busy={busy}
                  mutate={mutate}
                  onBranch={() => void loadUser()}
                  error={error}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
