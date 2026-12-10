from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db import Session, now
from app.main import app
from app.models import Region
from app.worker import tick

PASSWORD = "correct-horse-battery-938"


def onboard(client, name="Basil Kitchen"):
    email = uuid4().hex + "@example.test"
    response = client.post(
        "/api/auth/register",
        json={"name": "Owner", "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    response = client.post("/api/onboard", json={"name": name, "branch": "Main"})
    assert response.status_code == 201, response.text
    return email, f"/api/branches/{response.json()['id']}"


def make_table(client, base, label="T01"):
    result = client.post(base + "/tables", json={"label": label, "capacity": 4})
    assert result.status_code == 201, result.text
    return result.json()["id"]


def test_demo_lifecycle_and_report(client):
    result = client.post("/api/demo", json={})
    assert result.status_code == 200, result.text
    base = f"/api/branches/{result.json()['branch']}"
    before = client.get(base + "/snapshot").json()
    assert before["metrics"]["total"] == 20
    assert before["restaurant"]["demo"]
    assert before["metrics"]["waiting"] == 3
    table = next(table for table in before["tables"] if table["status"] == "available")
    path = base + f"/tables/{table['id']}/action"
    assert client.post(
        path, json={"action": "arrive", "party": 2, "source": "demo"}
    ).is_success
    assert client.post(path, json={"action": "service", "source": "demo"}).is_success
    assert client.post(path, json={"action": "depart", "source": "demo"}).is_success
    assert (
        client.post(path, json={"action": "depart", "source": "demo"}).status_code
        == 409
    )
    snapshot = client.get(base + "/snapshot").json()
    tasks = [task for task in snapshot["tasks"] if task["table_id"] == table["id"]]
    assert len(tasks) == 1
    assert (
        next(t for t in snapshot["tables"] if t["id"] == table["id"])["status"]
        == "cleaning"
    )
    assert client.patch(
        base + f"/tasks/{tasks[0]['id']}", json={"status": "done"}
    ).is_success
    assert (
        next(
            t
            for t in client.get(base + "/snapshot").json()["tables"]
            if t["id"] == table["id"]
        )["status"]
        == "available"
    )
    tick()
    assert client.get(base + "/reports").json()["archive"]
    assert (
        client.get(base + "/analytics.csv")
        .headers["content-type"]
        .startswith("text/csv")
    )
    assert client.post(
        base + "/assistant", json={"question": "Which hours are busiest?"}
    ).is_success


def test_guest_queue_recommendation_and_cancel(client):
    _, base = onboard(client)
    table = make_table(client, base)
    key = client.get(base + "/snapshot").json()["branch"]["queue_key"]
    guest = TestClient(app)
    url = f"/api/guest/{key}"
    first = guest.post(url, json={"name": "Rory", "party": 3}).json()["ticket"]
    second = guest.post(url, json={"name": "Jules", "party": 4}).json()["ticket"]
    assert guest.get(url + "/" + second).json()["position"] == 2
    assert guest.delete(url + "/" + first).is_success
    assert guest.get(url + "/" + second).json()["position"] == 1
    item = client.get(base + "/snapshot").json()["queue"][0]
    assert item["suggestions"][0]["tables"] == [table]
    query = base + f"/queue/{item['id']}"
    assert client.patch(query, json={"status": "ready"}).is_success
    assert guest.get(url + "/" + second).json()["status"] == "ready"
    assert client.patch(query, json={"status": "seated", "tables": [table]}).is_success
    assert guest.get(url + "/" + second).json()["status"] == "seated"
    assert (
        client.patch(query, json={"status": "seated", "tables": [table]}).status_code
        == 409
    )


def test_tenant_and_branch_roles(client):
    _, base = onboard(client)
    table = make_table(client, base)
    other = TestClient(app)
    onboard(other)
    assert other.get(base + "/snapshot").status_code == 404
    assert (
        other.post(
            base + f"/tables/{table}/action", json={"action": "arrive"}
        ).status_code
        == 404
    )
    email = "waiter@example.test"
    assert client.post(
        base + "/staff",
        json={"email": email, "password": PASSWORD, "name": "Waiter", "role": "waiter"},
    ).is_success
    branch_two = client.post(base + "/branches", json={"name": "Second branch"}).json()[
        "id"
    ]
    staff = TestClient(app)
    assert staff.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).is_success
    assert staff.get(base + "/snapshot").json()["role"] == "waiter"
    assert staff.get(f"/api/branches/{branch_two}/snapshot").status_code == 404
    assert (
        staff.post(base + "/tables", json={"label": "T02", "capacity": 4}).status_code
        == 403
    )
    assert staff.get(base + "/analytics").status_code == 403
    assert (
        client.post(
            base + f"/tables/{table}/action",
            json={"action": "arrive", "source": "demo"},
        ).status_code
        == 403
    )


def test_password_reset_revokes_sessions(client):
    email, _ = onboard(client)
    token = client.post("/api/auth/reset-request", json={"email": email}).json()[
        "development_token"
    ]
    assert client.post(
        "/api/auth/reset", json={"token": token, "password": PASSWORD + "-new"}
    ).is_success
    assert client.get("/api/me").status_code == 401
    assert (
        client.post(
            "/api/auth/reset", json={"token": token, "password": PASSWORD}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/login", json={"email": email, "password": PASSWORD}
        ).status_code
        == 401
    )
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD + "-new"}
    ).is_success


