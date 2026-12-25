# SO-101 抓红色方块：ACT / Diffusion / SmolVLA / π₀.₅ / VLM agent 真机对比

在一台 SO-101 从臂上，用 [LeRobot 0.7.0](https://github.com/huggingface/lerobot) 训练并评估 4 种模仿学习策略，再加 1 个零样本的 VLM agent（Claude Haiku 5.5 + IK）。5 个方法用同一份数据、同一个场景、同一套评估规则。

**任务**："Pick up the red cube and put it in the box"：把 1 英寸红色方块从 5 个区域之一夹起来，放进固定位置的纸盒。

| ACT + temporal ensemble（区域 2） | Diffusion（区域 3） | SmolVLA + RTC（区域 4） |
|---|---|---|
| ![act](assets/gifs/act_te.gif) | ![diffusion](assets/gifs/diffusion.gif) | ![smolvla](assets/gifs/smolvla_rtc.gif) |
| **π₀.₅ + RTC（区域 5）** | **VLM agent（区域 5，每次调用一帧）** | |
| ![pi05](assets/gifs/pi05_rtc.gif) | ![vlm](assets/gifs/vlm_agent.gif) | |

GIF 来自正式评估里成功的那几次，俯视相机，2 倍速。

## 结果

每个方法测 5 个区域，每个区域 8 次，一共 40 次。每次限时 30 s，方块放进纸盒才算成功。成功率后面括号里是 Wilson 95% 置信区间。

| 方法 | 成功率 | 区域 1 / 2 / 3 / 4 / 5 | 成功用时中位数 | 与 π₀.₅ 比（Fisher 精确检验 p） |
|---|---|---|---|---|
| **π₀.₅ + RTC** | **36/40 = 90.0%**（76.9–96.0%） | 8 / 8 / 6 / 8 / 6 | 14.9 s | — |
| Diffusion（DDIM 10 步） | 32/40 = 80.0%（65.2–89.5%） | 6 / 7 / 8 / 8 / 3 | 15.5 s | 0.35 |
| SmolVLA + RTC | 28/40 = 70.0%（54.6–81.9%） | 8 / 5 / 7 / 8 / 0* | 16.9 s | 0.048 |
| ACT + temporal ensemble | 21/40 = 52.5%（37.5–67.1%） | 5 / 7 / 1 / 3 / 5 | 14.2 s | < 0.001 |
| VLM agent（30 s 内） | 21/40 = 52.5%（37.5–67.1%） | 6 / 7 / 3 / 0 / 5 | 27.3 s | < 0.001 |
| VLM agent（不限时，≤ 25 次调用） | 35/40 = 87.5%（73.9–94.5%） | 8 / 8 / 8 / 3 / 8 | 28.9 s | 1.0 |

\* SmolVLA 在区域 5 测了 3 次，机械臂都没往方块那边去，于是提前停止，没测的 5 次按失败计（[eval/results.csv](eval/results.csv) 里标了 `NOT RUN`）。

- **π₀.₅ 最稳，也最快**。离得最远的区域 5，它是唯一能稳定完成的学习型策略。
- **每个方法都有自己的弱点区域**：ACT 在区域 3（夹不准，夹爪反复开合）；Diffusion 和 SmolVLA 在区域 5（最远的角落）；VLM agent 在区域 4（IK 加夹爪偏移的误差，爪尖压在方块上）。
- **VLM agent 很准，但很慢**：Claude 指出的方块位置和颜色分割的结果只差 0–2 px，可是每次要调用 6–7 次模型，用时约 26–30 s。不限时它是 87.5%，按 30 s 算就只剩 52.5%。
- 40 次的样本不大。π₀.₅ 和 Diffusion、π₀.₅ 和不限时的 VLM 之间，差距还没有统计意义。

对比朋友在同一套 SO-101 上的结果（[Yufeng1216/Lerobot_so101](https://github.com/Yufeng1216/Lerobot_so101)）：π₀.₅ 他是 34/40，这里是 36/40；VLM agent 他是 29/40、成功用时中位数 92 s，这里是 35/40、28.9 s（同样按 ≤ 25 次调用的宽松标准）。

逐次结果见 [eval/results.csv](eval/results.csv)，汇总脚本是 [scripts/eval_summary.py](scripts/eval_summary.py)。

## 硬件与环境

- SO-101 从臂（12 V）+ 主臂（5 V），Feetech STS3215 舵机
- 两个 USB 相机：俯视（top）+ 腕部（wrist），640×480 @ 30 fps，MJPG
- 笔记本：Ubuntu，RTX 3060 Laptop 6 GB（功耗上限 100 W）
- conda 环境 `lerobot`：Python 3.12，lerobot 0.7.0，torch 2.15.0
- 云端：Hugging Face Jobs（Diffusion / SmolVLA / π₀.₅ 训练，π₀.₅ 推理）

## 数据

- 50 条遥操作示范，5 个区域各 10 条，方块的位置和朝向在区域内随机。原始数据 29030 帧，30 fps
- 观测：6 个关节位置 + 两路图像；动作：6 个关节的目标位置
- **剪掉每条开头的静止段**（[scripts/trim_start_idle.py](scripts/trim_start_idle.py)），剩 24955 帧，见下面的“踩过的坑 1”

50 条示范的最后一帧（[scripts/check_episodes.py](scripts/check_episodes.py) 生成）：

![dataset](assets/redcube_dataset_last_frames.jpg)

## 训练与推理

| 方法 | 训练 | 用在哪 | 用时 / 费用 | 推理设置 |
|---|---|---|---|---|
| ACT | 5 万步，batch 8，LeRobot 默认超参 | 本地 RTX 3060 | 5.6 h | temporal ensemble（coeff 0.01，每步重新预测），约 18 ms |
| Diffusion | 10 万步，batch 8 | HF Jobs a10g-large | 7.2 h / $10.7 | DDIM 10 步，约 165–200 ms/块 |
| SmolVLA | 从 `lerobot/smolvla_base` 微调 2 万步，batch 32 | HF Jobs a10g-large | 3.6 h / $5.4 | RTC guided（execution_horizon 10，guidance 10），约 240 ms/块，后台推理 |
| π₀.₅ | 从 `lerobot/pi05_base` 全量微调 3000 步，batch 32，float32 + gradient checkpointing | HF Jobs a100-large | 7.1 h / $17.7 | 云端 a10g-large 上跑 `lerobot-policy-server` + SSH 隧道，RTC guided（horizon 30），往返约 0.72–0.82 s |
| VLM agent | 不训练 | — | 全部评估约 $0.10 | Claude Haiku 5.5，工具调用 + 最小二乘 IK，见下方 |

评估统一用 [scripts/eval_run.sh](scripts/eval_run.sh)：

```bash
bash scripts/eval_run.sh <act_te|diffusion|smolvla_rtc|pi05_rtc> <区域 1-5> [次数=8] [后缀]
```

它调用 `lerobot-rollout --strategy.type=episodic` 录下每一次，同时每 2 秒记录一次显卡的功耗和频率（防止笔记本降频影响结果）。π₀.₅ 的云端服务器用 [scripts/serve_pi05_job.py](scripts/serve_pi05_job.py) 启动。

### VLM agent

[scripts/vlm_agent.py](scripts/vlm_agent.py)：Claude Haiku 5.5（adaptive thinking，effort low），一次只调用一个工具：

- `move_to(x_px, y_px, height_mm, cube_yaw_deg)`：在俯视图上指一个像素，程序把它换算成桌面坐标，再用 IK 移过去
- `nudge`、`gripper(open/close)`（返回夹爪读数）、`move_to_box`、`go_home`、`done`

每一步，模型都会收到带像素刻度尺的俯视图、腕部图，以及夹爪读数、高度、已用时间等状态。像素到桌面坐标的换算，是让夹爪尖碰桌上的 9 个标记点标定出来的：单应矩阵 + 径向下垂补偿（[scripts/touch_calib.py](scripts/touch_calib.py)、[scripts/jog_calib.py](scripts/jog_calib.py)，标定结果在 [config/vlm/](config/vlm/)）。IK 用 URDF + scipy 最小二乘，同时约束位置、夹爪朝向和俯仰（[scripts/grasp_ik.py](scripts/grasp_ik.py)）。

## 踩过的坑

1. **示范开头的 3 秒静止让 Diffusion 不会出发。** 每条示范开头平均有 92 帧停在起始姿态。Diffusion 只看最近 2 帧观测，分不清“刚开始”还是“已经等了很久”，所以一直输出“不动”。剪到只留起步前 10 帧之后，三个方法离开起始姿态都快得多。用一直喂同一张起始画面的测试来验证：[scripts/static_start_test.py](scripts/static_start_test.py)。
2. **从臂的电源接成了 5 V。** 模型发出的指令一直在变，机械臂却一动不动。直接读舵机寄存器，`Present_Voltage` 是 4.8 V，原来主从臂的两个电源接反了。排查脚本：[scripts/debug_closed_loop.py](scripts/debug_closed_loop.py)。
3. **π₀.₅ 不开 RTC 会抽。** 远程推理一个来回约 0.67 s，换新的一段动作时，前后两段接不上，单帧最多跳 57°。改用 RTC guided（horizon 30）后，最大跳动降到约 6°。
4. **SmolVLA 的动作在逐帧抖动。** 相邻帧的动作变化平均 0.8°，人类示范只有 0.08°，ACT 是 0.04°。这是模型输出本身的问题，不是推理跟不上：控制一直是 30 Hz，从来没有断档。评估时没改设置，照实记录。
5. **LeRobot 0.7 远程推理偶尔会让整次运行退出。** 一种是 SSH 隧道断了（把 keepalive 调宽就好了）。另一种是按 → 结束一次的那一刻，正好有一个请求还没回来，接下来的复位阶段客户端不再发请求，10 s 后超时退出。两种情况下已经录完的几次都会保存，剩下的用带后缀的命令补测（例如 `eval_run.sh pi05_rtc 3 5 c`）。
6. **复位时连按 → 会跳过下一次。** 程序在保存视频时，按下的 → 会留到下一阶段才生效，下一次刚开始就被结束，然后保存一个空回合，报 `ValueError: You must add one or several frames`。每个循环只按两次：一次结束这一次，一次结束复位。
7. **VLM agent 的 IK 腕部翻转。** 夹爪朝向原来按 90° 周期取值，夹爪旋转超过 45° 时，下降过程中会突然翻转约 86°。改成按 180° 周期就好了，但这个修复和夹爪偏移的调整（v2）是在评估途中做的。为了 40 次的条件一致，正式结果用的仍是 v1，v2 的代码和数据另存一份。
8. **远处的区域只看俯视图会看错。** 俯视相机是斜着拍的，手臂抬高后在画面里像是已经到了区域 5 的方块旁边，其实离得很远。判断结果要以现场看到的为准。

完整的操作记录（每条命令、每次评估、每个坑的排查过程）都在 [NOTES.md](NOTES.md)，按时间顺序写。

## 已知的不一致

- ACT 和 Diffusion 评估在前；SmolVLA、π₀.₅ 和 VLM agent 评估时，桌上多了 9 个笔画的十字（VLM 标定用的），训练数据里没有。
- 成功与否由操作员现场判断；有疑问的几次用录像的首尾帧核对过，备注在 results.csv 里。
- 用时是操作员按 → 的时刻，比方块真正落进盒子晚零点几秒到几秒。

## 仓库结构

```
NOTES.md                  完整操作记录（中文，按时间顺序）
eval/results.csv          每一次评估的结果：方法、区域、第几次、是否成功、用时、备注
config/calibration/       主从臂标定文件
config/vlm/, config/urdf/ VLM agent 的像素标定和 IK 用的 URDF
config/camera_ref/        俯视相机的参考画面（检查相机有没有被碰动）
scripts/
  eval_run.sh             正式评估（lerobot-rollout + 显卡功耗记录）
  eval_summary.py         成功率、Wilson 置信区间、各区域统计
  eval_review.py          每次评估的首尾帧拼图，用来核对结果
  make_gifs.py            生成 README 里的 GIF
  trim_start_idle.py      剪掉示范开头的静止帧
  check_episodes.py       检查示范是否完整，生成末帧拼图
  static_start_test.py    静止输入测试：模型会不会离开起始姿态
  offline_replay.py       把录好的示范逐帧喂给模型，看预测是否跟得上
  debug_closed_loop.py    闭环运行并记录指令和实际位置
  train_pi05_job.sh       在 HF Jobs 上训练 π₀.₅
  serve_pi05_job.py       在 HF Jobs 上启动 π₀.₅ 推理服务器
  pi05_server_launch.py   放宽 LeRobot 0.7 服务器对 π₀.₅ 输入的检查（2 个相机、6 维状态）
  vlm_agent.py            VLM agent
  grasp_ik.py, touch_calib.py, jog_calib.py, grasp_test.py, hover_test.py, cube_hover_test.py
                          IK、标定和脚本化抓取测试
  align_camera.py, focus_check.py, rerun_preview.py
                          相机对位和对焦
assets/                   README 用到的图片和 GIF
```

数据集和模型都放在 Hugging Face 上（私有），不在这个仓库里。

## 费用

云端合计约 $55，包括试错：两轮 Diffusion 和 SmolVLA 训练（含一次 2 万步验证）约 $34，π₀.₅ 训练和测试约 $19，π₀.₅ 推理约 $1.6，Claude API 约 $0.15。ACT 在本地训练，不花钱。

## 致谢

基于 [LeRobot](https://github.com/huggingface/lerobot) 和 [SO-ARM100/101](https://github.com/TheRobotStudio/SO-ARM100)。很多做法参考了 [Yufeng1216/Lerobot_so101](https://github.com/Yufeng1216/Lerobot_so101)。

## License

MIT
