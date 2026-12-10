"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowRight,
  Armchair,
  BarChart3,
  Camera,
  Check,
  ClipboardList,
  Radio,
  ScanLine,
  ShieldCheck,
  Sparkles,
  Timer,
  UsersRound,
} from "lucide-react";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { ErrorBox, Field, Modal } from "@/components/common";
import { api } from "@/lib/api";

const features = [
  {
    icon: ScanLine,
    title: "Live floor monitoring",
    description:
      "See available, occupied and cleaning tables on a single interactive map.",
  },
  {
    icon: UsersRound,
    title: "Digital waiting list",
    description:
      "Give guests a QR code and give reception a queue with seating recommendations.",
  },
  {
    icon: ClipboardList,
    title: "Staff task management",
    description:
      "Route floor resets to your team and track who has confirmed them.",
  },
  {
    icon: BarChart3,
    title: "Branch analytics",
    description:
      "Review recorded wait times, seating trends and table turnover.",
  },
  {
    icon: Camera,
    title: "Local camera processing",
    description:
      "Connect compatible IP cameras with an agent that runs inside your restaurant.",
  },
  {
    icon: Sparkles,
    title: "Restaurant assistant",
    description:
      "Ask questions using your branch’s recorded activity and historical trends.",
  },
];
const questions = [
  [
    "Do I need to replace my CCTV cameras?",
    "Compatible network cameras with RTSP can be connected through a local processing agent. You can also try the platform without a camera in the interactive demo.",
  ],
  [
    "Does DinePilot use facial recognition?",
    "DinePilot estimates presence inside table regions. It does not identify people, record audio or verify that service was completed.",
  ],
  [
    "What happens when guests leave?",
    "Sustained vacancy can create a cleaning task. Staff confirm the reset before DinePilot marks the table available.",
  ],
  [
    "Can I manage multiple branches?",
    "Yes. A restaurant owner can switch between locations, assign branch-scoped staff and compare operating metrics.",
  ],
];
type Plan = {
  id: string;
  name: string;
  price: number | null;
  description: string;
};
const initial = [
  "occupied",
  "available",
  "cleaning",
  "occupied",
  "reserved",
  "available",
  "occupied",
  "available",
  "occupied",
  "available",
  "cleaning",
  "occupied",
];

