from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from app.services.assets import decode_image
from app.services.capture import capture_gif
from app.services.display import DisplayService


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.driver = Mock()
        self.display = DisplayService(None, self.driver, None, lambda: {}, 30, None, day_brightness=12)

    async def test_delayed_sample_preserves_time_and_all_256_colours_in_studio(self):
        self.display.last_frame = [[1] * 32 for _ in range(8)]
        self.display.last_color_frame = [[(y * 32 + x, 12, 34) for x in range(32)] for y in range(8)]

        async def change_frame(delay):
            self.display.last_frame[0][0] = 0
            self.display.last_color_frame[0][1] = None

        # A late wake-up at 150 ms must not backdate the changed pixels.
        with patch('app.services.capture.monotonic', side_effect=[0, 0, .151, .151, 5]), \
                patch('app.services.capture.asyncio.sleep', side_effect=change_frame):
            gif = await capture_gif(self.display)
        with Image.open(BytesIO(gif)) as image:
            self.assertEqual(image.info["loop"], 0)
            self.assertEqual(image.size, (320, 80))
            self.assertEqual(image.n_frames, 2)
            self.assertEqual(image.info["duration"], 150)
        frames = decode_image(gif, "Clip", "contain")["frames"]
        self.assertEqual(sum(f["duration_ms"] for f in frames), 5000)
        self.assertEqual(frames[0]["pixels"], [(i << 16) | 0x0C22 for i in range(256)])
        self.assertEqual(frames[1]["pixels"][:2], [0, 0x505050])
        self.assertEqual(frames[1]["pixels"][2:], frames[0]["pixels"][2:])

    async def test_static_night_capture_holds_without_rendering_or_waking(self):
        self.display.last_source = "sleep"
        self.display.last_frame[3][7] = 1
        self.display.last_color_frame[3][7] = (255, 80, 12)
        self.display.time_stage = Mock()
        with patch('app.services.capture.monotonic', side_effect=[0, 0, 5]), \
                patch('app.services.capture.asyncio.sleep'):
            gif = await capture_gif(self.display)
        with Image.open(BytesIO(gif)) as image:
            self.assertEqual(image.n_frames, 1)
            self.assertEqual(image.info["duration"], 5000)
            self.assertEqual(image.convert('RGB').getpixel((70, 30)), (255, 80, 12))
        self.assertEqual(self.display.last_source, "sleep")
        self.assertFalse(self.display.time_stage.mock_calls)
        self.assertFalse(self.driver.mock_calls)
