#!/usr/bin/env python
"""Zero-shot VLM agent (Claude Haiku 5.5) for "pick up the red cube and put it in the box".

Claude sees the top camera image (with pixel rulers) + the wrist camera image after every action
and drives the arm with tools. It does all the perception itself (no HSV detection is given to it);
the code only turns its pixel targets into arm motions with the existing calibration and IK:
  top pixel -> table xy  : config/vlm/pixel_to_cmd.json (touch homography + radial sag + offset)
  table height           : jog calibration table_z(r)
  jaw yaw / IK           : scripts/grasp_ik.py (fixed jaw put beside the cube, JAW_OFFSET_MM)
  box drop point         : demo release median (same as grasp_test.py)

Tools: move_to(x_px, y_px, height_mm, cube_yaw_deg) / nudge(right_mm, down_mm, up_mm) /
       gripper(open|close) / move_to_box() / go_home() / done(success, summary)

Per trial: you place the cube (arm at rest), Enter -> the agent runs until done / call limit /
time limit -> arm goes home -> camera in-box check + your verdict -> saved to
outputs/vlm_agent/<run>/trial_XX.json (+ images of every step).

Usage:
    python scripts/vlm_agent.py --check                 # offline: no API, no robot (needs top camera)
    python scripts/vlm_agent.py --region 1              # real trials (needs API credentials)
    python scripts/vlm_agent.py --region 1 --effort medium
Credentials: `ant auth login` or ANTHROPIC_API_KEY in the shell that runs this.
"""

import argparse
import base64
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grasp_ik  # noqa: E402
from cube_hover_test import PixelToCmd, find_cube, grab, open_cam  # noqa: E402
from grasp_test import (BOX_ABOVE_Z, BOX_DROP_Z, BOX_PX, BOX_SEED, BOX_XY, G_CLOSE, G_OPEN, HOLD_MIN,  # noqa: E402
                        JAW_OFFSET_MM, SLOW, SPEED, in_box)
from hover_test import JOINTS, PORT, ROOT, URDF, joint_limits  # noqa: E402

MODEL_ID = "claude-haiku-5-5"
PRICE = {"in": 0.10, "out": 0.50}  # $ per 1M tokens, prompts <= 100K tokens; cache read 0.1x, 5-min write 1.25x
WRIST_CAM = "/dev/v4l/by-id/usb-Generic_USB_HD_Camera_200910120001-video-index0"
JOG = ROOT / "config/vlm/jog_calib.json"
OUTDIR = ROOT / "outputs/vlm_agent"
FPS = 30
SAFE_H = 60.0  # mm above the table: horizontal travel happens at or above this
MIN_H, MAX_H = 8.0, 150.0  # allowed jaw-tip height above the table (8 = grasp height used in grasp_test)
REACH = (150.0, 370.0)  # mm, allowed horizontal distance of the target from the base
STEP_MM = 8.0  # Cartesian sampling for the fine (straight-line) parts
MAX_NUDGE = 40.0

