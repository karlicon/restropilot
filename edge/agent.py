import os
import time
from pathlib import Path

import cv2
import httpx

from .detector import PersonDetector, observations


def run():
    api = os.environ["DINEPILOT_URL"].rstrip("/") + "/api/agent"
    secret = os.environ["DINEPILOT_AGENT_TOKEN"]
    source = os.environ["DINEPILOT_VIDEO_SOURCE"]
    live = source.lower().startswith(("rtsp://", "rtsps://"))
    if not live and not Path(source).is_file():
        raise SystemExit("Provide an RTSP URL or a local video file.")
    detector = PersonDetector(
        os.getenv("DINEPILOT_ONNX_MODEL"), int(os.getenv("DINEPILOT_MODEL_SIZE", "640"))
    )
    # OpenCV 4.14 moved the logging bindings into utils.logging. Suppress
    # video backend diagnostics that could include the RTSP connection URL.
    if hasattr(cv2, "setLogLevel"):
        cv2.setLogLevel(0)
    else:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    with httpx.Client(
        headers={"Authorization": f"Bearer {secret}"}, timeout=10
    ) as client:
        while True:
            capture = cv2.VideoCapture(
                source,
                cv2.CAP_FFMPEG,
                [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                    5000,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                    5000,
                ],
            )
            try:
                config = client.get(api + "/config").raise_for_status().json()
                next_config = time.monotonic() + 10
                next_sample = 0.0
                file_stride = max(1, round(capture.get(cv2.CAP_PROP_FPS) or 24))
                index = 0
                while capture.isOpened():
                    if not capture.grab():
                        break
                    index += 1
                    if live and time.monotonic() < next_sample:
                        continue
                    if not live and index % file_stride != 0:
                        continue
                    if time.monotonic() >= next_config:
                        config = client.get(api + "/config").raise_for_status().json()
                        next_config = time.monotonic() + 10
                    valid, frame = capture.retrieve()
                    scores = observations(
                        detector, frame if valid else None, config["regions"]
                    )
                    client.post(
                        api + "/observations", json={"scores": scores, "apply": live}
                    ).raise_for_status()
                    next_sample = time.monotonic() + 1
                if not live:
                    return
                print(
                    "Stream stopped responding. Retrying in five seconds.", flush=True
                )
            except httpx.HTTPError as exc:
                print(
                    f"Agent API request failed ({type(exc).__name__}). Retrying.",
                    flush=True,
                )
            finally:
                capture.release()
            time.sleep(5)


if __name__ == "__main__":
    run()
