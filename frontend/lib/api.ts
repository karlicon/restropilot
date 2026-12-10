export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
): Promise<T> {
  const response = await fetch("/api" + path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const details = payload?.detail;
    const message =
      typeof details === "string"
        ? details
        : Array.isArray(details)
          ? details.map((item) => item.msg).join(" ")
          : "Request failed. Try again.";
    throw Object.assign(new Error(message), { status: response.status });
  }
  return response.json();
}

export const currency = (amount: number | null) =>
  amount === null
    ? "—"
    : new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 0,
      }).format(amount / 100);
export const minutes = (amount: number | null) =>
  amount === null ? "—" : amount + " min";
export const age = (date: string | null, time = Date.now()) =>
  date
    ? Math.max(0, Math.floor((time - new Date(date).getTime()) / 60000))
    : null;
export const statusLabels: Record<string, string> = {
  available: "Available",
  occupied: "Occupied",
  cleaning: "Needs cleaning",
  reserved: "Reserved",
  attention: "Service attention",
  unknown: "Unknown",
};
export const roleLabels: Record<string, string> = {
  owner: "Restaurant owner",
  manager: "Branch manager",
  waiter: "Waiter",
  cleaner: "Cleaning staff",
  receptionist: "Receptionist",
  platform_admin: "Platform administrator",
};
