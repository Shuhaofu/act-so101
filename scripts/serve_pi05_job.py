"""Start a pi0.5 policy server on HF Jobs (PAID: a10g-large $1.50/h) and print the SSH tunnel command.

Usage:
  python scripts/serve_pi05_job.py --dry-run        # print server config + job script, submit nothing
  python scripts/serve_pi05_job.py --timeout 2h     # submit
Then, in its own terminal (keep open):  ssh -N -L 7447:127.0.0.1:7447 <printed user@host>
Wait for "ready" in `hf jobs logs <id>`, run `bash scripts/eval_run.sh pi05_remote <region>`,
and when done:  hf jobs cancel <id>   (billing stops)

Server config mirrors our dataset (Jeremy1o1/so101_redcube_trim): 6 joint positions, two 480x640
RGB cameras named with the checkpoint's keys (the server drops the rename step, so the laptop
renames top->base_0_rgb, wrist->left_wrist_0_rgb with --rename_map). SSH needs a public key at
https://huggingface.co/settings/keys.
"""

import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

from huggingface_hub import HfApi, get_token

MODEL_REPO = "Jeremy1o1/pi05_so101_redcube_trim_2026-12-24_04-55-55"
MODEL_DIR = "/tmp/pi05"
PORT = 7447
SEMANTICS = "so101_follower_v1"
JOINTS = ["shoulder_pan.pos", "shoulder_lift.pos", "elbow_flex.pos", "wrist_flex.pos", "wrist_roll.pos", "gripper.pos"]


def server_config(rtc_horizon: int = 0) -> dict:
    cam = lambda name: {"name": name, "shape": [480, 640, 3], "dtype": "uint8", "kind": "rgb", "semantics": SEMANTICS}
    return {
        "deployment": "pi05",
        "model": {"repo_or_path": MODEL_DIR, "device": "cuda"},
        "execution": (
            {"action_fps": 30.0}
            if not rtc_horizon
            else {
                "action_fps": 30.0,
                "supported_modes": ["rtc_guided"],
                # execution_horizon must cover the cloud round trip (~0.65 s = 20 steps at 30 Hz)
                "rtc": {"enabled": True, "mode": "guided", "execution_horizon": rtc_horizon, "max_guidance_weight": 10.0},
            }
        ),
        "zenoh": {"listen_endpoints": [f"tcp/127.0.0.1:{PORT}"]},
        "semantics": SEMANTICS,
        "robot_type": "so101_follower",
        "features": [
            {"name": "observation.state", "shape": [6], "dtype": "float32", "kind": "tensor", "names": JOINTS, "semantics": SEMANTICS},
            cam("observation.images.base_0_rgb"),
            cam("observation.images.left_wrist_0_rgb"),
        ],
        "action_feature": {"name": "action", "shape": [6], "dtype": "float32", "kind": "tensor", "names": JOINTS, "semantics": SEMANTICS},
    }


JOB_SCRIPT = f"""
set -euo pipefail
PY="$(command -v python)"
if command -v uv >/dev/null; then uv pip install --python "$PY" -q "lerobot[pi,remote]==0.7.0";
else "$PY" -m pip install -q "lerobot[pi,remote]==0.7.0"; fi
"$PY" -c "import lerobot, torch; print('lerobot', lerobot.__version__, 'torch', torch.__version__, torch.cuda.get_device_name(0))"
hf download {MODEL_REPO} --local-dir {MODEL_DIR} --quiet
printf '%s' "$SERVER_CONFIG" > /tmp/pi05.json
printf '%s' "$LAUNCHER" > /tmp/pi05_server_launch.py
exec "$PY" /tmp/pi05_server_launch.py --config_path=/tmp/pi05.json
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--flavor", default="a10g-large")  # a10g-small has 15 GB RAM < 16.6 GB checkpoint
    ap.add_argument("--timeout", default="2h")
    ap.add_argument("--image", default="huggingface/lerobot-gpu:latest")
    ap.add_argument("--rtc-horizon", type=int, default=0, help="0 = plain chunk mode; e.g. 30 = RTC guided")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = json.dumps(server_config(args.rtc_horizon), indent=2)
    launcher = (Path(__file__).parent / "pi05_server_launch.py").read_text(encoding="utf-8")
    if args.dry_run:
        print(cfg)
        print(JOB_SCRIPT)
        return

    token = get_token()
    if not token:
        raise SystemExit("Not logged in: run `hf auth login` first")
    api = HfApi(token=token)
    job = api.run_job(
        image=args.image,
        command=["bash", "-c", JOB_SCRIPT],
        env={"SERVER_CONFIG": cfg, "LAUNCHER": launcher, "PYTHONUNBUFFERED": "1"},
        secrets={"HF_TOKEN": token},  # private model repo; passed as a job secret, never printed
        flavor=args.flavor,
        timeout=args.timeout,
        name="pi05_policy_server",
        ssh=True,
    )
    print(f"job id: {job.id}\n  logs:   hf jobs logs {job.id}\n  cancel: hf jobs cancel {job.id}")
    while True:
        info = api.inspect_job(job_id=job.id)
        stage = str(info.status.stage)
        ssh_url = getattr(info.status, "ssh_url", None)
        if "ERROR" in stage or "CANCEL" in stage or "COMPLETED" in stage:
            raise SystemExit(f"job ended early: {stage} {info.status.message}")
        if "RUNNING" in stage and ssh_url:
            break
        time.sleep(10)
    u = urlsplit(ssh_url if "://" in ssh_url else f"ssh://{ssh_url}")
    port = f" -p {u.port}" if u.port else ""
    print("\ntunnel (run in its own terminal, keep it open while evaluating):")
    print(f"  ssh -N -L {PORT}:127.0.0.1:{PORT}{port} {u.username}@{u.hostname}")


if __name__ == "__main__":
    main()