SYSTEM = f"""You control a real SO-101 robot arm (5 joints + parallel gripper) on a table. Task: pick up the red cube \
(25 mm) and put it in the box. Work fast: every tool call takes several seconds and the trial is timed.

Cameras (you get both after every action):
- TOP: fixed, looking straight down at the table, 640x480. Pixel x grows to the right, y grows downward; yellow rulers \
on the top and left edges are labelled in pixels. The box is near the top of the image (about x {BOX_PX[0]}-{BOX_PX[2]}, \
y {BOX_PX[1]}-{BOX_PX[3]}). The robot base is at the left edge. The arm can hide the cube when it is above it.
- WRIST: mounted on the gripper, looking along the jaws. When the gripper is above the cube and well aligned, the cube \
is centred between the two jaws in this image.

Tools (the controlled point is the middle between the jaw tips):
- move_to(x_px, y_px, height_mm, cube_yaw_deg): put the jaw middle above the TOP-image pixel (the cube centre) at \
height_mm above the table ({MIN_H:.0f} = grasp height, the jaws then surround the 25 mm cube). The jaws turn to match \
cube_yaw_deg = angle of one cube edge in the TOP image, degrees from the image +x axis toward +y (any edge, mod 90). \
Travel happens at a safe height; the final part goes straight down.
- nudge(right_mm, down_mm, up_mm): small relative move ({MAX_NUDGE:.0f} mm max each). right/down are TOP-image \
directions, up is vertical (negative = lower).
- gripper(action): "open" or "close". Returns the gripper reading: about 0.5 = closed on nothing, about 10 = holding \
the cube, {G_OPEN:.0f} = open.
- move_to_box(): carries whatever is held to above the box, at the drop height. Then open the gripper to release.
- go_home(): back to the start pose, out of the top camera's view.
- done(success, summary): finish the trial.

A good plan: gripper open -> move_to the cube centre at height 40 with its yaw -> check the WRIST image (and TOP) and \
nudge if needed -> move_to height {MIN_H:.0f} (or nudge down) -> gripper close -> if the reading is above {HOLD_MIN:.0f} \
you hold it, else open, go up and retry -> move_to_box -> gripper open -> done. Call exactly one tool per turn."""

TOOLS = [
    {"name": "move_to", "description": "Move the jaw middle above a TOP-image pixel at a height above the table, jaws turned to the cube yaw.",
     "input_schema": {"type": "object", "properties": {
         "x_px": {"type": "number", "description": "TOP image x, 0-639"},
         "y_px": {"type": "number", "description": "TOP image y, 0-479"},
         "height_mm": {"type": "number", "description": f"jaw-tip height above the table, {MIN_H:.0f}-{MAX_H:.0f}"},
         "cube_yaw_deg": {"type": "number", "description": "cube edge angle in the TOP image, deg from +x toward +y (mod 90)"}},
         "required": ["x_px", "y_px", "height_mm", "cube_yaw_deg"], "additionalProperties": False}},
    {"name": "nudge", "description": "Small relative move: right/down in TOP-image directions, up vertical (mm).",
     "input_schema": {"type": "object", "properties": {
         "right_mm": {"type": "number"}, "down_mm": {"type": "number"}, "up_mm": {"type": "number"}},
         "required": ["right_mm", "down_mm", "up_mm"], "additionalProperties": False}},
    {"name": "gripper", "description": "Open or close the gripper; returns the gripper reading.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["open", "close"]}},
                      "required": ["action"], "additionalProperties": False}},
    {"name": "move_to_box", "description": "Carry the held object to above the box at drop height.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "go_home", "description": "Return to the start pose (clears the TOP camera view).",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "done", "description": "Finish the trial.",
     "input_schema": {"type": "object", "properties": {
         "success": {"type": "boolean", "description": "true if the cube is in the box"},
         "summary": {"type": "string"}}, "required": ["success", "summary"], "additionalProperties": False}},
]


class ToolError(Exception):
    pass


