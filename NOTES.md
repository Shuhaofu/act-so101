# ACT on SO-101 — NOTES

## 环境
- conda：miniforge3（`source ~/miniforge3/etc/profile.d/conda.sh && conda activate lerobot`），env `lerobot`，Python 3.12.16
- GPU：NVIDIA GeForce RTX 3060 Laptop GPU，6 GB 显存
- 驱动：580.196.07（nvidia-smi 显示 CUDA 13.0，即驱动最高支持 CUDA 13.0）
- lerobot 0.7.0（PyPI 安装），torch 2.15.0+cu132，torchvision 0.29.2+cu132
  - cu132 > 驱动的 13.0，但 GPU 矩阵乘实测正常（CUDA 13.x 小版本兼容）；训练若报 PTX/kernel 错误再考虑换 cu130 版 torch
- feetech 支持已就绪（`lerobot[feetech]` 无需再装新包，FeetechMotorsBus 可导入）
- 串口权限：已 `sudo usermod -aG dialout $USER` 并重新登录（2026-12-09），无需 chmod

## 端口（2026-12-09 用 lerobot-find-port 确认）
| 臂 | 电源 | 控制板序列号 | 当时的 ttyACM | 固定路径（命令里用这个） |
|---|---|---|---|---|
| follower | 12V | 5B90101226 | /dev/ttyACM0 | `/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00` |
| leader | 5V | 5B79082527 | /dev/ttyACM1 | `/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B79082527-if00` |

ttyACM0/1 编号会随拔插/重启变化，by-id 路径跟着板子走，不会变。

## id（所有命令统一使用）
- follower：`--robot.id=so101_follower_1`
- leader：`--teleop.id=so101_leader_1`
- 标定文件位置：`~/.cache/huggingface/lerobot/calibration/`（robots/so101_follower/、teleoperators/so101_leader/ 下，以 id 命名的 json）

## 相机（2026-12-11 抓帧确认，样图在 camera_check/）
| 名字 | 设备 | 固定路径（命令里用这个） | 640x480 MJPG 实测 fps |
|---|---|---|---|
| wrist | Generic USB HD Camera（当时 /dev/video0） | `/dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0` | 30.5 ✅ |
| top | HHWei USB Camera（当时 /dev/video4） | `/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0` | 25.2 ⚠️ 自动曝光 300（=30ms），光线不足导致掉帧 |
| （不用） | Azurewave USB2.0 HD UVC WebCam（/dev/video2） | — | — |

- 补光后（2026-12-11）复测：wrist 30.0 fps，top 30.0 fps ✅。光线一暗 top 就会掉到 25 fps，录数据前要开灯
- 本机 OpenCV 是 headless 版，cv2.imshow 不能用；看画面用 `--display_data=true`（rerun）
- 每个摄像头有 index0/index1 两个节点，只有 index0 出图
- lerobot 的 `index_or_path` 接受路径；建议加 `fourcc: MJPG`

## 可用命令
> 每个新终端先 `conda activate lerobot`。在 app 消息框里直接跑命令时每次是新 shell，要写成 `conda activate lerobot && <命令>`。

### 标定 follower（2026-12-12 00:18 重标 ✅，修正 wrist_roll 零点）
```bash
lerobot-calibrate --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1
```
- 已有标定时提示要输 `c` 才重新标定，直接回车 = 沿用旧文件
- 文件：`~/.cache/huggingface/lerobot/calibration/robots/so_follower/so101_follower_1.json`
- 结果（ticks）：pan 738–3454，lift 817–3214，elbow 879–3076，wrist_flex 809–3160，wrist_roll 0–4095（自动，homing_offset=-1670），gripper 2043–3504
### 标定 leader（2026-12-09 01:16 完成 ✅）
```bash
lerobot-calibrate --teleop.type=so101_leader --teleop.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B79082527-if00 --teleop.id=so101_leader_1
```
- 文件：`~/.cache/huggingface/lerobot/calibration/teleoperators/so_leader/so101_leader_1.json`
- 结果（ticks）：pan 856–3578，lift 873–3250，elbow 828–3041，wrist_flex 836–3153，wrist_roll 0–4095（自动），gripper 2042–3222
- 不要用 `echo c | lerobot-calibrate ...`：后续 input() 会 EOFError。手动输 `c`。
- 建议先转夹爪再转其他关节（两条臂都出现过漏转夹爪）

### follower 标定的坑
- 踩过的坑：① 中位时 wrist_flex 没摆正中 → 读数绕圈成 0–4086；② 忘了转夹爪 → gripper 范围只有 4；③ wrist_roll 是整圈电机，零点 = 按第一次回车时的手腕角度。follower 第一次标定时手腕转了 90°，遥操作时爪子左右张合而 leader 手柄朝下 → 必须按示意图：follower 活动爪在上（上下张合），leader 手柄朝正下方；④ elbow 没转到底 → 中点偏 ~15°。检查标准：各关节范围 >1000，且非 wrist_roll 的关节不出现 0 或 >4000

### 遥操作（带摄像头，2026-12-12 验证 ✅：上下张合、手腕同向、30 Hz）
```bash
lerobot-teleoperate --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" --teleop.type=so101_leader --teleop.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B79082527-if00 --teleop.id=so101_leader_1 --fps=30 --display_data=true
```
- `--fps=30`（默认 60），与相机/录制一致；实测 29.77 Hz，work 均值 5.9 ms，最差 10.5 ms
- rerun 内存上限 1GB 的提示、关掉 rerun 窗口后的 gRPC 报错都不影响遥操作
- 2026-12-12 15:22:33 top 相机 USB 断开（内核日志 `usb 3-2: USB disconnect`，2 秒后重新枚举）→ 遥操作报 `read thread is not running` 退出。疑似调相机时碰松线。by-id 路径在重连后仍有效。录制时若再出现要查线/换 USB 口
- 2026-12-13 14:41:17 wrist 相机 USB 断开（`usb 3-1: USB disconnect`，1 秒后重连，/dev/video0→video1，by-id 路径仍有效）。程序不会自动重连，断开后只能重启命令。两个相机都直连笔记本 USB（bus 3 port 1/2），舵机板在 port 4 的 hub 上。
  → 录制前：固定好相机线（腕部线沿手臂扎好、关节处留余量），USB 插头用胶带固定

### 测试录制（2026-12-13 19:40 ✅：2 条，每条 599 帧，实测 29.90 Hz，0 帧超时）
```bash
lerobot-record --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" --teleop.type=so101_leader --teleop.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B79082527-if00 --teleop.id=so101_leader_1 --display_data=true --dataset.repo_id=local/test_record --dataset.root=data/test_record --dataset.push_to_hub=false --dataset.no_stamp=true --dataset.fps=30 --dataset.num_episodes=2 --dataset.episode_time_s=20 --dataset.reset_time_s=15 --dataset.single_task="Pick up the black earphone case and put it in the box"
```
- 数据：`data/test_record`（本地，不上传 HF；HF 未登录）。视频编码 libsvtav1
- 按键：→ 提前结束本条/复位，← 重录本条，Esc 停止
- 录完退出后 follower 扭矩没释放（掰不动，串口上已无进程）→ 托住手臂，拔插 12V 即可
- 录制结束后 rerun 窗口仍会开着占 CPU，手动关掉
- 2026-12-13 20:08 遥操作启动时 `ConnectionError: Failed to enable torque ... 'wrist_roll' (motor ID 5): Operation timed out`。只读 ping 6 个舵机均 20/20、电压 ~12V、温度 34–35°C、Status 0 → 偶发丢包，按紧 wrist_flex↔wrist_roll 的 3 针线后重跑即正常。若反复出现再查线

### 正式录制 data/so101_earcase（5 区域 × 10 条，每区单独跑一次）
- 第 1 次运行之后都加 `--resume=true`，`--dataset.num_episodes` = 本次新增条数（源码确认：resume 追加到同一数据集）
- 坑：录制失败（如串口被占）也会留下空的 `data/so101_earcase/meta/info.json`，非 resume 重跑会因目录已存在而报错 → 确认 0 条后删掉该目录
- 坑：串口 busy = 别的终端里遥操作没退出。切换命令前确认上个程序已回到提示符
- 坑（2026-12-13 20:25、20:28 各一次）：复位计时已结束、程序正在保存上一条时按 →，按键会被记住，下一条刚开始就被结束（0 帧）→ 复位结束保存时 `ValueError: You must add one or several frames...` 崩溃。已存条目不受影响。原因见源码：exit_early 标志在 record_loop 里才清零。对策：复位阶段不按 →，等 15 s 自动进入下一条；→ 只用来提前结束录制中的那条。若看到 'Recording episode N' 紧接着 'Reset the environment'，在复位里按 ← 丢弃空条，避免崩溃
- 进度：区域 1 ✅ 2026-12-13 20:38，episode 0–9（各 598/599 帧，29.88 Hz，0 超时）。下一批：`--resume=true --dataset.num_episodes=10`
- 进度：区域 2 ✅ 2026-12-13，episode 10–19
- 进度：区域 3 ✅ 2026-12-13，episode 20–29
- 进度：区域 4 ✅ 2026-12-13，episode 30–39
- 进度：区域 5 ✅ 2026-12-13，episode 40–49。共 50 条齐全

### 回放（2026-12-13 22:50，episode 0 运行正常：29.81 Hz，0 超时，20.1 s）
```bash
lerobot-replay --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --dataset.repo_id=local/so101_earcase --dataset.root=data/so101_earcase --dataset.episode=0
```
- 只用 follower，不需要相机/leader。开始时会直接驱动到第一帧，先把手臂摆到起始姿态附近

### 数据清理（2026-12-13 22:56）
- 回放 ep0 "卡在一半"不是硬件问题：20 s 时限到时任务没做完，数据本身被截断
- 用末帧俯视图 + 夹爪读数核查：0、1、2、9、31 没松手/没夹到 → 删除；3–8、10、25、26、30、34、44、46 已放进纸盒、只是没回起始姿态 → 保留
```bash
lerobot-edit-dataset --repo_id=local/so101_earcase --root=data/so101_earcase --new_repo_id=local/so101_earcase --new_root=data/so101_earcase --operation.type=delete_episodes --operation.episode_indices="[0, 1, 2, 9, 31]"
```
- 必须同时给 --new_root=原目录 才是原地修改（否则输出到 ~/.cache/huggingface/lerobot/...）；原数据备份在 `data/so101_earcase_old`
- 删除后 45 条、26910 帧，重新编号 0–44，抽查 4 条与备份逐帧一致
- 补录：区域 1 ×4、区域 4 ×1，`--dataset.episode_time_s=30`
- 22:58 改为删除全部 18 条截断条目（再删当前编号 [0,1,2,3,4,5,6,21,22,26,29,39,41]）→ 32 条、19136 帧，逐条与原始数据核对一致
  - 保留的原编号：11–24、27–29、32、33、35–43、45、47–49
  - 备份：`data/so101_earcase_orig50`（原始 50 条），`data/so101_earcase_old`（中间的 45 条版本，可删）。注意：原地修改会先 rmtree 旧的 `_old`，所以要保留的备份需先改名
  - 各区现有：区1 0、区2 9、区3 8、区4 7、区5 8 → 补录 区1×10、区2×1、区3×2、区4×3、区5×2（共 18），`--dataset.episode_time_s=30`
  - 20 s / 30 s 混用不影响：ACT 按帧采样 chunk，条目长短本来就不同
- 补录区域 1 ✅ 23:0x：episode 32–41，10 条全部完整（松手、回到起始姿态、末帧耳机盒在纸盒里）。总计 42 条
- 补录完成 ✅ 23:19：episode 42–49（区2×1、区3×2、区4×3、区5×2）。最终 50 条、35186 帧，编号 0–49 连续，启发式检查 0 条异常，末帧耳机盒都在纸盒里

### 训练（准备中）
- 已核对 ACTConfig 默认值：chunk_size=100、n_action_steps=100、use_vae=True、kl_weight=10、temporal_ensemble_coeff=None（不开时间集成）、resnet18、lr 1e-5
- TrainPipelineConfig 默认：batch_size=8、steps=100000、save_freq=20000、num_workers=4
- 文档（il_robots）：policy.push_to_hub 默认开 → 本地用 `--policy.push_to_hub=false`；跟踪默认 Trackio，但 trackio 未安装 → `--trackio.enable=false`
- 50 条 / 35186 帧，batch 8 → 1 epoch ≈ 4400 步；文档说 IL 一般 5–10 epoch 收敛 → 先跑 50000 步（≈11 epoch），每 10000 步存一次
- 2026-12-13 首次 lerobot-train 报 `'accelerate' is required` → `pip install "lerobot[training]==0.7.0"`（只新增 accelerate、trackio 等，torch 2.15.0+cu132 未变，CUDA 可用）
- 2026-12-13 23:48 开始训练 ✅（命令同上）。52M 参数，显存 3.72 GB / 6 GB，0.34 s/步（数据加载 0.002 s，不是瓶颈）→ 5 万步约 4.7 h。
  前 800 步：loss 6.69→2.21，l1 0.54→0.40，kld 0.62→0.18，正常下降。checkpoint：outputs/train/act_so101_earcase/checkpoints/{010000,...,050000,last}
  断了续训：`lerobot-train --config_path=outputs/train/act_so101_earcase/checkpoints/last/pretrained_model/train_config.json --resume=true`
- 2026-12-14 00:36 训练在第 8672 步中断：**合上笔记本盖子 → 系统挂起**（journal: "Lid closed. Suspending..."）→ 唤醒后 GPU MMU fault（NVRM Xid 31），驱动要求重启（Xid 154 / nvidia-smi "GPU Recovery Action: Reboot"）→ `CUDA error: unspecified launch failure`。
  第一个 checkpoint 在 10000 步，所以没有可续训的存档，需重启电脑后从头训。中断前 loss 0.23、l1 0.167，下降正常。
  对策：训练命令前加 `systemd-inhibit --what=sleep:idle:handle-lid-switch --why="lerobot training"`（只在命令运行期间阻止休眠/合盖挂起，不改系统设置）；save_freq 改 5000

