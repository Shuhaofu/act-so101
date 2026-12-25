#!/usr/bin/env python
"""Scripted grasp test (no VLM yet): top camera finds the red cube (position + yaw), the arm
grasps it top-down with the jaws turned to the cube faces, and drops it into the box.

Per trial:  rest -> above cube (gripper opens) -> straight down -> close -> check gripper
            -> straight up -> above box -> down -> open -> up -> rest
Heights use the jog calibration (command z for "tip on table" = table_z(r)).
Box drop point = median gripper-tip position at the release moment in the 50 demos.
Holding check: gripper reading after closing (~10 when holding the cube in the demos, ~0.5 empty).

Usage (follower powered, arm in start pose, gripper free, no other lerobot program running):
    python scripts/grasp_test.py
    python scripts/grasp_test.py --dry-run     # detection + IK plan only, no robot
"""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grasp_ik  # noqa: E402
from cube_hover_test import CUBE_MM, PixelToCmd, find_cube, grab, open_cam  # noqa: E402
from hover_test import JOINTS, PORT, ROOT, URDF, joint_limits  # noqa: E402

JOG = ROOT / "config/vlm/jog_calib.json"
LOGDIR = ROOT / "outputs/vlm_calib/grasp_test"
BOX_XY = np.array([290.0, 213.0])  # mm, demo release median (FK of joints at gripper opening)
BOX_SEED = dict(zip(JOINTS, [-40.0, 42.5, -37.1, 55.2, -8.0]))
BOX_ABOVE_Z, BOX_DROP_Z = 120.0, 45.0  # tip z (mm); demos released at z 15-40 mm (p10-p90)
BOX_PX = (222, 0, 360, 150)  # x0, y0, x1, y1: box region in the top image (for the in-box check)
PRE_MM = 60.0  # pre-grasp: tip this far above the cube top
GRASP_MM = 8.0  # grasp: tip this far above the table
# The calibrated point (gripper_frame_link) is the FIXED jaw tip; the moving jaw sits on the frame's -x side
# and swings further -x when opening (checked with placo on the URDF). So put the fixed jaw beside the cube:
# tip target = cube center + JAW_OFFSET along the frame +x (horizontal), cube ends up between the jaws.
JAW_OFFSET_MM = 18.0  # half cube (12.5) + about half the fixed jaw + a little clearance
G_OPEN, G_CLOSE = 35.0, 0.0
HOLD_MIN = 4.0  # gripper reading above this after closing = something in the jaws
SPEED = 25.0  # deg/s for free moves
SLOW = 10.0  # deg/s for the straight-down / straight-up parts
FPS = 30