class Arm:
    """Arm motion on top of the calibration. robot=None -> simulation (commands only update the state)."""

    def __init__(self, robot, rest, g_rest, kin, lim, model):
        self.robot, self.kin, self.lim, self.model = robot, kin, lim, model
        self.rest, self.g_rest = dict(rest), g_rest
        self.q, self.g = dict(rest), g_rest
        self.pose = "home"  # home | table | box
        self.xy, self.h, self.jaw = None, None, 0.0  # jaw-middle target over the table (pose == table)
        self.box_above = None
        self.seeds = json.loads(JOG.read_text())["records"]

    # ---- low level
    def _go(self, q_goal, g_goal=None, speed=SPEED):
        q0, g0 = self.q, self.g
        g1 = g0 if g_goal is None else g_goal
        dist = max(max(abs(q_goal[j] - q0[j]) for j in JOINTS), abs(g1 - g0))
        n = max(1, int(np.ceil(dist / speed * FPS)))
        if self.robot is not None:
            for i in range(1, n + 1):
                s = i / n
                s = s * s * (3 - 2 * s)
                a = {f"{j}.pos": q0[j] + (q_goal[j] - q0[j]) * s for j in JOINTS}
                a["gripper.pos"] = g0 + (g1 - g0) * s
                self.robot.send_action(a)
                time.sleep(1 / FPS)
        self.q, self.g = dict(q_goal), g1

    def read_gripper(self):
        if self.robot is None:
            return self.g
        return float(self.robot.bus.sync_read("Present_Position")["gripper"])

    def _seed(self, xy):
        return min(self.seeds, key=lambda r: np.hypot(*(np.array(r["cmd_xyz"][:2]) * 1000 - xy)))["cmd_joints_deg"]

    def _ik(self, seed, center_xy, h, jaw):
        """IK for the jaw middle at center_xy, h mm above the table. Fixed-jaw tip goes JAW_OFFSET along the jaw."""
        r = np.linalg.norm(center_xy)
        if not REACH[0] <= r <= REACH[1]:
            raise ToolError(f"target is {r:.0f} mm from the robot base, outside the reachable {REACH[0]:.0f}-{REACH[1]:.0f} mm")
        tip = center_xy + JAW_OFFSET_MM * np.array([np.cos(np.radians(jaw)), np.sin(np.radians(jaw))])
        q, info = grasp_ik.solve(self.kin, seed, [*tip, self.model.table_z_mm(tip) + h], jaw, self.lim)
        if info["pos_err_mm"] > 3.0:
            raise ToolError(f"cannot reach that pose (IK error {info['pos_err_mm']:.0f} mm)")
        return q

    def _line(self, xy0, h0, xy1, h1, jaw, seed):
        n = max(1, int(np.ceil(max(np.linalg.norm(xy1 - xy0), abs(h1 - h0)) / STEP_MM)))
        qs, q = [], seed
        for s in np.linspace(0, 1, n + 1)[1:]:
            q = self._ik(q, xy0 + (xy1 - xy0) * s, h0 + (h1 - h0) * s, jaw)
            qs.append(q)
        return qs

    def _leave(self):
        """Plan to get to a safe travel pose from wherever we are (lift / box_above)."""
        if self.pose == "table" and self.h < SAFE_H:
            return [(q, SLOW) for q in self._line(self.xy, self.h, self.xy, SAFE_H, self.jaw, self.q)]
        if self.pose == "box":
            return [(self.box_above, SLOW)]
        return []

    # ---- tool level (plan everything first, move only if the whole plan is feasible)
    def move_to(self, xy, h, jaw):
        h = float(np.clip(h, MIN_H, MAX_H))
        plan = []
        far = self.pose != "table" or np.linalg.norm(xy - self.xy) > 20.0
        if far:
            plan += self._leave()
            q_travel = self._ik(self._seed(xy) if self.pose != "table" else (plan[-1][0] if plan else self.q),
                                xy, max(h, SAFE_H), jaw)
            plan.append((q_travel, SPEED))
            if h < SAFE_H:
                plan += [(q, SLOW) for q in self._line(xy, SAFE_H, xy, h, jaw, q_travel)]
        else:
            plan += [(q, SLOW) for q in self._line(self.xy, self.h, xy, h, jaw, self.q)]
        for q, sp in plan:
            self._go(q, speed=sp)
        self.pose, self.xy, self.h, self.jaw = "table", xy, h, jaw

    def nudge(self, d_xy, d_h):
        if self.pose != "table":
            raise ToolError("nudge works only after move_to (the arm is not above the table)")
        self.move_to(self.xy + d_xy, self.h + d_h, self.jaw)

    def gripper(self, action):
        self._go(self.q, G_OPEN if action == "open" else G_CLOSE, speed=40)
        time.sleep(0.6 if action == "close" else 0.3)
        return self.read_gripper()

    def move_to_box(self):
        plan = self._leave()
        q_above, i1 = grasp_ik.solve(self.kin, BOX_SEED, [*BOX_XY, BOX_ABOVE_Z], self.jaw, self.lim)
        q_drop, i2 = grasp_ik.solve(self.kin, q_above, [*BOX_XY, BOX_DROP_Z], self.jaw, self.lim)
        if max(i1["pos_err_mm"], i2["pos_err_mm"]) > 3.0:
            raise ToolError("box pose not reachable with this jaw angle")
        for q, sp in plan + [(q_above, SPEED), (q_drop, SLOW)]:
            self._go(q, speed=sp)
        self.pose, self.box_above = "box", q_above

    def go_home(self):
        for q, sp in self._leave():
            self._go(q, speed=sp)
        self._go(self.rest, speed=SPEED)
        self.pose, self.xy, self.h = "home", None, None

    def status(self):
        if self.pose == "table":
            return f"jaw middle {self.h:.0f} mm above the table (table xy {self.xy[0]:.0f},{self.xy[1]:.0f} mm)"
        return {"home": "at the start pose", "box": "above the box at drop height"}[self.pose]


