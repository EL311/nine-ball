"""Browser host integration tests with standalone Kit."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from physics import default_aim, layout, simulate
from server import Table


class BrowserGame(unittest.TestCase):
    def setUp(self):
        self.t = Table()

    def host(self, action, **kw):
        return self.t.request(dict(action=action, version=self.t.version, **kw), self.t.host, True)

    def gesture(self, kind):
        if self.t.gesture:
            self.t.gesture["end"] = 0
        return self.host("gesture", kind=kind)

    def test_smoking_sequence(self):
        with self.assertRaises(ValueError):
            self.gesture("smoke")
        self.gesture("light")
        with self.assertRaises(ValueError):
            self.gesture("light")
        for left in reversed(range(8)):
            self.assertEqual(self.gesture("smoke")["props"][0]["puffs"], left)
        with self.assertRaises(ValueError):
            self.gesture("smoke")
        self.assertEqual(self.gesture("light")["props"][0]["puffs"], 8)

    def test_drinks_and_chalk(self):
        t = self.t
        before = (t.version, t.aim.copy(), t.balls.copy(), t.game.player)
        self.gesture("chalk")
        with self.assertRaises(ValueError):
            self.host("gesture", kind="drink")
        for left in [4, 3, 2, 1, 0, 4]:
            self.assertEqual(self.gesture("drink")["props"][0]["drinks"], left)
        self.assertEqual(before, (t.version, t.aim, t.balls, t.game.player))
        t.reset(2)
        self.assertEqual(
            self.gesture("light")["props"], [dict(puffs=0, drinks=4), dict(puffs=8, drinks=5)]
        )

    def test_gesture_sync(self):
        t = self.t
        t.listener = True
        t.invite = "example"
        guest = t.request({"action": "join"}, "example", False)["key"]
        self.gesture("light")
        other = t.request({"action": "state"}, guest, False)
        self.assertEqual(other["gesture"]["kind"], "light")
        self.assertEqual(other["props"][0]["puffs"], 8)
        with self.assertRaises(ValueError):
            t.request(dict(action="gesture", kind="light", version=t.version), guest, False)

    def test_invitation_and_ownership(self):
        t = self.t
        t.listener = True
        t.invite = "example"
        guest = t.request({"action": "join"}, "example", False)["key"]
        with self.assertRaises(PermissionError):
            t.request({"action": "join"}, "example", False)
        with self.assertRaises(PermissionError):
            t.request({"action": "state"}, t.host, False)
        with self.assertRaises(ValueError):
            t.request({"action": "shoot", "version": t.version, "aim": t.aim}, guest, False)
        self.assertIsNone(t.motion)
        self.assertEqual(t.request({"action": "state"}, guest, False)["seat"], 2)

    def test_scratch_and_hand(self):
        t = self.t
        a = dict(t.aim, x=-0.9, y=-0.265, angle=-135, speed=2)
        self.host("aim", aim=a)
        frames = t.preview[2]
        self.assertEqual(self.host("shoot", aim=a)["frames"], frames)
        with self.assertRaises(ValueError):
            self.host("shoot", aim=a)
        t.motion["end"] = 0
        s = self.host("state")
        self.assertEqual((s["result"], s["player"], s["hand"]), ("scratch", 2, True))
        with self.assertRaises(ValueError):
            self.host("aim", aim=dict(t.aim, x=0.635, y=0))
        self.host("aim", aim=dict(t.aim, x=0.33, y=0.12))
        self.assertEqual(t.aim["x"], 0.33)

    def test_illegal_parameters(self):
        for fields in (dict(side=14, high=14), dict(speed=9), dict(angle=float("nan")), dict(x=0)):
            with self.assertRaises(ValueError):
                self.host("shoot", aim=dict(self.t.aim, **fields))

    def test_break(self):
        p = layout()
        end, events, frames, lines = simulate(p, default_aim(p, True))
        self.assertEqual(events.first, 1)
        self.assertEqual(set(lines), {0, 1})
        self.assertGreaterEqual(len(events.rails), 4)
        self.assertEqual(set(end), set(frames[-1]) - events.sunk - events.off)

    def test_spin(self):
        p = {0: (-0.34, 0), 1: (-0.06, 0), 9: (0.65, 0.35)}

        def shot(angle=0, side=0, high=0):
            return simulate(p, dict(default_aim(p, False), angle=angle, speed=3, side=side, high=high))[
                2
            ][12][0]

        self.assertLess(shot(high=-12)[0], shot(high=12)[0])
        self.assertLess(shot(90, -11)[0], shot(90, 11)[0])


if __name__ == "__main__":
    unittest.main()
