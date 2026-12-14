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