def cube_yaw_to_jaw(model, px, yaw_img, xy):
    a = np.radians(yaw_img)
    d = model.xy_mm(np.asarray(px) + 10 * np.array([np.cos(a), np.sin(a)])) - model.xy_mm(px)
    cube_yaw = (np.degrees(np.arctan2(d[1], d[0])) + 45) % 90 - 45
    return grasp_ik.yaw_target(xy, cube_yaw)


def img_dirs(model, xy):
    """Unit vectors (robot xy) of the TOP-image +x and +y directions near table point xy (found numerically)."""
    # invert xy -> px around the point with a few Newton steps on the forward model
    px = np.array([320.0, 240.0])
    for _ in range(20):
        f = model.xy_mm(px)
        J = np.stack([(model.xy_mm(px + [1, 0]) - f), (model.xy_mm(px + [0, 1]) - f)], axis=1)
        px = px + np.linalg.solve(J, xy - f)
    ex, ey = J[:, 0] / np.linalg.norm(J[:, 0]), J[:, 1] / np.linalg.norm(J[:, 1])
    return ex, ey, px


def with_rulers(img):
    out = img.copy()
    h, w = out.shape[:2]
    for x in range(0, w, 40):
        L = 10 if x % 80 == 0 else 5
        cv2.line(out, (x, 0), (x, L), (0, 255, 255), 1)
        if x % 80 == 0 and x:
            cv2.putText(out, str(x), (x - 10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1)
    for y in range(0, h, 40):
        L = 10 if y % 80 == 0 else 5
        cv2.line(out, (0, y), (L, y), (0, 255, 255), 1)
        if y % 80 == 0 and y:
            cv2.putText(out, str(y), (12, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1)
    return out


def b64jpg(img):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return base64.standard_b64encode(buf.tobytes()).decode()


class Cams:
    def __init__(self):
        self.top = open_cam()
        self.wrist = cv2.VideoCapture(WRIST_CAM, cv2.CAP_V4L2)
        self.wrist.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.wrist.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.wrist.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    def grab(self):
        return grab(self.top), grab(self.wrist)

    def release(self):
        self.top.release()
        self.wrist.release()


def observation(cams, arm, t0, calls_left, save_prefix):
    top, wrist = cams.grab()
    top_r = with_rulers(top)
    cv2.imwrite(f"{save_prefix}_top.jpg", top_r)
    cv2.imwrite(f"{save_prefix}_wrist.jpg", wrist)
    text = (f"State: {arm.status()}; gripper reading {arm.read_gripper():.1f}. "
            f"Elapsed {time.time() - t0:.0f} s, {calls_left} tool calls left. Images: TOP, then WRIST.")
    return [
        {"type": "text", "text": text},
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64jpg(top_r)}},
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64jpg(wrist)}},
    ], top