### 训练完成（2026-12-14 05:32）
- 50000 步跑完，用时 4h45m，约 11.4 epoch；最终 loss 0.076（l1 0.073，kld≈0）
- checkpoint：outputs/train/act_so101_earcase/checkpoints/{005000..050000}，last -> 050000

## 第 6 步：真机评估（lerobot-rollout，base 策略，flag 已用 --help 核对）
```
lerobot-rollout --strategy.type=base --policy.path=outputs/train/act_so101_earcase/checkpoints/last/pretrained_model --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" --task="Pick up the black earphone case and put it in the box" --device=cuda --display_data=true --duration=30
```
- 2026-12-14 23:51 首次 rollout（ckpt 050000，30s）：区域1 ✅ 成功放进纸盒；区域5 ❌ 失败（原因待记录）。循环 29.64 Hz，推理约 19 ms
- 23:53 区域5 单独运行（起始姿态 + 45s）：✅ 完美成功。教训：每次测试都要单独运行，并从起始姿态开始
- base 策略不录制任何数据，Rerun 窗口里的画面也会因 1GiB 上限被丢弃 → 想回放需改用 episodic 策略（行为同 lerobot-record，各集之间机械臂回到初始姿态）

### 评估录制（episodic，可回放；参数已核对 rollout/configs.py）
```
lerobot-rollout --strategy.type=episodic --policy.path=outputs/train/act_so101_earcase/checkpoints/last/pretrained_model --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" --task="Pick up the black earphone case and put it in the box" --device=cuda --display_data=false --dataset.repo_id=local/rollout_act_draft --dataset.root=data/rollout_act_draft --dataset.single_task="Pick up the black earphone case and put it in the box" --dataset.push_to_hub=false --dataset.no_stamp=true --dataset.fps=30 --dataset.num_episodes=10 --dataset.episode_time_s=45 --dataset.reset_time_s=20
```
回放：`lerobot-dataset-viz --repo-id local/rollout_act_draft --root data/rollout_act_draft --episode-index 0`

### 代码位置与 temporal ensemble
- 所有代码都来自 pip 安装的 lerobot 0.7.0：~/miniforge3/envs/lerobot/lib/python3.12/site-packages/lerobot/
  - 模型：policies/act/modeling_act.py；超参：policies/act/configuration_act.py
  - 训练入口：scripts/lerobot_train.py；评估入口：scripts/lerobot_rollout.py + rollout/
- 当前模型没有使用 temporal ensemble（temporal_ensemble_coeff=None，n_action_steps=100：每次推理执行完 100 步再重新推理）
- TE 只在推理阶段生效，不用重新训练。rollout 时加 `--policy.temporal_ensemble_coeff=0.01 --policy.n_action_steps=1`（论文用的系数就是 0.01；源码要求 n_action_steps 必须为 1）
- 2026-12-15 00:02 开启 TE（coeff 0.01，n_action_steps=1，区域1，45s）：✅ 成功，动作更平滑。实际 29.63 Hz，每步推理平均 16.6 ms，每帧约剩 15.8 ms 余量；只有 1 帧超时（117 ms 一次偶发卡顿）

### 正式评估计划
- 两组对比：A 组无 TE / B 组开 TE；都用 ckpt 050000、episodic 策略、每个区域 2 集，共 10 集
- 数据集：data/rollout_act_noTE、data/rollout_act_TE；每集结果由人工记录（A/B/C/D）

## 总体路线（2026-12-15 定；参照朋友的 Yufeng1216/Lerobot_so101）
同一个任务、同一份数据（data/so101_earcase）、同一套评估协议，依次复现：ACT → Diffusion → SmolVLA → π₀.₅ →（可选）VLM agent
- 评估协议（和朋友一致）：5 个区域 × 8 次 = 40 次；30 秒内把耳机盒放进纸盒算成功；episodic 策略全程录像；报告成功率、Wilson 95% CI、各区域成功次数、成功耗时中位数
- 场景固定：纸盒、区域标记、两个摄像头都不能动（拍照存档）；光照尽量一致
- 跑法：每个区域单独跑一次（num_episodes=8），第一次不加 --resume，之后都加 --resume=true（rollout/context.py 支持 LeRobotDataset.resume）
- ACT 两组：rollout_act_TE（--policy.temporal_ensemble_coeff=0.01 --policy.n_action_steps=1）和 rollout_act_noTE
- 坑：rollout 录制的数据集名必须以 `rollout_` 开头（rollout/context.py:447 会检查），否则报 ValueError。所以评估集改名为 rollout_act_TE / rollout_act_noTE；报错时还没建目录，没有留下空文件夹

### 顶部相机对齐（scripts/align_camera.py）
- 参考图：config/camera_ref/top_ref_v1.png（50 条训练数据第一帧的逐像素中位数，耳机盒被去掉，只留下固定场景）
- 生成：`python scripts/align_camera.py make-ref`（已生成；不需要相机）
- 检查：`python scripts/align_camera.py check`（占用顶部相机，要先关掉 lerobot 程序；机械臂放在起始姿态；rerun 显示实时画面、叠加图、差异图，终端打印 dx/dy/rot/scale，全部接近 0 时显示 OK）
- 自测：把参考图人为平移 (+12,-7) px、旋转 1°，能估出约 12 px / 7 px / 1°；原图与自身对比为 0
- OpenCV 是 headless 版本（不能用 imshow），所以显示用 rerun
- 2026-12-15 首次实测 check：当前画面与参考图相差约 dx +15.5px, dy +2.8px, rot +2.07°（读数很稳定）
- 逐集检查训练数据第一帧：第 0–31 集（最初录的那批）≈ 0；第 32–49 集（后来补录的 18 条）整体偏移 dx +10px, dy +2.3px, rot +1.33°
  → 顶部支架在两次录制之间已经移动过一次，之后到现在又往同一方向偏了约 5px / 0.7°（像是慢慢下垂或转动）。训练数据里本来就包含两个略有不同的视角

## 决定（2026-12-15）：换新支架，重新录制
- 原因：旧支架在慢慢偏移（见上面的 check 结果），撑不过接下来几周的多方法对比
- 旧数据和旧模型保留，作为“试做 / v1”：data/so101_earcase、outputs/train/act_so101_earcase（暂时不删）
- 新数据集名：local/so101_earcase_v2 → data/so101_earcase_v2；新的参考图在录制前生成（make-ref 需要改成从实时画面取图，到时再做）
- 新支架装好后的流程：固定、贴标记 → 拍照存档 → 保存参考画面 → 录 50 条（每个区域 10 条，30s）→ 每录一个区域跑一次 check → check_episodes 检查数据 → 训练 ACT（systemd-inhibit）→ 按协议评估
- 补充：新支架装好后，先尝试对齐到 top_ref_v1.png（第 0–31 集的视角），调到 check 显示 OK（scale→dx/dy→rot 依次调）。
  能对齐 → 方案 A：继续使用旧数据和旧模型（18 条有约 10px/1.3° 的偏差，可以接受；对比是否公平，关键在于各方法训练用的数据相同、评估时视角固定）
  对不齐 → 方案 C：在新视角下重新生成参考图，重录 50 条并重新训练
- 2026-12-17 22:54 遥操作时顶部相机 USB 断开（内核日志：usb 3-2 USB disconnect，2 秒内反复断开、重连了两次）→ teleop 报错 read failed / read thread is not running。相机已自动重连，by-id 路径不变（现在指向 video4）。原因应该是装新支架时 USB 线被扯动或接触不良 → 线要留出余量，并固定在支架上

## v2：新支架，全部重新开始（2026-12-17 决定）
- 决定：不再沿用旧数据和旧模型（方案 C）。v1（data/so101_earcase、outputs/train/act_so101_earcase、data/rollout_act_v1_demo）保留作为试做记录，不删除
- 参考图：v1 改名为 config/camera_ref/top_ref_v1.png；v2 默认路径为 config/camera_ref/top_ref_v2.png
- align_camera.py 新增 `capture-ref`（从实时画面取 30 帧的中位数；文件已存在时拒绝覆盖）和 `--ref`；make-ref 现在必须写明 --repo-id/--root。已测试：两张间隔几分钟拍摄的新支架画面，偏移为 0
- 灯光（12-17）：顶部画面平均亮度 130（v1 训练时为 144），没有过曝；调亮之后 fps 从 20 升到 30。偏冷色调。腕部画面发雾（对比度 std 8），需要擦镜头
- v2 流程：定好视角并锁死 → 贴标记、拍照 → 定灯光并记录 → 拿走红色方块 → 擦腕部镜头 → capture-ref → 录 so101_earcase_v2（每个区域 10 条，30s）→ 每录完一个区域跑一次 check → check_episodes → 训练 → 评估
- 12-17 发现：ORB 偏移估计可能被骗——画面里有东西挪动（红色方块、机械臂）时，即使相机没动，也给出了 dy -32 / rot -6.7° 的错误结果（相位相关显示平移约 0，逐像素对比也证实相机没动）。check 已加入相位相关交叉验证：两种方法不一致时显示 UNSURE，提示去看叠加图。已用已知平移 (+12,-7) 验证正负号
- v2 视角检查（12-17）：顶部画面和之前一样（相机没动）；亮度 130、没有过曝、颜色中性（B/G/R 126/131/130）。腕部画面依然很糊（清晰度 3，v1 训练时为 8–50）
- 12-17 已生成 v2 参考图 config/camera_ref/top_ref_v2.png（capture-ref：空桌、纸盒在原位、机械臂在起始姿态、红色方块已拿走）。腕部摄像头已调好对焦：清晰度 3 → 11–12（空桌场景），对比度 std 10 → 21
- v2 录制命令（第一个区域不加 --resume，之后的区域都加 --resume=true）：
lerobot-record --robot.type=so101_follower --robot.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00 --robot.id=so101_follower_1 --robot.cameras="{ wrist: {type: opencv, index_or_path: /dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}, top: {type: opencv, index_or_path: /dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0, width: 640, height: 480, fps: 30, fourcc: MJPG}}" --teleop.type=so101_leader --teleop.port=/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B79082527-if00 --teleop.id=so101_leader_1 --display_data=true --dataset.repo_id=local/so101_earcase_v2 --dataset.root=data/so101_earcase_v2 --dataset.push_to_hub=false --dataset.no_stamp=true --dataset.fps=30 --dataset.num_episodes=10 --dataset.episode_time_s=30 --dataset.reset_time_s=15 --dataset.single_task="Pick up the black earphone case and put it in the box"
- 12-17 23:41 第一次录 v2 时又报 wrist_roll (ID 5) enable torque 超时（第 2 次出现）。只读 ping：6 个舵机都是 20/20，电压 11.9–12.1V，温度 33–35°C，Status 0 → 仍然是偶发丢包；怀疑调腕部相机对焦时碰到了 wrist 那根 3 针线。失败后留下了空目录 data/so101_earcase_v2（只有 meta/info.json），会挡住不加 resume 的重跑
- 已按用户确认删除空目录 data/so101_earcase_v2（0 条数据）

## v2 改为抓红色方块（2026-12-17 决定）
- 物体：1 英寸红色方块（不再用耳机盒）→ 新任务。数据集 local/so101_redcube → data/so101_redcube；task 文字 "Pick up the red cube and put it in the box"（SmolVLA/π₀.₅ 会读这句话，必须和实际任务一致）
- data/so101_earcase_v2 只有 1 集（其实抓的是方块，但任务文字写错了）→ 不用；等你确认后再删
- 第一次录 v2 时又在复位阶段连按了 5 次 → → 第 1 集 0 帧 → ValueError（同 v1 的坑）。第 0 集已经保存
- check_episodes.py 新增 --object {earcase,redcube}：方块被夹住时夹爪读数约 0–1，松开时约 23 → redcube 预设：open>15，hold 在 (-1,8) 之间。已验证：earcase_v2 的第 0 集为 OK，v1 的 50 集依然全部完整
- 夹爪有保护：so_follower 启动时把夹爪的最大扭矩和保护电流都限制在 50%（so_follower.py:154–157），夹满也不会烧
- 录制命令：同上面的 v2 命令，只改 --dataset.repo_id=local/so101_redcube --dataset.root=data/so101_redcube --dataset.single_task="Pick up the red cube and put it in the box"
- 12-17 区域 1 录完：so101_redcube 共 10 集、6229 帧；check_episodes --object redcube 全部 OK（每集 16.8–29.9 s，end_dist 1–20）；最后一帧都是方块在纸盒里。录完后 check：ORB 平移 -0.1/+0.2 px、旋转 -0.08°，相位相关 0.5/-0.3 px → 支架没动
- 后面每个区域：加 --resume=true，--dataset.num_episodes=10
- 12-18 区域 2 录完：共 20 集、11816 帧；第 10–19 集全部 OK（15.0–29.9 s）；check：ORB 偏移 -0.4/-0.3 px、旋转 0.08°，相位相关偏移 -0.4/0.2 px → 支架没动。第 10 集录到一半按了 ← 作废重录（录制过程中按 ← 也有效）
- 12-18 区域 3 录完：共 30 集、16798 帧；第 20–29 集全部 OK（14.7–18.1 s）；check：ORB 偏移 +0.4/+0.9 px、旋转 -0.23°，相位相关偏移 0.1/-0.4 px → 支架没动（只是小幅波动）。第 25 集按了 ← 作废后重录
- 12-18 区域 4 录完：共 40 集、23450 帧。第 32、33、34、38 集录满 30 s，但都完整（end_dist 8–11）。第 37 集被误判为不完整：松开时夹爪只张到 14（阈值是 15）；最后一帧里方块在纸盒中 → 把 redcube 的 open 阈值改为 10，重新检查后 40 集全部 OK。check：ORB 偏移 -0.1/+0.2 px、旋转 -0.09°，相位相关偏移 0.2/-0.4 px → 支架没动
- 12-18 00:3x 区域 5 录完 ✅：so101_redcube 共 50 集、29030 帧、227 MB；50 集全部完整（`check_episodes --object redcube`）。
  末帧拼图：assets/redcube_dataset_last_frames.jpg。check：ORB 偏移 +0.05/+0.5 px、旋转 -0.14°，相位相关偏移 0.4/-0.4 px → 整个录制过程支架没动
  第 25 集、43 集录制中按 ← 重录过

