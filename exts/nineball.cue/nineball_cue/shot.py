"""Table-plane impact model. All distances in metres except the contact pad (mm)."""

from dataclasses import dataclass
from math import atan2, cos, degrees, hypot, radians, sin, sqrt

from pxr import Gf

V = Gf.Vec3d
Z = V(0, 0, 1)
R = 0.028575
LIMIT = 14.0
BED = 0.762
CUE = "/World/Cue"
WHITE = "/World/Balls/CueBall"
BALLS = [WHITE] + [f"/World/Balls/Ball_{i:02d}" for i in range(1, 10)]
TIP = 0.0063


def clamp_point(x, y):
    scale = LIMIT / max(LIMIT, hypot(x, y))
    return x * scale, y * scale


def bearing(p, q):
    return degrees(atan2(q[1] - p[1], q[0] - p[0]))


@dataclass
class Shot:
    velocity: Gf.Vec3d
    spin: Gf.Vec3d
    contact: Gf.Vec3d
    axis: Gf.Vec3d
    direction: Gf.Vec3d
    tip: Gf.Vec3d
    orientation: Gf.Quatf

    @classmethod
    def plan(cls, stage, positions, angle, speed, x, y):
        x, y = clamp_point(x, y)
        d = V(cos(radians(angle)), sin(radians(angle)), 0)
        right = Gf.Cross(d, Z)
        offset = 0.001 * (right * x + Z * y)
        normal = (offset - d * sqrt(R * R - Gf.Dot(offset, offset))) / R
        center = positions[WHITE][0]
        contact = center + R * normal
        # A single impulse along the shot line, applied at the selected point.
        # Effective inverse mass includes rotation of the struck sphere.
        ball = stage.GetPrimAtPath(WHITE)
        mass = ball.GetAttribute("physics:mass").Get()
        inertia = ball.GetAttribute("physics:diagonalInertia").Get()[0]
        cue_mass = stage.GetPrimAtPath(CUE).GetAttribute("physics:mass").Get()
        e = (
            stage.GetPrimAtPath("/World/PhysicsMaterials/Leather")
            .GetAttribute("physics:restitution")
            .Get()
        )
        impulse = (1 + e) * speed / (1 / mass + 1 / cue_mass + Gf.Dot(offset, offset) / inertia)
        velocity = d * (impulse / mass)
        spin = Gf.Cross(offset, d) * degrees(impulse / inertia)  # USD uses degrees/sec

        # Raise the butt for rail clearance. The impact calculation stays planar.
        tip_center = contact + TIP * normal
        slope = 0.04
        for i, edge in enumerate((1.27, 0.635)):
            if abs(d[i]) > 1e-6:
                along = (tip_center[i] + (edge if d[i] > 0 else -edge)) / d[i]
                if 0 < along < 1.47:
                    slope = max(slope, (BED + 0.058 - tip_center[2]) / along)
        for name, (p, _) in positions.items():
            if name == WHITE or p[2] < BED:
                continue
            delta = tip_center - p
            along = Gf.Dot(delta, d)
            if 0.01 < along < 1.47 and abs(Gf.Dot(delta, right)) < R + 0.016:
                slope = max(slope, (p[2] + R + 0.016 - tip_center[2]) / along)
        # Lift the tip itself when it lies over the cushion, then clear the
        # rail over the full backswing, allowing 18 mm for the shaft radius.
        slope = min(slope, 1.5)
        z = tip_center[2]
        for i, edge in enumerate((1.27, 0.635)):
            if abs(tip_center[i]) >= edge - 0.018:
                z = max(z, BED + 0.066)
            elif abs(d[i]) > 1e-8:
                dist = (edge - 0.018 + (tip_center[i] if d[i] > 0 else -tip_center[i])) / abs(d[i])
                slope = max(slope, min(1.5, (BED + 0.066 - z) / dist))
                z = max(z, BED + 0.066 - dist * slope)
        tip_center = V(tip_center[0], tip_center[1], z)
        axis = (d - Z * min(slope, 1.5)).GetNormalized()
        orient = Gf.Quatf(Gf.Rotation(V(1, 0, 0), axis).GetQuat())
        return cls(velocity, spin, contact, axis, d, tip_center + TIP * axis, orient)