export default function Home() {
  const [show, setShow] = useState(false),
    [sent, setSent] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [plans, setPlans] = useState<Plan[]>([]);
  const [states, setStates] = useState(initial),
    [selected, setSelected] = useState(1);
  useEffect(() => {
    api<Plan[]>("/plans")
      .then(setPlans)
      .catch(() => setPlans([]));
  }, []);
  const current = states[selected],
    next =
      current === "available"
        ? "occupied"
        : current === "occupied"
          ? "cleaning"
          : "available";
  return (
    <main className="landing">
      <header className="landing-nav">
        <div className="landing-frame inline">
          <Brand />
          <nav className="landing-links" aria-label="Site navigation">
            <a href="#product">Product</a>
            <a href="#workflow">How it works</a>
            <a href="#pricing">Pricing</a>
          </nav>
          <div className="landing-cta">
            <Button asChild variant="ghost">
              <Link href="/login">Sign in</Link>
            </Button>
            <Button asChild>
              <Link href="/login?mode=register">
                Start free trial <ArrowRight size={15} />
              </Link>
            </Button>
          </div>
        </div>
      </header>
      <div className="landing-frame hero">
        <div className="hero-content">
          <div className="hero-kicker">
            <ScanLine size={15} /> YOUR RESTAURANT’S AI CO-PILOT
          </div>
          <h1>
            Turn your existing restaurant cameras into an{" "}
            <em>AI-powered management system.</em>
          </h1>
          <p>
            See your dining room in real time, seat guests faster, and keep your
            team on top of every table.
          </p>
          <div className="inline">
            <Button asChild>
              <Link href="/demo">
                Try interactive demo <ArrowRight size={16} />
              </Link>
            </Button>
            <Button
              variant="outline"
              onClick={() => {
                setShow(true);
                setSent(false);
                setError("");
              }}
            >
              Book a demo
            </Button>
          </div>
          <div className="hero-trust">
            <ShieldCheck size={16} /> Local processing supported <span>·</span>{" "}
            No facial recognition
          </div>
        </div>
        <section
          className="panel hero-product"
          aria-label="Interactive floor plan sample"
        >
          <div className="hero-product-top">
            <div className="inline">
              <span className="metric-icon blue">
                <ScanLine size={17} />
              </span>
              <div>
                <strong>Live floor plan</strong>
                <small>Interactive example</small>
              </div>
            </div>
            <span className="live">Simulated</span>
          </div>
          <div className="mini-metrics">
            <div>
              <small>Available</small>
              <strong className="green">
                {states.filter((s) => s === "available").length}
              </strong>
            </div>
            <div>
              <small>Occupied</small>
              <strong className="red">
                {states.filter((s) => s === "occupied").length}
              </strong>
            </div>
            <div>
              <small>Needs cleaning</small>
              <strong className="yellow">
                {states.filter((s) => s === "cleaning").length}
              </strong>
            </div>
          </div>
          <div className="mini-floor">
            {states.map((state, index) => (
              <button
                key={index}
                aria-label={"Sample table " + (index + 1) + " " + state}
                aria-pressed={selected === index}
                className={state + (selected === index ? " chosen" : "")}
                onClick={() => setSelected(index)}
              >
                <strong>T{String(index + 1).padStart(2, "0")}</strong>
                <small>{[2, 4, 4, 6][index % 4]} seats</small>
              </button>
            ))}
          </div>
          <div className="hero-product-foot">
            <span>
              <i className={"dot " + current} /> Table {selected + 1} ·{" "}
              {current === "cleaning" ? "needs cleaning" : current}
            </span>
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                setStates((previous) =>
                  previous.map((s, i) => (i === selected ? next : s)),
                )
              }
            >
              {next === "occupied"
                ? "Simulate arrival"
                : next === "cleaning"
                  ? "Simulate departure"
                  : "Release table"}{" "}
              <ArrowRight size={13} />
            </Button>
          </div>
        </section>
      </div>
      <div className="landing-frame landing-strip">
        <span>
          <Radio size={16} /> Live table status
        </span>
        <span>
          <Armchair size={16} /> Faster seating decisions
        </span>
        <span>
          <Timer size={16} /> Visible reset times
        </span>
        <a href="#product" aria-label="Explore product">
          <ArrowDown size={16} />
        </a>
      </div>
      <section id="product" className="landing-frame marketing-section">
        <div className="hero-kicker">PRODUCT</div>
        <h2>Run service from one place.</h2>
        <p>
          Give reception, servers, cleaners and managers a shared view of what
          needs attention.
        </p>
        <div className="feature-grid">
          {features.map(({ icon: Icon, title, description }) => (
            <article className="panel feature" key={title}>
              <span className="metric-icon blue">
                <Icon size={16} />
              </span>
              <h3>{title}</h3>
              <p>{description}</p>
            </article>
          ))}
        </div>
      </section>
      <section id="workflow" className="landing-frame marketing-section">
        <div className="hero-kicker">HOW IT WORKS</div>
        <h2>Set up a floor. Keep it moving.</h2>
        <div className="feature-grid">
          <article className="panel feature">
            <Camera size={19} />
            <h3>Connect your cameras</h3>
            <p>
              Register a camera and run the agent on the restaurant network.
            </p>
          </article>
          <article className="panel feature">
            <ScanLine size={19} />
            <h3>Map seating regions</h3>
            <p>
              Draw each table’s seating region and evaluate a clip before
              activating live updates.
            </p>
          </article>
          <article className="panel feature">
            <Check size={19} />
            <h3>Confirm floor changes</h3>
            <p>
              Use the shared floor plan to seat parties, record service and
              confirm cleaning.
            </p>
          </article>
        </div>
      </section>
      <section id="pricing" className="landing-frame marketing-section">
        <div className="hero-kicker">PRICING</div>
        <h2>Plans for your restaurant.</h2>
        <div className="plan-grid">
          {plans.map((p) => (
            <article className="panel feature" key={p.id}>
              <h3>{p.name}</h3>
              <strong className="price">
                {p.price === null
                  ? "Custom"
                  : "₹" + p.price.toLocaleString("en-IN")}{" "}
                {p.price !== null && <small>/ month</small>}
              </strong>
              <p>{p.description}</p>
              <Button
                asChild
                variant={p.id === "professional" ? "default" : "outline"}
              >
                <Link href="/login?mode=register">Start free trial</Link>
              </Button>
            </article>
          ))}
        </div>
        {!plans.length && (
          <p className="muted">Pricing is temporarily unavailable.</p>
        )}
      </section>
      <section className="landing-frame marketing-section faq">
        <div className="hero-kicker">FAQ</div>
        <h2>Frequently asked questions</h2>
        {questions.map(([q, a]) => (
          <details key={q}>
            <summary>{q}</summary>
            <p>{a}</p>
          </details>
        ))}
      </section>
      <footer className="landing-frame landing-footer">
        <Brand />
        <span>Your restaurant’s AI co-pilot.</span>
        <Link href="/demo">
          Explore the demo <ArrowRight size={14} />
        </Link>
      </footer>
      {show && (
        <Modal title="Book a DinePilot demo" onClose={() => setShow(false)}>
          {sent ? (
            <p>
              Demo request saved. Your restaurant and work email have been
              recorded.
            </p>
          ) : (
            <form
              className="stack"
              onSubmit={async (event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                setBusy(true);
                setError("");
                try {
                  await api("/demo-request", {
                    restaurant: form.get("name"),
                    email: form.get("email"),
                  });
                  setSent(true);
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Field label="Restaurant name">
                <input name="name" required maxLength={100} />
              </Field>
              <Field label="Work email">
                <input name="email" type="email" required maxLength={100} />
              </Field>
              <ErrorBox message={error} />
              <Button disabled={busy}>Request demo</Button>
            </form>
          )}
        </Modal>
      )}
    </main>
  );
}
