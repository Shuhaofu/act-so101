#!/usr/bin/env python
"""Independent check of the pixel -> command mapping with the red cube at NEW places.

Loop: you put the cube somewhere on the table (only one red cube in view), press Enter.
The top camera finds the cube (red blob), the pixel goes through config/vlm/pixel_to_cmd.json
(hand-touch homography + radial sag correction), and the arm moves the closed tip to
--above mm over the cube top. You look straight down and type the offset (cm, your own view).
The arm then goes back to its start pose (so it does not hide the cube from the camera).

Usage (follower powered, arm in its start pose, no other lerobot program running):
    python scripts/cube_hover_test.py              # tip 10 mm above the cube top
    python scripts/cube_hover_test.py --above 20
    python scripts/cube_hover_test.py --detect-only  # just test the cube detection, no robot
"""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hover_test import JOINTS, PORT, ROOT, URDF, joint_limits, move, solve  # noqa: E402

MODEL = ROOT / "config/vlm/pixel_to_cmd.json"
JOG = ROOT / "config/vlm/jog_calib.json"
TOP_CAM = "/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0"
LOGDIR = ROOT / "outputs/vlm_calib/cube_test"
CUBE_MM = 25.0
LIFT_MM = 80.0


class PixelToCmd:
    def __init__(self):
        d = json.loads(MODEL.read_text())
        self.H = np.array(d["H_touch_pixel_to_xy_m"])
        self.c0, self.c1, self.t = d["radial_c0_mm"], d["radial_c1"], d["tangential_mm"]
        self.zs, self.zi = d["table_z_cmd_mm"]["slope"], d["table_z_cmd_mm"]["intercept"]
        self.off = np.array(d.get("final_offset_mm", [0.0, 0.0]))

    def xy_mm(self, px):
        g = cv2.perspectiveTransform(np.float32(px).reshape(1, 1, 2), self.H).reshape(2) * 1000
        r = np.linalg.norm(g)
        u = g / r
        return g + (self.c0 + self.c1 * r) * u + self.t * np.array([-u[1], u[0]]) + self.off

    def table_z_mm(self, xy):
        return self.zs * np.linalg.norm(xy) + self.zi


def open_cam():
    cam = cv2.VideoCapture(TOP_CAM, cv2.CAP_V4L2)
    cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cam


def grab(cam):
    for _ in range(10):  # drop buffered frames
        cam.read()
    ok, f = cam.read()
    if not ok:
        raise RuntimeError("top camera read failed (USB unplugged?)")
    return f


def find_cube(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (0, 120, 70), (8, 255, 255)) | cv2.inRange(hsv, (170, 120, 70), (180, 255, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    cands = [(st[i][4], cen[i]) for i in range(1, n)
             if 250 <= st[i][4] <= 4000 and st[i][4] / (st[i][2] * st[i][3]) > 0.55]
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--above", type=float, default=10.0, help="tip height above the cube top, mm")
    ap.add_argument("--detect-only", action="store_true")
    args = ap.parse_args()

    LOGDIR.mkdir(parents=True, exist_ok=True)
    model = PixelToCmd()
    cam = open_cam()

    if args.detect_only:
        img = grab(cam)
        c = find_cube(img)
        print("红色方块候选（面积, 像素中心）:", [(int(a), np.round(p, 1).tolist()) for a, p in c])
        for a, p in c:
            print("  → 指令 xy (mm):", model.xy_mm(p).round(1))
        cv2.imwrite(str(LOGDIR / "detect_only.jpg"), img)
        return

    from lerobot.model.kinematics import RobotKinematics
    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    seeds = json.loads(JOG.read_text())["records"]

    def ik(seed, xyz_mm):
        q, err = solve(kin, seed, np.asarray(xyz_mm, float) / 1000)
        bad = err > 0.003 or any(not lim[j][0] <= q[j] <= lim[j][1] for j in JOINTS)
        return q, bad

    robot = SOFollower(SOFollowerRobotConfig(port=PORT, id="so101_follower_1"))
    robot.bus.connect()
    assert robot.is_calibrated, "calibration file does not match the motors"
    present = robot.bus.sync_read("Present_Position")
    robot.bus.sync_write("Goal_Position", present)
    input("\n从臂放在起始姿态，手离开。回车后上扭矩... ")
    robot.configure()
    rest = {j: present[j] for j in JOINTS}
    grip = present["gripper"]
    cur = dict(rest)
    log = []
    n = 0
    try:
        while True:
            k = input("\n把方块放到桌上一个新位置（画面里只能有这一个红方块），回车 = 测试，q = 结束: ").strip().lower()
            if k == "q":
                break
            img = grab(cam)
            c = find_cube(img)
            if len(c) != 1:
                print(f"  找到 {len(c)} 个红色块，需要正好 1 个。检查一下画面里有没有别的红色东西")
                cv2.imwrite(str(LOGDIR / "bad_detect.jpg"), img)
                continue
            px = c[0][1]
            xy = model.xy_mm(px)
            zt = model.table_z_mm(xy)
            seed = min(seeds, key=lambda r: np.hypot(*(np.array(r["cmd_xyz"][:2]) * 1000 - xy)))["cmd_joints_deg"]
            hover, b1 = ik(seed, [*xy, zt + CUBE_MM + args.above])
            above, b2 = ik(hover, [*xy, zt + CUBE_MM + LIFT_MM])
            if b1 or b2:
                print(f"  像素 {px.round(1)} → xy {xy.round(1)} mm：IK 不可行或超出关节范围，换个位置")
                continue
            n += 1
            ann = img.copy()
            cv2.drawMarker(ann, (round(px[0]), round(px[1])), (0, 255, 0), cv2.MARKER_CROSS, 20, 2)
            cv2.imwrite(str(LOGDIR / f"cube_{n}.jpg"), ann)
            print(f"  第 {n} 次：方块像素 {px.round(1)} → 指令 xy ({xy[0]:.0f}, {xy[1]:.0f}) mm，伸出 {np.linalg.norm(xy):.0f} mm")
            input("  回车 → 移到方块上方 ")
            cur = move(robot, cur, above, grip)
            cur = move(robot, cur, hover, grip)
            ans = input(f"  夹爪尖在方块顶面上方约 {args.above:.0f} mm。偏了多少（cm，你的视角，如 '左 1'、'准'），回车 → 回起始姿态: ")
            cur = move(robot, cur, above, grip)
            cur = move(robot, cur, rest, grip)
            log.append({"n": n, "px": px.round(1).tolist(), "cmd_xy_mm": xy.round(1).tolist(), "reach_mm": float(np.linalg.norm(xy)),
                        "observed": ans})
    except KeyboardInterrupt:
        print("\n已停止发送指令，机械臂保持在当前位置。")
    finally:
        cam.release()
        try:
            input("扶住从臂（或确认它已经在起始姿态），回车后关扭矩... ")
        except KeyboardInterrupt:
            print("\n（再次 Ctrl+C）直接关扭矩")
        robot.bus.disconnect(True)
        out = LOGDIR / f"cube_test_{time.strftime('%m%d_%H%M')}.json"
        out.write_text(json.dumps({"above_mm": args.above, "trials": log}, ensure_ascii=False, indent=1))
        print(f"记录已存到 {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
