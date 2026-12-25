#!/usr/bin/env python
"""Jog calibration WITH torque on: drive the gripper tip onto each pen cross with the
keyboard, so the recorded commands already include gear backlash, link flex and gravity
(the hand-touch calibration with torque off missed these: hover test was off by 1-2.5 cm).

For each cross the arm first goes to the estimate from config/vlm/touch_calib.json,
10 mm above the table. Then you jog until the closed tip LIGHTLY touches the cross center
and press Enter. Saved: commanded joints -> FK "command space" (x, y, z) per cross, and a
homography pixel -> commanded (x, y) plus table z(r) -> config/vlm/jog_calib.json.

Keys:  arrows  move in the table plane (o rotates the arrow mapping by 90 deg)
       w / s   up / down
       1 2 3   step 1 / 3 / 10 mm   (default 3)
       Enter   record this cross     n  skip this cross     q  finish
Ctrl+C: stop; the arm holds its position and asks before torque goes off.

Usage (follower powered, arm in its start pose, no other lerobot program running):
    python scripts/jog_calib.py            # all crosses in order 1..9
    python scripts/jog_calib.py 3 5 7      # only some
"""

import argparse
import json
import os
import sys
import termios
import time
import tty
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hover_test import JOINTS, PORT, ROOT, URDF, Calib, joint_limits, move, solve  # noqa: E402

OUT = ROOT / "config/vlm/jog_calib.json"
START_H = 0.010  # start 10 mm above the estimated table
LIFT = 0.080
Z_FLOOR = 0.020  # never command more than 20 mm below the estimated table
ARROWS = {"\x1b[A": (0, -1), "\x1b[B": (0, 1), "\x1b[C": (1, 0), "\x1b[D": (-1, 0)}  # image dx, dy


def read_key(fd):
    k = os.read(fd, 1).decode(errors="ignore")
    if k == "\x1b":
        k += os.read(fd, 2).decode(errors="ignore")
    return k


def plane_dirs(cal, xy_now):
    """Unit vectors in robot (x, y) for 'image right' and 'image down' at this spot."""
    Hinv = np.linalg.inv(cal.H)
    p = cv2.perspectiveTransform(np.float32(xy_now).reshape(1, 1, 2), Hinv).reshape(2)
    right = cal.xy(p + [5, 0]) - cal.xy(p)
    down = cal.xy(p + [0, 5]) - cal.xy(p)
    return right / np.linalg.norm(right), down / np.linalg.norm(down)


def rot90(v, k):
    for _ in range(k % 4):
        v = (-v[1], v[0])
    return v


