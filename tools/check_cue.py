"""Integration tests in the real Kit update loop, invoked by test_cue.sh."""

import asyncio
import gc
import json
import math
import traceback

import omni.kit.app
from nineball_cue import CuePanel
from nineball_cue.shot import BALLS, WHITE
from nineball_cue.table import pose
from pxr import Sdf

app = omni.kit.app.get_app()


async def until(predicate, frames=1500):
    for _ in range(frames):
        await app.next_update_async()
        if predicate():
            return
    raise AssertionError("Kit update timeout")


async def test():
    try:
        panel = next(v for v in gc.get_objects() if type(v) is CuePanel)
        await until(lambda: panel.table is not None, 180)
        table = panel.table
        from nineball_cue.shot import BED, R, V
        from nineball_cue.table import GUIDE
        from pxr import Gf

        def path(name):
            line = table.stage.GetPrimAtPath(GUIDE + "/" + name)
            assert line.GetAttribute("visibility").Get() == "inherited"
            return line.GetAttribute("points").Get()[: line.GetAttribute("curveVertexCounts").Get()[0]]

        async def play():
            panel._fire()
            assert table.phase == "stroke"
            await until(lambda: table.phase == "ready", 3500)
            print("SCORED", table.game, flush=True)

        await until(lambda: table.refined)
        assert table.predicted == 1
        initial = table.angle
        panel._nudge(0.1)
        panel._nudge(-0.5)
        assert abs(table.angle - initial + 0.4) < 1e-5
        panel._aim()
        assert abs(initial - table.angle) < 1e-5
        panel._point(14, 14)
        assert abs(math.hypot(table.spin_x, table.spin_y) - 14) < 1e-4
        panel._point(0, 0)
        panel._guide()
        assert table.stage.GetPrimAtPath(GUIDE).GetAttribute("visibility").Get() == "invisible"
        panel._guide()
        panel._toggle_map()
        panel._place(0, 0)
        assert not panel.shoot.enabled and table.invalid == "box"
        panel._place(-0.90, -0.265)
        panel._toggle_map()
        panel.models["speed"].set_value(2.0)
        panel.models["angle"].set_value(-135.0)
        await until(lambda: table.refined)
        print("SCRATCH PREVIEW", table.predicted, path("White")[-1], flush=True)
        assert table.predicted == 0 and path("White")[-1][0] < -1.23
        await play()
        assert table.game.result == "scratch" and table.game.hand and table.game.player == 2
        assert panel.map_group.visible
        panel._place(*table.positions[BALLS[1]][0][:2])
        assert table.invalid == "overlap" and not panel.shoot.enabled
        panel._place(0.25, 0.1)
        panel.coords[0].set_value(-340.0)
        panel.coords[1].set_value(0.0)
        assert panel.shoot.enabled and abs(table.positions[WHITE][0][0] + 0.34) < 0.00001
        panel._aim()
        panel._nudge(0.5)
        panel._point(-4, 7)
        await until(lambda: table.refined)
        assert table.predicted == 1
        print("CUT", path("White")[-1], path("Target")[-1], flush=True)
        await play()
        assert table.game.last.first == 1 and not table.game.hand
        assert not table.place(0.0, 0.0)

        # A repeatable fixture with a clear long bank for comparing shot endpoints.
        table.positions = {
            BALLS[i]: (V(x, y, BED + R), Gf.Quatf(1))
            for i, x, y in [(0, -0.34, 0.0), (1, -0.06, 0.0), (9, 0.65, 0.35)]
        }
        table.speed, table.angle = 3.0, 0.0
        table.restore()
        panel._sync()
        result = {}
        for name, angle, x, y in [
            ("follow", 0, 0, 12),
            ("left", 90, -11, 0),
            ("right", 90, 11, 0),
            ("draw", 0, 0, -12),
        ]:
            panel.models["angle"].set_value(angle)
            panel._point(x, y)
            await until(lambda: table.refined)
            track = path("White")
            if angle:
                # Check direction just after the first bank, before later collisions.
                top = next(k for k, p in enumerate(track) if p[1] > 0.59)
                assert track[top][1] > 0.59
                result[name] = list(next(v for v in track[top + 1 :] if v[1] < 0.56))
            else:
                result[name] = list(track[-1])
            print(name, result[name], flush=True)
        assert result["follow"][0] > result["draw"][0] + 0.15
        assert result["left"][0] < -0.34 < result["right"][0]
        assert table.predicted == 1
        target = path("Target")
        assert max(v[0] for v in target) > 1.22 and target[-1][0] < 1.2
        ends = [path("White")[-1], target[-1]]
        await play()
        assert table.game.last.first == 1 and 1 in table.game.last.rails
        errors = [round(math.dist(table.positions[BALLS[i]][0], p) * 1000, 3) for i, p in enumerate(ends)]
        print("ERROR_MM", errors, flush=True)
        assert max(errors) < 5

        table._begin(1)
        panel._sync()
        panel._enabled(True)
        await until(lambda: table.refined)
        await play()
        assert table.game.last.first == 1 and table.game.last.rails
        assert table.game.can_push and panel.push.visible
        panel._push()
        assert table.game.push
        panel._push()
        assert not table.game.push
        for n, (p, q) in table.positions.items():
            assert (pose(table.stage, n)[0] - p).GetLength() < 0.0001
        root = table.stage.GetRootLayer()
        source = Sdf.Layer.OpenAsAnonymous(root.realPath)
        for path in BALLS + ["/World/Cue"]:
            for name in (
                "xformOp:translate",
                "xformOp:orient",
                "physics:velocity",
                "physics:angularVelocity",
            ):
                key = path + "." + name
                assert root.GetAttributeAtPath(key).default == source.GetAttributeAtPath(key).default, key
        panel._visibility(False)
        assert (pose(table.stage, WHITE)[0] - table.start[WHITE][0]).GetLength() < 1e-6
        assert not table.stage.GetPrimAtPath("/World/NineballAim")
        print("PASSED Nineball Cue", json.dumps(result), flush=True)
    except Exception:
        traceback.print_exc()
    finally:
        app.post_quit()


asyncio.ensure_future(test())
