"""Host layout and cue controls. All shot dynamics run inside standalone Kit."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exts/nineball.cue/nineball_cue"))
from rules import R, X, free_spot

from kit_client import simulate

D = 2 * R

RATE = 30


def layout():
    p = {0: (-0.705, -0.115)}
    step = D + 0.000005
    for j, row in enumerate(((1,), (7, 2), (5, 9, 3), (6, 4), (8,))):
        for k, n in enumerate(row):
            p[n] = (X / 2 + (j - 2) * math.sqrt(0.75) * step, (k - (len(row) - 1) / 2) * step)
    return p


def default_aim(p, opening):
    x, y = p[0]
    a, b = p[min(p.keys() - {0}, default=0)]
    return dict(
        angle=math.degrees(math.atan2(b - y, a - x)),
        speed=6.4 if opening else 2.5,
        side=0,
        high=0,
        x=x,
        y=y,
        push=False,
    )


def settle(game, p, aim, result):
    end, events, _, _ = result
    end = end.copy()
    game.push = aim["push"]
    spot = game.settle(min(p.keys() - {0}), events)
    if game.hand:
        end.pop(0, None)
    if spot:
        end[9] = free_spot(list(end.values()), True)
    if 0 not in end:
        end[0] = free_spot(list(end.values()))
    return end
