"""Nine-ball scoring from actual PhysX contacts. Positions here use metres."""

from dataclasses import dataclass, field
from math import hypot, sqrt

R = 0.028575
X, Y = 1.27, 0.635
HEAD = -0.635


def placement_error(x, y, objects, opening=False):
    if not (abs(x) <= X - R and abs(y) <= Y - R):
        return "outside"
    if opening and (x >= HEAD or abs(y) > Y / 2):
        return "box"
    if any(hypot(x - u, y - v) < 2 * R + 0.00005 for u, v in objects):
        return "overlap"
    return ""


def free_spot(objects, nine=False):
    # Search along the long string, toward the foot cushion first for a spotted nine.
    start = 0.635 if nine else HEAD
    for sign in (1, -1):
        x = start
        for px, py in sorted(objects, key=lambda p: p[0] * sign):
            if abs(py) < 2 * R + 0.0001:
                half = sqrt((2 * R + 0.0001) ** 2 - py * py)
                if abs(x - px) < half:
                    x = px + sign * half
        if not placement_error(x, 0, objects):
            return x, 0.0
    raise RuntimeError("No free position on long string")


@dataclass
class Events:
    first: int = 0
    rails: set = field(default_factory=set)
    crossed: set = field(default_factory=set)
    off: set = field(default_factory=set)
    sunk: set = field(default_factory=set)

    def contact(self, a, b):
        # 0 is the white ball, -1 any cushion. Before contact, banks do not count.
        if not self.first and min(a, b) == 0 and max(a, b) > 0:
            self.first = max(a, b)
        if self.first and min(a, b) == -1:
            self.rails.add(max(a, b))

    def observe(self, n, x, y, z, bed):
        if n and x < HEAD and z > bed:
            self.crossed.add(n)
        if abs(x) > X + 0.15 or abs(y) > Y + 0.15:
            self.off.add(n)
        if z < bed - 0.03 and n not in self.off:
            self.sunk.add(n)


@dataclass
class Rack:
    player: int = 1
    opening: bool = True
    hand: bool = False
    can_push: bool = False
    push: bool = False
    choice: str = ""
    winner: int = 0
    fouls: dict = field(default_factory=lambda: {1: 0, 2: 0})
    result: str = "break"
    last: Events = field(default_factory=Events)

    def decide(self, give_back):
        if not self.choice:
            return
        if give_back:
            self.player = 3 - self.player
        self.can_push = give_back and self.choice == "soft"
        self.choice = ""
        self.result = "pass" if give_back else "accept"

    def settle(self, target, e):
        """Return True if the nine must be spotted."""
        self.last = e
        shooter = self.player
        opening, push = self.opening, self.can_push and self.push
        self.opening = self.can_push = self.hand = self.push = False
        self.choice = ""
        potted = e.sunk - {0}
        foul = ""
        if 0 in e.sunk or 0 in e.off:
            foul = "scratch"
        elif e.off:
            foul = "off"
        elif not push:
            if not e.first:
                foul = "miss"
            elif e.first != target:
                foul = "wrong"
            elif opening and not potted and len(e.rails - {0}) < 4:
                foul = "weak"
            elif not potted and not e.rails:
                foul = "no_rail"
        if foul:
            self.fouls[shooter] += 1
            self.player = 3 - shooter
            self.hand = True
            self.result = foul
            if self.fouls[shooter] >= 3:
                self.winner = self.player
                self.result = "three"
                self.hand = False
            return 9 in potted or 9 in e.off
        self.fouls[shooter] = 0
        if push or (opening and len(e.crossed | potted) < 3):
            self.choice = "push" if push else "soft"
            self.player = 3 - shooter
            self.result = self.choice
            return 9 in potted
        if 9 in potted:
            self.winner = shooter
            self.result = "win"
        else:
            self.can_push = opening
            self.result = "continue" if potted else "change"
            if not potted:
                self.player = 3 - shooter
        return False
