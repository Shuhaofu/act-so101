"""IK for top-down grasps on the SO-101 (5 joints), by bounded least squares over joint angles.

Goal, in priority order (weights below):
  1. tip (gripper_frame_link) at the target position          (hard: ~1 mm)
  2. jaw yaw matches the cube (90-deg periodic, cube is square) (strong)
  3. approach axis (frame z) pointing straight down             (soft: tilts when out of reach)
placo's soft frame task diverged for far targets, so this uses scipy.optimize.least_squares.
"""

import numpy as np
from scipy.optimize import least_squares

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
W_POS = 1.0  # per mm
W_YAW = 0.6  # per deg of jaw-yaw error (wrapped to +-45, cube is square)
W_TILT = 0.15  # per deg of tilt from vertical
W_REG = 0.02  # per deg away from the seed (keeps unconstrained joints, e.g. wrist_roll, put)


def _yaw(F):
    x = F[:3, 0]
    return np.degrees(np.arctan2(x[1], x[0]))


def _wrap90(d):
    return (d + 45.0) % 90.0 - 45.0


def _frame(kin, q):
    return kin.forward_kinematics(np.asarray(q, dtype=float))


def yaw_target(xy_mm, cube_yaw_deg):
    """Pick the jaw yaw equivalent to the cube yaw (mod 90) closest to the arm's natural yaw
    (frame x-axis points back toward the base when wrist_roll = 0), to keep wrist_roll small."""
    natural = np.degrees(np.arctan2(-xy_mm[1], -xy_mm[0]))
    k = np.round((natural - cube_yaw_deg) / 90.0)
    return cube_yaw_deg + 90.0 * k


def solve(kin, seed_deg, target_mm, yaw_deg=None, lim=None, w_tilt=W_TILT):
    """Returns (q dict, info). yaw_deg None = do not care about yaw."""
    q0 = np.array([seed_deg[j] for j in JOINTS], dtype=float)
    lo = np.array([lim[j][0] if lim else -180 for j in JOINTS])
    hi = np.array([lim[j][1] if lim else 180 for j in JOINTS])
    q0 = np.clip(q0, lo + 1e-3, hi - 1e-3)
    tgt = np.asarray(target_mm, dtype=float)
    if yaw_deg is not None:  # seed wrist_roll so the jaw yaw already matches (keeps the wrapped error smooth)
        i = JOINTS.index("wrist_roll")
        q = q0.copy()
        q[i] = 0.0
        y0 = _yaw(_frame(kin, q))
        q[i] = 10.0
        sign = np.sign(_wrap90(_yaw(_frame(kin, q)) - y0)) or 1.0
        q0[i] = np.clip(sign * _wrap90(yaw_deg - y0), lo[i] + 1e-3, hi[i] - 1e-3)
    qref = q0.copy()

    def res(q):
        F = _frame(kin, q)
        r = [(F[:3, 3] * 1000 - tgt) * W_POS]
        z = F[:3, 2]
        tilt = np.degrees(np.arctan2(np.hypot(z[0], z[1]), -z[2]))
        r.append([tilt * w_tilt])
        if yaw_deg is not None:
            r.append([_wrap90(_yaw(F) - yaw_deg) * W_YAW])
        r.append((q - qref) * W_REG)
        return np.concatenate(r)

    sol = least_squares(res, q0, bounds=(lo, hi), x_scale=10.0, max_nfev=400)
    F = _frame(kin, sol.x)
    z = F[:3, 2]
    info = {
        "pos_err_mm": float(np.linalg.norm(F[:3, 3] * 1000 - tgt)),
        "tilt_deg": float(np.degrees(np.arctan2(np.hypot(z[0], z[1]), -z[2]))),
        "yaw_err_deg": None if yaw_deg is None else float(_wrap90(_yaw(F) - yaw_deg)),
    }
    return dict(zip(JOINTS, map(float, sol.x))), info
