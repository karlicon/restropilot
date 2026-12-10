"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Brand } from "@/components/brand";
import { ErrorBox, Field } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

function Auth() {
  const query = useSearchParams();
  const [mode, setMode] = useState(
    query.get("reset")
      ? "reset"
      : query.get("mode") === "register"
        ? "register"
        : "login",
  );
  const [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const title =
    mode === "login"
      ? "Sign in to DinePilot"
      : mode === "register"
        ? "Create your account"
        : mode === "request"
          ? "Request a password reset"
          : "Choose a new password";
  function switchMode(next: string) {
    setMode(next);
    setNotice("");
    setError("");
  }
  return (
    <main className="auth-page">
      <Brand />
      <div className="panel auth-card">
        <h1>{title}</h1>
        <p className="muted">Your restaurant’s AI co-pilot.</p>
        <form
          className="stack"
          onSubmit={async (event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            setError("");
            setNotice("");
            setBusy(true);
            try {
              if (mode === "request") {
                const result = await api<{ development_token?: string }>(
                  "/auth/reset-request",
                  { email: data.get("email") },
                );
                setNotice(
                  result.development_token
                    ? "Development reset token: " + result.development_token
                    : "If the email is registered, a reset link will be sent when email delivery is configured.",
                );
              } else if (mode === "reset") {
                await api("/auth/reset", {
                  token: data.get("token"),
                  password: data.get("password"),
                });
                switchMode("login");
                setNotice("Password updated. Sign in with your new password.");
              } else {
                await api("/auth/" + mode, {
                  email: data.get("email"),
                  password: data.get("password"),
                  ...(mode === "register" ? { name: data.get("name") } : {}),
                });
                location.href = "/operations";
              }
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          {mode === "register" && (
            <Field label="Name">
              <input name="name" autoComplete="name" required maxLength={100} />
            </Field>
          )}
          {mode !== "reset" && (
            <Field label="Email">
              <input
                name="email"
                type="email"
                autoComplete="email"
                required
                maxLength={254}
              />
            </Field>
          )}
          {mode === "reset" && (
            <Field label="Reset token">
              <input
                name="token"
                defaultValue={query.get("reset") || ""}
                required
              />
            </Field>
          )}
          {mode !== "request" && (
            <Field label={mode === "reset" ? "New password" : "Password"}>
              <input
                name="password"
                type="password"
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                minLength={mode === "login" ? 1 : 10}
                maxLength={128}
                required
              />
            </Field>
          )}
          <ErrorBox message={error} />
          {notice && (
            <div className="notice" role="status">
              {notice}
            </div>
          )}
          <Button disabled={busy}>
            {busy
              ? "Working…"
              : mode === "register"
                ? "Create account"
                : mode === "request"
                  ? "Send reset link"
                  : mode === "reset"
                    ? "Update password"
                    : "Sign in"}
          </Button>
        </form>
        {mode === "login" ? (
          <>
            <button className="switch" onClick={() => switchMode("request")}>
              Forgot your password?
            </button>
            <button className="switch" onClick={() => switchMode("register")}>
              Create an account
            </button>
          </>
        ) : (
          <button className="switch" onClick={() => switchMode("login")}>
            Back to sign in
          </button>
        )}
        <Link className="switch" href="/demo">
          Try the interactive demo
        </Link>
      </div>
    </main>
  );
}
export default function LoginPage() {
  return (
    <Suspense fallback={<main className="auth-page">Loading sign in…</main>}>
      <Auth />
    </Suspense>
  );
}