def fit_report(rec):
    px = np.float32([r["px"] for r in rec])
    xyz = np.array([r["cmd_xyz"] for r in rec])
    H, _ = cv2.findHomography(px, np.float32(xyz[:, :2]), 0)
    loo = []
    for i in range(len(rec)):
        m = np.arange(len(rec)) != i
        if m.sum() < 4:
            break
        Hi, _ = cv2.findHomography(px[m], np.float32(xyz[m, :2]), 0)
        loo.append(float(np.linalg.norm(cv2.perspectiveTransform(px[i : i + 1].reshape(1, 1, 2), Hi).reshape(2) - xyz[i, :2]) * 1000))
    r = np.hypot(xyz[:, 0], xyz[:, 1])
    zfit = np.polyfit(r, xyz[:, 2], 1)
    zres = (xyz[:, 2] - np.polyval(zfit, r)) * 1000
    print("\n 十字  像素            指令 x,y,z (mm)            相对手碰估计 (mm)   留一法 (mm)  z 残差")
    for i, t in enumerate(rec):
        x, y, z = (xyz[i] * 1000).round(1)
        dx, dy, dz = np.round(t["delta_mm"], 1)
        l = f"{loo[i]:6.1f}" if loo else "   n/a"
        print(f" {t['mark']:>3}  ({t['px'][0]:5.1f},{t['px'][1]:5.1f})  ({x:6.1f},{y:6.1f},{z:6.1f})  ({dx:5.1f},{dy:5.1f},{dz:5.1f})   {l}      {zres[i]:5.1f}")
    if loo:
        print(f"\n 留一法误差：中位数 {np.median(loo):.1f} mm，最大 {np.max(loo):.1f} mm")
    print(f" 桌面 z(r) = {zfit[1]*1000:.1f} + {zfit[0]:.4f}·r  (mm)，残差最大 {np.abs(zres).max():.1f} mm")
    return H, zfit, loo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("marks", nargs="*", type=int)
    ap.add_argument("--init", choices=["touch", "jog"], default="touch",
                    help="start estimate: hand-touch calib, or the previous jog_calib.json (+15 mm)")
    args = ap.parse_args()

    from lerobot.model.kinematics import RobotKinematics
    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    cal = Calib()
    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    ids = args.marks or list(range(1, len(cal.marks) + 1))
    prev, prev_records = {}, []
    if args.init == "jog":
        prev_records = json.loads(OUT.read_text())["records"]
        prev = {r["mark"]: r["cmd_xyz"] for r in prev_records}
        (ROOT / "outputs/vlm_calib" / f"jog_calib_before_{time.strftime('%m%d_%H%M')}.json").write_text(OUT.read_text())

    def ik(seed, xyz):
        q, err = solve(kin, seed, np.asarray(xyz, dtype=float))
        bad = err > 0.003 or any(not lim[j][0] <= q[j] <= lim[j][1] for j in JOINTS)
        return q, bad

    def send_lin(q_from, q_to, n=3):
        for i in range(1, n + 1):
            a = {f"{j}.pos": q_from[j] + (q_to[j] - q_from[j]) * i / n for j in JOINTS}
            a["gripper.pos"] = grip
            robot.send_action(a)
            time.sleep(1 / 30)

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
    rec = []
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    rot = 0
    step = 0.003
    try:
        for m in ids:
            px = cal.marks[m - 1]
            xy0 = cal.xy(px)
            zt0 = cal.table_z(xy0)
            start_h = START_H
            if args.init == "jog" and m in prev:
                xy0, zt0 = np.array(prev[m][:2]), prev[m][2]
                start_h = 0.015
            est = np.array([*xy0, zt0])
            above, bad1 = ik(cal.seed(xy0), [*xy0, zt0 + LIFT])
            start, bad2 = ik(above, [*xy0, zt0 + start_h])
            if bad1 or bad2:
                print(f"十字 {m}: 估计位置 IK 不可行，跳过")
                continue
            input(f"\n回车 → 移到十字 {m}（估计位置上方 {start_h*1000:.0f} mm）")
            cur = move(robot, cur, above, grip)
            cur = move(robot, cur, start, grip)
            target = np.array([*xy0, zt0 + start_h])
            print("方向键平移，w/s 升降，1/2/3 步长，o 旋转方向键，回车记录，n 跳过，q 结束")
            tty.setcbreak(fd)
            action = None
            while action is None:
                d = target - est
                sys.stdout.write(f"\r  相对估计: dx={d[0]*1000:6.1f} dy={d[1]*1000:6.1f} dz={d[2]*1000:6.1f} mm   步长 {step*1000:.0f} mm")
                sys.stdout.flush()
                k = read_key(fd)
                new = target.copy()
                if k in ARROWS:
                    right, down = plane_dirs(cal, target[:2])
                    ix, iy = rot90(ARROWS[k], rot)
                    new[:2] += step * (ix * right + iy * down)
                elif k == "w":
                    new[2] += step
                elif k == "s":
                    new[2] = max(new[2] - step, zt0 - Z_FLOOR)
                elif k in ("1", "2", "3"):
                    step = {"1": 0.001, "2": 0.003, "3": 0.010}[k]
                elif k == "o":
                    rot += 1
                    sys.stdout.write("\n  方向键已旋转 90°\n")
                elif k in ("\n", "\r"):
                    action = "rec"
                elif k == "n":
                    action = "skip"
                elif k == "q":
                    action = "quit"
                if not np.allclose(new, target):
                    q, bad = ik(cur, new)
                    if bad:
                        sys.stdout.write("\n  这个位置 IK 不可行或超出关节范围，没有移动\n")
                    else:
                        n = 6
                        for i in range(1, n + 1):
                            a = {f"{j}.pos": cur[j] + (q[j] - cur[j]) * i / n for j in JOINTS}
                            a["gripper.pos"] = grip
                            robot.send_action(a)
                            time.sleep(1 / 30)
                        cur, target = q, new
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
            print()
            if action == "rec":
                time.sleep(0.5)
                pres = robot.bus.sync_read("Present_Position")
                cmd_xyz = kin.forward_kinematics(np.array([cur[j] for j in JOINTS]))[:3, 3]
                rec.append({"mark": m, "px": px, "cmd_joints_deg": cur, "present_joints_deg": {j: pres[j] for j in JOINTS},
                            "cmd_xyz": cmd_xyz.tolist(), "delta_mm": ((target - est) * 1000).tolist()})
                d = (target - est) * 1000
                print(f"  已记录十字 {m}：相对估计 dx={d[0]:.1f} dy={d[1]:.1f} dz={d[2]:.1f} mm")
            up_q, bad = ik(cur, [*target[:2], target[2] + LIFT])
            if not bad:
                cur = move(robot, cur, up_q, grip)
            if action == "quit":
                break
        input("\n回车 → 回到起始姿态 ")
        move(robot, cur, rest, grip)
    except KeyboardInterrupt:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        print("\n已停止发送指令，机械臂保持在当前位置。")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        try:
            input("扶住从臂（或确认它已经在起始姿态），回车后关扭矩... ")
        except KeyboardInterrupt:
            print("\n（再次 Ctrl+C）直接关扭矩")
        robot.bus.disconnect(True)
        if args.init == "jog":  # keep crosses not redone this time from the previous jog calibration
            done = {r["mark"] for r in rec}
            rec = sorted(rec + [r for r in prev_records if r["mark"] not in done], key=lambda r: r["mark"])
        if len(rec) >= 4:
            H, zfit, loo = fit_report(rec)
            OUT.write_text(json.dumps({"created": time.strftime("%Y-%m-%d %H:%M"), "frame": "FK of COMMANDED joints, base frame, m",
                                       "H_pixel_to_xy": H.tolist(), "z_fit_r": zfit.tolist(), "loo_err_mm": loo,
                                       "records": rec}, indent=1))
            print(f"已保存 {OUT.relative_to(ROOT)}")
        else:
            bak = ROOT / "outputs/vlm_calib" / f"jog_partial_{time.strftime('%m%d_%H%M')}.json"
            bak.write_text(json.dumps(rec, indent=1))
            print(f"只记录了 {len(rec)} 个点（至少要 4 个），没有拟合；记录存到 {bak.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
