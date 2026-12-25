"""Static-input test: feed a policy the same first frame of an episode for N steps and see whether it ever leaves the start pose.
A policy that only predicts 'stay' from a static start (start-idle frames in demos) fails here; a healthy one moves within ~10 steps.
Usage: python scripts/static_start_test.py NAME=PATH [NAME=PATH ...] [--set k=v] [--episodes 0 15 25 45] [--steps 300]"""
import argparse, json, numpy as np, torch
from lerobot.configs.policies import PreTrainedConfig
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.policies.factory import get_policy_class, make_pre_post_processors
ap = argparse.ArgumentParser()
ap.add_argument("policies", nargs="+"); ap.add_argument("--set", nargs="*", default=[])
ap.add_argument("--episodes", nargs="*", type=int, default=[0, 15, 25, 45]); ap.add_argument("--steps", type=int, default=300)
ap.add_argument("--repo_id", default="local/so101_redcube"); ap.add_argument("--root", default="data/so101_redcube")
args = ap.parse_args()
ds = LeRobotDataset(args.repo_id, root=args.root)
ep = np.asarray(ds.hf_dataset["episode_index"])
for spec in args.policies:
    name, path = spec.split("=", 1)
    cfg = PreTrainedConfig.from_pretrained(path)
    for kv in args.set:
        k, v = kv.split("=", 1)
        if hasattr(cfg, k): setattr(cfg, k, json.loads(v) if v[0] in "0123456789-" else v)
    pol = get_policy_class(cfg.type).from_pretrained(path, config=cfg).to("cuda").eval()
    pre, post = make_pre_post_processors(cfg, pretrained_path=path)
    for e in args.episodes:
        first = ds[int(np.where(ep == e)[0][0])]
        obs0 = {k: first[k].unsqueeze(0) for k in first if k.startswith("observation.")}
        obs0["task"] = [ds.meta.tasks.index[0] if hasattr(ds.meta.tasks, "index") else "Pick up the red cube and put it in the box"]
        pol.reset(); preds = []
        with torch.inference_mode():
            for t in range(args.steps):
                preds.append(post(pol.select_action(pre(dict(obs0)))).squeeze(0).float().cpu().numpy())
        p = np.array(preds); d = np.abs(p - first["observation.state"].numpy()).max(1)
        print(f"{name:14s} ep{e:2d}: max deviation from start pose {d.max():5.1f} deg; first >5deg at t={int(np.argmax(d>5)) if (d>5).any() else None}", flush=True)
    del pol; torch.cuda.empty_cache()
