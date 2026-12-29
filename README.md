# SO-101 red-cube pick-and-place: ACT / Diffusion / SmolVLA / π₀.₅ / VLM agent on a real arm

**English** | [中文](README.zh-CN.md)

Four imitation-learning policies trained and evaluated with [LeRobot 0.7.0](https://github.com/huggingface/lerobot) on one SO-101 follower arm, plus one zero-shot VLM agent (Claude Haiku 5.5 + IK). All five methods use the same data, the same scene and the same evaluation rules.

**Task**: "Pick up the red cube and put it in the box": pick a 1-inch red cube from one of 5 regions and put it into a cardboard box at a fixed position.

| ACT + temporal ensemble (region 2) | Diffusion (region 3) | SmolVLA + RTC (region 4) |
|---|---|---|
| ![act](assets/gifs/act_te.gif) | ![diffusion](assets/gifs/diffusion.gif) | ![smolvla](assets/gifs/smolvla_rtc.gif) |
| **π₀.₅ + RTC (region 5)** | **VLM agent (region 5, one frame per call)** | |
| ![pi05](assets/gifs/pi05_rtc.gif) | ![vlm](assets/gifs/vlm_agent.gif) | |

The GIFs are successful trials from the formal evaluation, top camera, 2× speed.

## Results

Each method is tested in 5 regions, 8 trials per region, 40 trials in total. Each trial has a 30 s limit; it counts as a success only if the cube ends up in the box. The numbers in brackets are Wilson 95% confidence intervals.

| Method | Success rate | Region 1 / 2 / 3 / 4 / 5 | Median success time | vs. π₀.₅ (Fisher exact test p) |
|---|---|---|---|---|
| **π₀.₅ + RTC** | **36/40 = 90.0%** (76.9–96.0%) | 8 / 8 / 6 / 8 / 6 | 14.9 s | — |
| Diffusion (DDIM 10 steps) | 32/40 = 80.0% (65.2–89.5%) | 6 / 7 / 8 / 8 / 3 | 15.5 s | 0.35 |
| SmolVLA + RTC | 28/40 = 70.0% (54.6–81.9%) | 8 / 5 / 7 / 8 / 0 | 16.9 s | 0.048 |
| ACT + temporal ensemble | 21/40 = 52.5% (37.5–67.1%) | 5 / 7 / 1 / 3 / 5 | 14.2 s | < 0.001 |
| VLM agent (within 30 s) | 21/40 = 52.5% (37.5–67.1%) | 6 / 7 / 3 / 0 / 5 | 27.3 s | < 0.001 |
| VLM agent (no time limit, ≤ 25 calls) | 35/40 = 87.5% (73.9–94.5%) | 8 / 8 / 8 / 3 / 8 | 28.9 s | 1.0 |

- **π₀.₅ is the most reliable and the fastest.** In region 5, the farthest one, it is the only learned policy that succeeds consistently.
- **Each method has its own weak region**: ACT in region 3 (imprecise grasps, the gripper opens and closes repeatedly); Diffusion and SmolVLA in region 5 (the far corner); the VLM agent in region 4 (IK plus gripper-offset error, the fingertips press down on the cube).
- **The VLM agent is accurate but slow**: the cube position Claude points to is within 0–2 px of a color-segmentation result, but each trial takes 6–7 model calls, about 26–30 s. With no time limit it reaches 87.5%; under the 30 s rule only 52.5%.
- 40 trials is a small sample. The gaps between π₀.₅ and Diffusion, and between π₀.₅ and the no-limit VLM agent, are not statistically significant.

Per-trial results are in [eval/results.csv](eval/results.csv); the summary script is [scripts/eval_summary.py](scripts/eval_summary.py).

## Hardware and software

- SO-101 follower (12 V) + leader (5 V), Feetech STS3215 servos
- Two USB cameras: top + wrist, 640×480 @ 30 fps, MJPG
- Laptop: Ubuntu, RTX 3060 Laptop 6 GB (100 W power limit)
- conda env `lerobot`: Python 3.12, lerobot 0.7.0, torch 2.15.0
- Cloud: Hugging Face Jobs (training for Diffusion / SmolVLA / π₀.₅, inference for π₀.₅)

## Data

- 50 teleoperated demonstrations, 10 per region, with random cube position and orientation inside each region. 29030 raw frames at 30 fps
- Observation: 6 joint positions + two camera images; action: 6 target joint positions
- **The idle segment at the start of each episode is trimmed** ([scripts/trim_start_idle.py](scripts/trim_start_idle.py)), leaving 24955 frames; see pitfall 1 below

Last frame of each of the 50 demonstrations (made by [scripts/check_episodes.py](scripts/check_episodes.py)):

![dataset](assets/redcube_dataset_last_frames.jpg)

## Training and inference

| Method | Training | Where | Time / cost | Inference |
|---|---|---|---|---|
| ACT | 50k steps, batch 8, LeRobot default hyperparameters | local RTX 3060 | 5.6 h | temporal ensemble (coeff 0.01, re-predict every step), about 18 ms |
| Diffusion | 100k steps, batch 8 | HF Jobs a10g-large | 7.2 h / $10.7 | DDIM 10 steps, about 165–200 ms per chunk |
| SmolVLA | fine-tuned from `lerobot/smolvla_base` for 20k steps, batch 32 | HF Jobs a10g-large | 3.6 h / $5.4 | RTC guided (execution_horizon 10, guidance 10), about 240 ms per chunk, background inference |
| π₀.₅ | full fine-tune from `lerobot/pi05_base` for 3000 steps, batch 32, float32 + gradient checkpointing | HF Jobs a100-large | 7.1 h / $17.7 | `lerobot-policy-server` on a cloud a10g-large + SSH tunnel, RTC guided (horizon 30), round trip about 0.72–0.82 s |
| VLM agent | no training | — | about $0.10 for the whole evaluation | Claude Haiku 5.5, tool calls + least-squares IK, see below |

All policy evaluations use [scripts/eval_run.sh](scripts/eval_run.sh):

```bash
bash scripts/eval_run.sh <act_te|diffusion|smolvla_rtc|pi05_rtc> <region 1-5> [trials=8] [suffix]
```

It runs `lerobot-rollout --strategy.type=episodic`, which records every trial, and logs GPU power and clock every 2 s (so laptop throttling cannot skew the results). The π₀.₅ cloud server is started with [scripts/serve_pi05_job.py](scripts/serve_pi05_job.py).

### VLM agent

[scripts/vlm_agent.py](scripts/vlm_agent.py): Claude Haiku 5.5 (adaptive thinking, effort low), one tool call at a time:

- `move_to(x_px, y_px, height_mm, cube_yaw_deg)`: point at a pixel in the top view; the program converts it to table coordinates and moves there with IK
- `nudge`, `gripper(open/close)` (returns the gripper reading), `move_to_box`, `go_home`, `done`

At every step the model gets the top view with pixel rulers, the wrist view, and the state (gripper reading, height, elapsed time). The pixel-to-table mapping was calibrated by touching 9 marks on the table with the gripper tip: a homography plus a radial sag correction ([scripts/touch_calib.py](scripts/touch_calib.py), [scripts/jog_calib.py](scripts/jog_calib.py); results in [config/vlm/](config/vlm/)). IK uses the URDF + scipy least squares, constraining position, gripper yaw and pitch together ([scripts/grasp_ik.py](scripts/grasp_ik.py)).

## Pitfalls

1. **A 3 s idle start in the demos kept Diffusion from moving.** Each demo started with 92 frames at the start pose on average. Diffusion only sees the last 2 observations, so it cannot tell "just started" from "has been waiting a long time", and it kept outputting "stay still". After trimming to 10 frames before motion, all three methods leave the start pose much sooner. Verified with a test that keeps feeding the same start image: [scripts/static_start_test.py](scripts/static_start_test.py).
2. **The follower was powered with 5 V.** The model's commands kept changing but the arm did not move. Reading the servo registers directly showed `Present_Voltage` at 4.8 V: the leader and follower power supplies had been swapped. Debug script: [scripts/debug_closed_loop.py](scripts/debug_closed_loop.py).
3. **π₀.₅ is jerky without RTC.** A remote inference round trip takes about 0.67 s, and when a new action chunk starts it does not join the previous one; a single frame jumped by up to 57°. With RTC guided (horizon 30) the largest jump is about 6°.
4. **SmolVLA's actions jitter frame to frame.** The mean change between consecutive actions is 0.8°, vs. 0.08° in the human demos and 0.04° for ACT. This comes from the model output, not from inference falling behind: control stayed at 30 Hz with no gaps. The evaluation kept the settings unchanged.
5. **LeRobot 0.7 remote inference sometimes ends the whole run.** One cause is the SSH tunnel dropping (fixed with a longer keepalive). The other is pressing → to end a trial while a request is still in flight: the client sends no requests during the following reset phase and times out after 10 s. In both cases the trials already recorded are saved.
6. **Pressing → repeatedly during reset skips the next trial.** While the program saves the video, a → press is held until the next phase, so the next trial ends as soon as it starts and an empty episode is saved, raising `ValueError: You must add one or several frames`. Press only twice per cycle: once to end the trial, once to end the reset.
7. **IK wrist flip in the VLM agent.** The gripper yaw used to be taken modulo 90°; when the gripper rotated past 45°, the wrist suddenly flipped by about 86° during the descent. Taking it modulo 180° fixes this, but the fix and a gripper-offset adjustment (v2) were made in the middle of the evaluation. To keep all 40 trials under the same conditions, the formal results use v1; the v2 code and data are kept separately.
8. **The top view alone is misleading for far regions.** The top camera looks down at an angle, so a raised arm looks as if it is already next to the cube in region 5 when it is actually far away. Results are judged from what is seen on site.

## Known inconsistencies

- ACT and Diffusion were evaluated first; when SmolVLA, π₀.₅ and the VLM agent were evaluated, the table had 9 drawn crosses (used for the VLM calibration) that are not in the training data.
- Times are when the operator pressed →, which is a fraction of a second to a few seconds after the cube actually drops into the box.

## Repository layout

```
eval/results.csv          every evaluation trial: method, region, trial, success, time, notes
config/calibration/       leader/follower calibration files
config/vlm/, config/urdf/ VLM agent pixel calibration and the URDF used for IK
config/camera_ref/        top-camera reference images (to check the camera has not moved)
scripts/
  eval_run.sh             formal evaluation (lerobot-rollout + GPU power log)
  eval_summary.py         success rate, Wilson CI, per-region counts
  eval_review.py          first/last-frame grid of each trial, for reviewing results
  make_gifs.py            makes the GIFs in this README
  trim_start_idle.py      trims idle frames at the start of the demos
  check_episodes.py       checks the demos are complete, makes the last-frame grid
  static_start_test.py    static-input test: does the model leave the start pose
  offline_replay.py       feeds recorded demos to the model frame by frame to check its predictions
  debug_closed_loop.py    runs closed loop and logs commands vs. actual positions
  train_pi05_job.sh       trains π₀.₅ on HF Jobs
  serve_pi05_job.py       starts the π₀.₅ inference server on HF Jobs
  pi05_server_launch.py   relaxes the LeRobot 0.7 server's input check for π₀.₅ (2 cameras, 6-dim state)
  vlm_agent.py            VLM agent
  grasp_ik.py, touch_calib.py, jog_calib.py, grasp_test.py, hover_test.py, cube_hover_test.py
                          IK, calibration and scripted grasp tests
  align_camera.py, focus_check.py, rerun_preview.py
                          camera alignment and focus
assets/                   images and GIFs used in the README
```

The datasets and models are on Hugging Face (private), not in this repository.

## Cost

About $55 of cloud compute in total, including trial and error: two rounds of Diffusion and SmolVLA training (including one 20k-step validation run) about $34, π₀.₅ training and tests about $19, π₀.₅ inference about $1.6, Claude API about $0.15. ACT was trained locally at no cost.

## Acknowledgements

Built on [LeRobot](https://github.com/huggingface/lerobot) and [SO-ARM100/101](https://github.com/TheRobotStudio/SO-ARM100).

## License

MIT