def cube_pose(img, model):
    """Pixel center and yaw (deg, robot frame, mod 90) of the single red cube, or None."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (0, 120, 70), (8, 255, 255)) | cv2.inRange(hsv, (170, 120, 70), (180, 255, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    c = find_cube(img)
    if len(c) != 1:
        return None, len(c)
    px = c[0][1]
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cnt = min(cnts, key=lambda k: cv2.pointPolygonTest(k, (float(px[0]), float(px[1])), True) * -1)
    (cx, cy), (w, h), ang = cv2.minAreaRect(cnt)
    a = np.radians(ang)
    p2 = px + 10 * np.array([np.cos(a), np.sin(a)])  # a point along one rectangle edge
    d = model.xy_mm(p2) - model.xy_mm(px)
    yaw = (np.degrees(np.arctan2(d[1], d[0])) + 45) % 90 - 45
    return (px, yaw, cv2.boxPoints(((cx, cy), (w, h), ang))), 1


def in_box(img):
    c = find_cube(img)
    x0, y0, x1, y1 = BOX_PX
    return any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for _, p in c), len(c)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--jaw-offset", type=float, default=JAW_OFFSET_MM, help="fixed-jaw tip offset from cube center, mm")
    ap.add_argument("--img-yaw", type=float, default=None,
                    help="override the cube yaw with this TOP-image edge angle (deg, like the VLM's cube_yaw_deg)")
    ap.add_argument("--g-open", type=float, default=G_OPEN, help="gripper open value (0-100; demos opened up to 43)")
    ap.add_argument("--pre-mm", type=float, default=PRE_MM, help="pause height: tip this far above the cube top, mm")
    args = ap.parse_args()

    from lerobot.model.kinematics import RobotKinematics

    LOGDIR.mkdir(parents=True, exist_ok=True)
    model = PixelToCmd()
    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    seeds = json.loads(JOG.read_text())["records"]
    cam = open_cam()

    def seed_for(xy):
        return min(seeds, key=lambda r: np.hypot(*(np.array(r["cmd_xyz"][:2]) * 1000 - xy)))["cmd_joints_deg"]

    def plan(img):
        pose, n = cube_pose(img, model)
        if pose is None:
            return None, f"找到 {n} 个红色块，需要正好 1 个"
        px, yaw_img, box = pose
        xy = model.xy_mm(px)
        if args.img_yaw is not None:  # same conversion as vlm_agent.cube_yaw_to_jaw
            a = np.radians(args.img_yaw)
            d = model.xy_mm(px + 10 * np.array([np.cos(a), np.sin(a)])) - xy
            yaw_img = (np.degrees(np.arctan2(d[1], d[0])) + 45) % 90 - 45
        zt = model.table_z_mm(xy)
        jaw = grasp_ik.yaw_target(xy, yaw_img)
        cube_xy = xy
        xy = cube_xy + args.jaw_offset * np.array([np.cos(np.radians(jaw)), np.sin(np.radians(jaw))])
        wps, info_all = {}, {}
        q, info = grasp_ik.solve(kin, seed_for(xy), [*xy, zt + CUBE_MM + args.pre_mm], jaw, lim)
        wps["pre"], info_all["pre"] = q, info
        down = []
        for z in np.linspace(zt + CUBE_MM + args.pre_mm, zt + GRASP_MM, 8)[1:]:
            q, info = grasp_ik.solve(kin, q, [*xy, z], jaw, lim)
            down.append(q)
            info_all[f"down_{z:.0f}"] = info
        wps["down"] = down
        q, info = grasp_ik.solve(kin, BOX_SEED, [*BOX_XY, BOX_ABOVE_Z], jaw, lim)
        wps["box_above"], info_all["box_above"] = q, info
        q, info = grasp_ik.solve(kin, q, [*BOX_XY, BOX_DROP_Z], jaw, lim)
        wps["box_drop"], info_all["box_drop"] = q, info
        worst = max(v["pos_err_mm"] for v in info_all.values())
        tilt = info_all["pre"]["tilt_deg"]
        msg = (f"方块像素 ({px[0]:.0f},{px[1]:.0f}) → xy ({xy[0]:.0f},{xy[1]:.0f}) mm，伸出 {np.linalg.norm(xy):.0f} mm；"
               f"方块转角 {yaw_img:+.0f}°，夹爪倾斜 {tilt:.0f}°，wrist_roll {wps['pre']['wrist_roll']:+.0f}°；IK 最大误差 {worst:.1f} mm")
        if worst > 2.0:
            return None, msg + " → IK 没到位，换个位置"
        ann = img.copy()
        cv2.drawContours(ann, [np.int32(box)], 0, (0, 255, 0), 1)
        cv2.drawMarker(ann, (round(px[0]), round(px[1])), (0, 255, 0), cv2.MARKER_CROSS, 16, 1)
        return {"px": px.tolist(), "xy": xy.tolist(), "cube_xy": cube_xy.tolist(), "zt": zt, "yaw": yaw_img, "jaw": jaw, "wps": wps,
                "info": info_all, "ann": ann}, msg

    if args.dry_run:
        p, msg = plan(grab(cam))
        print(msg)
        if p:
            cv2.imwrite(str(LOGDIR / "dry_run.jpg"), p["ann"])
            for k in ("pre", "box_above", "box_drop"):
                print(f"  {k:10s}", {j: round(v, 1) for j, v in p["wps"][k].items()}, p["info"][k])
        return

    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    robot = SOFollower(SOFollowerRobotConfig(port=PORT, id="so101_follower_1"))
    robot.bus.connect()
    assert robot.is_calibrated, "calibration file does not match the motors"
    present = robot.bus.sync_read("Present_Position")
    robot.bus.sync_write("Goal_Position", present)
    input("\n从臂放在起始姿态，手离开。回车后上扭矩... ")
    robot.configure()
    rest = {j: present[j] for j in JOINTS}
    g_rest = present["gripper"]
    state = {"q": dict(rest), "g": g_rest}

    def go(q_goal, g_goal=None, speed=SPEED):
        q0, g0 = state["q"], state["g"]
        g1 = g0 if g_goal is None else g_goal
        dist = max(max(abs(q_goal[j] - q0[j]) for j in JOINTS), abs(g1 - g0))
        n = max(1, int(np.ceil(dist / speed * FPS)))
        for i in range(1, n + 1):
            s = i / n
            s = s * s * (3 - 2 * s)
            a = {f"{j}.pos": q0[j] + (q_goal[j] - q0[j]) * s for j in JOINTS}
            a["gripper.pos"] = g0 + (g1 - g0) * s
            robot.send_action(a)
            time.sleep(1 / FPS)
        state["q"], state["g"] = dict(q_goal), g1

    log, n = [], 0
    try:
        while True:
            k = input("\n把方块放好（手拿开），回车 = 抓一次，q = 结束: ").strip().lower()
            if k == "q":
                break
            img = grab(cam)
            p, msg = plan(img)
            print("  " + msg)
            if p is None:
                cv2.imwrite(str(LOGDIR / "bad_plan.jpg"), img)
                continue
            n += 1
            cv2.imwrite(str(LOGDIR / f"grasp_{n}_before.jpg"), p["ann"])
            if input("  回车 = 开始抓，s = 跳过这次: ").strip().lower() == "s":
                continue
            t0 = time.time()
            go(p["wps"]["pre"], args.g_open)
            if input("  停在方块上方：看固定爪（下爪）是不是在方块旁边、张开的爪在另一边。回车 = 往下抓，s = 放弃: ").strip().lower() == "s":
                go(rest, g_rest)
                continue
            for q in p["wps"]["down"]:
                go(q, speed=SLOW)
            time.sleep(0.3)
            go(state["q"], G_CLOSE, speed=40)
            time.sleep(0.6)
            g_read = robot.bus.sync_read("Present_Position")["gripper"]
            holding = g_read > HOLD_MIN
            print(f"  夹爪读数 {g_read:.1f} → {'夹住了' if holding else '没夹到'}")
            for q in reversed(p["wps"]["down"][:-1]):
                go(q, speed=SLOW)
            go(p["wps"]["pre"], speed=SLOW)
            if holding:
                go(p["wps"]["box_above"])
                go(p["wps"]["box_drop"], speed=SLOW)
                go(state["q"], args.g_open, speed=40)
                time.sleep(0.3)
                go(p["wps"]["box_above"], speed=SLOW)
            go(rest, g_rest)
            dt = time.time() - t0
            time.sleep(0.5)
            after = grab(cam)
            cv2.imwrite(str(LOGDIR / f"grasp_{n}_after.jpg"), after)
            ok_box, nred = in_box(after)
            print(f"  用时 {dt:.1f} s；相机看：方块{'在盒子里' if ok_box else '不在盒子里'}")
            note = input("  你看到的结果（如 '成功'、'夹偏了'、'掉在盒子外'），回车: ")
            log.append({"n": n, "px": p["px"], "xy_mm": p["xy"], "yaw_deg": p["yaw"], "tilt_deg": p["info"]["pre"]["tilt_deg"],
                        "gripper_after_close": g_read, "holding": bool(holding), "in_box_cam": bool(ok_box),
                        "time_s": round(dt, 1), "note": note})
    except KeyboardInterrupt:
        print("\n已停止发送指令，机械臂保持在当前位置。")
    finally:
        cam.release()
        try:
            input("扶住从臂（或确认它已经在起始姿态），回车后关扭矩... ")
        except KeyboardInterrupt:
            print("\n（再次 Ctrl+C）直接关扭矩")
        robot.bus.disconnect(True)
        out = LOGDIR / f"grasp_test_{time.strftime('%m%d_%H%M')}.json"
        out.write_text(json.dumps(log, ensure_ascii=False, indent=1))
        print(f"记录已存到 {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
