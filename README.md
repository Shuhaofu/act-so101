# ACT on SO-101：抓取耳机盒放进纸盒

在一对 SO-101 主从臂上，用 [LeRobot](https://github.com/huggingface/lerobot) 复现 ACT（[Action Chunking with Transformers, arXiv 2304.13705](https://arxiv.org/abs/2304.13705)）。

**任务**：从 5 个区域之一夹起黑色耳机盒，放进固定位置的棉签纸盒，然后回到起始姿态。

| 俯视相机 | 腕部相机 |
|---|---|
| ![top](assets/top_view.jpg) | ![wrist](assets/wrist_view.jpg) |

## 进度

| 步骤 | 状态 |
|---|---|
| 1. 端口识别 + 主从臂标定 | ✅ |
| 2. 带相机遥操作（30 Hz） | ✅ |
| 3. 录制 50 条示范（5 区域 × 10） | ✅ 35186 帧，实测 29.9 Hz |
| 4. 可视化 + 回放检查，清理截断条目 | ✅ |
| 5. 训练 ACT | ⏳ |
| 6. 真机部署评估 | ⏳ |

## 硬件与环境

- SO-101 follower（12 V）+ leader（5 V），Feetech STS3215 舵机
- 两个 USB 相机：俯视（top）+ 腕部（wrist），640×480 @ 30 fps，MJPG
- Ubuntu，RTX 3060 Laptop 6 GB，driver 580（CUDA 13.0）
- conda 环境 `lerobot`：Python 3.12，lerobot 0.7.0，torch 2.15.0+cu132

## 数据集

- 50 条示范，每条 20–30 s，共 35186 帧，30 fps
- 观测：6 维关节位置 + 两路图像；动作：6 维关节目标位置
- 5 个区域，每区 10 条；耳机盒朝向固定，区域内随机偏移 1–2 cm
- 抓法统一：夹爪竖直朝下，沿耳机盒短边夹取

所有条目的最后一帧（[scripts/check_episodes.py](scripts/check_episodes.py) 生成，绿色 = 完整）：

![dataset](assets/dataset_last_frames.jpg)

### 踩过的坑：示范被截断

最初录制时每条限时 20 s，有 18 条在任务完成前就被截断（没松手，或没回到起始姿态）。回放时这类条目看起来就像"卡在一半"。处理方法：用 `lerobot-edit-dataset --operation.type=delete_episodes` 删掉这 18 条，再以 30 s 时限补录。

![truncated](assets/truncated_episodes_last_frames.jpg)

## 训练配置

ACT 使用 LeRobot 默认值：`chunk_size=100`、`n_action_steps=100`、`use_vae=True`、`kl_weight=10`、不开 temporal ensemble、ResNet-18 backbone、lr 1e-5、batch 8。训练 50000 步（约 11 个 epoch）。

```bash
lerobot-train --dataset.repo_id=local/so101_earcase --dataset.root=data/so101_earcase \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --output_dir=outputs/train/act_so101_earcase --job_name=act_so101_earcase \
  --steps=50000 --save_freq=10000 --trackio.enable=false
```

## 结果

待训练和真机评估完成后补充。

## 仓库结构

```
NOTES.md            完整操作记录：端口、id、相机、每一步验证过的命令和踩过的坑
config/calibration/ 主从臂标定文件（拷到 ~/.cache/huggingface/lerobot/calibration/ 即可复用）
scripts/
  rerun_preview.py  只开相机、不连机械臂的 rerun 实时预览，用来调相机角度
  check_episodes.py 检查每条示范是否完整（夹取 → 松手 → 回到起始姿态），并生成末帧拼图
assets/             README 用到的图片
```

完整命令（标定、遥操作、录制、回放、清理数据、训练）见 [NOTES.md](NOTES.md)。

## 致谢

基于 [LeRobot](https://github.com/huggingface/lerobot) 和 [SO-ARM100/101](https://github.com/TheRobotStudio/SO-ARM100)。

## License

MIT
