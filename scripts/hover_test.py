#!/usr/bin/env python
"""Hover test for the touch calibration: move the closed gripper tip to a few mm above a
pen cross and let a human judge the offset.

target (x, y) = homography(pixel of the cross)        (config/vlm/touch_calib.json)
target z      = table_z(r) + height, table_z(r) fitted from the touches (z drops with reach)
joints        = position-only IK (placo), seeded with the joints recorded when that cross
                (or the nearest one) was touched by hand.

Motion: slow joint-space interpolation  start -> above target (+lift) -> hover -> above -> start.
Safety: joint targets are checked against the calibrated ranges; IK must reach within 3 mm;
Ctrl-C stops sending (the arm holds its last target) and then asks before torque goes off.

Usage (follower powered, arm resting in its start pose, no other lerobot program running):
    python scripts/hover_test.py 6 2 9          # crosses by number (config/vlm/marks_numbered.png)
    python scripts/hover_test.py all --height 15
    python scripts/hover_test.py --dry-run all  # IK + checks only, no robot
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / "config/vlm/touch_calib.json"
MARKS = ROOT / "config/vlm/marks_px.json"
ROBOT_CAL = Path.home() / ".cache/huggingface/lerobot/calibration/robots/so_follower/so101_follower_1.json"
URDF = ROOT / "config/urdf/so101_kinematics_only.urdf"
PORT = "/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
SPEED_DEG_S = 25.0  # max joint speed during interpolation
FPS = 30


class Calib:
    def __init__(self):
        d = json.loads(CALIB.read_text())
        self.H = np.array(d["H_pixel_to_xy"])
        self.touches = d["touches"]
        xyz = np.array([t["tip_xyz"] for t in self.touches])
        r = np.hypot(xyz[:, 0], xyz[:, 1])
        self.z_fit = np.polyfit(r, xyz[:, 2], 1)  # table z (m) as a function of reach r (m)
        self.marks = json.loads(MARKS.read_text())["marks"]

    def xy(self, px):
        return cv2.perspectiveTransform(np.float32(px).reshape(1, 1, 2), self.H).reshape(2)

    def table_z(self, xy):
        return float(np.polyval(self.z_fit, np.hypot(*xy)))

    def seed(self, xy):
        d = [np.hypot(*(np.array(t["tip_xyz"][:2]) - xy)) for t in self.touches]
        return self.touches[int(np.argmin(d))]["joints_deg"]


def joint_limits(margin=3.0):
    cal = json.loads(ROBOT_CAL.read_text())
    lim = {}
    for j in JOINTS:
        c = cal[j]
        half = (c["range_max"] - c["range_min"]) / 2 * 360 / 4096
        lim[j] = (-half + margin, half - margin)
    return lim


def solve(kin, seed_deg, target_xyz):
    q0 = np.array([seed_deg[j] for j in JOINTS], dtype=float)
    T = kin.forward_kinematics(q0)
    T[:3, 3] = target_xyz
    q = kin.inverse_kinematics(q0, T, position_weight=1.0, orientation_weight=0.0, max_iters=50)
    err = np.linalg.norm(kin.forward_kinematics(q)[:3, 3] - target_xyz)
    return dict(zip(JOINTS, map(float, q))), float(err)


def plan(kin, cal, lim, px, height, lift):
    xy = cal.xy(px)
    zt = cal.table_z(xy)
    seed = cal.seed(xy)
    hover, e1 = solve(kin, seed, np.array([*xy, zt + height]))
    above, e2 = solve(kin, hover, np.array([*xy, zt + lift]))
    problems = []
    if max(e1, e2) > 0.003:
        problems.append(f"IK 没到位（误差 {max(e1, e2)*1000:.1f} mm）")
    for name, q in (("hover", hover), ("above", above)):
        for j in JOINTS:
            lo, hi = lim[j]
            if not lo <= q[j] <= hi:
                problems.append(f"{name}.{j}={q[j]:.1f}° 超出范围 [{lo:.0f},{hi:.0f}]")
    return dict(xy=xy, z_table=zt, hover=hover, above=above, problems=problems)


def move(robot, start, goal, gripper):
    dist = max(abs(goal[j] - start[j]) for j in JOINTS)
    n = max(1, int(np.ceil(dist / SPEED_DEG_S * FPS)))
    for i in range(1, n + 1):
        s = i / n
        s = s * s * (3 - 2 * s)  # smoothstep: gentle start and stop
        act = {f"{j}.pos": start[j] + (goal[j] - start[j]) * s for j in JOINTS}
        act["gripper.pos"] = gripper
        robot.send_action(act)
        time.sleep(1 / FPS)
    time.sleep(0.5)
    return dict(goal)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("marks", nargs="+", help="cross numbers, or 'all'")
    ap.add_argument("--height", type=float, default=20.0, help="hover height above table, mm")
    ap.add_argument("--lift", type=float, default=80.0, help="approach height above table, mm")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    from lerobot.model.kinematics import RobotKinematics

    cal = Calib()
    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    ids = range(1, len(cal.marks) + 1) if args.marks == ["all"] else [int(m) for m in args.marks]

    plans = {}
    for m in ids:
        p = plan(kin, cal, lim, cal.marks[m - 1], args.height / 1000, args.lift / 1000)
        plans[m] = p
        q = " ".join(f"{p['hover'][j]:6.1f}" for j in JOINTS)
        flag = "OK" if not p["problems"] else "跳过: " + "; ".join(p["problems"])
        print(f"十字 {m}: 目标 x={p['xy'][0]*1000:6.1f} y={p['xy'][1]*1000:6.1f} mm, "
              f"桌面 z={p['z_table']*1000:5.1f} mm, 悬停关节 [{q}]  {flag}")
    if args.dry_run:
        return

    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    robot = SOFollower(SOFollowerRobotConfig(port=PORT, id="so101_follower_1"))
    robot.bus.connect()
    assert robot.is_calibrated, "calibration file does not match the motors"
    present = robot.bus.sync_read("Present_Position")
    robot.bus.sync_write("Goal_Position", present)  # no jump when torque comes on
    input("\n从臂放在起始姿态，手离开。回车后上扭矩，开始测试（中途 Ctrl+C 可以停）... ")
    robot.configure()  # sets PID and enables torque
    rest = {j: present[j] for j in JOINTS}
    grip = present["gripper"]
    cur = dict(rest)
    try:
        for m, p in plans.items():
            if p["problems"]:
                continue
            input(f"\n回车 → 移到十字 {m} 上方 {args.height:.0f} mm ")
            cur = move(robot, cur, p["above"], grip)
            cur = move(robot, cur, p["hover"], grip)
            time.sleep(1.0)
            pres = robot.bus.sync_read("Present_Position")
            qa = np.array([pres[j] for j in JOINTS])
            qt = np.array([p["hover"][j] for j in JOINTS])
            tip_a = kin.forward_kinematics(qa)[:3, 3]
            tip_t = kin.forward_kinematics(qt)[:3, 3]
            d = (tip_a - tip_t) * 1000
            p["joint_err_deg"] = (qa - qt).round(2).tolist()
            p["tip_err_mm"] = d.round(1).tolist()
            print(f"   关节实际-目标 = {np.round(qa - qt, 1)}°  → 尖端偏 dx={d[0]:.1f} dy={d[1]:.1f} dz={d[2]:.1f} mm")
            ans = input("   看一下夹爪尖偏了多少（从正上方看，例：'左 5'、'准'），输入后回车 → 抬起: ")
            p["observed"] = ans
            cur = move(robot, cur, p["above"], grip)
        input("\n回车 → 回到起始姿态 ")
        move(robot, cur, rest, grip)
    except KeyboardInterrupt:
        print("\n已停止发送指令，机械臂保持在当前位置。")
    finally:
        try:
            input("扶住从臂（或确认它已经在起始姿态），回车后关扭矩... ")
        except KeyboardInterrupt:
            print("\n（再次 Ctrl+C）直接关扭矩")
        robot.bus.disconnect(True)
        log = ROOT / "outputs/vlm_calib" / f"hover_{time.strftime('%m%d_%H%M')}.json"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({m: {"observed": p.get("observed"), "xy_mm": (p["xy"] * 1000).round(1).tolist(),
                                       "joint_err_deg": p.get("joint_err_deg"), "tip_err_mm": p.get("tip_err_mm"),
                                       "height_mm": args.height, "problems": p["problems"]}
                                   for m, p in plans.items()}, ensure_ascii=False, indent=1))
        print(f"记录已存到 {log.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
