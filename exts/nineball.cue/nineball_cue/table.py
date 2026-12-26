"""Non-destructive stage edits and a Kit timeline-driven shot state machine."""

from math import cos, hypot, pi, sin

import omni.physx
import omni.timeline
from pxr import Gf, Sdf, Usd, UsdGeom

from .contacts import Contacts, watch_balls
from .forecast import Predictor, simplify
from .rules import Events, Rack, free_spot, placement_error
from .shot import BALLS, BED, CUE, WHITE, R, Shot, V, bearing

GUIDE = "/World/NineballAim"
ZERO = Gf.Vec3f(0)


def pose(stage, path):
    obj = stage.GetPrimAtPath(path)
    return obj.GetAttribute("xformOp:translate").Get(), obj.GetAttribute("xformOp:orient").Get()


def set_pose(stage, path, p, q):
    obj = stage.GetPrimAtPath(path)
    obj.GetAttribute("xformOp:translate").Set(p)
    obj.GetAttribute("xformOp:orient").Set(q)


def compatible(stage):
    if not stage or not stage.GetRootLayer().identifier.endswith("NineBall.usd"):
        return False
    return all(
        stage.GetPrimAtPath(n)
        for n in [*BALLS, CUE, "/World/PhysicsScene", "/World/PhysicsMaterials/Leather"]
    ) and bool(stage.GetPrimAtPath(WHITE).GetAttribute("physics:mass"))


