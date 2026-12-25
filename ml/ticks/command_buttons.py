"""Held CS2 buttons from the player's command. Scroll inputs use a separate mask."""

import numpy as np
import pandas as pd

HELD = "usercmd_buttonstate_1"
BITS = {
    "attack": 0, "jump": 1, "duck": 2, "forward": 3, "back": 4, "use": 5,
    "left": 9, "right": 10, "attack2": 11, "reload": 13, "walk": 16, "inspect": 35,
}


def prefer_command(raw: pd.DataFrame, fallback: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Use the original signal where the command is missing. A recorded zero means released."""
    if HELD not in raw:
        return fallback
    present = raw[HELD].notna().to_numpy()
    mask = raw[HELD].to_numpy(dtype=np.uint64, na_value=0)
    return {name: np.where(present, (mask & (1 << BITS[name])) != 0, old)
            for name, old in fallback.items()}
