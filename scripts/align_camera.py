"""Put the top camera back where it was when the training data was recorded.

The ACT policy learned from the top-camera view, so if the stand gets moved the
image must be brought back to the same framing. This script compares the live
top camera against a reference image and tells you how far off it is.

Step 1 - make the reference, either
  a) from the live camera, right after fixing the stand and BEFORE recording data:
    python scripts/align_camera.py capture-ref
     Empty table (no earphone case, no hands), box in place, arm at its start pose.
     Saves the median of 30 frames to the reference file.
  b) from an existing dataset (no camera needed):
    python scripts/align_camera.py make-ref --root data/<dataset> --repo-id local/<dataset>
     Per-pixel median of every episode's first frame (the object mostly disappears).
  Default reference: config/camera_ref/top_ref_v2.png (v1 = old stand, top_ref_v1.png).
  Use --ref <path> on any command to pick another file.

Step 2 - check / adjust (needs the top camera free, i.e. no lerobot program running):
    python scripts/align_camera.py check
  Opens a rerun window with: live image, 50/50 overlay with the reference, and
  the absolute difference (dark = matching). It also prints the estimated
  offset of the live image vs. the reference: dx, dy (pixels), rotation
  (degrees) and scale. Move the stand until all are close to 0. Ctrl+C to stop.

Rough guide: |dx|,|dy| < 5 px, |rot| < 0.5 deg, |scale-1| < 0.01 is "back in place".
The arm should be at the start pose when checking, as it was in the reference.
"""
import argparse
import time
from pathlib import Path

import cv2
import numpy as np

TOP = "/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0"
REF_DIR = Path("config/camera_ref")
REF = REF_DIR / "top_ref_v2.png"


def open_top():
    cap = cv2.VideoCapture(TOP, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        raise SystemExit("cannot open the top camera (is a lerobot program still running?)")
    return cap


def capture_ref(ref: Path) -> None:
    if ref.exists():
        raise SystemExit(f"{ref} already exists - refusing to overwrite. Rename it first or pass --ref <new path>.")
    cap = open_top()
    for _ in range(60):  # ~2 s for auto-exposure / white balance to settle
        cap.read()
    frames = []
    while len(frames) < 30:
        ok, f = cap.read()
        if ok:
            frames.append(f)
    cap.release()
    ref.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(ref), np.median(np.stack(frames), axis=0).astype(np.uint8))
    print(f"saved {ref} (median of {len(frames)} live frames)")


def make_ref(repo_id: str, root: str, camera: str, ref: Path) -> None:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    ds = LeRobotDataset(repo_id, root=root)
    frames = []
    for e in range(ds.meta.total_episodes):
        idx = ds.meta.episodes[e]["dataset_from_index"]
        img = ds[idx][camera]  # CHW float in [0, 1], RGB
        img = (img.permute(1, 2, 0).numpy() * 255).round().astype(np.uint8)
        frames.append(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    if ref.exists():
        raise SystemExit(f"{ref} already exists - refusing to overwrite. Rename it first or pass --ref <new path>.")
    ref.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(ref), np.median(np.stack(frames), axis=0).astype(np.uint8))
    print(f"saved {ref} (median of {len(frames)} first frames)")


def estimate_offset(ref_gray, live_gray, orb, matcher):
    """Similarity transform live -> ref from ORB feature matches. Returns (dx, dy, rot_deg, scale, n_inliers)."""
    k1, d1 = orb.detectAndCompute(ref_gray, None)
    k2, d2 = orb.detectAndCompute(live_gray, None)
    if d1 is None or d2 is None:
        return None
    matches = sorted(matcher.match(d1, d2), key=lambda m: m.distance)[:300]
    if len(matches) < 10:
        return None
    src = np.float32([k2[m.trainIdx].pt for m in matches])  # live
    dst = np.float32([k1[m.queryIdx].pt for m in matches])  # ref
    M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if M is None:
        return None
    scale = float(np.hypot(M[0, 0], M[1, 0]))
    rot = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
    # how far the image centre moves when mapping live -> ref
    h, w = ref_gray.shape
    c = np.array([w / 2, h / 2, 1.0])
    dx, dy = (M @ c) - c[:2]
    return float(dx), float(dy), rot, scale, int(inl.sum())


def check(ref_path: Path) -> None:
    import rerun as rr

    if not ref_path.exists():
        raise SystemExit(f"{ref_path} not found - run capture-ref or make-ref first")
    ref = cv2.imread(str(ref_path))
    ref_gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)

    cap = open_top()

    rr.init("align_camera", spawn=True)
    rgb = lambda im: cv2.cvtColor(im, cv2.COLOR_BGR2RGB)  # noqa: E731
    rr.log("reference", rr.Image(rgb(ref)), static=True)
    orb = cv2.ORB_create(2000)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    last_print = 0.0
    try:
        while True:
            ok, live = cap.read()
            if not ok:
                print("WARNING: camera read failed")
                continue
            if live.shape != ref.shape:
                live = cv2.resize(live, (ref.shape[1], ref.shape[0]))
            rr.log("live", rr.Image(rgb(live)).compress(jpeg_quality=80))
            rr.log("overlay", rr.Image(rgb(cv2.addWeighted(live, 0.5, ref, 0.5, 0))).compress(jpeg_quality=80))
            rr.log("difference", rr.Image(rgb(cv2.absdiff(live, ref))).compress(jpeg_quality=80))
            if time.time() - last_print > 0.5:
                last_print = time.time()
                live_gray = cv2.cvtColor(live, cv2.COLOR_BGR2GRAY)
                est = estimate_offset(ref_gray, live_gray, orb, matcher)
                # Independent cross-check: whole-image phase correlation (translation only).
                # ORB can be fooled when something in the scene moved (arm, an object);
                # phase correlation looks at the whole image and is hard to fool that way.
                (px, py), _ = cv2.phaseCorrelate(np.float32(ref_gray), np.float32(live_gray))
                if est is None:
                    print(f"offset: not enough matching features  (phase shift {px:+.1f},{py:+.1f}px)", flush=True)
                else:
                    dx, dy, rot, s, n = est
                    ok_all = abs(dx) < 5 and abs(dy) < 5 and abs(rot) < 0.5 and abs(s - 1) < 0.01
                    # ORB reports the live->ref correction, phase reports ref->live shift: compare with sign flipped
                    agree = abs(dx + px) < 5 and abs(dy + py) < 5
                    status = ("OK" if ok_all else "adjust") if agree else "UNSURE (methods disagree: look at overlay)"
                    print(f"dx {dx:+6.1f}px  dy {dy:+6.1f}px  rot {rot:+5.2f}deg  scale {s:.3f}  "
                          f"(inliers {n}; phase {px:+.1f},{py:+.1f})  {status}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make-ref")
    m.add_argument("--repo-id", required=True)
    m.add_argument("--root", required=True)
    m.add_argument("--camera", default="observation.images.top")
    sub.add_parser("capture-ref")
    sub.add_parser("check")
    for sp in sub.choices.values():
        sp.add_argument("--ref", type=Path, default=REF)
    a = p.parse_args()
    if a.cmd == "make-ref":
        make_ref(a.repo_id, a.root, a.camera, a.ref)
    elif a.cmd == "capture-ref":
        capture_ref(a.ref)
    else:
        check(a.ref)
