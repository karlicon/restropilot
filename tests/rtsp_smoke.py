"""Replay the OpenCV pedestrian fixture through a loopback RTSP camera agent."""

import argparse
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import httpx


def start(stack, args, **kwargs):
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, **kwargs)

    def stop():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    stack.callback(stop)
    return proc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--mediamtx", type=Path, required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    if (
        hashlib.sha256(args.video.read_bytes()).hexdigest()
        != "45cddc9490be69345cbdab64ca583be65987e864ca408038e648db99e10516cf"
    ):
        raise ValueError("Supply the OpenCV vtest.avi used by this test.")
    with (
        tempfile.TemporaryDirectory(prefix="dinepilot-rtsp-") as directory,
        ExitStack() as stack,
    ):
        folder = Path(directory)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        config = folder / "fixture.yml"
        config.write_text(
            f"logLevel: warn\nrtspAddress: 127.0.0.1:{port}\nrtspTransports: [tcp]\nrtmp: no\nhls: no\nwebrtc: no\nsrt: no\npaths:\n  dining:\n    source: publisher\n"
        )
        movie = folder / "fixture.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-t",
                "14",
                "-i",
                str(args.video),
                "-f",
                "lavfi",
                "-t",
                "18",
                "-i",
                "testsrc2=size=768x576:rate=10",
                "-filter_complex",
                "[0:v]fps=10,setsar=1,format=yuv420p[a];[1:v]setsar=1,format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[out]",
                "-map",
                "[out]",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-g",
                "10",
                str(movie),
            ],
            check=True,
        )
        client = stack.enter_context(
            httpx.Client(
                base_url=args.origin.rstrip("/") + "/api", timeout=12, trust_env=False
            )
        )

        def call(path, data, method="POST"):
            return client.request(method, path, json=data).raise_for_status().json()

        call(
            "/auth/register",
            {
                "email": uuid4().hex + "@example.test",
                "password": uuid4().hex,
                "name": "RTSP test owner",
            },
        )
        branch = call("/onboard", {"name": "RTSP fixture", "branch": "Camera test"})[
            "id"
        ]
        base = f"/branches/{branch}"
        table = call(base + "/tables", {"label": "Fixture", "capacity": 4})["id"]
        settings = {
            "name": "Loopback RTSP",
            "enter_seconds": 2,
            "exit_seconds": 10,
            "confidence": 0.55,
        }
        camera = call(base + "/cameras", settings)
        path = base + f"/cameras/{camera['id']}"
        call(
            path + "/regions",
            {"table_id": table, "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]]},
            "PUT",
        )
        call(path, {**settings, "active": True}, "PATCH")
        stack.callback(call, path, {**settings, "active": False}, "PATCH")
        server = start(stack, [str(args.mediamtx.resolve()), str(config)])
        for _ in range(80):
            if server.poll() is not None:
                raise RuntimeError("RTSP server failed to start.")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.1)
        stream = f"rtsp://127.0.0.1:{port}/dining"
        publisher = start(
            stack,
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-re",
                "-stream_loop",
                "-1",
                "-i",
                str(movie),
                "-an",
                "-c",
                "copy",
                "-f",
                "rtsp",
                "-rtsp_transport",
                "tcp",
                stream,
            ],
        )
        agent = start(
            stack,
            [sys.executable, "-m", "edge.agent"],
            cwd=Path(__file__).resolve().parents[1],
            env={
                **os.environ,
                "DINEPILOT_URL": args.origin,
                "DINEPILOT_AGENT_TOKEN": camera["agent_token"],
                "DINEPILOT_VIDEO_SOURCE": stream,
                "DINEPILOT_ONNX_MODEL": str(args.model.resolve()),
                "NO_PROXY": "127.0.0.1,localhost",
            },
        )
        observed = []
        deadline = time.monotonic() + 80
        while time.monotonic() < deadline:
            if publisher.poll() is not None or agent.poll() is not None:
                raise RuntimeError("Publisher or agent stopped.")
            snapshot = client.get(base + "/snapshot").raise_for_status().json()
            state = snapshot["tables"][0]["status"]
            if not observed or observed[-1] != state:
                observed.append(state)
            if state == "cleaning" and "occupied" in observed:
                assert snapshot["cameras"][0]["online"]
                tasks = [
                    t
                    for t in snapshot["tasks"]
                    if t["kind"] == "cleaning" and t["table_id"] == table
                ]
                assert len(tasks) == 1
                call(base + f"/tasks/{tasks[0]['id']}", {"status": "done"}, "PATCH")
                assert (
                    client.get(base + "/snapshot").json()["tables"][0]["status"]
                    == "available"
                )
                print(
                    "RTSP stream, presence, sustained vacancy, one cleaning task and staff confirmation passed."
                )
                return
            time.sleep(1)
        raise RuntimeError(f"Timed out. Observed {observed}.")


if __name__ == "__main__":
    main()
