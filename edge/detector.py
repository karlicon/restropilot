"""Person detection without tracking identities or retaining frames."""

import cv2
import numpy as np


class PersonDetector:
    def __init__(self, model=None, size=640):
        self.size = size
        self.network = cv2.dnn.readNetFromONNX(model) if model else None
        self.hog = None
        if self.network is None:
            self.hog = cv2.HOGDescriptor()
            self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, frame):
        if self.network is None:
            height, width = frame.shape[:2]
            ratio = min(1, 960 / max(height, width))
            if ratio < 1:
                frame = cv2.resize(frame, (int(width * ratio), int(height * ratio)))
            if frame.shape[0] < 128 or frame.shape[1] < 64:
                return []
            boxes, weights = self.hog.detectMultiScale(
                frame, winStride=(8, 8), scale=1.05
            )
            return [
                (
                    (x + w / 2) / frame.shape[1],
                    (y + h) / frame.shape[0],
                    float(1 / (1 + np.exp(-weight))),
                )
                for (x, y, w, h), weight in zip(boxes, weights)
            ]
        return self.detect_yolox(frame)

    def detect_yolox(self, frame):
        height, width = frame.shape[:2]
        ratio = self.size / max(width, height)
        resized = cv2.resize(frame, (int(width * ratio), int(height * ratio)))
        canvas = np.full((self.size, self.size, 3), 114, dtype=np.uint8)
        canvas[: resized.shape[0], : resized.shape[1]] = resized
        self.network.setInput(cv2.dnn.blobFromImage(canvas, swapRB=True))
        output = self.network.forward().reshape(-1, 85)
        grids, strides = [], []
        for stride in (8, 16, 32):
            cells = self.size // stride
            x, y = np.meshgrid(np.arange(cells), np.arange(cells))
            grids.append(np.stack((x, y), axis=-1).reshape(-1, 2))
            strides.append(np.full((cells * cells, 1), stride))
        grid, stride = np.concatenate(grids), np.concatenate(strides)
        if len(output) != len(grid):
            raise ValueError(
                "The YOLOX model output does not match the configured input size."
            )
        centers = (output[:, :2] + grid) * stride
        dimensions = np.exp(np.clip(output[:, 2:4], -15, 15)) * stride
        scores = output[:, 4] * output[:, 5]
        boxes, confidences, positions = [], [], []
        for center, bounds, confidence in zip(centers, dimensions, scores):
            x, y = center
            w, h = bounds
            point = x / (ratio * width), (y + h / 2) / (ratio * height)
            if confidence >= 0.1 and 0 <= point[0] <= 1 and 0 <= point[1] <= 1:
                boxes.append([float(x - w / 2), float(y - h / 2), float(w), float(h)])
                confidences.append(float(confidence))
                positions.append(point)
        indices = cv2.dnn.NMSBoxes(boxes, confidences, 0.1, 0.45)
        return [
            (float(positions[i][0]), float(positions[i][1]), confidences[i])
            for i in indices
        ]


def observations(detector, frame, regions):
    if frame is None or frame.size == 0:
        return {region["id"]: None for region in regions}
    sample = cv2.cvtColor(cv2.resize(frame, (48, 27)), cv2.COLOR_BGR2GRAY)
    if sample.std() < 4 or sample.mean() < 10:
        return {region["id"]: None for region in regions}
    people = detector.detect(frame)
    scores = {}
    for region in regions:
        polygon = np.asarray(region["polygon"], dtype=np.float32)
        scores[region["id"]] = max(
            (
                score
                for x, y, score in people
                if cv2.pointPolygonTest(polygon, (float(x), float(y)), False) >= 0
            ),
            default=0,
        )
    return scores
