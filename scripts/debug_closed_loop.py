"""Closed-loop policy run that logs every command and measured joint position (debug for 'arm does not move').
Mirrors lerobot-rollout's sync path: prepare_observation_for_inference -> preprocessor -> select_action -> postprocessor.
Usage: python scripts/debug_closed_loop.py --policy PATH [--seconds 12] [--set k=v ...]"""
import argparse, time, json, numpy as np, torch
from lerobot.configs.policies import PreTrainedConfig
from lerobot.policies.factory import get_policy_class, make_pre_post_processors
from lerobot.policies.utils import prepare_observation_for_inference
from lerobot.robots.so_follower import SOFollowerRobotConfig, SOFollower
from lerobot.cameras.opencv import OpenCVCameraConfig

ap = argparse.ArgumentParser()
ap.add_argument("--policy", required=True); ap.add_argument("--seconds", type=float, default=12)
ap.add_argument("--set", nargs="*", default=[]); ap.add_argument("--out", default="outputs/debug_closed_loop.npz")
args = ap.parse_args()
cfg = PreTrainedConfig.from_pretrained(args.policy)
for kv in args.set:
    k, v = kv.split("=", 1); setattr(cfg, k, json.loads(v) if v[0] in "0123456789-[{tf" else v)
pol = get_policy_class(cfg.type).from_pretrained(args.policy, config=cfg).to("cuda").eval()
pre, post = make_pre_post_processors(cfg, pretrained_path=args.policy)
cams = {"wrist": OpenCVCameraConfig(index_or_path="/dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0", width=640, height=480, fps=30, fourcc="MJPG"),
        "top": OpenCVCameraConfig(index_or_path="/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0", width=640, height=480, fps=30, fourcc="MJPG")}
robot = SOFollower(SOFollowerRobotConfig(port="/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00", id="so101_follower_1", cameras=cams))
names = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
robot.connect()
S, A = [], []
try:
    pol.reset(); t_end = time.time() + args.seconds
    while time.time() < t_end:
        t0 = time.time(); r = robot.get_observation()
        state = np.array([r[f"{n}.pos"] for n in names], dtype=np.float32)
        obs = prepare_observation_for_inference({"observation.state": state.copy(), "observation.images.top": r["top"], "observation.images.wrist": r["wrist"]},
                                                torch.device("cuda"), "Pick up the red cube and put it in the box", "so_follower")
        with torch.inference_mode():
            a = post(pol.select_action(pre(obs))).squeeze(0).float().cpu().numpy()
        robot.send_action({f"{n}.pos": float(x) for n, x in zip(names, a)})
        S.append(state); A.append(a)
        if len(A) % 15 == 0: print(f"t={len(A):4d} state {np.round(state,1)}  cmd {np.round(a,1)}", flush=True)
        time.sleep(max(0, 1 / 30 - (time.time() - t0)))
finally:
    # like lerobot-rollout: move back to the start pose before torque is released
    cur = np.array([robot.get_observation()[f"{n}.pos"] for n in names]); home = S[0] if S else cur
    for k in range(1, 61):
        robot.send_action({f"{n}.pos": float(x) for n, x in zip(names, cur + (home - cur) * k / 60)}); time.sleep(1 / 30)
    robot.disconnect()
    np.savez(args.out, state=np.array(S), action=np.array(A)); print("saved", args.out)