class Table:
    def __init__(self, stage):
        self.stage = stage
        self.timeline = omni.timeline.get_timeline_interface()
        self.physx = omni.physx.get_physx_interface()
        self.layer = Sdf.Layer.CreateAnonymous("NineballPlay.usda")
        stage.GetSessionLayer().subLayerPaths.insert(0, self.layer.identifier)
        self.start = {n: pose(stage, n) for n in BALLS}
        self.phase = "ready"
        self.old_target = None
        self.hits = self.predictor = None
        self.predicted = 0
        self.refined = False
        self.show_line = True
        self.spin_x = self.spin_y = 0.0
        try:
            with self.edit():
                for light in stage.GetPrimAtPath("/World/Studio").GetChildren():
                    if light.GetTypeName().endswith("Light"):
                        light.GetAttribute("inputs:exposure").Set(
                            3.0 if light.GetName() == "Ambient" else 2.5
                        )
                for cam in stage.GetPrimAtPath("/World/Views").GetChildren():
                    UsdGeom.Imageable(cam).CreateVisibilityAttr().Set("invisible")
                watch_balls(stage, BALLS)
                UsdGeom.Xform.Define(stage, GUIDE)
            self.predictor = Predictor(stage.GetRootLayer().realPath)
            self._begin(1)
        except Exception:
            self.close()
            raise

    def _release_target(self):
        if self.old_target and self.stage and self.stage.GetEditTarget().GetLayer() == self.layer:
            self.stage.SetEditTarget(self.old_target)
        self.old_target = None

    def close(self):
        self.hits = None
        if self.predictor:
            self.predictor.close()
            self.predictor = None
        if self.stage and self.phase in ("moving", "starting", "stopping"):
            self.timeline.stop()
            self.timeline.commit()
        if self.stage:
            self._release_target()
            paths = self.stage.GetSessionLayer().subLayerPaths
            if self.layer.identifier in paths:
                paths.remove(self.layer.identifier)

    def edit(self):
        return Usd.EditContext(self.stage, self.layer)

    def _begin(self, player):
        self.game = Rack(player=player)
        self.positions = self.start.copy()
        self.angle = self.auto_angle()
        self.speed = 6.4
        self.spin_x = self.spin_y = 0.0
        self.invalid = ""
        self.restore()

    def next_rack(self):
        if self.game.winner and self.phase == "ready":
            self._begin(self.game.winner)

    def lowest(self):
        return next((i for i in range(1, 10) if BALLS[i] in self.positions), 0)

    def objects(self):
        return [(p[0], p[1]) for path, (p, q) in self.positions.items() if path != WHITE]

    def place(self, x, y):
        if self.phase != "ready" or not (self.game.hand or self.game.opening):
            return False
        self.invalid = placement_error(x, y, self.objects(), self.game.opening)
        if self.invalid:
            return False
        self.positions[WHITE] = (V(x, y, BED + R), Gf.Quatf(1))
        with self.edit():
            set_pose(self.stage, WHITE, *self.positions[WHITE])
        self.preview()
        return True

    def auto_angle(self):
        for name in BALLS[1:]:
            if name in self.positions and self.positions[name][0][2] >= BED:
                return bearing(self.positions[WHITE][0], self.positions[name][0])
        return 0.0

    def restore(self):
        self.hits = None
        self._release_target()
        self.phase = "ready"
        with self.edit():
            for path in BALLS:
                obj = self.stage.GetPrimAtPath(path)
                obj.SetActive(path in self.positions)
                if path in self.positions:
                    set_pose(self.stage, path, *self.positions[path])
                    obj.GetAttribute("physics:velocity").Set(ZERO)
                    obj.GetAttribute("physics:angularVelocity").Set(ZERO)
            # Handled contact is an impulse. Disallow a second, solver-generated hit.
            for obj in self.stage.GetPrimAtPath(CUE).GetChildren():
                if obj.HasAttribute("physics:collisionEnabled"):
                    obj.GetAttribute("physics:collisionEnabled").Set(False)
            self.stage.GetPrimAtPath(CUE).GetAttribute("physics:kinematicEnabled").Set(True)
        self.preview()

    def _draw(self, target, tracks, refined):
        self.predicted = target
        self.refined = refined
        with self.edit():
            for name, pts, color in zip(
                ("White", "Target"), tracks, ((0.025, 0.92, 1.0), (1.0, 0.43, 0.015))
            ):
                line = UsdGeom.BasisCurves.Define(self.stage, GUIDE + "/" + name)
                points = simplify(pts)
                visible = len(points) >= 2
                line.CreateVisibilityAttr().Set("inherited" if visible else "invisible")
                if not visible:
                    continue
                # Continuous track, direction chevrons and a ball-sized landing ring.
                verts = [Gf.Vec3f(x, y, BED + R) for x, y in points]
                counts = [len(verts)]
                distance = 0.15
                for (x, y), (u, v) in zip(points, points[1:]):
                    length = hypot(u - x, v - y)
                    while distance < length:
                        a, b = (u - x) / length, (v - y) / length
                        cx, cy = x + a * distance, y + b * distance
                        verts.extend(
                            [
                                Gf.Vec3f(cx - 0.022 * a + 0.011 * b, cy - 0.022 * b - 0.011 * a, BED + R),
                                Gf.Vec3f(cx, cy, BED + R),
                                Gf.Vec3f(cx - 0.022 * a - 0.011 * b, cy - 0.022 * b + 0.011 * a, BED + R),
                            ]
                        )
                        counts.append(3)
                        distance += 0.45
                    distance -= length
                x, y = points[-1]
                verts.extend(
                    Gf.Vec3f(x + R * cos(i * pi / 16), y + R * sin(i * pi / 16), BED + R) for i in range(33)
                )
                counts.append(33)
                line.CreateTypeAttr("linear")
                line.CreateWrapAttr("nonperiodic")
                line.CreateCurveVertexCountsAttr(counts)
                line.CreatePointsAttr(verts)
                line.CreateWidthsAttr([0.004])
                line.SetWidthsInterpolation("constant")
                line.CreateDisplayColorAttr([color])

    def preview(self):
        if self.phase != "ready":
            return
        plan = self.plan = Shot.plan(
            self.stage, self.positions, self.angle, self.speed, self.spin_x, self.spin_y
        )
        with self.edit():
            set_pose(self.stage, CUE, plan.tip - 0.038 * plan.axis, plan.orientation)
            self.stage.GetPrimAtPath(CUE).GetAttribute("visibility").Set(
                "invisible" if self.game.winner else "inherited"
            )
            visible = self.show_line and not self.game.winner
            self.stage.GetPrimAtPath(GUIDE).GetAttribute("visibility").Set(
                "inherited" if visible else "invisible"
            )
        if visible:
            state = {
                BALLS.index(n): [*p, q.GetReal(), *q.GetImaginary()] for n, (p, q) in self.positions.items()
            }
            self._draw(*self.predictor.request(state, list(plan.velocity), list(plan.spin)), False)
        else:
            self.predictor.cancel()

    def fire(self):
        if (
            self.phase != "ready"
            or not self.timeline.is_stopped()
            or self.invalid
            or self.game.choice
            or self.game.winner
        ):
            return
        self.predictor.cancel()
        self.events = Events()
        self.required = self.lowest()
        self.phase, self.elapsed = "stroke", 0.0
        self.stop_frames = 0
        with self.edit():
            self.stage.GetPrimAtPath(GUIDE).GetAttribute("visibility").Set("invisible")

    def _launch(self):
        listener = Contacts(self.stage, BALLS, self.events)
        self.hits = omni.physx.get_physx_simulation_interface().subscribe_contact_report_events(listener)
        with self.edit():
            self.stage.GetPrimAtPath(CUE).GetAttribute("visibility").Set("invisible")
            ball = self.stage.GetPrimAtPath(WHITE)
            ball.GetAttribute("physics:velocity").Set(Gf.Vec3f(self.plan.velocity))
            ball.GetAttribute("physics:angularVelocity").Set(Gf.Vec3f(self.plan.spin))
        self.prev, self.quiet, self.last_time = None, 0.0, 0.0
        self.phase, self.elapsed = "starting", 0.0
        # PhysX restores the initial transforms to the current edit target on Stop.
        # Keep even those writes out of the user's root USD layer.
        self.old_target = self.stage.GetEditTarget()
        self.stage.SetEditTarget(self.layer)
        self.timeline.set_current_time(0.0)
        self.timeline.play(looping=False)

    def _read(self):
        state = {}
        for path in self.positions:
            data = self.physx.get_rigidbody_transformation(path)
            if not data["ret_val"]:
                return None
            x, y, z, w = data["rotation"]
            state[path] = (V(*data["position"]), Gf.Quatf(w, x, y, z).GetNormalized())
        return state

    def _finish(self):
        self.phase = "stopping"
        self.timeline.stop()

    def _score(self, current):
        self.hits = None
        e = self.events
        spot_nine = self.game.settle(self.required, e)
        self.positions = {n: pose for n, pose in current.items() if BALLS.index(n) not in (e.off | e.sunk)}
        if spot_nine:
            objects = self.objects()
            if not self.game.hand and WHITE in self.positions:
                objects.append(self.positions[WHITE][0][:2])
            x, y = free_spot(objects, True)
            self.positions[BALLS[9]] = V(x, y, BED + R), Gf.Quatf(1)
        if WHITE not in self.positions or self.game.hand:
            x, y = free_spot(self.objects())
            self.positions[WHITE] = V(x, y, BED + R), Gf.Quatf(1)
        self.invalid = ""
        self.angle = self.auto_angle()
        self.spin_x = self.spin_y = 0.0
        self.speed = 2.5

    def update(self, dt):
        if self.phase == "ready":
            if self.show_line and not self.game.winner and self.timeline.is_stopped():
                result = self.predictor.poll()
                if result:
                    self._draw(*result, True)
                    return "refined"
        elif self.phase == "stroke":
            if not self.timeline.is_stopped():
                self._finish()
                return "cancel"
            self.elapsed += dt
            if self.elapsed >= 0.30:
                with self.edit():
                    set_pose(self.stage, CUE, self.plan.tip, self.plan.orientation)
                self.phase = "contact"
            else:
                u = self.elapsed
                gap = (
                    0.038 + 0.091 * min(1.0, u / 0.20) ** 2
                    if u < 0.2
                    else 0.129 * (1 - ((u - 0.2) / 0.10) ** 2)
                )
                with self.edit():
                    set_pose(self.stage, CUE, self.plan.tip - gap * self.plan.axis, self.plan.orientation)
        elif self.phase == "contact":
            self._launch()
        elif self.phase == "starting":
            self.elapsed += dt
            if self.timeline.is_playing():
                self.phase = "moving"
            elif self.elapsed > 2.0:
                self._finish()
                return "cancel"
        elif self.phase == "moving":
            if self.timeline.is_stopped():
                self.phase = "stopping"
                return "cancel"
            t = self.timeline.get_current_time()
            delta = t - self.last_time
            if delta <= 1e-6 or not self.timeline.is_playing():
                return
            current = self._read()
            if not current:
                if t > 0.5:
                    self._finish()
                    return "cancel"
                return
            for path, (point, _) in current.items():
                self.events.observe(BALLS.index(path), *point, BED)
            still = self.prev and all(
                (p - self.prev[n][0]).GetLength() < 0.001 * delta
                and abs(Gf.Dot(q, self.prev[n][1])) > 0.999999
                for n, (p, q) in current.items()
            )
            self.quiet = self.quiet + delta if still else 0.0
            self.prev, self.last_time = current, t
            if self.quiet > 0.35 or t >= 18.0:
                self._score(current)
                self._finish()
                return "done"
        elif self.phase == "stopping" and self.timeline.is_stopped():
            # Timeline Stop and PhysX writeback complete on different Kit updates.
            self.stop_frames += 1
            if self.stop_frames >= 3:
                self.restore()
