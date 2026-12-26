"""Portable tests for scoring and ball-in-hand placement."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "exts/nineball.cue/nineball_cue"))
from rules import Events, Rack, free_spot, placement_error


class NineBall(unittest.TestCase):
    def test_fouls(self):
        for reason, event in [
            ("miss", Events()),
            ("wrong", Events(first=3, sunk={1})),
            ("no_rail", Events(first=1)),
            ("off", Events(first=1, off={9})),
            ("scratch", Events(first=1, sunk={0, 9})),
        ]:
            with self.subTest(reason=reason):
                g = Rack(opening=False)
                spot = g.settle(1, event)
                self.assertEqual(spot, 9 in event.sunk | event.off)
                self.assertEqual((g.result, g.player, g.hand, g.fouls[1]), (reason, 2, True, 1))

    def test_bank_must_be_after_contact(self):
        e = Events()
        e.contact(0, -1)
        e.contact(2, 0)
        self.assertFalse(e.rails)
        e.contact(-1, 0)
        g = Rack(opening=False)
        g.settle(2, e)
        self.assertEqual((g.result, g.hand), ("change", False))

    def test_break(self):
        for count in [3, 4]:
            g = Rack()
            g.settle(1, Events(1, set(range(1, count + 1)) | {0}, {1, 2, 4}))
            self.assertEqual((g.player, g.hand, g.can_push), (2, count == 3, count == 4))

    def test_illegal_break(self):
        for back in [False, True]:
            g = Rack()
            self.assertTrue(g.settle(1, Events(1, crossed={1}, sunk={9})))
            self.assertEqual((g.choice, g.winner, g.hand), ("soft", 0, False))
            g.decide(back)
            self.assertEqual((g.player, g.can_push), (1 if back else 2, back))

    def test_push_out(self):
        g = Rack()
        g.settle(1, Events(1, crossed={1, 4}, sunk={2}))
        self.assertTrue(g.can_push)
        g.push = True
        self.assertTrue(g.settle(1, Events(first=9, sunk={9})))
        self.assertEqual((g.choice, g.player, g.winner), ("push", 2, 0))
        g.decide(True)
        self.assertEqual((g.player, g.can_push), (1, False))
        g.settle(1, Events(first=1, sunk={9}))
        self.assertEqual(g.winner, 1)

    def test_three_consecutive(self):
        g = Rack(opening=False)
        for _ in range(2):
            g.settle(2, Events())
            g.settle(2, Events(2, {2}))
        self.assertEqual(g.fouls, {1: 2, 2: 0})
        g.settle(2, Events(first=9))
        self.assertEqual((g.winner, g.hand), (2, False))

    def test_positions(self):
        self.assertEqual(placement_error(-0.705, -0.115, [], True), "")
        self.assertEqual(placement_error(0, 0, [], True), "box")
        self.assertEqual(placement_error(-0.7, 0.4, [], True), "box")
        self.assertEqual(placement_error(0, 0.63, []), "outside")
        self.assertEqual(placement_error(0.05, 0, [(0, 0)]), "overlap")
        objects = [(0.635, 0), (0.694, 0.005), (-0.635, 0)]
        for nine in [False, True]:
            x, y = free_spot(objects, nine)
            self.assertFalse(placement_error(x, y, objects))
            self.assertEqual(x > 0.7, nine)


if __name__ == "__main__":
    unittest.main()
