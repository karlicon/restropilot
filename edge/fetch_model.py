"""Install the checksum-verified Apache-2.0 OpenCV Zoo YOLOX person detector."""
import argparse
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx"
SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("models/yolox.onnx"))
    path = parser.parse_args().output
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            with urlopen(URL, timeout=45) as response:
                while chunk := response.read(1024*1024):
                    digest.update(chunk)
                    out.write(chunk)
        if digest.hexdigest() != SHA256:
            raise SystemExit("Model checksum mismatch.")
        temp.chmod(0o644)
        temp.replace(path)
        print(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
