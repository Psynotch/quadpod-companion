"""Capture and enroll a person's face photos into data/faces/<name>/."""

from __future__ import annotations

import argparse
from pathlib import Path
import cv2


def main() -> None:
    parser = argparse.ArgumentParser(description="Enroll a known face for QuadPod Companion.")
    parser.add_argument("--name", required=True, help="Person's name (e.g. Owais)")
    parser.add_argument("--count", type=int, default=5, help="Number of photos to capture")
    parser.add_argument("--source", default="0", help="Camera index or video path")
    parser.add_argument("--output-dir", default="data/faces", help="Root faces directory")
    args = parser.parse_args()

    out_dir = Path(args.output_dir) / args.name
    out_dir.mkdir(parents=True, exist_ok=True)

    source = int(args.source) if args.source.isdigit() else args.source
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera {source!r}")

    print(f"Enrolling '{args.name}'. Press SPACE to save a photo ({args.count} needed), or 'q' to quit.")
    saved = 0

    try:
        while saved < args.count:
            ok, frame = cap.read()
            if not ok:
                break

            preview = frame.copy()
            cv2.putText(
                preview,
                f"Enrolling: {args.name} ({saved}/{args.count}) - Press SPACE",
                (10, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 255, 0),
                2,
            )
            cv2.imshow("Enroll Face", preview)
            key = cv2.waitKey(1) & 0xFF
            if key == ord(" "):
                img_path = out_dir / f"{args.name}_{saved + 1}.jpg"
                cv2.imwrite(str(img_path), frame)
                saved += 1
                print(f"Saved {img_path}")
            elif key == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
