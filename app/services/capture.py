"""On-demand GIFs from the same logical pixels as the live preview."""

import asyncio
from io import BytesIO
from time import monotonic

from PIL import Image


FRAME_MS = 50
SAMPLES = 5000 // FRAME_MS


def _snapshot(display) -> bytes:
    frame = display.get_preview_frame()
    colors = display.get_preview_colors()
    return bytes(
        channel
        for y, row in enumerate(frame)
        for x, lit in enumerate(row)
        for channel in ((colors[y][x] or (80, 80, 80)) if lit else (0, 0, 0))
    )


def _encode(samples: list[bytes]) -> bytes:
    frames, durations = [], []
    previous = None
    for pixels in samples:
        if pixels == previous:
            durations[-1] += FRAME_MS
            continue
        # 32x8 fits exactly in a GIF palette. Index the colours directly to
        # avoid running a clustering algorithm on the Pi for every frame.
        palette = {}
        indices = bytes(palette.setdefault(pixels[i:i+3], len(palette))
                        for i in range(0, len(pixels), 3))
        image = Image.frombytes("P", (32, 8), indices)
        image.putpalette(b"".join(palette))
        frames.append(image.resize((320, 80), Image.Resampling.NEAREST))
        durations.append(FRAME_MS)
        previous = pixels
    output = BytesIO()
    frames[0].save(output, "GIF", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, disposal=1, optimize=False)
    return output.getvalue()


async def capture_gif(display) -> bytes:
    """Sample for five seconds without requesting renders or polling hardware."""
    start = monotonic()
    samples = [_snapshot(display)]
    while len(samples) < SAMPLES:
        deadline = start + len(samples) * FRAME_MS / 1000
        await asyncio.sleep(max(0, deadline - monotonic()))
        # If the event loop was delayed, hold the old image for missed slots.
        index = min(SAMPLES, int((monotonic() - start) * 1000 / FRAME_MS))
        samples.extend([samples[-1]] * (index - len(samples)))
        if len(samples) < SAMPLES:
            samples.append(_snapshot(display))
    return await asyncio.to_thread(_encode, samples)
