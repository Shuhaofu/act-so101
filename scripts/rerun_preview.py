"""Camera-only live preview in rerun (no robot arms involved), for aiming the cameras.
Usage:  conda activate lerobot && python camera_check/rerun_preview.py      (Ctrl+C to stop)
"""
import time

import cv2
import rerun as rr

CAMS = {
    "wrist": "/dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0",
    "top": "/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0",
}

rr.init("camera_preview", spawn=True)

caps = {}
for name, path in CAMS.items():
    cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {name}: {path} (is teleoperate still running?)")
    caps[name] = cap

counts = {n: 0 for n in caps}
t0 = time.time()
try:
    while True:
        for name, cap in caps.items():
            ok, frame = cap.read()
            if not ok:
                print(f"WARNING: {name} read failed")
                continue
            counts[name] += 1
            rr.log(name, rr.Image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).compress(jpeg_quality=80))
        if time.time() - t0 >= 2:
            dt = time.time() - t0
            print("  ".join(f"{n}: {c / dt:.1f} fps" for n, c in counts.items()), flush=True)
            counts = {n: 0 for n in caps}
            t0 = time.time()
except KeyboardInterrupt:
    pass
finally:
    for cap in caps.values():
        cap.release()