### v2 训练 ACT（so101_redcube）
- 超参与 v1 一致，便于对比：50000 步、batch 8、save_freq 5000。29030 帧 → 1 epoch ≈ 3630 步，50000 步 ≈ 13.8 epoch
```
conda activate lerobot && cd ~/act-so101 && systemd-inhibit --what=sleep:idle:handle-lid-switch --why="lerobot training" lerobot-train --dataset.repo_id=local/so101_redcube --dataset.root=data/so101_redcube --policy.type=act --policy.device=cuda --policy.push_to_hub=false --output_dir=outputs/train/act_so101_redcube --job_name=act_so101_redcube --steps=50000 --save_freq=5000 --trackio.enable=false
```

### 参考：朋友仓库的算力（Yufeng1216/Lerobot_so101）
- ACT：自己的笔记本（RTX 3070 Laptop），50k 步，4 h
- Diffusion（100k 步，约 4 h）、SmolVLA（20k 步，约 14 h）：在 Slurm GPU 集群的 V100 上训练（cloud/slurm/），推理回笔记本
- π₀.₅：Hugging Face Jobs 的 a100-large（$2.50/h），3000 步（默认 30000），7.1 h，约 $18，显存约 67 GB；
  推理用 HF Jobs 的 a10g-large（$1.50/h），通过 SSH 隧道连 lerobot-policy-server，40 次评估约 45 分钟，约 $1.1（cloud/hf_jobs/，docs/07_pi05）

### 决定（12-18）：ACT 本地训练，Diffusion 和 SmolVLA 在 HF Jobs 上同时训练
- LeRobot 0.7.0 自带 `--job.target=<型号>`（configs/default.py JobConfig、jobs/hf.py）：本地只上传配置，训练在 HF 上跑，训完模型推到私有仓库；timeout 默认 2d，`--job.detach=true` 提交后直接返回
- 数据：jobs/dataset.py 只会在 ~/.cache/huggingface/lerobot 找本地数据，而且 `local/` 这个命名空间在 Hub 上不能用 → 要先手动 push 成 `<用户名>/so101_redcube`（private）
- Diffusion 用默认大小（不减半），SmolVLA 用 batch 32，和朋友一致；正式训练前每个先跑 200 步测速度
- 价格（hf jobs hardware）：a10g-small $1.00/h、a10g-large $1.50/h、l4x1 $0.80/h、a100-large $2.50/h。估计两个合计 $11–22（未实测）
- 12-18 00:43 v2 ACT 开始训练 ✅：52M 参数，显存 3.72 GB，0.356 s/步，预计约 4.9 h（约 05:40 完成）。step 200：loss 6.64、l1 0.61、kld 0.60；step 400：loss 2.97、l1 0.49、kld 0.25，和 v1 的下降趋势一致。输出目录 outputs/train/act_so101_redcube
- 12-18 HF 登录：浏览器登录（oauth）拿到的 token 没有 Jobs 权限（报 403 missing job.read）→ 改用 Write 类型的 token，通过 'Paste an access token' 登录。用户名 Jeremy1o1，现在 hf jobs ps 正常。云端镜像默认是 huggingface/lerobot-gpu:latest（版本可能和本地 0.7.0 不同，先跑 200 步测试来确认）
- 12-18 数据集已上传 ✅：Jeremy1o1/so101_redcube（private），25 个文件，237.9 MB，tag v3.0。
  做法：Python 里 `LeRobotDataset("Jeremy1o1/so101_redcube", root="data/so101_redcube").push_to_hub(private=True)`，本地数据没动
- 12-18 提交云端 200 步测试（a10g-large，timeout 30m）：Diffusion job 6b24ce430b2303e81590bc20 → 模型仓库 Jeremy1o1/diffusion_so101_redcube_smoke；SmolVLA job 6b24ce4d0b2303e81590bc2c → 模型仓库 Jeremy1o1/smolvla_redcube_smoke_2026-12-18_06-10-20（policy.path 模式下会忽略 --policy.repo_id，自动起名）
- 云端 200 步测试都通过 ✅（a10g-large，镜像 lerobot-gpu:latest，模型都成功推到 Hub）：
  - Diffusion：278M 参数，0.257 s/步，显存 8.4 GB，loss 1.04→0.16；整个 job 2m03s
  - SmolVLA：100M 可训练参数，batch 32，0.64 s/步，显存 7.9 GB，loss 0.38→0.19；整个 job 3m12s
  - 测试一共约 $0.13
  - 正式训练估算：Diffusion 100k 步 ≈ 7.2 h ≈ $11；SmolVLA 20k 步 ≈ 3.6 h ≈ $5.5
- 本地 ACT 训练完成 ✅（12-18 05:17）：50000 步用了 4h33m，13.8 epoch，最终 loss 0.070（l1 0.067，kld≈0），和 v1（0.076）相当。模型在 outputs/train/act_so101_redcube/checkpoints/050000/pretrained_model（last 指向它）
- 12-18 16:39 UTC 提交云端正式训练（a10g-large）：
  - Diffusion：job 6b2561c51ba84414f283a3b8 → Jeremy1o1/diffusion_so101_redcube；100k 步，batch 8，save_freq 20k，save_checkpoint_to_hub，timeout 10h；0.256 s/步，预计约 7.1 h
  - SmolVLA：job 6b2561cab24e6835cb57e15b → Jeremy1o1/smolvla_so101_redcube_2026-12-18_16-39-37；20k 步，batch 32，scheduler_decay_steps 20000，save_freq 5k，save_checkpoint_to_hub，timeout 6h；约 3.5 h
  - 查看：`hf jobs ps -a`、`hf jobs logs <id>`；停止：`hf jobs cancel <id>`
- 云端训练都完成 ✅：Diffusion 7h10m（约 $10.8），SmolVLA 3h35m（约 $5.4），模型都已推到 Hub

### 试运行 Diffusion 和 SmolVLA（12-18 晚）
- 只下载最终模型：`hf download <repo> --exclude "checkpoints/*" --local-dir outputs/train/<name>/pretrained_model`（整个仓库带 checkpoints 和优化器状态，Diffusion 17.8 GB、SmolVLA 6.2 GB，没必要下）
  - outputs/train/diffusion_so101_redcube/pretrained_model（100k 步，1.1 GB）
  - outputs/train/smolvla_so101_redcube/pretrained_model（20k 步，0.9 GB）
- 安装 `pip install "lerobot[smolvla,diffusion]==0.7.0"`：diffusers 0.39 要求 huggingface_hub<2，所以 hub 从 2.6.0 降到 1.33.0（在 lerobot 要求的 >=1.31,<3 范围内）；torch 2.15.0 没变；pip check 正常；hf auth 和 hf jobs 都还能用
- 三个模型都能在 GPU 上加载：ACT 52M、Diffusion 278M、SmolVLA 450M
- Diffusion 推理用 DDIM 10 步（`--policy.noise_scheduler_type=DDIM --policy.num_inference_steps=10`，和朋友一致；训练目标不变，只是换了采样器）
- SmolVLA 推理必须传和训练时相同的 `--rename_map`（官方 smolvla 文档）；inference 用默认的 sync
- 12-19 00:02 Diffusion 真机试运行：**停在起始姿态不动，原地抽动**（DDIM 10 步，推理 167 ms/块，26 Hz）
  诊断（scripts/offline_replay.py + 静止输入测试）：
  - 把训练数据逐帧喂给模型：Diffusion 能跟上人的动作（第 0 集平均误差约 1°）→ 模型本身没坏
  - **原因在数据：每集开头都有 58–115 帧（中位数 92 帧，约 3 秒）停在起始姿态不动**。机械臂在起始姿态时，Diffusion 只看最近 2 帧观测，
    分不出"刚开始"还是"已经等了很久"，就一直输出"保持不动"；只执行 32 步就重新规划，所以永远离不开（抽动是在原地的去噪噪声）
  - 一直输入第 0 帧（静止输入）测 300 步：ACT 在第 96 步离开（一个动作块 100 步，开环执行时把"开始动"也带出来了）；Diffusion 始终不动（漂移 ≤1°）；SmolVLA 不稳定（第 0 集不动，第 25 集第 25 步开始动）
- 12-19 00:05 SmolVLA 真机试运行：能正常离开起始姿态完成任务（用户反馈“好的”）；推理约 143 ms/块（50 步），27.9 Hz
  - 和朋友的数据对比（Yufeng1216/so101_pick_place，公开数据集）：开头静止的帧数中位数 2 帧（0.1 s），最多 27 帧，没有一集超过 32 帧；我们的中位数 92 帧（3.1 s），最少 58 帧，50 集全部超过 32 帧（Diffusion 一次执行 32 步）。他的录制文档里写了：听到 Recording episode 就马上开始动
- SmolVLA 卡顿：默认 sync 推理每 50 步停下来推理一次（约 143 ms）。朋友的 SmolVLA 也是默认 sync，文档里没有处理卡顿（只有 π₀.₅ 用了 remote + refill_seconds=1.0）
  官方解决办法：RTC（Real-Time Chunking，https://huggingface.co/docs/lerobot/rtc）：后台线程提前推理下一块，并让新块和正在执行的块衔接
  - 支持 SmolVLA、Pi0、Pi0.5；guided 模式不用重新训练
  - 推荐参数：`--inference.type=rtc --inference.rtc.mode=guided --inference.rtc.execution_horizon=10 --inference.rtc.max_guidance_weight=10.0`（文档说 10 步 flow matching 用 10.0 最合适；execution_horizon 一般 8–12）

### 剪掉开头静止帧：so101_redcube_trim（12-19）
- `python scripts/trim_start_idle.py`（默认 thr 2°、keep 10）：每集找到起步帧（任一关节动作偏离第 0 帧超过 2°），只保留起步前 10 帧；中间和结尾不动；视频用默认编码器重新编码。原数据没动
- 结果：50 集，24955 帧（剪掉 4075 帧，14%），184 MB；每集剪掉多少记录在 data/so101_redcube_trim/trim_log.json
- 核对（抽 5 集 × 开头/中间/结尾）：action 和 state 与原数据对应帧完全一致（差 0）；图像平均像素差 0.5–0.8%（重新编码造成，约 1.5/255）；新数据开头静止 10–20 帧（都 < 32）
- 12-19 00:34 SmolVLA + RTC（guided，execution_horizon 10，guidance 10）：29.76 Hz，0/1339 步超时，没有低频警告，starved 0；后台推理每块 turnaround 约 228 ms（推理放在后台线程，控制循环不用等）。对比 sync：27.9 Hz，每 1.7 s 停约 143 ms
- 12-19 ACT（开平滑）真机：区域 5 一次都没成功，总是去区域 4 的位置
  - 人在两个区域的抓取姿态：区域 4 pan -54°，区域 5 pan -68°（只差 14°，主要差在伸出去的远近：区域 5 更远，而且 elbow 在 -50 到 -2 之间变化很大，说明区域 5 里方块位置不太统一）
  - 离线把第 40–49 集的录制帧喂给 ACT（不开平滑和开平滑都试了）：到抓取那一帧，预测都在区域 5（pan -69 到 -72），和人一致 → 模型在录制数据上能分清区域 4 和 5
  - 当前俯视画面和第 40/45/49 集的第一帧对比：方块位置、纸盒、视角都一致
  - 所以问题只在真机闭环里出现（离线时每一步喂的都是人当时的状态，误差不会累积）。还需要真机对比：不开平滑和开平滑，以及 SmolVLA 在区域 5 的表现
  - SmolVLA + RTC 在区域 5 试了 3 次，3 次都成功 → 场景和数据都没问题，区域 5 失败是 ACT 自己的问题（预训练模型更稳；朋友的结果也是 ACT 最弱）
- 12-19 剪好的数据集已上传：Jeremy1o1/so101_redcube_trim（private，192.8 MB）
- 提交验证训练：Diffusion 在 so101_redcube_trim 上训 20k 步（a10g-large，timeout 150m；注意 --job.timeout 只能写一个单位，"2h30m" 会报错），job 6b261bfe1ba84414f285894d → Jeremy1o1/diffusion_so101_redcube_trim_20k
（此处原有一行笔记，文件损坏丢失）- 12-19 验证训练完成：20k 步，用时 1h26m，最终 loss 0.009，模型 → Jeremy1o1/diffusion_so101_redcube_trim_20k，已下载到 outputs/train/diffusion_so101_redcube_trim_20k/pretrained_model
- 静止输入测试（一直喂同一张起始画面，跑 300 步，DDIM 10 步）：
  - 旧模型（未剪数据，100k 步）：4 个起始画面下，300 步里最多只动了 0.4–0.8° → 原地不动
  - 新模型（剪过的数据，20k 步）：第 3–9 步就动了超过 5°，最多动了 73–84° → 会出发，说明剪掉开头静止帧有效
  - 下一步：上真机试
- 12-20 真机试新 Diffusion（trim 20k，DDIM10）：用户反馈“完全静止”。日志：推理 166 ms，循环 26.6 Hz，看起来动作块在正常发出
  - 不发指令、只喂真机实时画面：每个 32 步动作块里 1 秒内就把 shoulder_lift 从 -102 抬到 -41、pan 转到 -35；8 个随机种子都会动 → 模型在真机输入上是想出发的
  - 和 lerobot-rollout 的 sync 推理代码对过：流程一样（prepare_observation_for_inference → pre → select_action → post），use_amp=false
  - 原因还没找到。写了 scripts/debug_closed_loop.py：同样流程的闭环运行，但会逐帧记录下发的指令和实际关节位置，结束时先慢慢回到起始姿态再断开
  - 闭环调试结果：发出的指令一直在大幅变化（shoulder_lift 从 -105 到 -18），但实际关节位置 12 秒内一点没变（-101.9 一直不动）→ 不是模型的问题，是电机没执行
  - 直接读舵机寄存器：力矩已开启（Torque_Enable=1），Status=0，温度 24–25°C，但 **Present_Voltage = 48–49，也就是 4.8–4.9 V**。从臂应该接 12 V → 从臂现在接的很可能是 5 V 电源（两个电源接反了？）
  - 两个摄像头画面都正常（截图核对过）
  - 用户确认两个电源接反了，已换回。换好后第一次连接时 wrist_roll（ID 5）启用力矩超时（可能是刚上电）；逐个读取 6 个舵机：电压 11.8–12.1 V，Status 都是 0；再完整连接一次正常
