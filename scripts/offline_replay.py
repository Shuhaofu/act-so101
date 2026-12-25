"""Replay recorded episodes through a trained policy, offline (no robot).

Feeds each frame's observation (state + camera images) to policy.select_action in order,
exactly like a closed-loop rollout would but with the recorded observations, and compares
the predicted actions with the actions the human actually sent.

If the error is small here but the robot misbehaves, the problem is on the runtime side
(processing, timing, cameras). If it is large here, the model or its inference settings are wrong.

Usage:
  python scripts/offline_replay.py --policy outputs/train/diffusion_so101_redcube/pretrained_model \
      --episodes 0 25 --set noise_scheduler_type=DDIM num_inference_steps=10
"""

import argparse
import time

import numpy as np
import torch

from lerobot.configs.policies import PreTrainedConfig
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.policies.factory import get_policy_class, make_pre_post_processors

JOINTS = ["pan", "lift", "elbow", "wrist_flex", "wrist_roll", "gripper"]


def parse_override(s: str):
    k, v = s.split("=", 1)
    for cast in (int, float):
        try:
            return k, cast(v)
        except ValueError:
            pass
    return k, v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", required=True)
    ap.add_argument("--repo-id", default="local/so101_redcube")
    ap.add_argument("--root", default="data/so101_redcube")
    ap.add_argument("--episodes", type=int, nargs="+", default=[0])
    ap.add_argument("--max-frames", type=int, default=450)
    ap.add_argument("--set", nargs="*", default=[], help="config overrides, key=value")
    ap.add_argument("--task", default="Pick up the red cube and put it in the box")
    args = ap.parse_args()

    cfg = PreTrainedConfig.from_pretrained(args.policy)
    for k, v in map(parse_override, args.set):
        setattr(cfg, k, v)
    cfg.device = "cuda"
    policy = get_policy_class(cfg.type).from_pretrained(args.policy, config=cfg).to("cuda").eval()
    pre, post = make_pre_post_processors(cfg, pretrained_path=args.policy)

    ds = LeRobotDataset(args.repo_id, root=args.root, episodes=args.episodes)
    obs_keys = [k for k in ds.features if k.startswith("observation.")]
    print(f"policy={cfg.type} overrides={args.set} obs_keys={obs_keys}")

    for ep in args.episodes:
        policy.reset()
        idx = [i for i in range(len(ds)) if int(ds.hf_dataset[i]["episode_index"]) == ep][: args.max_frames]
        pred, true, times = [], [], []
        for i in idx:
            item = ds[i]
            obs = {k: item[k].unsqueeze(0) for k in obs_keys}
            obs["task"] = [args.task]
            t0 = time.perf_counter()
            with torch.inference_mode():
                a = post(policy.select_action(pre(obs)))
            torch.cuda.synchronize()
            times.append(time.perf_counter() - t0)
            pred.append(a.squeeze(0).float().cpu().numpy())
            true.append(item["action"].numpy())
        pred, true = np.array(pred), np.array(true)
        err = np.abs(pred - true)
        jitter = np.abs(np.diff(pred, axis=0)).mean(0)
        jitter_true = np.abs(np.diff(true, axis=0)).mean(0)
        print(f"\nepisode {ep}: {len(idx)} frames, infer mean {np.mean(times)*1e3:.1f} ms, max {np.max(times)*1e3:.0f} ms")
        print("            " + " ".join(f"{j:>10}" for j in JOINTS))
        print("MAE (deg)   " + " ".join(f"{x:10.2f}" for x in err.mean(0)))
        print("step jitter " + " ".join(f"{x:10.2f}" for x in jitter) + "   (predicted, mean |Δ| per frame)")
        print("human jitter" + " ".join(f"{x:10.2f}" for x in jitter_true))
        for t in (0, 60, 120, 180, 240, 300, 360):
            if t < len(idx):
                print(f"  t={t:3d}  pred " + " ".join(f"{x:7.1f}" for x in pred[t]) + "   human " + " ".join(f"{x:7.1f}" for x in true[t]))


if __name__ == "__main__":
    main()
