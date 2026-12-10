# DinePilot AI

Your restaurant’s AI co-pilot. DinePilot gives restaurant teams a live floor plan, QR waitlist, documented service interactions, cleaning tasks, alerts and branch analytics.

## Try the demo

Open **Try interactive demo** on the landing page or go to `/demo`. A new browser session gets its own simulated restaurant with 20 tables, a seeded waitlist, staff records and historical seating and payment events. Use **Simulate event** or select a table to work through an arrival, staff interaction, departure and cleaning confirmation. Open **Waiting list → QR link** to exercise the guest flow in a second browser session. On a private Cloud preview the guest also needs access to that preview. A public HTTPS deployment is required for customers to use the QR code.

## Run with Docker Compose

Requirements are Docker with Compose v2 and an available port 3000.

```sh
cp .env.example .env
# Edit POSTGRES_PASSWORD. Use a long URL-safe password or percent encode it in DATABASE_URL.
docker compose up --build
```

Visit `http://localhost:3000`. Compose starts PostgreSQL, applies Alembic migrations, and then launches the API, scheduled worker and frontend. The API and database stay on the Compose network. Only the web port is published. On corporate networks, BuildKit can mount a trusted registry CA as the optional `registry_ca` build secret for both image builds.

## Run without Docker

Requires Python 3.12, Node 24 and npm. SQLite is the default for local development. Set `DATABASE_URL` to a PostgreSQL URL using the `postgresql+psycopg://` driver to use Postgres.

```sh
python -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt -r edge/requirements.txt
cd frontend
npm ci
cd ..
```

Run these in separate terminals from the repository root.

```sh
(cd backend && ../.venv/bin/alembic upgrade head && PYTHONPATH=.. ../.venv/bin/uvicorn app.main:app --port 8100)
(cd backend && ../.venv/bin/python -m app.worker)
(cd frontend && API_INTERNAL_URL=http://127.0.0.1:8100 npm run dev)
```

Create additional branches in **Settings**. Branch managers can add staff scoped to a branch. Configure SMTP with STARTTLS for password reset. The API supports a development reset token with `DEV_RESET_TOKENS=1`; use it only when developing locally.

## Local camera processing

1. Create a restaurant and add tables. In **Cameras**, register each camera. Copy its one-time agent token to the restaurant computer.
2. Capture a short clip from the intended camera angle. In **Calibrate and test a camera**, open the clip, pause at a clear frame, draw a polygon around the area where a person’s feet would be visible at the table and save it against the table. Inspect overlapping regions so a single person is unlikely to register at both tables. Basic confidence calibration still requires real footage and manual comparison.
3. **Evaluate uploaded clip** samples up to 20 seconds of a video under 40 MB and reports how many sampled frames contain detected people in configured regions. Use the local agent with a file for local sample inference if you prefer to keep footage on-site. Upload evaluation explicitly transfers a clip to the server temporarily.
4. Install `edge/requirements.txt` on the restaurant computer and set these environment variables using a restricted environment file or service manager. Keep RTSP credentials and the agent token out of command history, source control and logs.

```sh
export DINEPILOT_URL=https://your-dinepilot-host.example
export DINEPILOT_AGENT_TOKEN=your-camera-agent-token
export DINEPILOT_VIDEO_SOURCE='rtsp://camera-user:camera-password@camera-ip:554/path'
python -m edge.agent
```

5. Save camera confidence and entry/exit timings, verify the agent appears online, then enable **Apply live occupancy observations**. The agent reads frames without audio and posts region scores; the backend never receives the RTSP URL, frames or camera credentials in the live workflow.

The default pretrained detector is OpenCV’s HOG people detector. The agent also accepts raw-output COCO YOLOX ONNX models compatible with the decoding contract in [edge/detector.py](edge/detector.py). YOLOX is Apache-2.0 licensed at [Megvii-BaseDetection/YOLOX](https://github.com/Megvii-BaseDetection/YOLOX). Supply a weight artifact with documented usage rights via `DINEPILOT_ONNX_MODEL` and set `DINEPILOT_MODEL_SIZE` if it differs from 640. HOG works best with visible upright people and is a weak fit for occluded, seated or overhead views. Evaluate on representative footage before enabling automatic updates.

Observation gaps reset hysteresis. Positive evidence from one active camera can open a session. All active cameras mapped to a table must report sustained vacancy to close it. A blocked or disconnected view does not imply vacancy. Cameras never confirm a greeting, servicing or cleaning. Staff confirm cleaning before a table returns to the available pool.

## Deploy to a cloud service

- Provision PostgreSQL, persistent backups and a one-time migration job running `alembic upgrade head`. Use the Dockerfiles for API and web services and run one separate `python -m app.worker` scheduler.
- Terminate HTTPS at the ingress, forward WebSocket upgrades and configure the web build’s `API_INTERNAL_URL` as the private API URL. Set `PUBLIC_URL` to the canonical public origin and `SECURE_COOKIES=1`. Expose only the web ingress.
- Configure a Fernet key to enable encrypted guest phone collection. The worker removes historic guest identifiers and branch audit records based on the retention setting. Operational aggregates and archived reports are retained. Configure backups and deletion policies to match your obligations.
- Keep camera and provider tokens in secrets management. Only aggregate statistics and the current question are sent to a configured AI provider. With no key, the assistant uses rule-based insights. If you enable video uploads, enforce an upload limit at ingress and provide enough temporary disk space.
- Add deployment-specific shared rate limits, monitoring, backup restore checks and isolation for processing untrusted video before public production use. Apply local camera-analytics disclosures and train staff on manual confirmation.

## Validation

```sh
.venv/bin/pytest -q tests/test_operations.py
(cd frontend && npm run typecheck && npm run build)
# Install Chromium via Playwright if your system does not provide it.
.venv/bin/python tests/browser_smoke.py
```

The browser checks use separate desktop, mobile, guest and real onboarding contexts. They create records, so point them at a development instance. Set `DINEPILOT_TEST_URL` to change the origin.

## Delivery scope

- Implemented workflows include sign-up, password reset with configured mail, branch permissions, floor editing, manual table events, demo simulation, QR waitlists, recommendations, staff tasks, real-time alerts, agent integration, uploaded clip evaluation, branch analytics and CSV export, reports, availability estimates and the restaurant assistant.
- Payments, delivery and POS are integration work. Plan preferences are saved locally; checkout, payment webhooks, automatic receipts, SMS/WhatsApp sending, scheduled report delivery and POS sync need provider credentials and further integration. A demo request is stored for follow-up; it does not book a calendar appointment.
- Test real cameras and representative clips during rollout. Presence-based detection cannot identify guests or distinguish all staff activity, occlusions and seating angles. Single-process local rate limits are suitable for development. Alert views are branch-specific and reports can compare authorized branches.

See the [architecture and phased development plan](docs/architecture.md).

Use the demo role picker to exercise the same branch access controls as restaurant staff. Platform administrator privileges can be granted from a trusted deployment shell with `python -m app.admin EMAIL`. Owners and managers can record an already-paid bill against an open table session. This records a total in analytics and does not charge a customer. Provider contracts for Stripe, Razorpay, WhatsApp, SMS and report delivery are in [integrations.py](backend/app/integrations.py).
