import asyncio
from pathlib import Path
import tempfile
import threading
import unittest
import time
from unittest.mock import AsyncMock, Mock, patch

from app.config import Settings
from app.services.bitmap_loader import BitmapLoader
from app.services.display import DisplayService
from app.services.led_mapper import LEDMapper
from app.services.rendering import blank_color_frame, blank_frame
from app.modules.base import ModulePayload
from app.services.assets import AssetStore


class DisplayLoopTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.driver = Mock()
        self.driver.should_force_frame_send.return_value = False
        self.mapper = LEDMapper(Settings(_env_file=None, mapping_state_file=str(Path(directory.name) / "mapping.json")))
        self.display = DisplayService(None, self.driver, self.mapper, lambda: {}, 30, BitmapLoader(Path("app/bitmaps")))

    async def test_initial_black_frame_is_sent_and_unchanged_frame_skipped(self):
        calls = 0

        async def render():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.display._running = False
            return blank_frame(32, 8), blank_color_frame(32, 8)

        self.display._get_next_frame = render
        self.display._running = True
        await self.display._loop()
        self.driver.write_color_frame.assert_called_once_with({})
        self.assertEqual(self.display.unchanged_frame_skips, 1)

    async def test_mapping_revision_resends_unchanged_logical_frame(self):
        calls = 0
        frame, colors = blank_frame(32, 8), blank_color_frame(32, 8)
        frame[0][0], colors[0][0] = 1, (1, 2, 3)

        async def render():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.mapper.set_pixel_fix(logical_x=0, logical_y=0, observed_x=1, observed_y=0)
                self.display._running = False
            return frame, colors

        self.display._get_next_frame = render
        self.display._running = True
        await self.display._loop()
        self.assertEqual(self.driver.write_color_frame.call_count, 2)
        self.assertNotEqual(self.driver.write_color_frame.call_args_list[0], self.driver.write_color_frame.call_args_list[1])

    async def test_dither_advances_on_still_content_but_sleep_remains_static(self):
        self.display.output_stage.temporal_dither = True
        self.display._day_brightness = 64
        frame, colors = blank_frame(32, 8), blank_color_frame(32, 8)
        frame[0][0], colors[0][0] = 1, (90, 90, 90)

        async def render():
            if self.display.frame_counter == 6:
                self.display.last_source = 'sleep'
                colors[0][0] = (255, 80, 12)
            if self.display.frame_counter == 8:
                self.display._running = False
            return frame, colors

        self.display._get_next_frame = render
        self.display._running = True
        await self.display._loop()
        calls = self.driver.write_color_frame.call_args_list
        self.assertEqual(len(calls), 7)
        self.assertGreater(len({next(iter(call.args[0].values())) for call in calls[:6]}), 1)

    async def test_start_is_idempotent_and_stop_cancels_task(self):
        self.display._get_next_frame = AsyncMock(return_value=(blank_frame(32, 8), blank_color_frame(32, 8)))
        await self.display.start()
        task = self.display._task
        await self.display.start()
        self.assertIs(self.display._task, task)
        await asyncio.sleep(0)
        await self.display.stop()
        self.assertTrue(task.done())

    async def test_animated_content_does_not_restart_module_transition(self):
        self.display._get_enabled_module_rows = AsyncMock(return_value=[{
            "key": "animations", "duration_seconds": 10,
            "settings": {"transition_ms": 1000, "transition_on_content_change": True},
        }])
        frame1, frame2 = blank_frame(32, 8), blank_frame(32, 8)
        colors1, colors2 = blank_color_frame(32, 8), blank_color_frame(32, 8)
        frame1[0][0], colors1[0][0] = 1, (1, 2, 3)
        frame2[0][1], colors2[0][1] = 1, (4, 5, 6)
        module = Mock(render=AsyncMock(side_effect=[
            ModulePayload(text="", frame=frame1, color_frame=colors1),
            ModulePayload(text="", frame=frame2, color_frame=colors2),
        ]))
        self.display.last_target_key = "textbox"
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 100
        with patch.dict("app.services.display.MODULE_REGISTRY", {"animations": module}), patch("app.services.display.time", clock):
            await self.display._get_next_frame()
            state = self.display.transition_state
            clock.monotonic.return_value = 100.1
            await self.display._get_next_frame()
        self.assertIs(self.display.transition_state, state)
        self.assertEqual(state["start_time"], 100)
        self.assertEqual(self.display.last_target_frame, frame2)

    async def test_asset_preloads_once_finishes_loop_and_then_returns_to_playlist(self):
        with tempfile.TemporaryDirectory() as directory:
            store = AssetStore(directory)
            saved = store.save({"name":"Test", "frames":[{"pixels":[0x123456] * 256, "duration_ms":2000}]})
            self.display.asset_store = store
            self.display._get_enabled_module_rows = AsyncMock(return_value=[{
                "id":10, "key":"asset-test", "duration_seconds":3,
                "settings":{"asset_id":saved["id"], "transition_ms":0, "playback_mode":"finish_loop"},
            }, {"id":11, "key":"clock", "duration_seconds":8, "settings":{}}])
            clock = Mock(wraps=time)
            clock.monotonic.return_value = 100
            with patch("app.services.display.time", clock), patch.object(store, "load", wraps=store.load) as load:
                frame, colors = await self.display._get_next_frame()
                self.assertEqual(colors[0][0], (0x12,0x34,0x56))
                self.assertEqual(self.display.playlist.deadline, 104)
                clock.monotonic.return_value = 103.5
                await self.display._get_next_frame()
                self.assertEqual(self.display.last_module_key, "asset-test")
                load.assert_called_once()
                clock.monotonic.return_value = 104
                await self.display._get_next_frame()
                self.assertEqual(self.display.last_module_key, "clock")

    async def test_replaced_asset_load_cannot_extend_the_new_play_once(self):
        started = asyncio.Event()
        loop = asyncio.get_running_loop()
        release = threading.Event()

        def load(asset_id):
            loop.call_soon_threadsafe(started.set)
            release.wait(2)
            return {'cycle_seconds': 60, 'frames': [{'duration_ms': 100, 'pixels': [0] * 256}]}

        self.display.asset_store = Mock(load=load)
        self.display._get_enabled_module_rows = AsyncMock(return_value=[])
        self.display.play_once(Mock(id=1, key='asset-test', duration_seconds=10,
                                    settings={'asset_id': 'test', 'playback_mode': 'once'}))
        rendering = asyncio.create_task(self.display._get_next_frame())
        await asyncio.wait_for(started.wait(), 1)
        self.display.play_once(Mock(id=2, key='textbox-new', duration_seconds=3, settings={}))
        release.set()
        await rendering
        self.assertEqual(self.display.last_module_key, 'textbox-new')
        self.assertEqual(self.display.playlist_status()['duration_s'], 3)

    async def test_skip_during_asset_load_wins_over_automatic_loop_duration(self):
        asset = dict(id=1, key='asset-test', duration_seconds=10,
                     settings={'asset_id': 'test', 'playback_mode': 'once'})
        text = dict(id=2, key='textbox-next', duration_seconds=5, settings={'lines': 'NEXT'})

        async def load(*args):
            self.assertTrue(self.display.skip_current())
            return {'cycle_seconds': 60, 'frames': [{'duration_ms': 100, 'pixels': [0] * 256}]}

        self.display.asset_store = Mock()
        with patch('app.services.display.asyncio.to_thread', side_effect=load):
            self.display._get_enabled_module_rows = AsyncMock(return_value=[asset, text])
            await self.display._get_next_frame()
            self.assertEqual(self.display.last_module_key, 'textbox-next')
            self.display.play_once(Mock(**asset))
            await self.display._get_next_frame()
            self.assertIsNone(self.display._play_once)
            self.assertEqual(self.display.last_module_key, 'textbox-next')

    async def test_asset_modes_apply_to_playlist_and_play_once(self):
        with tempfile.TemporaryDirectory() as directory:
            store=AssetStore(directory);self.display.asset_store=store
            asset=store.save({'name':'12 seconds','frames':[{'pixels':[0x123456]*256,'duration_ms':2000} for _ in range(6)]})
            for once in (False,True):
                for mode,speed,duration in [('limit',1,6),('once',1,12),('once',2,6),('finish_loop',1,12)]:
                    with self.subTest(once=once,mode=mode,speed=speed):
                        self.display._asset_identity=None;self.display.playlist.current=None;self.display._play_once=None
                        settings={'asset_id':asset['id'],'playback_mode':mode,'speed':speed,'transition_ms':0}
                        row={'id':10,'key':'asset-test','duration_seconds':6,'settings':settings}
                        self.display._get_enabled_module_rows=AsyncMock(return_value=[row,{'id':11,'key':'clock','duration_seconds':8,'settings':{}}])
                        clock=Mock(wraps=time);clock.monotonic.return_value=100
                        with patch('app.services.display.time',clock):
                            if once:self.display.play_once(Mock(**row))
                            await self.display._get_next_frame()
                            deadline=self.display._play_once['end'] if once else self.display.playlist.deadline
                            self.assertEqual(deadline,100+duration)
                            clock.monotonic.return_value=100+duration-.01
                            await self.display._get_next_frame();self.assertEqual(self.display.last_module_key,'asset-test')
                            clock.monotonic.return_value=100+duration
                            await self.display._get_next_frame()
                            if once:self.assertIsNone(self.display._play_once)
                            else:self.assertEqual(self.display.last_module_key,'clock')

    async def test_play_once_works_with_empty_playlist_and_expires(self):
        module = Mock(id=10, key="clock", duration_seconds=8, settings={})
        self.display._get_enabled_module_rows = AsyncMock(return_value=[])
        clock = Mock(wraps=time)
        clock.monotonic.return_value = 100
        with patch("app.services.display.time", clock):
            self.display.play_once(module)
            frame, _ = await self.display._get_next_frame()
            self.assertTrue(any(any(row) for row in frame))
            clock.monotonic.return_value = 108
            frame, _ = await self.display._get_next_frame()
            self.assertFalse(any(any(row) for row in frame))
            self.assertIsNone(self.display._play_once)
