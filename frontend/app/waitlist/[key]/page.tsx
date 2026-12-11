"use client";
import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Brand } from "@/components/brand";
import { ErrorBox } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Restaurant = {
  name: string;
  demo: boolean;
  branches: { name: string; key: string }[];
};
export default function RestaurantWaitlist() {
  const { key } = useParams<{ key: string }>();
  const [data, setData] = useState<Restaurant | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    api<Restaurant>("/guest-restaurant/" + key)
      .then(setData)
      .catch((e) => setError(e.message));
  }, [key]);
  return (
    <main className="auth-page">
      <Brand />
      <section className="panel auth-card stack">
        <h1>{data?.name || "Restaurant waitlist"}</h1>
        <ErrorBox message={error} />
        {data ? (
          <>
            <p className="muted">
              Choose the branch you’re visiting.
              {data.demo ? " This is a simulated restaurant." : ""}
            </p>
            {data.branches.map((b) => (
              <Button asChild key={b.key}>
                <Link href={"/guest/" + b.key}>{b.name}</Link>
              </Button>
            ))}
          </>
        ) : (
          !error && <p>Loading branches…</p>
        )}
      </section>
    </main>
  );
}
