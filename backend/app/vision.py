import os
import secrets
from typing import Annotated

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from .auth import Actor, Db, MANAGERS, branch_access, digest, lock_branch
from .db import now
from .models import Branch, Camera, Region, Restaurant, Table
from .operations import audit, find, refresh_alerts, transition

router = APIRouter(prefix="/api")


class CameraInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    confidence: float = Field(default=0.55, ge=0.1, le=1)
    enter_seconds: int = Field(default=8, ge=2, le=300)
    exit_seconds: int = Field(default=90, ge=10, le=1800)
    active: bool = False


class RegionInput(BaseModel):
    table_id: int
    polygon: list[tuple[float, float]] = Field(min_length=3, max_length=30)


class Observations(BaseModel):
    scores: dict[int, float | None] = Field(max_length=1000)
    apply: bool = False


def camera_config(db, camera):
    regions = list(db.scalars(select(Region).where(Region.camera_id == camera.id)))
    return {
        "id": camera.id,
        "name": camera.name,
        "confidence": camera.confidence,
        "active": camera.active,
        "regions": [
            {
                "id": r.id,
                "table_id": r.table_id,
                "polygon": r.polygon,
                "present": r.present,
            }
            for r in regions
        ],
    }


@router.post("/branches/{branch_id}/cameras", status_code=201)
def add_camera(branch_id: int, data: CameraInput, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, MANAGERS)
    if db.get(Restaurant, branch.restaurant_id).demo:
        raise HTTPException(
            403, "Real cameras can only be connected to an onboarded restaurant."
        )
    secret = secrets.token_urlsafe(32)
    camera = Camera(
        branch_id=branch_id,
        agent_digest=digest(secret),
        **data.model_dump(exclude={"active"}),
    )
    db.add(camera)
    audit(db, branch_id, user.id, "Camera registered", data.name)
    db.commit()
    return {**camera_config(db, camera), "agent_token": secret}


@router.get("/branches/{branch_id}/cameras/{camera_id}")
def get_camera(branch_id: int, camera_id: int, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS)
    return camera_config(db, find(db, Camera, branch_id, camera_id))


@router.patch("/branches/{branch_id}/cameras/{camera_id}")
def set_camera(branch_id: int, camera_id: int, data: CameraInput, user: Actor, db: Db):
    branch, _, _ = branch_access(db, user, branch_id, MANAGERS, lock=True)
    camera = find(db, Camera, branch_id, camera_id)
    if data.active and not camera_config(db, camera)["regions"]:
        raise HTTPException(409, "Calibrate at least one table region first.")
    for key, value in data.model_dump().items():
        setattr(camera, key, value)
    audit(db, branch_id, user.id, "Camera settings updated", camera.name)
    refresh_alerts(db, branch)
    db.commit()
    return camera_config(db, camera)


@router.put("/branches/{branch_id}/cameras/{camera_id}/regions")
def set_region(branch_id: int, camera_id: int, data: RegionInput, user: Actor, db: Db):
    branch_access(db, user, branch_id, MANAGERS, lock=True)
    camera = find(db, Camera, branch_id, camera_id)
    table = find(db, Table, branch_id, data.table_id)
    if camera.active:
        raise HTTPException(409, "Pause the camera before editing regions.")
    if any(not 0 <= axis <= 1 for point in data.polygon for axis in point):
        raise HTTPException(422, "Polygon coordinates must be between 0 and 1.")
    area = abs(
        sum(
            a[0] * b[1] - a[1] * b[0]
            for a, b in zip(data.polygon, data.polygon[1:] + data.polygon[:1])
        )
    )
    if area < 0.0001:
        raise HTTPException(422, "Draw a region with an enclosed area.")
    item = db.scalar(
        select(Region).where(Region.camera_id == camera.id, Region.table_id == table.id)
    )
    if item is None:
        item = Region(camera_id=camera.id, table_id=table.id)
        db.add(item)
    item.polygon = data.polygon
    item.present = item.observed_at = item.changed_at = None
    audit(db, branch_id, user.id, "Camera region calibrated", table.label)
    db.commit()
    return camera_config(db, camera)


def agent_camera(db, authorization, lock=False):
    if (
        not authorization
        or not authorization.startswith("Bearer ")
        or not 20 <= len(authorization) <= 200
    ):
        raise HTTPException(401, "A camera agent token is required.")
    camera = db.scalar(
        select(Camera).where(Camera.agent_digest == digest(authorization[7:]))
    )
    if camera is None:
        raise HTTPException(401, "Camera agent token is invalid.")
    if lock:
        lock_branch(db, camera.branch_id)
        db.refresh(camera)
    return camera


AgentHeader = Annotated[str | None, Header()]


