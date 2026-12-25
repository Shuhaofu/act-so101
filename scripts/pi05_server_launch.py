"""Run lerobot-policy-server for pi0.5 with a relaxed pre-serving input check.

LeRobot 0.7's default check requires the served features to exactly match the checkpoint's
input_features (three 224x224 cameras + a 32-dim state). Our robot sends two 480x640 cameras
and a 6-dim state; pi0.5's own preprocessor resizes images, pads the state and fills the
missing camera, exactly as during training. So we only require: every non-camera input
present, at least one known camera, RGB HxWx3 images, and a state no longer than max_state_dim.
(Same approach as Yufeng1216/Lerobot_so101 cloud/hf_jobs/pi05_server_launch.py.)
"""

import sys

from lerobot.configs import FeatureType
from lerobot.policies.pi05.modeling_pi05 import PI05Policy


def validate_chunk_input_features(self, features) -> None:
    expected = self.config.input_features or {}
    supplied = {f.name: f for f in features}
    required = {n for n, f in expected.items() if f.type != FeatureType.VISUAL}
    if not required <= supplied.keys() or not supplied.keys() <= expected.keys():
        raise ValueError(f"pi0.5 needs every non-camera input and only known names; got {sorted(supplied)}")
    cams = [n for n in supplied if expected[n].type == FeatureType.VISUAL]
    if not cams:
        raise ValueError("pi0.5 needs at least one camera")
    for n in cams:
        f = supplied[n]
        if f.kind != "rgb" or len(f.shape) != 3 or f.shape[-1] != 3:
            raise ValueError(f"camera {n} must be an HxWx3 RGB image")
    state = supplied.get("observation.state")
    if state is not None and (len(state.shape) != 1 or state.shape[0] > self.config.max_state_dim):
        raise ValueError("state must be a vector no longer than max_state_dim")


PI05Policy.validate_chunk_input_features = validate_chunk_input_features

if __name__ == "__main__":
    from lerobot.scripts.lerobot_policy_server import main

    sys.argv = ["lerobot-policy-server", *sys.argv[1:]]
    main()