def run_tool(arm, model, name, inp):
    """Executes one tool call. Returns (result text, done-info or None)."""
    def num(k, lo, hi):
        v = inp.get(k)
        if not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ToolError(f"{k} must be a number in [{lo}, {hi}], got {v!r}")
        return float(v)

    if name == "move_to":
        px = np.array([num("x_px", 0, 639), num("y_px", 0, 479)])
        h = num("height_mm", MIN_H, MAX_H)
        yaw = num("cube_yaw_deg", -360, 360)
        xy = model.xy_mm(px)
        arm.move_to(xy, h, cube_yaw_to_jaw(model, px, yaw, xy))
        return f"moved: jaw middle above pixel ({px[0]:.0f},{px[1]:.0f}), {h:.0f} mm above the table.", None
    if name == "nudge":
        r, d, u = (num(k, -MAX_NUDGE, MAX_NUDGE) for k in ("right_mm", "down_mm", "up_mm"))
        if arm.pose != "table":
            raise ToolError("nudge works only after move_to (the arm is not above the table)")
        ex, ey, _ = img_dirs(model, arm.xy)
        arm.nudge(r * ex + d * ey, u)
        return f"nudged right {r:.0f}, down {d:.0f}, up {u:.0f} mm; now {arm.status()}.", None
    if name == "gripper":
        if inp.get("action") not in ("open", "close"):
            raise ToolError('action must be "open" or "close"')
        g = arm.gripper(inp["action"])
        return f"gripper {'opened' if inp['action'] == 'open' else 'closed'}, reading {g:.1f}.", None
    if name == "move_to_box":
        arm.move_to_box()
        return "above the box at drop height.", None
    if name == "go_home":
        arm.go_home()
        return "at the start pose.", None
    if name == "done":
        return "trial finished.", {"success": bool(inp.get("success")), "summary": str(inp.get("summary", ""))}
    raise ToolError(f"unknown tool {name}")


def cost(u):
    return (u["input"] * PRICE["in"] + u["cache_read"] * PRICE["in"] * 0.1 + u["cache_write"] * PRICE["in"] * 1.25
            + u["output"] * PRICE["out"]) / 1e6