@router.get("/agent/config")
def agent_config(db: Db, authorization: AgentHeader = None):
    return camera_config(db, agent_camera(db, authorization))


@router.post("/agent/observations")
def agent_observe(data: Observations, db: Db, authorization: AgentHeader = None):
    if not data.apply:
        camera = agent_camera(db, authorization)
        regions = camera_config(db, camera)["regions"]
        return {
            "sample": {
                region["id"]: data.scores.get(region["id"]) for region in regions
            }
        }
    camera = agent_camera(db, authorization, lock=True)
    branch = db.get(Branch, camera.branch_id)
    timestamp = now()
    previous_seen = camera.last_seen_at
    camera.last_seen_at = timestamp
    own = list(db.scalars(select(Region).where(Region.camera_id == camera.id)))
    for region in own:
        score = data.scores.get(region.id)
        if score is not None and not 0 <= score <= 1:
            raise HTTPException(422, "Region scores must be between 0 and 1.")
        present = None if score is None else score >= camera.confidence
        if (
            present != region.present
            or not region.observed_at
            or (timestamp - region.observed_at).total_seconds() > 15
        ):
            region.changed_at = timestamp
        region.present, region.observed_at = present, timestamp
        if not camera.active:
            continue
        table = db.get(Table, region.table_id)
        if table.manual_until and table.manual_until > timestamp:
            continue
        sources = list(
            db.execute(
                select(Region, Camera)
                .join(Camera)
                .where(Region.table_id == table.id, Camera.active.is_(True))
            )
        )

        def stable(observation, source, desired):
            delay = source.enter_seconds if desired else source.exit_seconds
            return (
                observation.present is desired
                and observation.observed_at
                and observation.changed_at
                and (timestamp - observation.observed_at).total_seconds() <= 15
                and (timestamp - observation.changed_at).total_seconds() >= delay
            )

        if table.status in {"available", "unknown", "reserved"} and any(
            stable(r, c, True) for r, c in sources
        ):
            transition(db, table, "occupied", source="camera")
            audit(
                db, branch.id, None, "Camera observed sustained presence", table.label
            )
        elif (
            table.status == "occupied"
            and sources
            and all(stable(r, c, False) for r, c in sources)
        ):
            transition(db, table, "cleaning", source="camera")
            audit(db, branch.id, None, "Camera observed sustained vacancy", table.label)
    if not previous_seen or (timestamp - previous_seen).total_seconds() > 120:
        audit(db, branch.id, None, "Camera agent connected", camera.name)
    refresh_alerts(db, branch)
    db.commit()
    return camera_config(db, camera)


@router.post("/branches/{branch_id}/cameras/{camera_id}/evaluate")
def evaluate_video(
    branch_id: int, camera_id: int, user: Actor, db: Db, clip: UploadFile = File()
):
    import tempfile
    from pathlib import Path

    branch_access(db, user, branch_id, MANAGERS)
    camera = find(db, Camera, branch_id, camera_id)
    config = camera_config(db, camera)
    if not config["regions"]:
        raise HTTPException(409, "Save at least one table region before evaluation.")
    if not clip.content_type or not clip.content_type.startswith("video/"):
        raise HTTPException(415, "Upload a video file.")
    if clip.size and clip.size > 40 * 1024 * 1024:
        raise HTTPException(413, "Use a clip smaller than 40 MB.")
    import cv2
    from edge.detector import PersonDetector, observations

    detector = PersonDetector(
        os.getenv("DINEPILOT_ONNX_MODEL"), int(os.getenv("DINEPILOT_MODEL_SIZE", "640"))
    )
    with tempfile.TemporaryDirectory(prefix="dinepilot-clip-") as directory:
        path = Path(directory) / "video"
        with path.open("wb") as output:
            remaining = 40 * 1024 * 1024
            while chunk := clip.file.read(1024 * 1024):
                remaining -= len(chunk)
                if remaining < 0:
                    raise HTTPException(413, "Use a clip smaller than 40 MB.")
                output.write(chunk)
        capture = cv2.VideoCapture(str(path))
        sampled = detected = 0
        try:
            fps = capture.get(cv2.CAP_PROP_FPS)
            stride = max(1, min(60, round(fps))) if fps > 0 else 24
            for index in range(stride * 20):
                if not capture.grab():
                    break
                if index % stride != 0:
                    continue
                valid, frame = capture.retrieve()
                if not valid:
                    continue
                sampled += 1
                scores = observations(detector, frame, config["regions"])
                detected += any(
                    score is not None and score >= camera.confidence
                    for score in scores.values()
                )
        finally:
            capture.release()
    if not sampled:
        raise HTTPException(422, "The video could not be decoded.")
    return {"sampled": sampled, "detected": detected}
