"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Brand } from "@/components/brand";
import { ErrorBox, Field } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Guest = {
  name: string;
  branch: string;
  demo: boolean;
  phone_enabled: boolean;
  channels: string[];
  delivery_mode: string;
};
type Ticket = {
  position: number | null;
  estimate: number[] | null;
  status: string;
  party: number;
};
export default function GuestPage() {
  const { key } = useParams<{ key: string }>();
  const [guest, setGuest] = useState<Guest | null>(null),
    [ticket, setTicket] = useState(""),
    [state, setState] = useState<Ticket | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const path = "/guest/" + key;
  useEffect(() => {
    api<Guest>(path)
      .then(setGuest)
      .catch((e) => setError(e.message));
    setTicket(localStorage.getItem("dinepilot-ticket-" + key) || "");
  }, [key, path]);
  useEffect(() => {
    if (!ticket) return;
    let active = true;
    const refresh = () =>
      api<Ticket>(path + "/" + ticket)
        .then((result) => {
          if (active) {
            setState(result);
            setError("");
          }
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    void refresh();
    const poll = window.setInterval(() => void refresh(), 6000);
    return () => {
      active = false;
      window.clearInterval(poll);
    };
  }, [path, ticket]);
  return (
    <main className="auth-page">
      <Brand />
      <div className="panel auth-card">
        <h1>{guest?.name || "Restaurant waitlist"}</h1>
        {guest && (
          <p className="muted">
            {guest.branch}
            {guest.demo ? " · Simulated restaurant" : ""}
          </p>
        )}
        <ErrorBox message={error} />
        {ticket ? (
          state ? (
            <div className="stack" style={{ marginTop: 12 }}>
              <div className="notice" role="status">
                {state.status === "ready"
                  ? "Your table is ready. Please see reception."
                  : state.status === "seated"
                    ? "Your party has been seated."
                    : state.status === "cancelled"
                      ? "Your ticket has been cancelled."
                      : "You’re on the waiting list."}
              </div>
              {state.position !== null && (
                <>
                  <div className="detail-grid">
                    <div>
                      <small>Queue position</small>
                      <strong>{state.position}</strong>
                    </div>
                    <div>
                      <small>Estimated wait</small>
                      <strong>
                        {state.estimate
                          ? state.estimate.join("–") + " min"
                          : "Unavailable"}
                      </strong>
                    </div>
                  </div>
                  <Button
                    variant="danger"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await api(path + "/" + ticket, undefined, "DELETE");
                        setState(await api<Ticket>(path + "/" + ticket));
                      } catch (e) {
                        setError((e as Error).message);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Cancel waiting
                  </Button>
                </>
              )}
              {state.position === null && (
                <Button
                  variant="outline"
                  onClick={() => {
                    setTicket("");
                    setState(null);
                    localStorage.removeItem("dinepilot-ticket-" + key);
                  }}
                >
                  Back to waitlist
                </Button>
              )}
            </div>
          ) : (
            <p className="muted">Loading your ticket…</p>
          )
        ) : (
          guest && (
            <form
              className="stack"
              onSubmit={async (event) => {
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                setBusy(true);
                setError("");
                try {
                  const result = await api<{ ticket: string }>(path, {
                    name: data.get("name"),
                    party: Number(data.get("party")),
                    phone: data.get("phone") || null,
                    consent: data.has("consent"),
                    notification_channel: data.get("channel") || null,
                  });
                  localStorage.setItem(
                    "dinepilot-ticket-" + key,
                    result.ticket,
                  );
                  setTicket(result.ticket);
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Field label="Name or nickname">
                <input
                  name="name"
                  autoComplete="nickname"
                  required
                  maxLength={100}
                />
              </Field>
              <Field label="Party size">
                <input
                  name="party"
                  type="number"
                  min={1}
                  max={100}
                  defaultValue={2}
                  required
                />
              </Field>
              {guest.phone_enabled && (
                <>
                  <Field label="Mobile number (optional)">
                    <input
                      name="phone"
                      type="tel"
                      autoComplete="tel"
                      maxLength={32}
                    />
                  </Field>
                  <Field label="Table-ready notification (optional)"><select name="channel" defaultValue=""><option value="">No messages</option>{guest.channels.map(c=><option value={c} key={c}>{c==="sms"?"SMS":"WhatsApp"}{guest.delivery_mode==="preview"?" (preview)":""}</option>)}</select></Field>
                  <label className="check">
                    <input type="checkbox" name="consent" />I consent to the
                    restaurant storing my number with this ticket and sending the table-ready notification I select.
                  </label>
                </>
              )}
              <Button disabled={busy}>Join waiting list</Button>
            </form>
          )
        )}
      </div>
    </main>
  );
}
