"""Make README GIFs: one successful evaluation episode per method from the top camera (2x speed, 320 px),
plus a VLM-agent GIF from the top-camera snapshot saved at each tool call."""
import glob
from pathlib import Path

import av
import cv2
import numpy as np
import pandas as pd
from PIL import Image

OUT = Path("assets/gifs")
EPISODES = {  # name: (dataset dir, episode index, label)
    "act_te": ("data/eval/rollout_act_te_r2", 0, "ACT + temporal ensemble - region 2"),
    "diffusion": ("data/eval/rollout_diffusion_r3", 1, "Diffusion - region 3"),
    "smolvla_rtc": ("data/eval/rollout_smolvla_rtc_r4", 1, "SmolVLA + RTC - region 4"),
    "pi05_rtc": ("data/eval/rollout_pi05_rtc_r5", 1, "pi0.5 + RTC - region 5"),
}
W, H, SPEED, FPS_OUT = 320, 240, 2, 10


def label(img, text):
    cv2.putText(img, text, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3)
    cv2.putText(img, text, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    return img


def save(frames, path, ms):
    ims = [Image.fromarray(f) for f in frames]
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=ms, loop=0, optimize=True)
    print(path, len(frames), "frames", round(path.stat().st_size / 1e6, 2), "MB")


def policy_gif(name, root, ep, text):
    d = pd.concat(pd.read_parquet(f) for f in sorted(glob.glob(f"{root}/meta/episodes/chunk-000/*.parquet")))
    e = d[d.episode_index == ep].iloc[0]
    key = "videos/observation.images.top"
    t0, t1 = e[f"{key}/from_timestamp"], e[f"{key}/to_timestamp"]
    step = SPEED / FPS_OUT  # seconds of video per GIF frame
    frames, nxt = [], t0
    for f in av.open(f"{root}/videos/observation.images.top/chunk-000/file-000.mp4").decode(video=0):
        if f.time is None or f.time < nxt - 1e-6:
            continue
        if f.time >= t1 - 1e-6:  # the frame at to_timestamp already belongs to the next episode
            break
        img = cv2.resize(f.to_ndarray(format="rgb24"), (W, H), interpolation=cv2.INTER_AREA)
        frames.append(label(img, f"{text}  {f.time - t0:4.1f}s  (x{SPEED})"))
        nxt += step
    save(frames, OUT / f"{name}.gif", int(1000 / FPS_OUT))


def vlm_gif(trial_dir, text):
    tops = sorted(Path(trial_dir).glob("step*_top.jpg")) + [Path(trial_dir) / "after_top.jpg"]
    frames = []
    for i, p in enumerate(t for t in tops if t.exists()):
        img = cv2.resize(cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB), (W, H), interpolation=cv2.INTER_AREA)
        frames.append(label(img, f"{text}  call {i}" if p.name != "after_top.jpg" else f"{text}  done"))
    save(frames, OUT / "vlm_agent.gif", 900)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for n, (root, ep, text) in EPISODES.items():
        policy_gif(n, root, ep, text)
    vlm_gif("outputs/vlm_agent/region5_1224_2354/trial_03", "VLM agent (Claude Haiku 5.5) - region 5")