def run_trial(client, args, cams, arm, model, tdir):
    t0 = time.time()
    trace, usage = [], {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    obs, _ = observation(cams, arm, t0, args.max_calls, tdir / "step00")
    messages = [{"role": "user", "content": [{"type": "text", "text": "New trial. The arm is at the start pose, "
                                              "gripper closed."}, *obs]}]
    result, t_release = None, None
    for step in range(1, args.max_calls + 1):
        if time.time() - t0 > args.max_seconds:
            result = {"success": None, "summary": f"time limit {args.max_seconds:.0f} s"}
            break
        tq = time.time()
        resp = client.messages.create(
            model=MODEL_ID, max_tokens=4000, system=SYSTEM, tools=TOOLS, messages=messages,
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            thinking={"type": "adaptive"}, output_config={"effort": args.effort},
            cache_control={"type": "ephemeral"},
        )
        latency = time.time() - tq
        u = resp.usage
        usage["input"] += u.input_tokens
        usage["output"] += u.output_tokens
        usage["cache_read"] += u.cache_read_input_tokens or 0
        usage["cache_write"] += u.cache_creation_input_tokens or 0
        messages.append({"role": "assistant", "content": resp.content})
        texts = " ".join(b.text for b in resp.content if b.type == "text").strip()
        calls = [b for b in resp.content if b.type == "tool_use"]
        rec = {"step": step, "t": round(tq - t0, 1), "latency_s": round(latency, 1), "stop_reason": resp.stop_reason,
               "text": texts, "out_tokens": u.output_tokens}
        if resp.stop_reason == "refusal":
            rec["stop_details"] = str(resp.stop_details)
            trace.append(rec)
            result = {"success": None, "summary": "model refused"}
            break
        if not calls:
            trace.append(rec)
            print(f"  [{step}] ({latency:.1f}s) 没调用工具：{texts[:120]}")
            messages.append({"role": "user", "content": [{"type": "text", "text": "Call exactly one tool."}]})
            continue
        call = calls[0]
        rec.update(tool=call.name, input=call.input)
        try:
            out, fin = run_tool(arm, model, call.name, call.input)
            err = False
        except ToolError as e:
            out, fin, err = f"Error: {e}. The arm did not move.", None, True
        rec.update(result=out, error=err, t_end=round(time.time() - t0, 1))
        trace.append(rec)
        print(f"  [{step}] ({latency:.1f}s) {call.name} {json.dumps(call.input, ensure_ascii=False)} → {out}")
        if call.name == "gripper" and call.input.get("action") == "open" and arm.pose == "box" and t_release is None:
            t_release = round(time.time() - t0, 1)
        if fin is not None:
            result = fin
            break
        obs, _ = observation(cams, arm, t0, args.max_calls - step, tdir / f"step{step:02d}")
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": out, "is_error": err}, *obs]})
    else:
        result = {"success": None, "summary": f"call limit {args.max_calls}"}
    t_end = round(time.time() - t0, 1)
    with open(tdir / "messages.json", "w") as f:  # full conversation (images replaced by their file names)
        json.dump(serialize(messages), f, ensure_ascii=False, indent=1)
    return {"claimed": result, "trace": trace, "calls": len(trace), "time_s": t_end, "t_release_s": t_release,
            "usage": usage, "cost_usd": round(cost(usage), 4)}


def serialize(messages):
    out = []
    for m in messages:
        content = m["content"]
        blocks = []
        for b in content:
            d = b.model_dump() if hasattr(b, "model_dump") else dict(b)
            if d.get("type") == "image":
                d = {"type": "image", "data": "<omitted>"}
            blocks.append(d)
        out.append({"role": m["role"], "content": blocks})
    return out


def check(args):
    """Offline self-test: real cameras, simulated arm, scripted tool calls. No API, no motors."""
    from lerobot.model.kinematics import RobotKinematics

    model = PixelToCmd()
    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    rest = dict(zip(JOINTS, [0.0, -100.0, 95.0, 70.0, 0.0]))
    rest = {j: float(np.clip(v, *lim[j])) for j, v in rest.items()}
    arm = Arm(None, rest, 0.5, kin, lim, model)
    cams = Cams()
    tdir = OUTDIR / "check"
    tdir.mkdir(parents=True, exist_ok=True)
    obs, top = observation(cams, arm, time.time(), 25, tdir / "step00")
    cams.release()
    px = np.array(args.px, float)
    print(f"相机画面已存到 {tdir.relative_to(ROOT)}；用像素 {px.round(0)} 做脚本化测试")
    script = [("gripper", {"action": "open"}),
              ("move_to", {"x_px": px[0], "y_px": px[1], "height_mm": 40, "cube_yaw_deg": 10}),
              ("nudge", {"right_mm": 5, "down_mm": -5, "up_mm": 0}),
              ("move_to", {"x_px": px[0], "y_px": px[1], "height_mm": 8, "cube_yaw_deg": 10}),
              ("gripper", {"action": "close"}),
              ("move_to_box", {}), ("gripper", {"action": "open"}),
              ("move_to", {"x_px": 620, "y_px": 470, "height_mm": 30, "cube_yaw_deg": 0}),  # expected: out of reach
              ("nudge", {"right_mm": 99, "down_mm": 0, "up_mm": 0}),  # expected: bad input
              ("go_home", {}), ("done", {"success": True, "summary": "check"})]
    for name, inp in script:
        t = time.time()
        try:
            out, _ = run_tool(arm, model, name, inp)
        except ToolError as e:
            out = f"Error: {e}"
        print(f"  {name:12s} {json.dumps(inp)} → {out}  ({(time.time() - t) * 1000:.0f} ms 规划)")
    n_img = sum(1 for b in obs if b["type"] == "image")
    print(f"观测：{n_img} 张图 + 文本：{obs[0]['text']}")
    print(f"工具 {len(TOOLS)} 个；系统提示 {len(SYSTEM)} 字符")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="offline self-test (no API, no robot)")
    ap.add_argument("--px", type=float, nargs=2, default=[312.9, 344.7], help="--check: cube pixel to use")
    ap.add_argument("--region", type=int, help="eval region 1-5 (for the log)")
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    ap.add_argument("--max-calls", type=int, default=25)
    ap.add_argument("--max-seconds", type=float, default=180.0)
    args = ap.parse_args()
    if args.check:
        return check(args)
    if args.region is None:
        ap.error("--region is required for real trials")

    import anthropic
    from lerobot.model.kinematics import RobotKinematics
    from lerobot.robots.so_follower import SOFollower, SOFollowerRobotConfig

    client = anthropic.Anthropic()
    model = PixelToCmd()
    kin = RobotKinematics(str(URDF), "gripper_frame_link", JOINTS)
    lim = joint_limits()
    run_dir = OUTDIR / f"region{args.region}_{time.strftime('%m%d_%H%M')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    cams = Cams()

    robot = SOFollower(SOFollowerRobotConfig(port=PORT, id="so101_follower_1"))
    robot.bus.connect()
    assert robot.is_calibrated, "calibration file does not match the motors"
    present = robot.bus.sync_read("Present_Position")
    robot.bus.sync_write("Goal_Position", present)
    input("\n从臂放在起始姿态，手离开。回车后上扭矩... ")
    robot.configure()
    arm = Arm(robot, {j: present[j] for j in JOINTS}, present["gripper"], kin, lim, model)
    n = len(list(OUTDIR.glob(f"region{args.region}_*/trial_*.json")))
    total_cost = 0.0
    try:
        while True:
            k = input(f"\n区域 {args.region}：把方块放好（手拿开），回车 = 开始第 {n + 1} 次，q = 结束: ").strip().lower()
            if k == "q":
                break
            n += 1
            tdir = run_dir / f"trial_{n:02d}"
            tdir.mkdir()
            res = run_trial(client, args, cams, arm, model, tdir)
            if arm.pose != "home":
                if arm.pose == "box" and arm.g < G_OPEN:
                    print("  结束时还在盒子上方且夹爪没开：保持夹住，直接回起始姿态")
                arm.go_home()
            time.sleep(0.5)
            after, _ = cams.grab()
            cv2.imwrite(str(tdir / "after_top.jpg"), after)
            ok_box, _ = in_box(after)
            lat = [s["latency_s"] for s in res["trace"]]
            print(f"  模型说：{res['claimed']}")
            print(f"  {res['calls']} 次调用，用时 {res['time_s']} s（松爪时刻 {res['t_release_s']} s），"
                  f"每次决策中位 {np.median(lat) if lat else 0:.1f} s；花费 ${res['cost_usd']:.3f}；"
                  f"相机看：方块{'在盒子里' if ok_box else '不在盒子里'}")
            total_cost += res["cost_usd"]
            verdict = input("  你判断成功了吗？y = 成功 / n = 失败，后面可加备注（如 'n 夹偏'）: ").strip()
            res.update(region=args.region, trial=n, model=MODEL_ID, effort=args.effort, in_box_cam=bool(ok_box),
                       success_user=verdict[:1].lower() == "y", note=verdict[1:].strip())
            (run_dir / f"trial_{n:02d}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    except KeyboardInterrupt:
        print("\n已停止发送指令，机械臂保持在当前位置。")
    finally:
        cams.release()
        print(f"本次花费合计约 ${total_cost:.3f}")
        try:
            input("扶住从臂（或确认它已经在起始姿态），回车后关扭矩... ")
        except KeyboardInterrupt:
            print("\n（再次 Ctrl+C）直接关扭矩")
        robot.bus.disconnect(True)
        print(f"记录在 {run_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
