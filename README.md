# PixelDock32

![PixelDock32 — an open-source LED controller with an 8 × 32 clock preview](docs/media/banner.svg)

[![Latest release](https://img.shields.io/github/v/release/lns2bt/PixelDock32?label=Release)](https://github.com/lns2bt/PixelDock32/releases/latest)
[![Hardware-free tests](https://github.com/lns2bt/PixelDock32/actions/workflows/tests.yml/badge.svg)](https://github.com/lns2bt/PixelDock32/actions/workflows/tests.yml)
[![License](https://img.shields.io/github/license/lns2bt/PixelDock32)](LICENSE)

**Turn four WS2812B panels into a browser-controlled 8 × 32 display.** A Raspberry Pi renders the pixels and sends them over USB to an Arduino Uno.

[Get started](docs/setup-and-operation.md) · [Hardware & wiring](docs/hardware-and-mapping.md) · [Changelog](CHANGELOG.md)

## What it does

- **Show:** [Clocks](docs/time-stage.md), [weather](docs/weather-stage.md), [Bitcoin](docs/bitcoin-stage.md) and pixel animations.
- **Create:** Draw sprites, edit GIFs or [record a five-second loop](docs/gif-editing.md#record-the-live-display) from the dashboard.
- **Control:** Arrange playlists, preview scenes, set brightness and schedule sleep from your browser.
- **Connect:** Let a [paired Cinema control](docs/connect.md) darken the display during a film without sharing web credentials.

![Three rendered LED scenes: Aquarium clock, Aurora animation and current weather](docs/media/scenes.webp)

## Dashboard

[![PixelDock32 dashboard with the Aquarium clock preview and illustrative weather and Bitcoin data](docs/media/dashboard.webp)](docs/media/dashboard.webp)

*Dashboard shown with sample data.*

## Documentation

[Pi autostart](docs/autostart-raspberry-pi.md) · [Architecture](docs/overview.md) · [API](docs/api.md) · [Tests](docs/tests-and-measurements.md)

No hardware yet? Use the [mock transport](docs/tests-and-measurements.md#local-testing-without-piuno).