def test_camera_hysteresis_and_no_vacancy_from_missing_view(client):
    _, base = onboard(client)
    table = make_table(client, base)
    config = {"name": "Dining room", "enter_seconds": 2, "exit_seconds": 10}
    camera = client.post(base + "/cameras", json=config).json()
    route = base + f"/cameras/{camera['id']}"
    polygon = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    regions = client.put(
        route + "/regions", json={"table_id": table, "polygon": polygon}
    ).json()["regions"]
    region_id = regions[0]["id"]
    assert client.patch(route, json={**config, "active": True}).is_success
    headers = {"Authorization": "Bearer " + camera["agent_token"]}

    def observe(score, apply=True):
        result = client.post(
            "/api/agent/observations",
            json={"scores": {region_id: score}, "apply": apply},
            headers=headers,
        )
        assert result.is_success, result.text

    def age(seconds):
        with Session() as session:
            session.get(Region, region_id).changed_at = now() - timedelta(
                seconds=seconds
            )
            session.commit()

    def status():
        return client.get(base + "/snapshot").json()["tables"][0]["status"]

    observe(0.95, apply=False)
    assert status() == "available"
    observe(0.95)
    assert status() == "available"
    age(3)
    observe(0.95)
    assert status() == "occupied"
    observe(None)
    age(12)
    observe(None)
    assert status() == "occupied"
    other = client.post(base + "/cameras", json={**config, "name": "Side view"}).json()
    other_route = base + f"/cameras/{other['id']}"
    other_region = client.put(
        other_route + "/regions", json={"table_id": table, "polygon": polygon}
    ).json()["regions"][0]["id"]
    assert client.patch(other_route, json={**config, "active": True}).is_success
    observe(0)
    age(12)
    observe(0)
    assert status() == "occupied"
    other_headers = {"Authorization": "Bearer " + other["agent_token"]}
    empty_view = {"scores": {other_region: 0}, "apply": True}
    assert client.post(
        "/api/agent/observations", json=empty_view, headers=other_headers
    ).is_success
    with Session() as session:
        session.get(Region, other_region).changed_at = now() - timedelta(seconds=12)
        session.commit()
    assert client.post(
        "/api/agent/observations", json=empty_view, headers=other_headers
    ).is_success
    assert status() == "cleaning"
    assert client.get(base + "/snapshot").json()["tasks"][0]["kind"] == "cleaning"


def test_demo_role_switch_and_paid_bill(client):
    response = client.post("/api/demo", json={}).json()
    base = f"/api/branches/{response['branch']}"
    table = next(
        t
        for t in client.get(base + "/snapshot").json()["tables"]
        if t["status"] == "occupied"
    )
    assert client.post("/api/demo/role", json={"role": "waiter"}).is_success
    assert client.get(base + "/snapshot").json()["role"] == "waiter"
    assert (
        client.post(
            base + "/orders", json={"amount_minor": 75000, "table_id": table["id"]}
        ).status_code
        == 403
    )
    assert client.post("/api/demo/role", json={"role": "owner"}).is_success
    before = client.get(base + "/snapshot").json()["metrics"]["revenue"] or 0
    payload = {"amount_minor": 75000, "table_id": table["id"]}
    first = client.post(base + "/orders", json=payload)
    assert first.status_code == 201, first.text
    second = client.post(base + "/orders", json=payload)
    assert first.json()["id"] == second.json()["id"]
    assert client.get(base + "/snapshot").json()["metrics"]["revenue"] == before + 75000


def test_uploaded_clip_does_not_mutate_occupancy(client, tmp_path):
    import cv2
    import numpy as np

    _, base = onboard(client)
    table = make_table(client, base)
    camera = client.post(base + "/cameras", json={"name": "Test camera"}).json()
    route = base + f"/cameras/{camera['id']}"
    assert client.put(
        route + "/regions",
        json={"table_id": table, "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]},
    ).is_success
    path = tmp_path / "calibration.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 5, (160, 132))
    for _ in range(10):
        writer.write(np.zeros((132, 160, 3), dtype=np.uint8))
    writer.release()
    with path.open("rb") as clip:
        result = client.post(
            route + "/evaluate",
            files={"clip": ("calibration.avi", clip, "video/x-msvideo")},
        )
    assert result.is_success, result.text
    assert result.json() == {"sampled": 2, "detected": 0}
    assert client.get(base + "/snapshot").json()["tables"][0]["status"] == "available"
