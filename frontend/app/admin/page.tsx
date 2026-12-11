"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Brand } from "@/components/brand";
import { ErrorBox, Empty } from "@/components/common";
import { api } from "@/lib/api";

type Data = {
  restaurants: {
    name: string;
    demo: boolean;
    plan: string;
    status: string;
    branches: number;
  }[];
  requests: {
    id: number;
    restaurant: string;
    email: string;
    created_at: string;
  }[];
};
export default function Admin() {
  const [data, setData] = useState<Data | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    api<Data>("/admin")
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);
  return (
    <main className="content">
      <div className="heading">
        <Brand />
        <Link href="/operations">Back to operations</Link>
      </div>
      <h1>Platform administration</h1>
      <ErrorBox message={error} />
      {data ? (
        <div className="chart-grid">
          <section className="panel report-text">
            <h2>Recent restaurants</h2>
            {data.restaurants.map((row, i) => (
              <div className="list-row" key={i}>
                <div className="grow">
                  <strong>{row.name}</strong>
                  <small>
                    {row.branches} branches · {row.demo ? "Demo" : row.plan}
                  </small>
                </div>
                <span className="tag">{row.status}</span>
              </div>
            ))}
          </section>
          <section className="panel report-text">
            <h2>Demo requests</h2>
            {data.requests.length ? (
              data.requests.map((row) => (
                <div className="list-row" key={row.id}>
                  <div>
                    <strong>{row.restaurant}</strong>
                    <small>
                      {row.email} ·{" "}
                      {new Date(row.created_at).toLocaleDateString()}
                    </small>
                  </div>
                </div>
              ))
            ) : (
              <Empty>No demo requests yet.</Empty>
            )}
          </section>
        </div>
      ) : (
        !error && <p>Loading administration…</p>
      )}
    </main>
  );
}
