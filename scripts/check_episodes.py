"""Check that every recorded episode is a complete demo, and save a montage of last frames.

An episode counts as complete when the gripper opens, holds the object (half-closed) for >= 1 s,
opens again to release it, and the arm ends near its starting pose.

Usage:
    conda activate lerobot && python scripts/check_episodes.py \
        --repo-id local/so101_earcase --root data/so101_earcase --montage assets/last_frames.jpg
"""

import argparse
import glob

import cv2
import numpy as np
import pandas as pd
from lerobot.datasets.lerobot_dataset import LeRobotDataset

GRIP_OPEN = 33  # gripper.pos above this = open
GRIP_HOLD = (4, 32)  # gripper.pos in this range = closed on the object
END_DIST_MAX = 100  # max sum |last - first| over the 5 arm joints (degrees)


# Gripper thresholds depend on the object: the earphone case is held half-open (4-32),
# the 1-inch red cube is held almost fully closed (~0-1) and released with a smaller opening.
PRESETS = {"earcase": dict(open=33, hold=(4, 32)), "redcube": dict(open=10, hold=(-1, 8))}


def check(actions: np.ndarray, fps: int, grip_open: float = None, grip_hold: tuple = None) -> tuple[bool, float]:
    GRIP_OPEN_ = GRIP_OPEN if grip_open is None else grip_open
    GRIP_HOLD_ = GRIP_HOLD if grip_hold is None else grip_hold
    grip = actions[:, 5]
    released = False
    opened = np.where(grip > GRIP_OPEN_)[0]
    if len(opened):
        run = 0
        for t in range(opened[0], len(grip)):
            run = run + 1 if GRIP_HOLD_[0] < grip[t] < GRIP_HOLD_[1] else 0
            if run >= fps:  # held for 1 s
                released = bool((grip[t:] > GRIP_OPEN_).any())
                break
    end_dist = float(np.abs(actions[-1, :5] - actions[0, :5]).sum())
    return released, end_dist


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo-id", default="local/so101_earcase")
    p.add_argument("--root", default="data/so101_earcase")
    p.add_argument("--camera", default="observation.images.top")
    p.add_argument("--montage", default=None, help="save last frames of all episodes as one image")
    p.add_argument("--object", choices=PRESETS, default="earcase", help="gripper thresholds preset")
    args = p.parse_args()

    ds = LeRobotDataset(args.repo_id, root=args.root)
    fps = ds.meta.fps
    df = pd.concat(pd.read_parquet(f) for f in glob.glob(f"{args.root}/data/**/*.parquet", recursive=True))
    print(f"{ds.meta.total_episodes} episodes, {ds.meta.total_frames} frames, {fps} fps")

    bad, tiles = [], []
    for e in range(ds.meta.total_episodes):
        ep = df[df.episode_index == e].sort_values("frame_index")
        actions = np.stack(ep["action"].values)
        released, end_dist = check(actions, fps, PRESETS[args.object]["open"], PRESETS[args.object]["hold"])
        ok = released and end_dist < END_DIST_MAX
        if not ok:
            bad.append(e)
        print(f"ep {e:3d}  {len(actions) / fps:5.1f}s  {'release' if released else 'NO release':10s}  "
              f"end_dist={end_dist:5.0f}  {'OK' if ok else 'INCOMPLETE'}")
        if args.montage:
            last = ds.meta.episodes[e]["dataset_to_index"] - 1
            img = (ds[last][args.camera].permute(1, 2, 0).numpy() * 255).astype(np.uint8)
            img = cv2.resize(cv2.cvtColor(img, cv2.COLOR_RGB2BGR), (320, 240))
            color = (0, 200, 0) if ok else (0, 0, 255)
            cv2.putText(img, f"ep{e}", (5, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
            tiles.append(img)

    print(f"incomplete: {bad}" if bad else "all episodes complete")
    if args.montage and tiles:
        cols = 10
        while len(tiles) % cols:
            tiles.append(np.zeros_like(tiles[0]))
        grid = np.vstack([np.hstack(tiles[i : i + cols]) for i in range(0, len(tiles), cols)])
        cv2.imwrite(args.montage, grid)
        print(f"montage saved to {args.montage}")


if __name__ == "__main__":
    main()
