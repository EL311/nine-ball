"""A fast two-ball preview while dragging, then an isolated PhysX rollout."""

import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path

from .rules import R, X, Y


def quick(paths, velocity, spin):
    # Planar rigid-sphere estimate, including tangent friction and cloth slip.
    # Other balls are obstacles until the full ten-ball PhysX result arrives.
    balls = {int(n): [*p[:2], 0.0, 0.0, 0.0, 0.0, 0.0] for n, p in paths.items()}
    balls[0][2:] = [*velocity[:2], *(math.radians(w) * R for w in spin)]
    lines = [[], []]
    target = 0
    active = [0]
    elapsed = 0.0
    for iteration in range(2600):
        moving = max((math.hypot(*balls[n][2:4]) for n in active if n in balls), default=0.0)
        if elapsed > 15 or (elapsed > 0.06 and moving < 0.06):
            break
        dt = min(0.012, 0.011 / max(0.1, moving))
        elapsed += dt
        for j, n in enumerate(active):
            if n not in balls:
                continue
            x, y, vx, vy, wx, wy, wz = balls[n]
            if not lines[j] or math.hypot(x - lines[j][-1][0], y - lines[j][-1][1]) > 0.035:
                lines[j].append((x, y))
            slipx, slipy = vx - wy, vy + wx
            f = min(1 / 3.5, 1.962 * dt / max(1e-12, math.hypot(slipx, slipy)))
            vx -= f * slipx
            vy -= f * slipy
            wx -= 2.5 * f * slipy
            wy += 2.5 * f * slipx
            damp = 1 - 0.68 * dt
            wx, wy, wz = wx * damp, wy * damp, wz * damp
            x += vx * dt
            y += vy * dt
            if abs(x) > X - R or abs(y) > Y - R:
                if (abs(x) > X - 0.069 and abs(y) > Y - 0.069) or (abs(x) < 0.046 and abs(y) > Y - R):
                    lines[j].append((x, y))
                    del balls[n]
                    continue
                lines[j].append((x, y))
                if abs(x) > X - R and x * vx > 0:
                    side = math.copysign(1, x)
                    kick = max(-0.37 * abs(vx), min(0.37 * abs(vx), -(vy + side * wz) / 3.5))
                    x, vx = side * (X - R), -0.85 * vx
                    vy += kick
                    wz += 2.5 * side * kick
                    wy *= 0.46
                if abs(y) > Y - R and y * vy > 0:
                    side = math.copysign(1, y)
                    kick = max(-0.37 * abs(vy), min(0.37 * abs(vy), -(vx - side * wz) / 3.5))
                    y, vy = side * (Y - R), -0.85 * vy
                    vx += kick
                    wz -= 2.5 * side * kick
                    wx *= 0.46
            for m, other in balls.items():
                if n == m:
                    continue
                dx, dy = other[0] - x, other[1] - y
                if abs(dx) > 2 * R or abs(dy) > 2 * R:
                    continue
                dist = math.hypot(dx, dy)
                if not 0 < dist <= 2 * R:
                    continue
                nx, ny = dx / dist, dy / dist
                approach = (vx - other[2]) * nx + (vy - other[3]) * ny
                if approach <= 0:
                    continue
                lines[j].append((x, y))
                if n == 0 and target == 0:
                    target = m
                    active.append(m)
                k = 0.975 * approach
                x -= (2 * R - dist) * nx
                y -= (2 * R - dist) * ny
                vx -= k * nx
                vy -= k * ny
                if m in active:
                    other[2] += k * nx
                    other[3] += k * ny
            balls[n] = [x, y, vx, vy, wx, wy, wz]
    for j, n in enumerate(active):
        if n in balls:
            lines[j].append(balls[n][:2])
    return target, lines


def simplify(points, tol=0.0014):
    # Preserve contacts and banks, remove submillimetre wiggle between them.
    if len(points) < 3:
        return points
    keep = {0, len(points) - 1}
    pending = [(0, len(points) - 1)]
    while pending:
        i, j = pending.pop()
        x, y = points[i]
        dx, dy = points[j][0] - x, points[j][1] - y
        length = max(dx * dx + dy * dy, 1e-16)
        maxerr, split = tol**2, None
        for k in range(i + 1, j):
            u, v = points[k][0] - x, points[k][1] - y
            t = max(0, min(1, (u * dx + v * dy) / length))
            error = (u - t * dx) ** 2 + (v - t * dy) ** 2
            if error > maxerr:
                maxerr, split = error, k
        if split is not None:
            keep.add(split)
            pending.extend([(i, split), (split, j)])
    return [points[i] for i in sorted(keep)]


class Predictor:
    """Atomic local files avoid blocking the Kit main thread on pipe writes."""

    def __init__(self, scene):
        self.temp = tempfile.TemporaryDirectory(prefix="nineball-")
        self.dir = Path(self.temp.name)
        self.version = 0
        self.pending = None
        self.process = None
        root = Path(os.getenv("ISAAC_ROOT", Path.home() / "isaacsim"))
        if not scene or not (root / "kit/kit").is_file() or not os.access(root / "kit/kit", os.X_OK):
            return
        env = os.environ.copy()
        env.update(
            NB_PARENT=str(os.getpid()),
            NB_WORK=str(self.dir),
            NB_SCENE=scene,
            NB_MODULE=str(Path(__file__).parent),
        )
        for name in ("PYTHONHOME", "PYTHONPATH", "LD_PRELOAD"):
            env.pop(name, None)
        with open(self.dir / "run.log", "w") as log:
            self.process = subprocess.Popen(
                [
                    str(root / "kit/kit"),
                    "--no-window",
                    "--portable-root",
                    str(self.dir),
                    "--ext-folder",
                    str(root / "extscache"),
                    "--enable",
                    "omni.physx",
                    "--/app/extensions/registryEnabled=false",
                    "--exec",
                    str(Path(__file__).with_name("rollout.py")),
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )

    def request(self, paths, vel, spin):
        self.version += 1
        self.pending = (time.monotonic() + 0.085, dict(id=self.version, balls=paths, vel=vel, spin=spin))
        return quick(paths, vel, spin)

    def cancel(self):
        self.pending = None
        self.version += 1
        (self.dir / "request").unlink(missing_ok=True)

    def poll(self):
        if not self.process or self.process.poll() is not None:
            return
        if self.pending and time.monotonic() >= self.pending[0]:
            scratch = self.dir / "new"
            scratch.write_text(json.dumps(self.pending[1]))
            scratch.replace(self.dir / "request")
            self.pending = None
        result = self.dir / "answer"
        if result.exists():
            data = json.loads(result.read_text())
            result.unlink(missing_ok=True)
            if data["id"] == self.version:
                return data["target"], data["lines"]

    def close(self):
        if self.process:
            (self.dir / "quit").touch()
            try:
                self.process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=2.0)
        self.temp.cleanup()
