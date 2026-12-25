"""Copy a LeRobot dataset, dropping the idle frames at the start of each episode.

For each episode, the motion onset is the first frame where any joint of the action moves more than
--thr degrees away from the episode's first action. Everything before (onset - --keep) is dropped;
the rest of the episode is copied unchanged. Videos are re-encoded with the same default encoder
that lerobot-record uses. The source dataset is not modified.

Why: our demos sit still at the start pose for ~3 s (58-115 frames) before moving. Diffusion Policy
re-plans every 32 steps and, at the start pose, only ever sees "keep waiting", so it never leaves.

Usage:
  python scripts/trim_start_idle.py --src-root data/so101_redcube --dst-root data/so101_redcube_trim
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from lerobot.datasets.lerobot_dataset import LeRobotDataset

SKIP = {"index", "episode_index", "frame_index", "timestamp", "task_index"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-repo-id", default="local/so101_redcube")
    ap.add_argument("--src-root", default="data/so101_redcube")
    ap.add_argument("--dst-repo-id", default="local/so101_redcube_trim")
    ap.add_argument("--dst-root", default="data/so101_redcube_trim")
    ap.add_argument("--thr", type=float, default=2.0, help="degrees; motion onset threshold")
    ap.add_argument("--keep", type=int, default=10, help="frames kept before the motion onset")
    args = ap.parse_args()

    if Path(args.dst_root).exists():
        raise SystemExit(f"{args.dst_root} already exists; refusing to overwrite")

    src = LeRobotDataset(args.src_repo_id, root=args.src_root)
    features = {k: v for k, v in src.meta.features.items() if k not in SKIP}
    cam_keys = src.meta.camera_keys
    dst = LeRobotDataset.create(
        repo_id=args.dst_repo_id,
        fps=src.meta.fps,
        features=features,
        root=args.dst_root,
        robot_type=src.meta.robot_type,
        use_videos=True,
    )

    hf = src.hf_dataset.with_format("numpy")
    ep_col = np.asarray(hf["episode_index"])
    actions = np.stack(hf["action"])
    log = []
    for ep in range(src.meta.total_episodes):
        idx = np.where(ep_col == ep)[0]
        a = actions[idx]
        moved = np.abs(a - a[0]).max(1) > args.thr
        onset = int(np.argmax(moved)) if moved.any() else 0
        start = max(onset - args.keep, 0)
        for i in idx[start:]:
            item = src[int(i)]
            frame = {}
            for k in features:
                v = item[k]
                if k in cam_keys:  # CHW float [0,1] -> HWC uint8, as lerobot-record writes it
                    v = (v.clamp(0, 1) * 255).round().to(torch.uint8).permute(1, 2, 0).numpy()
                elif isinstance(v, torch.Tensor):
                    v = v.numpy()
                frame[k] = v
            frame["task"] = item["task"]
            dst.add_frame(frame)
        dst.save_episode()
        log.append({"episode": ep, "src_frames": len(idx), "onset": onset, "cut": start, "dst_frames": len(idx) - start})
        print(f"ep {ep:2d}: {len(idx)} frames, onset {onset}, cut {start} -> {len(idx) - start}", flush=True)

    dst.finalize()
    Path(args.dst_root, "trim_log.json").write_text(json.dumps({"thr": args.thr, "keep": args.keep, "episodes": log}, indent=1))
    print("total frames", sum(e["dst_frames"] for e in log), "cut", sum(e["cut"] for e in log))


if __name__ == "__main__":
    main()
