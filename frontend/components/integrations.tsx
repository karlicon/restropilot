"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ErrorBox, Field } from "./common";
import { Button } from "./ui/button";

type Checkout = {
  reference: string;
  provider: string;
  state: string;
  plan: string;
  url: string | null;
};
type Billing = {
  plan: string;
  status: string;
  providers: Record<string, string[]>;
  checkout: Checkout | null;
};
type Preferences = {
  daily: boolean;
  weekly: boolean;
  email_reports: boolean;
  whatsapp: boolean;
  phone_enabled: boolean;
  email_available: boolean;
  whatsapp_available: boolean;
  mode: string;
  history: {
    id: number;
    event: string;
    channel: string;
    status: string;
    created_at: string;
  }[];
};
const providers: Record<string, string> = {
  simulator: "Local checkout simulator",
  stripe: "Stripe test checkout",
  razorpay: "Razorpay test checkout",
};

export function BillingPanel({ base }: { base: string }) {
  const [billing, setBilling] = useState<Billing | null>(null),
    [plan, setPlan] = useState("starter"),
    [provider, setProvider] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api<Billing>(base + "/billing")
      .then((result) => {
        if (active) {
          setBilling(result);
          setPlan(result.plan);
          setError("");
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [base]);
  async function act(path: string, body: object) {
    setError("");
    setBusy(true);
    try {
      await api(base + path, body);
      setBilling(await api<Billing>(base + "/billing"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const channels = billing?.providers[plan] || [];
  const selected = channels.includes(provider) ? provider : channels[0];
  const session = billing?.checkout;
  return (
    <section className="panel form-panel stack">
      <h2>Subscription checkout</h2>
      <ErrorBox message={error} />
      {!billing ? (
        <p>Loading subscription…</p>
      ) : (
        <>
          <p>
            Current plan · <strong>{billing.plan}</strong> ·{" "}
            {billing.status.replaceAll("_", " ")}
          </p>
          {session ? (
            <div className="stack">
              <p>
                {providers[session.provider]} · {session.plan} ·{" "}
                <strong>{session.state.replace("_", " ")}</strong>
              </p>
              {session.url && (
                <Button asChild>
                  <a href={session.url} rel="noreferrer">
                    Open hosted test checkout
                  </a>
                </Button>
              )}
              {session.provider === "simulator" && (
                <div className="inline">
                  {session.state === "pending" && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        void act(
                          "/billing/" + session.reference + "/simulate",
                          { action: "confirm" },
                        )
                      }
                    >
                      Confirm test subscription
                    </Button>
                  )}
                  <Button
                    disabled={busy}
                    variant="outline"
                    onClick={() =>
                      void act("/billing/" + session.reference + "/simulate", {
                        action: "cancel",
                      })
                    }
                  >
                    Cancel test subscription
                  </Button>
                </div>
              )}
              {session.provider !== "simulator" &&
                ["pending", "active", "past_due", "paused"].includes(
                  session.state,
                ) && (
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      void act("/billing/" + session.reference + "/cancel", {})
                    }
                  >
                    Cancel hosted test subscription
                  </Button>
                )}
              {session.state === "review" && (
                <p className="muted">
                  Provider confirmation is pending. Reference{" "}
                  {session.reference}.
                </p>
              )}
            </div>
          ) : (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                if (selected)
                  void act("/billing/checkout", { plan, provider: selected });
              }}
            >
              <Field label="Checkout plan">
                <select value={plan} onChange={(e) => setPlan(e.target.value)}>
                  {Object.keys(billing.providers).map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </Field>
              {channels.length > 0 ? (
                <Field label="Sandbox provider">
                  <select
                    value={selected}
                    onChange={(e) => setProvider(e.target.value)}
                  >
                    {channels.map((c) => (
                      <option key={c} value={c}>
                        {providers[c]}
                      </option>
                    ))}
                  </select>
                </Field>
              ) : (
                <small>
                  Configure a test provider and monthly plan ID to enable
                  checkout.
                </small>
              )}
              <Button disabled={busy || !selected}>
                Start sandbox checkout
              </Button>
            </form>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => {
              api<Billing>(base + "/billing")
                .then(setBilling)
                .catch((e) => setError(e.message));
            }}
          >
            Refresh billing status
          </Button>
        </>
      )}
    </section>
  );
}

export function DeliveryPanel({ base }: { base: string }) {
  const [preferences, setPreferences] = useState<Preferences | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [saved, setSaved] = useState(false);
  useEffect(() => {
    let active = true;
    api<Preferences>(base + "/delivery")
      .then((result) => {
        if (active) setPreferences(result);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [base]);
  return (
    <section className="panel form-panel stack">
      <h2>Management report delivery</h2>
      <ErrorBox message={error} />
      {preferences && (
        <>
          <p className="muted">
            {preferences.mode === "live"
              ? "Send completed reports through the configured providers."
              : "Preview mode records scheduled deliveries locally."}
          </p>
          <form
            className="stack"
            onSubmit={async (e) => {
              e.preventDefault();
              const d = new FormData(e.currentTarget);
              setBusy(true);
              setError("");
              setSaved(false);
              try {
                setPreferences(
                  await api<Preferences>(
                    base + "/delivery",
                    {
                      daily: d.has("daily"),
                      weekly: d.has("weekly"),
                      email_reports: d.has("email"),
                      whatsapp: d.has("whatsapp"),
                      phone: d.get("phone") || null,
                      phone_consent: d.has("consent"),
                    },
                    "PUT",
                  ),
                );
                setSaved(true);
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <div className="inline">
              <label className="check">
                <input
                  type="checkbox"
                  name="daily"
                  defaultChecked={preferences.daily}
                />
                Daily
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  name="weekly"
                  defaultChecked={preferences.weekly}
                />
                Weekly
              </label>
            </div>
            <label className="check">
              <input
                type="checkbox"
                name="email"
                defaultChecked={preferences.email_reports}
                disabled={!preferences.email_available}
              />
              Email reports to my account
            </label>
            {preferences.phone_enabled && preferences.whatsapp_available && (
              <>
                <label className="check">
                  <input
                    type="checkbox"
                    name="whatsapp"
                    defaultChecked={preferences.whatsapp}
                  />
                  WhatsApp reports
                </label>
                <Field label="My WhatsApp number">
                  <input
                    type="tel"
                    name="phone"
                    placeholder={
                      preferences.whatsapp
                        ? "Saved number · enter to change"
                        : "+country code and number"
                    }
                  />
                </Field>
                <label className="check">
                  <input type="checkbox" name="consent" />I agree to receive
                  these reports at the number entered.
                </label>
              </>
            )}
            <Button disabled={busy}>Save delivery preferences</Button>
            {saved && (
              <small role="status">Report delivery preferences saved.</small>
            )}
          </form>
          <div className="inline">
            <h3>Recent deliveries</h3>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                api<Preferences>(base + "/delivery")
                  .then(setPreferences)
                  .catch((e) => setError(e.message));
              }}
            >
              Refresh
            </Button>
          </div>
          {preferences.history.length ? (
            preferences.history.map((job) => (
              <div key={job.id} className="list-row">
                <div className="grow">
                  <strong>{job.event}</strong>
                  <small>
                    {job.channel} · {new Date(job.created_at).toLocaleString()}
                  </small>
                </div>
                <span className="tag">{job.status}</span>
              </div>
            ))
          ) : (
            <small>
              Deliveries appear here when a report closes or a guest requests a
              table-ready message.
            </small>
          )}
        </>
      )}
    </section>
  );
}
