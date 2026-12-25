"""Make a start/end top-camera montage + episode lengths for one eval session, and summarize its GPU log.
Usage: python scripts/eval_review.py rollout_act_te_r2"""
import sys, csv, numpy as np, cv2
from lerobot.datasets.lerobot_dataset import LeRobotDataset
name = sys.argv[1]
ds = LeRobotDataset(f"local/{name}", root=f"data/eval/{name}")
ep = np.asarray(ds.hf_dataset["episode_index"]); L = np.bincount(ep) / ds.fps; tiles = []
for e in range(ds.num_episodes):
    idx = np.where(ep == e)[0]
    for j, i in enumerate([idx[0], idx[-1]]):
        img = cv2.cvtColor((ds[int(i)]["observation.images.top"].permute(1, 2, 0).numpy() * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        tiles.append(cv2.putText(cv2.resize(img, (320, 240)), f"#{e+1} " + ("start" if j == 0 else f"{L[e]:.1f}s"), (6, 28), 0, 0.8, (0, 255, 0), 2))
while len(tiles) % 8: tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(f"eval/{name}_start_end.jpg", np.vstack([np.hstack(tiles[k:k + 8]) for k in range(0, len(tiles), 8)]))
print("episodes", ds.num_episodes, "lengths", [round(float(x), 1) for x in L])
rows = list(csv.reader(open(f"outputs/eval/gpu_{name}.csv")))[1:]
p = [float(r[1].split()[0]) for r in rows]; c = [float(r[2].split()[0]) for r in rows]; t = [int(r[3]) for r in rows]
print(f"GPU: mean {np.mean(p):.1f} W, {np.mean(c):.0f} MHz, max {max(t)} C, thermal-slowdown samples {sum(r[4].strip() == 'Active' for r in rows)}")
