"""Live view of one camera plus a sharpness number, for turning a lens to focus it.

Usage:  conda activate lerobot && python scripts/focus_check.py [--cam wrist|top]   (Ctrl+C to stop)

Sharpness = variance of the Laplacian over the centre of the image: higher = sharper.
It only means something relative to itself: keep the scene still, turn the lens
slowly, and stop where the number peaks (the "best so far" value helps).
Put something with texture/edges in front of the lens (e.g. the earphone case held
in the gripper) - a plain white table has nothing to focus on.
"""
import argparse
import time

import cv2
import rerun as rr

CAMS = {
    "wrist": "/dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0",
    "top": "/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0",
}

p = argparse.ArgumentParser()
p.add_argument("--cam", choices=CAMS, default="wrist")
a = p.parse_args()

cap = cv2.VideoCapture(CAMS[a.cam], cv2.CAP_V4L2)
cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
cap.set(cv2.CAP_PROP_FPS, 30)
if not cap.isOpened():
    raise SystemExit(f"cannot open {a.cam} camera (is another program using it?)")

rr.init(f"focus_{a.cam}", spawn=True)
best, last = 0.0, 0.0
try:
    while True:
        ok, frame = cap.read()
        if not ok:
            continue
        rr.log(a.cam, rr.Image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).compress(jpeg_quality=85))
        if time.time() - last > 0.3:
            last = time.time()
            h, w = frame.shape[:2]
            centre = cv2.cvtColor(frame[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4], cv2.COLOR_BGR2GRAY)
            s = cv2.Laplacian(centre, cv2.CV_64F).var()
            best = max(best, s)
            bar = "#" * min(60, int(s / max(best, 1e-6) * 60))
            print(f"sharpness {s:7.1f}   best so far {best:7.1f}   {bar}", flush=True)
except KeyboardInterrupt:
    pass
finally:
    cap.release()
