import random
import unittest

from app.services.playlist import Playlist


def row(key, duration=10, **settings):
    return {"key": key, "duration_seconds": duration, "settings": settings}


class PlaylistTests(unittest.TestCase):
    def test_short_priority_intervals_leave_room_for_other_entries(self):
        playlist = Playlist()
        rows = [row('a', priority_every=5), row('b'), row('c', priority_every=5), row('d')]
        played = [playlist.select(rows, t)['key'] for t in range(0, 100, 10)]
        self.assertEqual(set(played), {'a', 'b', 'c', 'd'})
        self.assertTrue(all(a != b for a, b in zip(played, played[1:])))

    def test_forecast_does_not_consume_shuffle_or_priority_visits(self):
        playlist = Playlist(random.Random(7))
        rows = [row('a'), row('b'), row('c'), row('x', shuffle=True), row('y', shuffle=True)]
        for t in (0, 10, 20):
            playlist.select(rows, t)
        expected = playlist.peek_next(rows, 30)
        self.assertIn(expected['key'], ('x', 'y'))
        self.assertEqual(playlist.peek_next(rows, 30), expected)
        self.assertEqual(playlist.visits, {'a': 1, 'b': 1, 'c': 1})
        self.assertEqual(playlist.select(rows, 30), expected)
        rows[1]['settings']['priority_every'] = 30
        self.assertEqual(playlist.peek_next(rows, 40)['key'], 'b')
        self.assertEqual(playlist.select(rows, 40)['key'], 'b')

    def test_order_and_no_mid_slot_interruption(self):
        playlist = Playlist()
        rows = [row("clock", 8), row("asset-a", 20), row("weather", 10)]
        self.assertEqual(playlist.select(rows, 0)["key"], "clock")
        self.assertEqual(playlist.select(rows, 8)["key"], "asset-a")
        self.assertEqual(playlist.select(rows, 27)["key"], "asset-a")
        self.assertEqual(playlist.select(rows, 28)["key"], "weather")

    def test_priority_waits_until_loop_completion(self):
        playlist = Playlist()
        rows = [row("asset-a", 50), row("clock", 8, priority_every=20), row("weather", 10)]
        self.assertEqual(playlist.select(rows, 0)["key"], "asset-a")
        playlist.finish_cycle(12)
        self.assertEqual(playlist.deadline, 60)
        self.assertEqual(playlist.select(rows, 59)["key"], "asset-a")
        self.assertEqual(playlist.select(rows, 60)["key"], "clock")
        self.assertEqual(playlist.select(rows, 68)["key"], "weather")

    def test_shuffle_is_inserted_without_losing_regular_order(self):
        playlist = Playlist(random.Random(0))
        rows = [row("a"), row("b"), row("c"), row("bonus", shuffle=True)]
        self.assertEqual([playlist.select(rows, t)["key"] for t in (0, 10, 20, 30, 40)], ["a", "b", "c", "bonus", "a"])

    def test_all_shuffle_and_disabled_current_are_handled(self):
        playlist = Playlist(random.Random(0))
        rows = [row("a", shuffle=True), row("b", shuffle=True)]
        first = playlist.select(rows, 0)
        self.assertNotEqual(first, playlist.select(rows, 10))
        self.assertEqual(playlist.select([row("remaining")], 11)["key"], "remaining")
        self.assertIsNone(playlist.select([], 12))

    def test_elapsed_is_not_wall_clock_and_visits_rotate(self):
        playlist = Playlist()
        rows = [row("clock", 2)]
        playlist.select(rows, 100)
        playlist.select(rows, 102)
        self.assertEqual(playlist.visits["clock"], 2)
        self.assertEqual(playlist.started, 102)
