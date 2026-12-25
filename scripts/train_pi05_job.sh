#!/usr/bin/env bash
# Submit pi0.5 fine-tuning to HF Jobs (paid!). Usage: bash scripts/train_pi05_job.sh STEPS TIMEOUT [FLAVOR]
#   smoke test: bash scripts/train_pi05_job.sh 200 40m
#   full run:   bash scripts/train_pi05_job.sh 3000 9h
# Settings follow docs/lerobot pi05 + friend's proven run (Yufeng1216/Lerobot_so101, 3000 steps, A100, 34/40):
#   full fine-tune, float32 (default), gradient checkpointing, batch 32, quantile norm (dataset has q01/q99),
#   one checkpoint at the end (a full checkpoint with optimizer state is ~66 GB), num_workers 10.
# Requires: PaliGemma licence accepted on the Hub (google/paligemma-3b-pt-224) by the account owner.
set -euo pipefail
STEPS=${1:?steps}; TIMEOUT=${2:?timeout e.g. 40m or 9h}; FLAVOR=${3:-a100-large}
NAME=pi05_so101_redcube_trim; [ "$STEPS" -lt 1000 ] && NAME=${NAME}_smoke
cd ~/act-so101
source ~/miniforge3/etc/profile.d/conda.sh && conda activate lerobot
lerobot-train \
  --dataset.repo_id=Jeremy1o1/so101_redcube_trim \
  --policy.path=lerobot/pi05_base \
  --policy.device=cuda \
  --policy.repo_id=Jeremy1o1/$NAME \
  --rename_map='{"observation.images.top": "observation.images.base_0_rgb", "observation.images.wrist": "observation.images.left_wrist_0_rgb"}' \
  --policy.gradient_checkpointing=true \
  --policy.scheduler_decay_steps=$STEPS \
  --batch_size=32 --steps=$STEPS --save_freq=$STEPS \
  --num_workers=10 --log_freq=$([ "$STEPS" -le 500 ] && echo 10 || echo 100) \
  --job_name=$NAME --output_dir=outputs/train/$NAME \
  --trackio.enable=false \
  --job.target=$FLAVOR --job.timeout=$TIMEOUT --job.detach=true