- 12-20 换回 12 V 后真机试 trim 20k 的 Diffusion：**出发了，走到了方块**（之前完全静止是电源接反造成的，旧模型原地抽动是数据开头静止帧造成的）→ 用户同意用剪过的数据完整重训
- 12-20 提交正式训练（剪过的数据 Jeremy1o1/so101_redcube_trim，超参和第一版完全一样，方便对比）：
  - Diffusion 10 万步：job 6b2818321ba84414f287dbea → Jeremy1o1/diffusion_so101_redcube_trim，0.256 s/步，预计约 7.1 h，约 $10.7
  - SmolVLA 2 万步：job 6b281845b24e6835cb5c70b3 → Jeremy1o1/smolvla_so101_redcube_trim_2026-12-20_18-02-44，0.64 s/步，预计约 3.6 h，约 $5.4
    - 注意：用 --policy.path 时，--save_checkpoint_to_hub 必须同时给 --policy.repo_id，否则报错；仓库名还会自动加上时间戳
  - ACT 5 万步：在本地训（等真机测试结束、本地 GPU 空出来再开始）
  - ACT 本地训练已开始（12-20 13:13）：剪过的数据，batch 8，5 万步，每 5000 步存一次 → outputs/train/act_so101_redcube_trim，日志在 outputs/train_act_trim.log，0.317 s/步，预计约 4.4 h。训练期间不能在真机上跑模型
- 12-20 SmolVLA（剪过的数据）训练完成：2 万步，用时 3h35m（约 $5.4），最终 loss 0.020 → 已下载到 outputs/train/smolvla_so101_redcube_trim/pretrained_model。等 ACT 本地训练结束、显卡空出来再做静止输入测试（两个同时跑可能显存不够，导致 ACT 训练被中断）
- ACT 本地训练后半段变慢了，0.41 s/步（16:40 时到 3.1 万步），预计 18:55 左右结束
- 12-20 18:47 ACT（剪过的数据）本地训练完成：5 万步，用时 5h34m，最终 loss 0.061 → outputs/train/act_so101_redcube_trim/checkpoints/last
- 静止输入测试（新脚本 scripts/static_start_test.py：一直喂某集的第一帧，跑 300 步，看什么时候离开起始姿态超过 5°），用了 4 集：
  - ACT 旧模型：第 84–99 步才动（要等一个 100 步的动作块执行完），最多 5–33°；新模型：第 8–12 步就动了，最多 91–132°
  - SmolVLA 旧模型：1 集不动，2 集要到第 145–198 步才动，1 集第 32 步动；新模型：第 4–8 步就动了，最多 83–123°
  - → 剪掉开头静止帧对三个方法都有效（Diffusion 的 2 万步版本之前已经验证过）
- 12-20 Diffusion（剪过的数据）10 万步训练完成：用时 7h09m（约 $10.7），最终 loss 0.004 → 已下载到 outputs/train/diffusion_so101_redcube_trim/pretrained_model
  - 静止输入测试（DDIM 10 步）：第 5–10 步就离开起始姿态，最多 65–101° ✅
  - 三个方法用剪过的数据重训的费用合计约 $16.1（Diffusion $10.7 + SmolVLA $5.4；ACT 在本地训，不花钱）。加上 2 万步验证的 $2.1
- 12-20 20:35 今晚推理比之前慢了约 25%，查原因：
  - 系统电源模式已经是 performance（用户刚切换的）；平台模式也是 performance
  - 连续压测 60 秒（Diffusion DDIM10）：显卡功耗一直顶在上限 100 W（官方最大 140 W），核心频率 1650–1700 MHz（最高 2100），温度 67→79°C；运行中没有触发温度降频，只有“功耗达到上限”的标记
  - 现在把所有模型都测一遍（中位数）：Diffusion 三个版本都是 207–208 ms（下午 13:00 时是 166 ms），ACT 新旧两个都是 21 ms（之前 15.5 ms）→ 模型完全相同也一起变慢了，所以是机器的状态变了，和模型无关
  - 开机以来显卡累计“软件温度降频” 4.5 小时（基本都发生在 5.5 小时的 ACT 训练期间，那段时间训练速度也从 0.317 降到 0.42 s/步），另有 0.3 小时“功耗达到上限”
  - 推测：显卡被长时间训练捂热了，在同样 100 W 的功耗上限下，温度越高能跑到的频率越低。没有装 nvidia-powerd（Dynamic Boost），所以功耗上限不会自动提到 140 W
  - 待验证：让笔记本冷却 15–20 分钟后再测一次，看能不能回到 166 ms
  - 这台笔记本的显卡从来没有跑到过 140 W：默认功耗上限是 100 W；能提升到 140 W 的 Dynamic Boost 服务（nvidia-powerd）程序已经装了，但没有启用，从 12-10 到现在的系统日志里也没有它运行过的记录
  - 以后测试时同时记录显卡的功耗、频率和温度，发现功耗或速度下降就马上告诉用户

