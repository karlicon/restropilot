"""Evaluate table-region predictions against manually labelled video frames."""

import argparse
import csv
import json
import os
from pathlib import Path
import cv2
from .detector import PersonDetector, observations


def evaluate(video, regions, labels, detector, confidence):
    normalized = {r["id"]: r for r in regions}
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError("Video cannot be opened.")
    counts = dict(
        true_positive=0, false_positive=0, true_negative=0, false_negative=0, unknown=0
    )
    seen = set()
    try:
        for label in labels:
            frame_id, region_id, expected = (
                int(label["frame"]),
                int(label["region_id"]),
                int(label["occupied"]),
            )
            if (
                frame_id < 0
                or region_id not in normalized
                or expected not in {0, 1}
                or (frame_id, region_id) in seen
            ):
                raise ValueError(
                    "Each row needs a unique frame/region pair and a binary occupancy label."
                )
            seen.add((frame_id, region_id))
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_id)
            ok, frame = capture.read()
            if not ok:
                raise ValueError(f"Cannot read frame {frame_id}.")
            score = observations(detector, frame, [normalized[region_id]])[region_id]
            if score is None:
                counts["unknown"] += 1
            elif score >= confidence:
                counts["true_positive" if expected else "false_positive"] += 1
            else:
                counts["false_negative" if expected else "true_negative"] += 1
    finally:
        capture.release()
    tp, fp, tn, fn, unknown = counts.values()

    def ratio(a, b):
        return round(a / b, 4) if b else None

    return {
        **counts,
        "labelled": len(seen),
        "coverage": ratio(len(seen) - unknown, len(seen)),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "accuracy_on_observed": ratio(tp + tn, tp + tn + fp + fn),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument(
        "regions", type=Path, help="JSON array of region IDs and normalized polygons"
    )
    parser.add_argument(
        "labels", type=Path, help="CSV containing frame,region_id,occupied"
    )
    parser.add_argument("--confidence", type=float, default=0.55)
    args = parser.parse_args()
    if not 0 < args.confidence <= 1:
        parser.error("Confidence must be between zero and one.")
    detector = PersonDetector(
        os.getenv("DINEPILOT_ONNX_MODEL"), int(os.getenv("DINEPILOT_MODEL_SIZE", "640"))
    )
    with args.labels.open(newline="") as data:
        result = evaluate(
            args.video,
            json.loads(args.regions.read_text()),
            csv.DictReader(data),
            detector,
            args.confidence,
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
