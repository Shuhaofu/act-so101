#!/usr/bin/env python
"""Touch calibration: map top-camera pixels to table (x, y) in the robot base frame.

For each pen cross on the table (pixel centers in config/vlm/marks_px.json, map in
config/vlm/marks_numbered.png), you put the closed gripper tip on the cross by hand and
press Enter. The script reads the follower joints (torque OFF), runs forward kinematics
on the SO-101 URDF (gripper_frame_link) and pairs the tip (x, y, z) with the cross pixel.
Then it fits a homography pixel -> (x, y) and reports leave-one-out errors in mm.

Usage (follower powered, leader not needed, no other lerobot program running):
    python scripts/touch_calib.py            # collect + fit, writes config/vlm/touch_calib.json
    python scripts/touch_calib.py --fit-only # refit from the saved touches
"""

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MARKS = ROOT / "config/vlm/marks_px.json"
OUT = ROOT / "config/vlm/touch_calib.json"
SHOTS = ROOT / "outputs/vlm_calib"
URDF = ROOT / "config/urdf/so101_kinematics_only.urdf"  # so101_new_calib.urdf with meshes stripped
PORT = "/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B90101226-if00"
TOP_CAM = "/dev/v4l/by-id/usb-HHWei_Technology_Co.__Ltd._USB_Camera_HHW001-video-index0"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]


def fk_tip(kin, q):
    return kin.forward_kinematics(np.array([q[j] for j in JOINTS], dtype=float))[:3, 3]


def fit(px, xy):
    H, _ = cv2.findHomography(np.float32(px), np.float32(xy), 0)
    return H


def apply_h(H, px):
    p = cv2.perspectiveTransform(np.float32(px).reshape(-1, 1, 2), H)
    return p.reshape(-1, 2)


def report(touches):
    px = [t["px"] for t in touches]
    xy = [t["tip_xyz"][:2] for t in touches]
    z = np.array([t["tip_xyz"][2] for t in touches])
    H = fit(px, xy)
    fit_err = np.linalg.norm(apply_h(H, px) - np.array(xy), axis=1) * 1000
    loo = []
    for i in range(len(px)):
        if len(px) - 1 < 4:
            break
        Hi = fit(px[:i] + px[i + 1 :], xy[:i] + xy[i + 1 :])
        loo.append(float(np.linalg.norm(apply_h(Hi, [px[i]])[0] - np.array(xy[i])) * 1000))
    print("\n mark   pixel            tip x,y,z (mm)              fit err  leave-one-out err (mm)")
    for i, t in enumerate(touches):
        x, y, zz = (np.array(t["tip_xyz"]) * 1000).round(1)
        l = f"{loo[i]:6.1f}" if loo else "   n/a"
        print(f" {t['mark']:>4}   ({t['px'][0]:5.1f},{t['px'][1]:5.1f})   ({x:6.1f},{y:6.1f},{zz:6.1f})   {fit_err[i]:6.1f}   {l}")
    print(f"\n table z: mean {z.mean()*1000:.1f} mm, spread (max-min) {np.ptp(z)*1000:.1f} mm")
    if loo:
        print(f" leave-one-out error: median {np.median(loo):.1f} mm, max {np.max(loo):.1f} mm  (cube is 25 mm)")
    return H, z, loo


def collect(kin):
    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    marks = json.loads(MARKS.read_text())["marks"]
    SHOTS.mkdir(parents=True, exist_ok=True)
    robot = SOFollower(SOFollowerRobotConfig(port=PORT, id="so101_follower_1"))
    robot.bus.connect()
    assert robot.is_calibrated, "calibration file does not match the motors"
    cam = cv2.VideoCapture(TOP_CAM, cv2.CAP_V4L2)
    cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    input("\n扶住从臂，按回车后关掉扭矩（机械臂会变软）... ")
    robot.bus.disable_torque()
    print("扭矩已关。合上夹爪，夹爪尖竖直朝下，放在十字中心上。")
    print("每个点：放好、扶稳 → 回车。输入 s 跳过这个点，r 重做上一个点，q 结束。\n")

    touches, i = [], 0
    try:
        while i < len(marks):
            cmd = input(f"第 {i+1}/{len(marks)} 号十字，放好后回车: ").strip().lower()
            if cmd == "q":
                break
            if cmd == "s":
                i += 1
                continue
            if cmd == "r":
                if touches:
                    i = touches.pop()["mark"] - 1
                continue
            reads = []
            for _ in range(10):
                reads.append(robot.bus.sync_read("Present_Position"))
                time.sleep(0.03)
            q = {j: float(np.mean([r[j] for r in reads])) for j in reads[0]}
            spread = max(np.ptp([r[j] for r in reads]) for j in JOINTS)
            tip = fk_tip(kin, q)
            for _ in range(5):
                cam.read()
            ok, frame = cam.read()
            if ok:
                cv2.imwrite(str(SHOTS / f"touch_{i+1}.jpg"), frame)
            print(f"   尖端 = ({tip[0]*1000:.1f}, {tip[1]*1000:.1f}, {tip[2]*1000:.1f}) mm，读数抖动 {spread:.2f}°")
            touches.append({"mark": i + 1, "px": marks[i], "joints_deg": q, "tip_xyz": tip.tolist()})
            i += 1
    finally:
        cam.release()
        robot.bus.disconnect(False)  # torque already off
    return touches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit-only", action="store_true")
    args = ap.parse_args()

    from lerobot.model.kinematics import RobotKinematics

    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    if args.fit_only:
        touches = json.loads(OUT.read_text())["touches"]
    else:
        touches = collect(kin)
    if len(touches) < 4:
        print(f"只有 {len(touches)} 个点，至少要 4 个，不保存。")
        return
    H, z, loo = report(touches)
    OUT.write_text(json.dumps({
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "urdf": str(URDF.relative_to(ROOT)),
        "frame": "gripper_frame_link, robot base frame, meters",
        "H_pixel_to_xy": H.tolist(),
        "table_z": float(z.mean()),
        "loo_err_mm": loo,
        "touches": touches,
    }, indent=1))
    print(f"\n已保存 {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