## 正式评估（12-20 开始）
- 评估方法：每个方法 × 5 个区域 × 每区域 8 次 = 40 次。每次限时 30 s，方块放进纸盒就算成功。用 `lerobot-rollout --strategy.type=episodic` 录下来，存到本地 data/eval/rollout_<方法>_r<区域>，不上传
- 统一用一个脚本跑：`bash scripts/eval_run.sh <方法> <区域>`，方法可选 act_te | act | diffusion | smolvla_rtc（都是用剪过的数据训练的模型）。脚本会同时每 2 秒记录一次显卡的功耗、频率、温度，存到 outputs/eval/gpu_*.csv；运行日志存到 outputs/eval/*.log。如果数据目录已经存在，脚本会拒绝运行，不会覆盖
- 按键：→ 提前结束当前这一次（方块一放进纸盒就按，这样录下来的时长就是完成用时）或提前结束复位；← 作废这一次、重新录（只在摆放出错时用）；Esc 结束整个评估
- 每次的结果记在 eval/results.csv（方法, 区域, 第几次, 是否成功, 用时, 备注）
- 第一组：ACT 开平滑和不开平滑交替测（同一个区域先测完一种再测另一种），避免机器温度或场景变化只影响其中一种
- 测试条件：100 W 功耗上限（没有开 Dynamic Boost），电源模式为 performance，笔记本垫高散热
- 12-20 ACT 开平滑，区域 1：录了 8 次（data/eval/rollout_act_te_r1），按每次最后一帧俯视画面初步判断：5 次成功（#1 #3 #4 #7 #8），#2 超时（方块还在夹爪里），#5、#6 待用户确认。推理 18.5 ms，循环 29.4–29.9 Hz，显卡平均 64 W、1738 MHz、最高 76°C，没有降频
  - 区域 1 第 2 次作废：上一次结束时连按了两下 →，复位阶段被跳过，视频里第 22 秒左右还能看到手在放方块，模型只剩约 8 秒。最后补测 1 次（scripts/eval_run.sh 加了第 4 个参数作为后缀，比如 redo）。用户确认第 5 次成功、第 6 次失败 → 区域 1 目前 6/7，还差补测的 1 次
  - 用户决定区域 1 整组重测：第一次的数据移到了 data/eval/_discarded/rollout_act_te_r1_try1（没有删除，不计入结果；那组是 6/7 有效成功，第 2 次作废）
- 12-20 ACT 开平滑，区域 1 重测：5/8 成功（第 2、3、4、5、7 次），成功的用时 12.2–14.2 s；第 1 次超时，第 6、8 次被操作员提前结束。每次开始时方块都在标记上（逐一核对过开始画面）。显卡平均 63 W、1743 MHz、最高 75°C，没有降频
- 12-20 ACT 开平滑，区域 2：7/8 成功（只有第 5 次超时），成功的用时 11.7–20.1 s。显卡平均 62 W、1743 MHz、最高 75°C。之后每组都用 scripts/eval_review.py 生成开始/结束画面的拼图，来核对结果
- 12-20 ACT 开平滑，区域 3：只有 1/8 成功（第 7 次，13.9 s），其余 7 次全部超时
  - 方块摆放没问题：评估时 8 次开始画面叠加的平均图，和训练数据区域 3（第 20–29 集）的平均图位置一致
  - 失败的方式都一样：机械臂能伸到方块那里，但夹不住，反复张开、合上 4–6 次（人示范时只有 1 次）
  - 第一次合上夹爪时的姿态：shoulder_lift 37–40、elbow -29 到 -35；人示范区域 3 的平均是 lift 35、elbow -28（每集差别比较大）→ 模型可能往前多伸了一点，夹爪落到了方块后面。还没确定
  - 下一步：在区域 3 测不开平滑的 ACT，看是不是平滑造成的
  - 不开平滑的 ACT 在区域 3 只测了 3 次就停了（用户：“没啥变化”）：第 1、3 次超时，第 2 次 13.9 s（按提前结束推断为成功，没有用视频核对）。因为是中途强行结束的，数据集没有正常收尾（缺 meta/episodes），所以没法用 eval_review 回放。结论：区域 3 的问题和平滑关系不大，主评估继续用开平滑的 ACT
- 12-20 ACT 开平滑，区域 4：3/8 成功（第 2、4、6 次，用时 13.4–16.0 s）。5 次失败都是跑满 30 秒超时，结束时方块都被碰离了原位、往外推开了一段距离，机械臂抬在空中。显卡平均 61 W、1632 MHz、最高 76°C
- 12-20 ACT 开平滑，区域 5：5/8 成功（第 2、3、6、7、8 次，用时 15.7–24.9 s）。之前 ACT 总跑到区域 4 去的问题，这次（用剪过的数据重训后）没有再出现
- **ACT（开平滑，剪过的数据，5 万步）正式评估结果：21/40 = 52.5%（Wilson 95% 置信区间 37.5%–67.1%），成功的中位用时 14.2 s**
  - 各区域：R1 5/8，R2 7/8，R3 1/8，R4 3/8，R5 5/8。区域 3 的问题是夹不准（反复开合夹爪）；区域 4 的问题是方块被碰走
  - 推理 18.5 ms，循环约 29.9 Hz；显卡平均 61–64 W、1630–1740 MHz、最高 76°C，整个过程没有触发温度降频
  - 新增 scripts/eval_summary.py：从 eval/results.csv 算出每个方法的成功率、Wilson 置信区间、各区域成功数和成功的中位用时

### Diffusion 正式评估，区域 1（12-20 22:53）
- 第一组只录了 5 次就停了：复位时连按了好几次 →，跳过了一次录制，循环提前结束；结束时去保存一个空回合，报了 ValueError。数据集已经正常收尾，前 5 次完好
- 第 1–5 次：成、败、成、成、成（第 2 次方块被推出桌边）
- 剩下 3 次另录为 rollout_diffusion_r1_b：成、成、败（第 8 次方块没夹起来，还在桌上）
- **区域 1 合计 6/8**。推理时显卡约 60 W、1960–1990 MHz、最高 70°C，没有温度降频；推理 202–204 ms（DDIM 10 步）
- 教训：复位时 → 只按一次，等终端出现 `Recording episode` 再放手

### Diffusion 正式评估，区域 2（12-20 23:03）
- 成、成、成、败、成、成、成、成 → **7/8**（第 4 次方块没夹起来，还在起点附近）。显卡最高 70°C，没有温度降频，推理约 203 ms
- 目前 Diffusion 累计 13/16；区域 3–5 暂停，先准备 π₀.₅

## π₀.₅ 准备（12-23）
- **本地跑不了**：约 41 亿参数，就算用 bf16 权重也要约 8.3 GB，大于 6 GB 显存。所以训练放在 HF Jobs 的 a100-large 上（$2.50/h），推理放在 a10g-large 上（$1.50/h），用 LeRobot 0.7 自带的远程推理：云端跑 lerobot-policy-server，本地跑 `lerobot-rollout --inference.type=remote`，中间用 SSH 隧道连到 127.0.0.1:7447
- **照朋友跑通的方案做**（Yufeng1216/Lerobot_so101 的 docs/07_pi05.md）：从 lerobot/pi05_base 开始全量微调，float32，开 gradient_checkpointing，batch 32，3000 步；他实测每步约 8.3 s，共约 7 小时、$18，显存占用 66.9 GB；他的结果是 34/40
- 检查结果：
  - 数据集 Jeremy1o1/so101_redcube_trim 的统计量里已经有 q01/q99，可以直接用分位数归一化
  - PaliGemma（google/paligemma-3b-pt-224）一开始是 403，账号本人在网页上同意许可后已经可以下载
  - ~/.ssh/id_ed25519.pub 已经有了，但要加到 huggingface.co/settings/keys 才能 SSH 连云端任务。12-23 加的时候密码确认超过了每天 10 次的上限，要等 1 天。只影响推理，不影响训练
- 本地 lerobot 环境补装了 `lerobot[pi,remote]==0.7.0` 的依赖：只新增 eclipse-zenoh、msgpack、scipy、sentencepiece 这 4 个包，没有升级任何已有的包
- 训练脚本：scripts/train_pi05_job.sh 步数 超时 [显卡型号]
- 朋友在云端推理时踩过的坑：
  - a10g-small 只有 15 GB 内存，装不下 16.6 GB 的模型，要用 a10g-large
  - LeRobot 0.7 的服务器会检查输入：π₀.₅ 要求 3 个 224 的相机和 32 维状态，我们只有 2 个相机和 6 个关节，检查不通过。解决办法是在启动脚本里改写 PI05Policy.validate_chunk_input_features
  - 云端任务里要装和本地同一个版本的 lerobot[pi,remote]==0.7.0，因为远程推理的协议有版本号
  - A100 有时要排队一个多小时，排队时间不收费

### π₀.₅ 200 步测试（12-23 19:51 提交）
- 任务 6b2c26611ba84414f28cf737，a100-large，超时 40m；模型仓库 Jeremy1o1/pi05_so101_redcube_trim_smoke_2026-12-23_19-51-59
- 没有排队，19:54 开始运行，19:57 开始训练。pi05_base（14.5 GB）和分词器都下载成功
- 显示 “All keys loaded successfully”；数据 50 条、24955 帧；41.4 亿参数全部参与训练
- 配置已核对：float32、gradient_checkpointing、动作和状态都用分位数归一化；相机 top 对应 base_0_rgb，wrist 对应 left_wrist_0_rgb，right_wrist 空着
- 注意：学习率预热是 1000 步，测试只跑 200 步，所以这次的 loss 只能说明程序能跑通，不代表效果。正式训练 3000 步没有这个问题
- **结果（12-23 20:28 完成，用时 34 分 25 秒，约 $1.4）**：每步 8.30 s，显存 67.2 GB，读数据 0.006 s/步（显卡没有在等数据）；loss 从 0.051（第 100 步）降到 0.037（第 200 步），没有报错，模型已推到 Hub
- 正式训练估算：3000 步 × 8.3 s ≈ 6.9 小时，加上启动约 7 小时，约 $17.5；超时设 9h

### Diffusion 正式评估，区域 3（12-23 23:28）
- 8 次全部成功 → **8/8**（用时 12.8–20.2 s）。用户报了 7 个“对”，首尾帧显示 8 次结束时方块都在盒子里，按 8/8 记
- ACT 在这个区域只有 1/8（夹不准），Diffusion 没有这个问题
- 机器没热：推理约 164 ms（之前发烫时 202 ms），显卡最高 67°C，没有温度降频

### Diffusion 正式评估，区域 4（12-23 23:39）
- 第一次开始后按了 ← 再按 Esc，一条都没保存，挪到 data/eval/_discarded/rollout_diffusion_r4_try1，重新录
- 重录：8 次全部成功 → **8/8**（用时 13.4–21.4 s）。ACT 在这个区域是 3/8（方块被碰走）
- 推理约 195 ms（区域 3 是 164 ms）；显卡功耗和频率与区域 3 相同，最高 70°C，没有温度降频，属于正常波动

### Diffusion 正式评估，区域 5（12-23 23:46）
- 败、败、败、败、成、成、成、败 → **3/8**（成功的用时 15.0–18.9 s）
- 失败的 5 次结束时机械臂都伸到了远处的区域 5，但方块没有放进盒子（结束画面里看不到方块，可能夹在手里或被推出画面）。区域 5 是 Diffusion 唯一明显的弱点；ACT 在这里是 5/8
- 推理约 195 ms，显卡最高 70°C，没有温度降频
- **Diffusion（DDIM 10 步，剪过的数据，10 万步）最终：32/40 = 80.0%（Wilson 95% 置信区间 65.2%–89.5%）**，各区域 R1 6/8，R2 7/8，R3 8/8，R4 8/8，R5 3/8；成功的中位用时 15.5 s
- 和 ACT（21/40）比：Fisher 精确检验 p = 0.017，差异有统计意义

### π₀.₅ 正式训练（12-24 04:55 UTC 提交，本地 12-23 23:55 左右）
- 任务 6b2ca5dcb24e6835cb63030f，a100-large，3000 步，超时 9h；模型仓库 Jeremy1o1/pi05_so101_redcube_trim_2026-12-24_04-55-55
- 预计约 7 小时、约 $17.5；提交前用户先想用 200 步测试模型上真机，但本机装不下（显存 6 GB、内存 15 GB），云端推理要等 SSH 公钥（明天），所以先提交正式训练，明天加好公钥后直接测正式模型
- 第 100 步正常：每步 8.5 s，显存 67.2 GB，loss 0.103；预计 3000 步约 7.1 小时

### π₀.₅ 训练完成 + 云端推理准备（12-24）
- 训练 COMPLETED，用时 7 小时 4 分（约 $17.7）。loss：第 100 步 0.103 → 第 400 步 0.032 → 1k 0.025 → 2k 0.012 → 3k 0.007，平稳下降
- 模型：Jeremy1o1/pi05_so101_redcube_trim_2026-12-24_04-55-55（私有）
- 新增 scripts/pi05_server_launch.py：放宽 LeRobot 0.7 服务器对 pi0.5 的输入检查（只要求非相机输入都在、至少一个已知相机、HxWx3 RGB、状态维度 ≤ 32）
- 新增 scripts/serve_pi05_job.py：在 HF Jobs a10g-large 上启动 lerobot-policy-server（ssh=True），HF token 以任务 secret 传入，不打印；打印 SSH 隧道命令。服务器配置照我们数据集写：6 个关节、两个 480×640 相机，名字用模型的 base_0_rgb / left_wrist_0_rgb，已用 ServerConfig 校验通过
- scripts/eval_run.sh 新增 pi05_remote：--inference.type=remote、deployment=pi05、semantics=so101_follower_v1、jpeg 编码、refill_seconds=1.0、rename_map top→base_0_rgb、wrist→left_wrist_0_rgb；远程模式不能传 --device

### π₀.₅ 真机试跑 1（12-24 12:21，区域 1，plain chunk 模式）
- 链路通了：云端 A10G 服务器 + SSH 隧道，循环 29.9 Hz，来回 0.62–0.72 s，没有被拒或断档
- **问题：机械臂抽动很厉害、瞬间移动**。录下的动作每隔约 20 帧（≈ 0.67 s，正好是一个来回、换一段新动作的时候）跳一次，单帧最大跳 40–57°；人类示范单帧最大只有 1.5–4°。命令和实际位置最多差 52°
- 判断：每次换新的一段动作时，新旧两段对不上（chunk 交界处不连续）。plain chunk 的 aligned 合并不会做平滑
- 下一步：服务器换 RTC guided 模式（推理时让新一段的开头贴合正在执行的旧动作，SmolVLA 就是这么跑的）

### π₀.₅ 换 RTC guided 模式（12-24）
- scripts/serve_pi05_job.py 新增 --rtc-horizon N：服务器 supported_modes=["rtc_guided"]，rtc={enabled, guided, execution_horizon=N, max_guidance_weight=10}；N 要盖住一个来回（约 0.65 s = 20 步），用 30
- scripts/eval_run.sh 新增 pi05_rtc：在 pi05_remote 基础上加 --inference.mode=rtc_guided（合并方式自动变成 append）。远程方法都不传 --device
- 两份配置都用 LeRobot 的类校验通过
- 关掉旧服务器 6b2d53501ba84414f28f6ada（plain chunk，用了约 10 分钟）；新服务器 6b2d56701ba84414f28f77b0（RTC，horizon 30，超时 2h）
- 小坑：`pkill -f "ssh ...7447..."` 会匹配到执行它的 shell 自身，把自己杀掉（exit 144）。关隧道要按 PID 或用更精确的方式

### π₀.₅ 真机试跑 2（12-24 12:38，RTC guided，horizon 30）
- 用户反馈：“好太多了”，不再抽动
- 数据对比（单帧动作最大变化）：plain chunk 32–57°、超过 5° 的帧有 13–37 个 → RTC 只有 6.1–6.9°、2–7 个（人类示范 1.5–4°）
- 来回从约 0.65 s 变成约 0.72 s（RTC 推理多一步引导计算），提前 1 s 要动作，仍不断档，循环 29.9 Hz
- 试跑 3 次，首尾帧显示 3 次方块都进了盒子（10.5–14.4 s）。只是试跑，不计入正式评估
- 结论：π₀.₅ 正式评估用 pi05_rtc（服务器 --rtc-horizon 30）
- 12-24 12:45 左右关掉 RTC 服务器 6b2d56701ba84414f28f77b0（约 15 分钟）和 SSH 隧道；`hf jobs ps` 确认没有在跑的任务。两次服务器加起来约 25 分钟，约 $0.6

### 调研：用 VLM 控制机械臂的开源做法（12-24，只看了 README，没跑过）
- 这类做法现在叫 RUA（Robot-Use Agent）：通用 VLM 负责做决定（指出目标在哪、调用工具），IK 负责把机械臂移过去；和 VLA 直接输出关节动作不同
- 朋友 Yufeng1216/Lerobot_so101 的 zero_shot/：Claude Haiku 5.5 + move_to/gripper/done 三个工具 + IK + 触碰标定；29/40（72.5%）；每次决定约 9 s，成功用时中位数 92 s；成功标准放宽为 25 次调用以内
- google-gemini/robotics-pointing-sample：Gemini 给出目标的像素坐标 → 用 ChArUco 标定板算单应矩阵，把像素换成桌面 X/Y → 用 MuJoCo 模型做 IK；只有一个俯视相机；只演示指向，不抓取；仓库已归档
- omjambhale/so101-claude：MCP 服务器，Claude 读俯视图中的像素位置；用夹爪尖碰 4 个胶带标记做标定；用 URDF 做 IK（只用 numpy）；俯视 + 手腕两个相机；LeRobot ≥0.6；需要 Claude Desktop（macOS/Windows）；没有成功率数据
- adoodevv/say-and-grasp：Meta Muse Spark + SAM 3.1 分割 + 俯视像素→桌面标定 + 手腕相机对齐 + placo IK；递物 10/10；唯一给出真机数据的
- gilbertgonz/so101_zero_shot：全部在本地跑，只用一个手腕鱼眼相机，用多视角深度估计（MVSAnywhere，1.5 GB 显存）；没有真机成功率
- DragonKingwhd/so101-agent：Gemini 或本地 qwen2.5vl，LLM 生成调用技能库的代码，带手腕视觉伺服；只有 1 次提交
- Danykrane/so101-control：只提供控制层（URDF IK、安全过滤、MCP 接口），没有视觉部分

### VLM 控制：触碰标定准备（12-24）
- 用户在桌上用笔画了 9 个十字（工作区近、远、左、右都有，也有靠近盒子的）。俯视相机和参考图 top_ref_v2 只差约 2 px / 0.3°，相机没动
- ⚠️ 这些十字会出现在之后 SmolVLA / π₀.₅ 评估的画面里（训练数据里没有）；画面左上角还多了一个水瓶，评估前要拿走
- 安装 `pip install "lerobot[placo-dep]==0.7.0"`（经用户同意）：只新增 placo 0.9.15、pin 3.4.0 等约 30 个包，没有升级已有的包；pip check 正常
- URDF：从 TheRobotStudio/SO-ARM100 下载 Simulation/SO101/so101_new_calib.urdf（LeRobot 的 lerobot_find_joint_limits.py 推荐这个文件）→ config/urdf/。placo 加载时会找 STL 网格文件，所以去掉 visual/collision 部分另存为 so101_kinematics_only.urdf，正运动学只需要这个，不用下载网格
- lerobot.model.kinematics.RobotKinematics(urdf, "gripper_frame_link", 5 个关节)；从臂 use_degrees 默认是 True，关节读数单位就是度，可以直接用于 FK。起始姿态时算出的夹爪尖位置约 (142, 19, -9) mm
- 十字的像素位置：config/vlm/marks_px.json；带编号的图：config/vlm/marks_numbered.png。第 3 号离机械臂太近，自动找中心时被机械臂的阴影带偏，缩小搜索窗口后重新定位
- 脚本 scripts/touch_calib.py：关掉扭矩，用手把夹爪尖放在每个十字上，按回车 → 读关节角度做 FK → 拟合像素到桌面 (x,y) 的单应矩阵；输出留一法误差（mm）和桌面 z 的范围 → config/vlm/touch_calib.json。用模拟数据（加 2 mm 噪声）测过：留一法误差中位数约 4 mm

### 触碰标定第一次结果（12-24 18:05–18:12）
- 第 1 号点先竖直碰、再斜着碰：两次水平位置差 2.4 mm → gripper_frame_link 基本就在合上的夹爪尖上，斜着碰也可以
- 坑 1：第二次碰第 1 号时没先输入 r，被记成了第 2 号；用户后来输入 r 删掉了这一条。后面 9 个点碰的顺序和图上的编号不一致，第一次拟合的误差有 200 mm 以上
  - 解决：试遍 9! 种顺序，只有一种能对上（均方根误差 5.1 mm，第二好的是 35.7 mm，区分很明显）：记录 1–9 依次对应十字 8,5,6,3,1,9,7,4,2。已经按这个顺序改好 touch_calib.json；按原始顺序记的那份备份在 outputs/vlm_calib/touch_calib_raw_order.json
  - 以后标定前要先确认用户看的是哪张编号图（或者让程序每一步把当前要碰的点标出来）
- 坑 2：18:11 顶部相机 USB 断开后又重新连上（/dev/video 号变了），touch_6–9.jpg 没存下来。之后和标定前的画面对比只差 0.3 px，相机没动。要检查 USB 线有没有松
- 结果（单应矩阵，像素 → FK 算出的 x,y）：留一法误差中位数 7.1 mm，最大 20.7 mm（第 1 号点，在最边上、靠近盒子，属于外推）；第 2、9 号在 5 mm 以内
- 桌面 z 随伸出距离 r 变低：z ≈ 3.8 − 0.0765·r（mm），残差 ≤2.5 mm。相当于 shoulder_lift 的零点和 URDF 差约 −5.5°（加上这个偏移后 z 的标准差从 5.6 降到 1.9 mm），但对 x,y 的误差几乎没影响（中位数 7.1→6.6 mm）
  - 因为像素是映射到"FK 算出的坐标"，IK 用的又是同一个模型，水平方向的系统误差会被抵消；但下降到桌面时，高度要用 z(r) 公式，不能用一个固定的 z
- 12-24 按用户要求改用他自己的编号：marks_px.json 和 marks_numbered.png 都重新编号（新编号 n = 旧编号 8,5,6,3,1,9,7,4,2 中的第 n 个），touch_calib.json 跟着改；拟合结果不变
- 判断：误差约 7 mm，方块 25 mm，这个精度够用来"移到方块上方"，最后对准还是要靠手腕相机（朋友和 say-and-grasp 都是这样做的）

### 悬停测试脚本 scripts/hover_test.py（12-24）
- 十字的像素 → 单应矩阵 → (x,y)；高度 = 桌面 z(r)（用触碰数据拟合的直线）+ 悬停高度（默认 20 mm）；IK 只约束位置（orientation_weight=0），初始值用手碰最近那个十字时记下的关节角度
- 动作：起始姿态 → 目标上方 80 mm → 悬停 → 上方 → 起始姿态；关节空间插值，最快 25°/s，用 smoothstep 让起停平缓；用户在悬停时输入看到的偏差，记录到 outputs/vlm_calib/hover_*.json
- 安全措施：上扭矩前先把 Goal_Position 设成当前位置（避免上扭矩时机械臂突然跳动）；关节目标限制在校准范围内（留 3° 余量）；IK 误差 >3 mm 的点跳过；按 Ctrl+C 后停止发指令，机械臂停在原地，等用户扶住后再关扭矩
- 离线检查（--dry-run 和路径模拟）：9 个点 IK 都能解出来，关节角度和手碰时记下的很接近（差 <10°）；整条路径上夹爪尖离桌面最低 19 mm（不算起始姿态附近）。没有检查和盒子会不会碰撞
- 12-24 18:30 第一次悬停测试（高度 20 mm，用户站在平时的位置从上往下看，单位 cm）：6 左 1；2 忘了记；9 右 2；1 左下 1；8 准；3 下 1；7 左下 2；4 准；5 右下 2.5
  - 偏差最大到 2.5 cm，比标定拟合误差（≤7.5 mm）大很多。可能的原因：(1) 上扭矩后机械臂在重力作用下下垂，位置控制有稳态误差（手碰标定时扭矩是关的，没有这个问题）；(2) 夹爪尖离桌面 2 cm，用户斜着看会有视差；(3) 每个人说的"左下"方向不一样，没法准确换算成机械臂坐标
  - hover_test.py 改成：悬停 1 s 后读取实际关节角度，算出 FK(实际) − FK(目标)，打印出来并记录（joint_err_deg、tip_err_mm）。下一轮用 --height 5，减小视差
- 12-24 第二次悬停测试（高度 5 mm）：前 3 个点实际关节角度和目标只差 ≤0.4°，换算到夹爪尖 ≤2 mm → 电机控制没问题，不是"位置控制下垂"。用户目测：6 左 1 cm，2 准；第 3 个测的点（9 号）碰到了桌子，用户按 Ctrl+C 停下
  - 结论：误差来自"关扭矩用手碰"和"上扭矩电机驱动"之间的差别：齿轮间隙、塑料件弯曲、重力，这些编码器都测不到
- 新脚本 scripts/jog_calib.py：上扭矩，用键盘把夹爪尖点动到每个十字上（方向键按相机画面方向平移，o 键把方向键整体转 90°；w/s 升降；1/2/3 设步长为 1/3/10 mm；回车记录；n 跳过；q 结束）。每个点先自动移到手碰标定估计位置的上方 10 mm；高度最低只能到估计桌面以下 20 mm。记录的是"指令关节角度"的 FK → 拟合单应矩阵和 z(r) → config/vlm/jog_calib.json。离线测试过方向映射和拟合部分
- 12-24 第一次键盘标定（上扭矩）结果：相对手碰估计的偏移基本都是"沿伸出方向往外 + 往上"，伸得越远越大（十字 3：往外 17 mm、往上 40 mm；1、7：往外约 24 mm、往上 25–28 mm），符合"伸出去的手臂在重力下往下、往回垂"（编码器测不到）。十字 2、4、6、8 的 dz 正好是 10.0，说明没有降下去碰桌面，所以 z 数据不可靠；留一法 xy 误差中位数 9.2 mm。还要和用户确认每个点按回车时有没有碰到桌面
- 用户反馈：用键盘往下降会压得太紧，所以第一次键盘标定的每个点都没有真正碰到桌面（1、3、5、7、9 是抬到"不压"的高度，2、4、6、8 停在起始高度）
- jog_calib.py 加了自动找桌面：按回车后每次下降 1 mm，监测 shoulder_lift、elbow_flex、wrist_flex 的位置误差（指令 − 实际）比开始时高 0.8°，或者负载变化超过 120，就判断为碰到桌面；再往回找"开始接触"的那一步，退回到它上方 1 mm；此时用户确认夹爪尖是否在十字中心（回车记录，a 抬起 5 mm 继续调）。最多下降 50 mm，找不到就抬回去
- 加了 --init jog：以上一次键盘标定的位置为起点，抬高 15 mm 开始（用户要求"保持刚刚校准的，在那个基础上调"）；没重做的点保留旧记录；旧结果备份在 outputs/vlm_calib/jog_calib_try1_no_touch.json
- 用模拟机械臂（真实桌面设在 z=−12 mm）在伪终端里把整个流程跑了一遍：4 个点检测到的桌面高度都在 −12.3 到 −12.7 mm 之间
- 用户不要自动下降（"不要自动"）→ 删掉了 auto_touch：回车直接记录当前位置，升降全靠 w/s；屏幕上显示"接触：没碰到/轻碰/压紧"（位置误差比到达该点时高 0.25°/0.8°，或负载变化超过 40/100），只用来提示；显示"压紧"时按 s 会被拒绝。每个点的起点仍然自动移过去（用户确认保留）
- 在这之前，旧的自动版本记下了十字 1（下降到 27 mm 才触发，回退到判断的开始接触位置；用户确认了），已经存进 jog_calib.json；19:0x 用新的手动版本、--init jog 重新做 9 个点
- 手动版第一轮：重做了十字 1、2；到十字 3 时"压紧"保护误判（当时还在估计位置上方 43 mm），用户 Ctrl+C 退出。用户要求"别设置判断，让我自己判断" → 接触提示和向下保护都删了；只保留最低高度限制（不能低于这次起点所参考的高度 20 mm 以下）。接着用 `--init jog 3 4 5 6 7 8 9` 做剩下的点
- 12-24 19:2x 手动键盘标定做完（1、2 在上一轮，3–9 这一轮，全是用户自己判断碰到桌面）。桌面高度（指令坐标）z ≈ −10.0 + 0.016·r mm，残差 ≤4.2 mm（之前没碰桌面时残差有 13 mm）
- 像素 → 指令 (x,y) 的模型，用留一法比较：
  - 直接拟合单应矩阵：中位数 9.4 mm，最大 25.8 mm
  - 二次多项式：中位数 8.6 mm，最大 26.5 mm
  - 手碰单应矩阵 + 常数偏移：中位数 9.0 mm，最大 20.6 mm
  - **手碰单应矩阵 + 沿伸出方向的修正 (c0 + c1·r)：中位数 6.5 mm，最大 14.0 mm** ← 采用。c0 = −3.2 mm，c1 = 0.049（伸出 170 mm 时往外补约 5 mm，350 mm 时补约 14 mm），左右方向只有 0.6 mm。物理上就是"手臂上扭矩后往回垂"
  - 存成 config/vlm/pixel_to_cmd.json。这 9 个点都用来拟合了，还需要用新的位置（比如随便放方块）做独立验证
- 新脚本 scripts/cube_hover_test.py（独立验证）：用户把方块放到新位置 → 俯视相机找红色块（HSV 两段红色阈值，面积 250–4000 px，填充率 >0.55，排除底座的红色 LED）→ 用 pixel_to_cmd.json 换算 → 夹爪尖移到方块顶面上方 10 mm（桌面 z + 25 + 10）→ 用户报偏差（cm）→ 回到起始姿态（避免挡住相机）。方块像素用的是整个红色块的中心，包含看得到的侧面，所以带一点视差偏差，这是完整流程误差的一部分
- 离线检查：在 9 个标定点上，模型和键盘标定结果差 ≤9.4 mm；画面网格（伸出 120–380 mm 的范围）里 IK 全部可行；实拍检测能找到方块（在 9 号十字附近，面积 497 px）
- 12-24 19:31–19:36 方块独立验证（夹爪尖在方块顶面上方 10 mm，用户目测，单位 cm）：1 左 1；2 左 1；3 左 1；4 左 0.5；5 准；6 左上 1.2；7 准；8 左 1.2；9 "完全不准"；10 左上 1
  - 第 9 次检测到的像素和第 8 次完全一样 (270.3, 397.9)，照片里方块也在同一个位置（两帧不是同一帧，平均像素差 2.8）→ 拍照时方块还没挪（大概是先按了回车再挪的），第 9 次作废
  - 有效的 9 次里：2 次准（5、7 号，都在画面左上、靠近盒子、y 为正）；其余都"偏左"约 0.5–1.2 cm，方向很一致 → 是系统偏差，不是随机误差。可能的原因：(1) 方块像素取的是整个红色块的中心，包括看得到的侧面，有视差；(2) 下垂修正在 y<0 那一侧不够。还要确认用户说的"左"对应画面里的哪个方向
- 用户站在画面左边（D 侧，机械臂底座后面），面朝画面右边 → 他说的"左" = 画面上方（朝盒子）≈ 机械臂 +y，"上" = 画面右方 ≈ +x。换算后，夹爪尖相对方块的平均偏差是 (+3.9, +6.2) mm
- 比较几种修正（留一法，平均残差）：不修正 7.8 mm；常数偏移 5.6 mm；肩部转角偏移（约 1.07°）6.8 mm；转角 + 常数 6.0 mm；仿射 4.6 mm（6 个参数只配 9 个粗略的目测点，容易过拟合）→ 采用常数偏移：final_offset_mm = (−3.9, −6.2)，写进 pixel_to_cmd.json，cube_hover_test.py 已经用上。还要在新位置再验证一次
- 用户提出：夹爪的水平朝向有时没和方块对齐（标定和验证时他只对了夹爪尖）。位置验证不受影响；到写抓取时要处理：从俯视图用 minAreaRect 算出方块的转角（按 90° 取模）→ wrist_roll = 方块转角 − 底座转角，取转动最小的那个解（不超过 ±45°）；抓取前让夹爪尽量竖直朝下（IK 加姿态约束），远处做不到竖直时允许倾斜，需要真机上试
- 12-24 19:4x 加了平移修正后的第二次方块验证：5 个新位置（伸出 196–323 mm，左右两侧都有）。用户没有逐个填数字，整体判断"准度可以了" → 标定这一步到此为止。当前模型：config/vlm/pixel_to_cmd.json（手碰单应矩阵 + 沿伸出方向的修正 + 常数偏移 (−3.9, −6.2) mm；桌面指令高度 z = −10.0 + 0.016·r mm）

### 抓取测试（不用 VLM）scripts/grasp_test.py（12-24）
- 夹爪数值（从 50 条示范统计）：空夹 ≈0.5，张开最大 43；夹着方块时读数 ≈10（直方图在 10–12 有个高峰，4850 帧）→ 张开设 35、合上指令 0；合上后读数 >4 判断为"夹住了"
- 盒子放置点：取每条示范里夹爪开始张开那一刻（动作值从 <5 变成 ≥5）的关节角度做 FK → 夹爪尖中位数 (290, 213, 27) mm，z 的 p10–p90 是 15–40 mm；对应关节角度中位数 [−40, 42.5, −37.1, 55.2, −8]。反算到俯视图是像素 (290, 100)，在盒子里面。不用单应矩阵外推，因为盒子在标定范围外，而且比桌面高
- 夹爪坐标系：z 轴 = 接近方向（竖直时 ≈ (0,0,−1)）；x/y 是夹爪的两个水平方向。方块是正方形，只要 x 轴和方块的一条边平行（按 90° 取模）就算对齐
- placo 的软约束 IK 加上姿态后，远处的点会发散（位置误差 100–400 mm）→ 自己写了 scripts/grasp_ik.py：用 scipy least_squares 解 5 个关节，带关节范围。目标按优先级：位置（每 mm 权重 1）> 夹爪转角（每度 0.6，误差按 ±45° 取模）> 竖直（每度 0.15，够不到竖直时允许倾斜）> 离初始值不要太远（每度 0.02）。wrist_roll 的初始值先按解析方法算好，避免收敛到差 45° 的错误解
  - 离线测试 330 组（画面网格 × 5 种方块转角）：位置误差 ≤0.2 mm，转角误差 ≤0.1°，|wrist_roll| ≤71°；伸出约 350 mm 以上时夹爪会倾斜 18–27°
- 流程：起始姿态 → 方块顶面上方 60 mm（同时张开夹爪）→ 分 7 段竖直往下降到桌面上方 8 mm（10°/s）→ 合上 → 读夹爪判断有没有夹住 → 竖直抬起 → 盒子上方 z=120 mm → 降到 z=45 mm → 张开 → 抬起 → 回到起始姿态；结束后拍照，检查红色块是否在盒子区域内，用户再口头确认
- 方块转角：minAreaRect 算出图像里的边方向，用模型映射到机械臂坐标后按 90° 取模。实拍 dry-run：方块在 (163,102) 像素、转角 +28°，夹爪倾斜 6°，wrist_roll −35°，IK 最大误差 0.3 mm
- 路径：从提起位置到盒子上方，夹爪尖离桌面最低 85 mm；起始姿态附近和之前的悬停测试一样会贴近桌面（起始姿态本身就在桌面高度）。没有检查和盒子边缘会不会碰撞
- 12-24 20:49 第一次真机抓取：2 次都没夹到（夹爪读数 0.5）。用户发现原因：标定时对准的是**下爪（固定爪）的尖**，所以程序把固定爪的尖放到了方块中心正上方；张开的是上爪（活动爪），往下降时固定爪直接戳到方块上
  - 用 placo 在 URDF 上确认：活动爪在 gripper_frame_link 的 −x 一侧，张开时继续往 −x 转（gripper 0°/20°/45° 时，活动爪质心在 x = −27/−37/−48 mm）
  - 修正：夹爪尖目标 = 方块中心 + 18 mm × 夹爪 x 轴方向（水平分量），让固定爪落在方块旁边，方块夹在两爪之间（--jaw-offset 可以调）；张开到方块上方后先停一下，让用户确认固定爪在方块旁边，再往下降
- 坑：在"回车后关扭矩"的提示处又按了一次 Ctrl+C → 程序直接退出，没有执行 disconnect，扭矩一直开着，记录也没保存。已经在 4 个真机脚本里改成：这里再按 Ctrl+C 也会照常关扭矩、保存记录
- 12-24 21:2x–21:41 修正后的真机抓取：**5/5 成功**（夹住后夹爪读数都是 10.8–10.9，相机看方块都在盒子里）。位置覆盖：伸出 194–352 mm，左右两侧都有，夹爪倾斜 0–24°，方块转角 −1° 到 +17°
  - 第 4 次用户输入的备注在终端显示成"参成"（输入法问题），json 里是空的；相机判断在盒子里，算成功。第 6 次用户在输入备注时按了 Ctrl+C，这一条没写进 json，但终端里显示夹住了、在盒子里
  - 每次用时 28–59 s，包括在方块上方等用户确认的时间（不是自动运行的时间）
  - 下一步：把"找方块 + 决定下一步"交给 VLM（朋友的做法是 Claude + move_to/gripper/done 三个工具），底层继续用这套标定、IK 和抓取动作；正式评估前要去掉"在方块上方等确认"这一步

## VLM agent（Claude Haiku 5.5，零样本）— 2026-12-24
- 脚本：`scripts/vlm_agent.py`。模型 `claude-haiku-5-5`（$0.10 / $0.50 每百万 token，≤100K 提示），adaptive thinking，effort 默认 `low`（可 `--effort medium`）。
- 感知全部由 Claude 做：每一步给它 俯视图（加了像素刻度尺）+ 腕部图 + 状态文字（夹爪读数、高度、已用时间、剩余调用数）。不把 HSV 检测结果给它（HSV 只用于结束后的"相机判断是否在盒内"记录）。
- 工具 6 个：`move_to(x_px, y_px, height_mm, cube_yaw_deg)`、`nudge(right_mm, down_mm, up_mm)`（俯视图方向）、`gripper(open/close)`（返回读数，>4 = 夹住）、`move_to_box()`、`go_home()`、`done(success, summary)`。一次只允许调用一个工具。
- 底层复用：pixel_to_cmd.json 标定、table_z(r)、grasp_ik（夹爪转到方块角度、固定爪偏 18 mm）、盒子点（示范松爪中位数）。水平移动在离桌 ≥60 mm 高度做，最后一段垂直下降（8 mm 一步 IK），低处 10°/s。
- 安全检查：像素范围、高度 8–150 mm、离基座 150–370 mm、IK 误差 >3 mm 不动并把错误告诉模型。
- 限制：每次最多 25 次调用、180 s（朋友的协议放宽为 25 次调用以内）。同时记录 总用时、松爪时刻（对比 30 s 标准）、每次决策延迟、token 和花费。
- 记录：`outputs/vlm_agent/region<N>_<时间>/trial_XX.json` + 每步图片 + 完整对话（图片省略）。
- 离线自检 `--check`（不调 API、不动电机）：两个相机正常；标记点 1/5/9/7 的 move_to→nudge→下降→盒子 全部规划成功（每步 <25 ms）；越界像素和超范围 nudge 正确报错。注意：盒子区域像素经单应外推约 419 mm，不可达，所以放盒子必须用 `move_to_box`。
- 12-24 已装 anthropic 2.25.0（pip check 通过；messages.create 支持 thinking/output_config/cache_control）。待办：用户自己 `ant auth login` 或设置 ANTHROPIC_API_KEY；先试 1–2 次再正式 5×8。
- 12-24 22:01 第一次真机试跑（区域 1）：**成功**。日志 `outputs/vlm_agent/region1_1224_2201/`
  - 7 次调用：open → move_to(316,343, 40 mm, yaw 0) → move_to(同点, 8 mm) → close（读数 10.9）→ move_to_box → open → done(success)。模型报的像素和方块实际位置一致（方块就在标记 1 附近，是最容易的位置）；它没有用 nudge，也没有停下来细看腕部图就直接下去了
  - 总用时 32.2 s，松爪时刻 29.7 s（刚好在 30 s 内）。每次决策 1.1–2.3 s（中位 1.3 s，effort low），API 合计约 10.5 s，其余约 21 s 是机械臂运动（低处 10°/s 慢速）+ 每步取图
  - token：输入大多走缓存（cache read 32.5K、cache write 9.0K、非缓存 28），输出 905；花费 $0.002
  - 对比朋友：他每次决策约 9 s、成功用时中位 92 s；我们这次快很多，但只有 1 次、且位置最容易，不能下结论
- 12-24 22:05– 区域 1 正式 8 次（第 1 次 = 上面的试跑，代码没改，算进去）：**8/8 成功**（用户判断，相机也都看到在盒子里；模型 8 次都自报成功，没有误报）
  - 松爪时刻：25.4 / 27.4 / 27.4 / 28.3 / 29.5 / 29.7 / 30.5 / 54.6 s，中位 28.9 s；按"30 s 内放进盒子"严格算 6/8（第 5 次 30.5 s 差一点，第 6 次重抓了一次）
  - 调用次数中位 7（6–14），每次决策中位 1.3–1.8 s；8 次合计花费约 $0.017
  - 第 6 次失败一次再成功：方块转了约 30–35°，模型给的转角是 20°，下到 8 mm 时方块在两爪之间，但闭合时爪子夹在棱角上把方块挤出去了（读数 0.5）。模型自己发现没夹到 → 张开、抬起、重新 move_to，再在 8 mm 高度连续 nudge 4 次（共约 3 cm）才夹住。弱点：方块转角估计不准；另外它在 8 mm 高度水平 nudge，有推到方块的风险
  - 第 3/4/6/7 次模型没先调用 gripper open：因为上一次放完方块后夹爪一直是张开的（go_home 不改夹爪），观测里的读数是 34.6，它看到了。但开局那句话写死了 "gripper closed"，和实际不符。为了 40 次条件一致，评估中先不改，记下来
  - 模型的习惯：先 move_to 40 mm（转角常给 0），看到腕部图后在下降那一步改转角（10–25°、69° 等价于 −21°）
- 12-24 22:15– 区域 2 正式 8 次：**8/8 成功**（用户判断和相机一致，模型自报全对）。日志 `outputs/vlm_agent/region2_1224_2215/`
  - 松爪时刻：26.2 / 26.6 / 26.7 / 27.2 / 27.3 / 27.6 / 29.6 / 32.3 s，中位 27.3 s；30 s 内 7/8（第 1 次多了一步 open，32.3 s）
  - 每次都是一次就夹住（读数 10.8–10.9），没有用 nudge；调用 6–7 次；决策中位 1.2–2.0 s；合计约 $0.013
  - 区域 2 在像素 (224–252, 230–243) 附近，标记 2 (240,245) 旁边
- 汇总脚本（临时）：/tmp/claude-1000/s/002440608960/scratchpad/vlm_sum.py <区域号>
- 12-24 22:24– 区域 3 正式 8 次：**8/8 成功**（第 8 次当时误输 n，用户事后更正为成功，json 已改并在 note 里注明）。日志 `outputs/vlm_agent/region3_1224_2224/`
  - 松爪时刻：25.1 / 26.6 / 28.7 / 30.5 / 35.5 / 37.8 / 38.6 / 38.6 s；30 s 内只有 3/8
  - 第 3/6/7/8 次第一次闭合没夹住（读数 0.5），把方块往基座方向推了 1–2 cm，模型张开后在 8 mm 高度直接平移到新位置再夹，都成功。第 5 次第一下点到 371 mm 超范围被拒，模型自己往里挪了 27 px
  - 区域 3 在像素 (376–384, 213–223)，伸出约 360 mm，接近手臂极限：IK 只能让夹爪倾斜 12–17°（区域 1/2 小于 1°）。这就是用户看到的"夹爪斜着"
- 12-24 分析（区域 1–3 共 24 次，用 HSV 检测结果作参照）：
  - 模型报的方块像素**非常准**：除第 3 区第 5 次外，和 HSV 中心相差 0–2 px
  - 方块转角**系统性估错**：换算到机器人坐标后误差 −8° 到 −41°（一次 +44 等价 −46），几乎都是同一个方向（模型以为方块转了 10–25°，实际接近 0–14°）。常见模式：悬停时给 0°，看了腕部图后下降时改成 10–25°（或 69/72），反而更偏——腕部相机跟着 wrist_roll 一起转、又有倾斜，它从腕部图读出的角度不可靠
  - 第一次没夹住的 5 次（区域 1 第 6 次、区域 3 第 3/6/7/8 次），转角误差都是 35–41°；误差 ≤30° 的除 1 次外都一次夹住。区域 3 因为倾斜，容错更小
  - 计划：为了 40 次条件一致，区域 4/5 先用同一版跑完作为 v1 基线；之后再考虑 v2（提示里说明转角只看俯视图、腕部相机会跟着转），v2 要重新跑完整的 40 次
- 12-24 22:37– 区域 4 正式 8 次：**3/8**（第 1/4/6 次成功，松爪 115.4 / 82.5 / 64.7 s，30 s 内 0/8）。日志 `outputs/vlm_agent/region4_1224_2237/`
  - 用户观察："每次都是下爪（固定爪）对准方块插下去"。腕部图证实：在 40 mm 悬停时方块正好在固定爪下面，而不是在两爪中间（区域 1 时方块在两爪正中）
  - 不是 Claude 指错：它悬停时报的像素和 HSV 中心差 ≤3 px；区域 4 第 1/2 次它给的转角换算后和 HSV 一致（−9°），照样夹不到。IK 也正确（frame x 朝向 = 目标夹爪朝向，倾斜 0°）
  - 推断：区域 4（像素约 (165–185, 155–168)，离基座约 190 mm、在盒子一侧 pan≈−54°）的标定误差约 1.5–2 cm，正好抵消了 18 mm 的固定爪偏移。之前 5/5 的脚本抓取没有覆盖到这个位置；手动悬停测试时标记 4 判断是"准"，但那是闭合爪尖、目测
  - Claude 的问题：它看到没夹到后主要按俯视图方向小幅 nudge，左右来回试，没有沿夹爪方向移半个爪距；5 次失败里 4 次用满 23–24 次调用或撞到 150 mm 下限
  - 下一步建议：先用脚本抓取（grasp_test.py，HSV 定位、悬停时暂停）在区域 4 测一下固定爪落点，确认是标定问题后再修（只改底层标定 → 需要重跑 v2 的 40 次）
- 12-24 22:59 区域 4 脚本抓取验证（grasp_test.py，HSV 定位，固定爪偏移 18 mm）：3 次，像素 (175,164)/(180,162)/(161,160)，伸出 172–180 mm，倾斜 1°，wrist_roll −42 到 −50°
  - 用户在悬停暂停时观察：方块中心偏向下爪约 0.3 cm（前两次用户按 s 放弃）
  - 第 3 次让它下去：夹爪读数 0.5，没夹到，方块被推到 (160,155) 附近。用户在备注处按了 Ctrl+C，json 为空
  - 结论：脚本抓取在区域 4 也失败 → 问题在底层（标定/固定爪余量），不只是 Claude。悬停时只差 3 mm，但固定爪离方块边只有几毫米余量（18 − 12.5 = 5.5 mm 减去半个爪厚），3 mm 偏向固定爪 + 下降过程的偏移就会压到方块
  - 用户补充：第 3 次下降时**下爪直接压在方块上**（不是蹭边）。说明实际落点误差远大于悬停时目测的 3 mm：悬停点在方块顶上 60 mm，从上往下目测有视差；或者下降过程中爪尖往方块方向漂
  - 给 grasp_test.py 加了 `--pre-mm`（暂停高度：爪尖在方块顶上多少 mm，默认 60），用来在更低处（25 mm）看清下爪和方块的相对位置
- 12-24 23:1x 找到"抓的时候转了个方向"的原因（用户在 --pre-mm 25 测试时看到：悬停时位置好多了，但往下抓时手腕转了 90°，失败）：
  - grasp_ik.solve 的转角残差和 wrist_roll 初值都按 90° 周期取（_wrap90）。每一步下降都会重新算 roll 初值；悬停时 roll 超过 ±45°（区域 4 脚本抓取 HSV 转角 +6~+11° → roll −47/−50°）时，下一步的初值就跳到另一边，roll 突变约 86°，夹爪转 90°，而固定爪偏移还按原方向加 → 固定爪压到方块上
  - 离线扫描（像素网格 × 转角 −45~45，950 种）：旧版 163 种（17%）在下降中翻转，最大 roll 变化 88°
  - 修复：转角残差和 roll 初值改成整圈（_wrap180），因为调用方（yaw_target）已经选好了等价角度，固定爪必须正好朝那个方向。修后 950 种 0 翻转，下降中 roll 最多变 1°。旧版备份 outputs/vlm_calib/grasp_ik_v1_backup.py
  - 用旧版回放 VLM 区域 1–4 的 32 次工具调用：**VLM 的 32 次都没有翻转**（Claude 给的转角让 roll 落在 −11~+33°，离 ±45 远）。所以 VLM 区域 4 的失败不是这个原因；翻转只影响区域 4 的脚本抓取。注意 grasp_ik 改了以后，VLM agent 也算 v2
  - VLM 区域 4 的推测：它的夹爪朝向是 −99°（固定爪偏移朝图像下方），脚本抓取是 −171°（朝基座）。如果区域 4 标定有约 1–1.5 cm、朝图像上方的误差，就正好抵消 VLM 那个方向的偏移，而对脚本抓取的方向影响不大。待验证
- 12-24 23:13 修好 IK 后区域 4 脚本抓取第 1 次：像素 (179,162)，HSV 转角 +14°，wrist_roll −38°，**夹住（10.7）并放进盒子**，27.0 s（用户在备注处 Ctrl+C，json 为空）
- 给 grasp_test.py 加 `--img-yaw`：用俯视图里的边角覆盖 HSV 转角（和 VLM 的 cube_yaw_deg 同样换算），用来在脚本抓取里复现 VLM 的夹爪朝向，验证"区域 4 的误差跟夹爪朝向有关"
- 12-24 23:2x 区域 4 脚本抓取 `--img-yaw 0`（复现 VLM 的夹爪朝向，wrist_roll +32°，固定爪偏移朝 −99°）：**下爪压住方块，失败**。对照：HSV 转角 → wrist_roll −38°（偏移朝约 −166°，接近朝基座）时成功
  - 证实：区域 4 的失败和夹爪朝向有关，VLM v1 区域 4 的问题在底层，不在 Claude 的感知
  - 用 jog 标定（爪尖碰桌、无视差）对比模型：标记 4 处 cmd−model = (3.2, 1.6) mm，只差约 3.5 mm，解释不了 1 cm 以上的偏差。可能原因：(a) jog 时 wrist_roll ≈ 0、夹爪闭合，抓取时 roll ±30–40°、张开——如果 URDF 的 gripper_frame_link 和真实固定爪尖不重合，误差会跟着 roll 转；(b) 方块测试的常数偏移 (−3.9, −6.2) 来自用户斜着目测，可能有视差（jog 残差在多数标记上是 +y，和这个偏移方向相反）
  - 下一步先试最简单的：加大固定爪偏移（--jaw-offset 24）看能否在这个朝向下抓住
- 12-24 23:19 区域 4 `--img-yaw 0 --jaw-offset 24`（wrist_roll +33°）：**夹住（10.8）放进盒子**，41.1 s。用户：下爪在方块外侧，但很极限 → 这个朝向下实际误差约 8 mm 朝固定爪方向（18 mm 压住，24 mm 刚好擦过）
  - grasp_test.py 再加 `--g-open`（夹爪张开值，默认 35；示范里最大张到 43），加大偏移时给张开的爪留余量
- 12-24 23:2x 区域 4 `--img-yaw 0 --jaw-offset 28 --g-open 42`（wrist_roll +34°）：**两边都有余量，夹住**。决定 v2 用固定爪偏移 28 mm、张开 42
  - 用户问"转角对吗，之前是垂直的"：这几次故意用 --img-yaw 0 复现 VLM 的朝向，而方块实际转了约 −10°，所以夹爪和方块面不平行、差约 10°；正常脚本抓取用 HSV 转角时夹爪和方块面是对齐的。夹爪本身是竖直向下的（倾斜 0°）
- 12-24 23:3x **VLM agent v2** 改动（v1 备份 outputs/vlm_agent/vlm_agent_v1_backup.py；grasp_test 改前备份 outputs/vlm_calib/grasp_test_before_v2.py）：
  1. grasp_ik 转角整圈（_wrap180），下降中不再翻转
  2. 固定爪偏移 18 → 28 mm，夹爪张开 35 → 42（grasp_test.py 的默认值，VLM agent 也从那里读）
  3. 提示：cube_yaw_deg 只看俯视图（腕部相机跟着夹爪转、远处还会倾斜）；没夹到时不要在抓取高度横移，先抬到 40 mm 或回起始姿态再找方块
  4. 开局那句不再写死 "gripper closed"（读数在状态里）
  5. 日志目录 `outputs/vlm_agent/v2_region<N>_<时间>/`，json 里加 version / jaw_offset_mm / g_open；v1 的目录名不带前缀
  - 离线自检 --check：区域 1/2/3/4 和标记 5 的像素都能规划（区域 3 处 nudge 往外 5 mm 会超 370 mm 限制，正常报错）
  - v1 结果保留（区域 1–4：8/8、8/8、8/8、3/8，区域 5 没测），作为改进前的基线
- 12-24 23:33– v2 区域 4（`outputs/vlm_agent/v2_region4_1224_233333/`）跑了 5 次多：成功 3/5（第 2/3/4 次，松爪 29.3 / 45.5 / 27.3 s），第 1/5 次失败（用满 23–24 次调用）。用户观察：v2 "总是下降过度压到方块"；第 5/6 次的记录里 Claude 多次在 8 mm 闭合空夹、方块被推走，又在 40 mm 处横移再降下去
- **用户决定：不用 v2，全部用 v1 测完**（理由：改了底层，前后不可比）。已恢复 v1 代码：scripts/vlm_agent.py ← vlm_agent_v1_backup.py，scripts/grasp_ik.py ← grasp_ik_v1_backup.py（mod-90 版），scripts/grasp_test.py ← grasp_test_before_v2.py（默认偏移 18、张开 35，保留 --pre-mm/--img-yaw/--g-open 选项）。v2 的三份代码存在 outputs/vlm_agent/v2_code/，v2 数据目录保留不删
  - v1 下一步：区域 5 跑 8 次，凑齐 v1 的 40 次（区域 1–4 已有）
- 12-24 23:44–12-25 00:0x v1 区域 5（`region5_1224_2344` 第 1–2 次，`region5_1224_2354` 第 3–8 次；`region5_1224_2352` 是没 key 中断的空目录）：**8/8 成功**，每次都是一次夹住，6–7 次调用；松爪 25.6–30.5 s，30 s 内 5/8。区域 5 在像素 (170, 75–78) 附近（标记 5）
  - 中途一次：方块还在盒子里时用户在开始提示处输了 y → 程序开始了，Claude 去夹盒边、空夹，用户 Ctrl+C，没写 json，不计入
- **VLM v1 最终 40 次（Claude Haiku 5.5，effort low）**：
  - 宽松标准（放进盒子即算，≤25 次调用，同朋友的 VLM 协议）：**35/40 = 87.5%（Wilson 95% CI 73.9–94.5%）**，按区域 8/8/8/3/8，成功的松爪时刻中位 28.9 s
  - 严格标准（30 s 内放进盒子，同策略评估）：**21/40 = 52.5%（CI 37.5–67.1%）**，按区域 6/7/3/0/5
  - 总花费约 $0.10（40 次 + 试跑）
  - 已写进 eval/results.csv：method `vlm_v1`（宽松）和 `vlm_v1_30s`（严格），time_s = 松爪时刻（失败用总用时）。加之前的备份 outputs/vlm_agent/results_before_vlm.csv
  - 对比朋友：VLM 29/40（72.5%），成功用时中位 92 s；我们 35/40、28.9 s
  - 失败全在区域 4：底层问题（某些夹爪朝向下固定爪偏移被约 8 mm 误差抵消），不是感知问题；v2 尝试（偏移 28、IK 整圈）在区域 4 只到 3/6，用户决定不用

### SmolVLA 正式评估（12-25）
- 00:19 区域 1 第一次尝试（`bash scripts/eval_run.sh smolvla_rtc 1`）：用户反馈“有点抽”，第 0 集约 11 s 时 Ctrl+C。推理正常：29.9/30 Hz，over budget 0，starved 0，turnaround 约 240 ms（和 12-19 试跑的 228 ms 一样）；显卡 30–43 W、1605 MHz，没有降频
  - 动作二阶差分（逐帧加速度）平均：SmolVLA 0.80°，Diffusion 0.21°，ACT(TE) 0.04°，人工示范 0.08° → SmolVLA 抖动约是示范的 10 倍。尖峰是连续的逐帧抖动，不是每 10 步一次的块边界跳变，主要在开始移动的前 2 s
  - 半截数据移到 data/eval/_discarded/rollout_smolvla_rtc_r1_try1，日志和功耗记录改名为 *_try1，不计入
- 00:23–00:27 **区域 1：8/8 成功**（用户判断），用时 20.6 / 21.5 / 18.0 / 17.9 / 15.2 / 21.1 / 15.4 / 25.3 s（按 → 结束的时刻），中位 19.6 s。29.8–29.9 Hz，over budget 0，starved 0；显卡平均 35.8 W，最低 30.2 W / 1605 MHz，无降频。已写入 eval/results.csv（method smolvla_rtc）
- 00:29–00:34 区域 2（rollout_smolvla_rtc_r2）：保存了 6 集，第 7 集因复位时连按 → 被瞬间结束（0 帧），保存空集时报 `ValueError: You must add one or several frames with add_frame before calling add_episode` 退出。前 6 集完好
- 00:35 补跑 `eval_run.sh smolvla_rtc 2 2 b`（rollout_smolvla_rtc_r2_b）：第 1 集保存，第 2 集又被同样的连按瞬间结束 → 同样报错。规律：保存视频（约 10 s）期间按的 → 会留到下一阶段生效。**以后每集只按一次 → 结束，复位阶段不按 →，等 60 s 复位走完**
- 用户记不清结果，按俯视视频判定：r2 第 1 集失败（没夹起）、第 2–5 集成功、第 6 集失败（没夹起）；r2_b 第 1 集失败（没夹起）→ 区域 2 目前 4/7，还差 1 集（用 tag c 补）
- 00:38 补跑第 8 集（rollout_smolvla_rtc_r2_c）：成功（视频确认，约 10 s 已放进盒子），按 → 时刻 20.9 s。这次只按一次 →，正常结束没报错
- **区域 2：5/8**（失败 3 次都是没夹起方块），成功用时 12.7 / 17.3 / 17.4 / 18.8 / 20.9 s
- 00:43–00:48 **区域 3：7/8**（rollout_smolvla_rtc_r3）。用户说只失败 1 次，视频确认是第 4 集：夹着方块停在盒子右侧外面，没放进去（19.9 s）。成功用时 16.5 / 25.4 / 14.4 / 13.3 / 13.9 / 16.2 / 23.8 s。这次每循环按两次 →，正常无报错。显卡平均 35.3 W，频率一直 1605 MHz
- 00:49 **区域 4：8/8**（用户判断全对），用时 20.6 / 14.7 / 14.9 / 16.4 / 15.3 / 13.9 / 14.9 / 24.2 s。无报错；显卡平均 35.8 W，频率一直 1605 MHz（最低功耗读数 18.2 W 是启停时刻）
- 00:54–00:57 **区域 5：0/3，用户叫停**（Esc，第 3 集后）。用户现场观察：机械臂实际根本没到方块那边（俯视图里抬高的手臂因为透视看起来离方块很近，是错觉），方块一直没被碰到。对比 12-19 用**旧模型**（没剪的数据）在区域 5 试跑 3/3 成功；剪过的新模型在区域 5 不行。Diffusion 区域 5 是 3/8，ACT(TE) 5/8
  - 只测了 3 集，不满 8 集：results.csv 只写了实际跑的 3 行
- **SmolVLA + RTC 合计：28/35 实测**（区域 1–5：8/8、5/8、7/8、8/8、0/3）。如果把没测的 5 集按失败算是 28/40 = 70%
- 用户决定区域 5 按 0/8 算：results.csv 补了第 4–8 集 5 行，success=0，time 30.0，note 写明 "NOT RUN - counted as failure"。README 里要注明这 5 次没实际跑
- **SmolVLA + RTC 最终：28/40 = 70%**

### π₀.₅ 正式评估（12-25）
- 18:02 开服务器：job 6b2ef59c1ba84414f2944733，a10g-large $1.50/h，RTC horizon 30，超时 2h（用户确认费用约 $1.5，最多 $3）
- 第一次跑区域 1 报 `zenoh.ZError: Unable to connect ... tcp/127.0.0.1:7447`：用户终端里的 ssh 隧道没保持住（终端退出）。改由我在后台开隧道（`ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -L 7447:...`），7447 监听正常
- 18:09–18:13 **区域 1：8/8**（用户判断），用时 16.4 / 14.3 / 16.7 / 13.3 / 19.9 / 12.8 / 17.9 / 15.3 s。来回 0.72–0.82 s（比 12-24 的 0.72 稍慢），提前量余量最低只有 0.010 s
  - 第 8 集末尾出现一次 `Remote actions exhausted`（断档），之后整个程序以 `Rollout ended by a terminal fault: Active motion buffer exhausted: action starvation grace expired` 退出（exit 1）。8 集都已保存。风险：区域中途断档会让程序直接退出，已存的集不受影响，没跑完的用 tag 补
  - 不改 refill 等参数（评估中途不改设置）
- 18:15 区域 2 第 2 集开始 2 s 后报 `TimeoutError: Expected one reply within its deadline` → 程序退出（又保存空集报 ValueError）。原因：**SSH 隧道断了**（ssh 输出 "Timeout, server ssh.hf.jobs not responding"，ServerAliveInterval 15 × 默认 3 次没回应就断开）。服务器本身正常（hf jobs logs：session released reason=client_absence）。区域 2 只保存了第 1 集
  - 重开隧道：ServerAliveInterval=10、ServerAliveCountMax=12（2 分钟没回应才断），剩下 7 集用 tag b 补
- 18:17–18:21 补跑 r2_b 7 集，正常结束（中途一次 Remote actions exhausted 在 1 s 宽限内恢复）。**区域 2：8/8**，用时 15.8 / 12.4 / 13.5 / 14.8 / 12.1 / 14.9 / 13.0 / 21.0 s
- 18:21 区域 3：第 1 集后复位阶段按 → 没反应，用户按 Esc 退出（保存 1 集）
- 18:23 补跑 r3_b：保存 2 集后报 `Remote inference stopped: Initial action deadline exceeded` → `RuntimeError: Faulted/closed remote sessions require a new rollout`。隧道和服务器都正常（服务器日志 session released reason=client_close，23:24:20 之后没收到新请求）
  - 规律：区域 1 结尾和这次一样，都是 → 结束一集的同一秒出现 `Remote actions exhausted`，接着复位阶段客户端没发出新请求，10 s 后 startup 超时故障退出。r2_b 中途也有过一次 exhausted 但不在集末尾，没出事。看起来是 LeRobot 0.7 远程客户端在“请求进行中被取消 + 会话重置”时的问题，不是网络
  - 处理：不改参数，继续用 tag 补跑。每次故障只损失重启的十几秒，已结束的集都保存了
- 18:26 补跑 r3_c 5 集正常结束。**区域 3：按视频 6/8**：第 5 集（r3_c 第 2 集）到 30 s 时方块还夹在爪里、没进盒子；第 7 集方块留在桌上。用户确认是自己记错了，6/8 为准
- 18:30 **区域 4：8/8**，一次跑完无故障，用时 21.2 / 13.9 / 13.0 / 15.3 / 18.5 / 14.3 / 14.2 / 13.0 s
- 18:35 **区域 5：6/8**（用户判断：错对对错对对对对），用时 28.7 / 14.4 / 15.1 / 24.1 / 16.2 / 14.4 / 17.4 / 17.5 s
- 测完立即 `hf jobs cancel 6b2ef59c1ba84414f2944733`（状态 CANCELED），`hf jobs ps` 无在跑任务；SSH 隧道已关（又踩了 pkill/pgrep -f 匹配到自身 shell 的坑，exit 144，但隧道和任务都确实关了）
- **π₀.₅ + RTC 最终：36/40 = 90%**（区域 1–5：8/8、8/8、6/8、8/8、6/8）
- 12-25 README 改写为 5 方法对比（结果表、GIF、训练/推理设置、8 个坑、费用），新增 scripts/make_gifs.py；推到 GitHub：git@github.com:Shuhaofu/act-so101.git（main，commit aacc3f3）
