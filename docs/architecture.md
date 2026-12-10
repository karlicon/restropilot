# DinePilot AI architecture and development plan

1. Build the tenant-scoped operations loop. Persist identities, memberships, branches, tables, queue tickets, sessions, tasks and alerts. Ship a demo tenant per visitor and exercise arrival → departure → cleaning → ready in a browser.
2. Add camera registration and region calibration. Run person detection inside the restaurant. Accept authenticated region observations and apply occupancy hysteresis in the API. Evaluate uploads before enabling a live stream.
3. Derive analytics, predictions and opportunity estimates from persisted events. Use the same aggregates for exports, management reports and the assistant.
4. Add subscription management and provider integrations. Enable real delivery and payments only after configuration and sandbox validation.

## Boundaries

Next.js serves the landing page, operations console and guest queue. FastAPI owns permissions and state transitions. The gateway forwards `/api` over the same origin. PostgreSQL stores operational data. SQLite supports single-machine development. Alembic applies schema changes before deployment. Signed-in clients receive branch change notifications over WebSockets and reload authorized snapshots.

A restaurant is the isolation boundary. Branch memberships further scope staff access. Demo sessions create independent tenants with simulated events. Guest tickets use opaque public identifiers. Authentication uses opaque, revocable session tokens in HttpOnly cookies and hashed passwords.

The camera agent runs on the restaurant network. It keeps RTSP credentials and video local, uses normalized polygons, and emits region presence instead of publishing frames. Only sustained presence can start a session. Vacating a table requests cleaning and a staff member confirms readiness. Staff interactions are explicit actions. Camera loss must never imply vacancy.
