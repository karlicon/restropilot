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

Visit `http://localhost:3000`. Compose starts PostgreSQL, applies Alembic migrations at API startup, and serves the frontend when the API is healthy. The API runs the scheduler in this single-instance deployment. The API and database stay on the Compose network. Only the web port is published. On corporate networks, BuildKit can mount a trusted registry CA as the optional `registry_ca` build secret for both image builds.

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
.venv/bin/pytest -q tests
(cd frontend && npm run typecheck && npm run build)
# Install Chromium via Playwright if your system does not provide it.
.venv/bin/python tests/browser_smoke.py
```

The browser checks use separate desktop, mobile, guest and real onboarding contexts. They create records, so point them at a development instance. Set `DINEPILOT_TEST_URL` to change the origin.

## Subscription checkout

Open **Settings → Subscription checkout** as a restaurant owner. The demo includes a local checkout simulator. For a separate development restaurant, set `BILLING_SIMULATOR=1`. Confirm or cancel the test subscription to exercise the full state transition.

For a hosted sandbox checkout, configure the appropriate provider in `.env`. Provider plan IDs must match the displayed INR amount and monthly interval. Enterprise uses custom pricing.

| Provider | Credentials | Subscription configuration | Signed webhook endpoint |
| --- | --- | --- | --- |
| Stripe | Test secret key and endpoint signing secret | A recurring test price ID per paid plan | `/api/billing/webhooks/stripe` |
| Razorpay | Test key ID, secret and webhook secret | A monthly test plan ID per paid plan | `/api/billing/webhooks/razorpay` |

Register the endpoint at your public HTTPS origin. Subscribe Stripe to `customer.subscription.*`, `checkout.session.completed` and `checkout.session.expired`. Subscribe Razorpay to subscription lifecycle events. DinePilot verifies provider signatures, reconciles the referenced subscription using authenticated provider data, and records processed events. An ambiguous checkout creation is held for provider reconciliation. Use the checkout reference in subscription metadata or notes when reviewing the provider dashboard. Real-money checkout is outside this release.

## Notifications and reports

`DELIVERY_MODE=preview` records delivery decisions locally. Branch owners can opt into daily or weekly email or WhatsApp reports under **Settings → Management report delivery**. Guest QR signup offers optional table-ready SMS and WhatsApp notifications when encrypted phone collection is configured. Existing tickets require an explicit channel selection to receive messages. The outbox stores record references. The worker rechecks the ticket or report preferences before dispatch.

To enable external delivery, set `DELIVERY_MODE=live` and configure each desired channel.

- **Email** uses SMTP with STARTTLS and the registered account email. Password reset also uses the SMTP settings.
- **SMS** uses the official Twilio Messages API. Configure the account SID, auth token and approved sender.
- **WhatsApp** uses the official Meta Cloud API. Configure the API version, phone number ID, access token, language and approved templates. The ready template has one body variable for the branch name. The report template has three body variables for branch name, period and report text.
- **Phone encryption** uses a Fernet key in `PII_ENCRYPTION_KEY`. Generate one using `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` in a private terminal and provision it to the API and worker.
- **Delivery history** distinguishes preview, cancelled, accepted, configuration error, failed and uncertain outcomes. Accepted means the provider accepted the request. Ambiguous sends are held for review to avoid duplicate messages. Provider rejection and connection failures are covered by tests. Use a private development deployment for integration testing.

## Camera evaluation

Install the checksum-verified OpenCV Zoo YOLOX model with `python -m edge.fetch_model`, then set `DINEPILOT_ONNX_MODEL` to its absolute path on the agent. Mount the same weights read-only into the API container and set the path there for uploaded-clip evaluation. The installer pins the model SHA-256. The model is distributed under Apache 2.0. [OpenCV Zoo model and license](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox)

To score occupancy estimates, prepare a video, a JSON array of table regions and a CSV with `frame,region_id,occupied`. Frame numbers start at zero. Label each selected table-region observation as 1 or 0 from manual review. Run:

```sh
python -m edge.evaluate path/to/clip.mp4 path/to/regions.json path/to/labels.csv --confidence 0.55
```

The evaluator reports confusion counts, coverage, precision, recall and accuracy on observed samples. Example annotations are in `tests/fixtures/vision` for the OpenCV pedestrian sample `samples/data/vtest.avi` with SHA-256 `45cddc9490be69345cbdab64ca583be65987e864ca408038e648db99e10516cf`. Across eight manually labelled region observations from four frames, the verified YOLOX model matched eight and HOG matched six at 0.55. This outdoor fixture exercises the pipeline. Accuracy for seated diners, occlusions and each restaurant’s camera angle requires labelled footage from that location.

## Administration and operating scope

Platform administrator access can be granted from a trusted deployment shell using `python -m app.admin EMAIL`. The platform console at `/admin` lists recent restaurants, subscriptions and demo requests. Use the demo role picker to exercise branch-level permissions. Owners and managers may record an already-paid bill against an open table session. POS-specific synchronization requires a separate integration.

For a public rollout, configure credentials at the deployment, verify webhook reachability, validate camera placement and review backup, retention and ingress configuration. The public waitlist QR supports one branch or a restaurant-wide branch picker. The development Cloud preview requires access to the associated workspace.

See the [architecture and phased development plan](docs/architecture.md).

The optional RTSP smoke test starts a loopback MediaMTX server and publishes a short FFmpeg sequence containing both pedestrians and an empty test pattern. It creates a test restaurant and checks the running app from camera registration through staff-confirmed table readiness.

```sh
.venv/bin/python tests/rtsp_smoke.py --video path/to/vtest.avi --model models/yolox.onnx --mediamtx path/to/mediamtx
```
