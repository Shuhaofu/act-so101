#!/usr/bin/env bash
# Formal evaluation: one region = one session of 8 episodes, recorded with lerobot-rollout episodic strategy.
# Usage: bash scripts/eval_run.sh <method> <region 1-5> [num_episodes=8] [tag, e.g. redo]
#   methods: act_te | act | diffusion | smolvla_rtc | pi05_remote (needs serve_pi05_job.py server + SSH tunnel)
# Keys during the session: → (Right) end episode early (press as soon as the cube is in the box) / end reset early,
#                          ← (Left) discard & redo the episode (only for setup mistakes), Esc stop the session.
set -euo pipefail
METHOD=$1; REGION=$2; N=${3:-8}; TAG=${4:-}
cd ~/act-so101
source ~/miniforge3/etc/profile.d/conda.sh && conda activate lerobot
case $METHOD in
  act_te)      P=(--policy.path=outputs/train/act_so101_redcube_trim/checkpoints/last/pretrained_model --policy.temporal_ensemble_coeff=0.01 --policy.n_action_steps=1) ;;
  act)         P=(--policy.path=outputs/train/act_so101_redcube_trim/checkpoints/last/pretrained_model) ;;
  diffusion)   P=(--policy.path=outputs/train/diffusion_so101_redcube_trim/pretrained_model --policy.noise_scheduler_type=DDIM --policy.num_inference_steps=10) ;;
  smolvla_rtc) P=(--policy.path=outputs/train/smolvla_so101_redcube_trim/pretrained_model "--rename_map={\"observation.images.top\": \"observation.images.camera1\", \"observation.images.wrist\": \"observation.images.camera2\"}" --inference.type=rtc --inference.rtc.mode=guided --inference.rtc.execution_horizon=10 --inference.rtc.max_guidance_weight=10.0) ;;
  pi05_remote) P=(--inference.type=remote --inference.deployment=pi05 --inference.semantics=so101_follower_v1 --inference.encoding=jpeg --inference.refill_seconds=1.0 "--rename_map={\"observation.images.top\": \"observation.images.base_0_rgb\", \"observation.images.wrist\": \"observation.images.left_wrist_0_rgb\"}") ;;
  pi05_rtc)    P=(--inference.type=remote --inference.mode=rtc_guided --inference.deployment=pi05 --inference.semantics=so101_follower_v1 --inference.encoding=jpeg --inference.refill_seconds=1.0 "--rename_map={\"observation.images.top\": \"observation.images.base_0_rgb\", \"observation.images.wrist\": \"observation.images.left_wrist_0_rgb\"}") ;;
  *) echo "unknown method $METHOD"; exit 1 ;;
esac
DEV=(--device=cuda); [[ "$METHOD" == pi05_* ]] && DEV=()   # remote rollout rejects local --device
NAME=rollout_${METHOD}_r${REGION}${TAG:+_$TAG}
ROOT=data/eval/$NAME
if [ -e "$ROOT" ]; then echo "$ROOT already exists - not overwriting. Move it away first if you want to redo this region."; exit 1; fi
mkdir -p outputs/eval
GPU_LOG=outputs/eval/gpu_${NAME}.csv
nvidia-smi --query-gpu=timestamp,power.draw,clocks.sm,temperature.gpu,clocks_event_reasons.sw_thermal_slowdown,clocks_event_reasons.sw_power_cap --format=csv -lms 2000 > "$GPU_LOG" &
GPU_PID=$!; trap 'kill $GPU_PID 2>/dev/null' EXIT
echo "=== $METHOD  region $REGION  $N episodes  ->  $ROOT  (GPU log: $GPU_LOG)"
lerobot-rollout --strategy.type=episodic "${P[@]}" \
  --dataset.repo_id=local/$NAME --dataset.root=$ROOT --dataset.no_stamp=true --dataset.push_to_hub=false \
  --dataset.single_task="Pick up the red cube and put it in the box" \
  --dataset.num_episodes=$N --dataset.episode_time_s=30 --dataset.reset_time_s=60 \
  --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 \
  --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" \
  --task="Pick up the red cube and put it in the box" "${DEV[@]}" --display_data=false 2>&1 | tee outputs/eval/${NAME}.log
