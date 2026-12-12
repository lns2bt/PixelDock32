# Changelog

All notable changes to PixelDock32 are documented in this file.

## [0.8.0] - 2026-12-12

### Changed

- Manual wake and sleep now take priority over Cinema, including automatic
  renewals. The header moon button and **Time-Stage → Wake up** work during
  Cinema. Select **Automatic** to resume an active Cinema request early.
- Existing manual overrides take effect immediately on upgrade. A pending
  wake override can bring the display back to daytime brightness at startup.

## [0.7.0] - 2026-12-12

### Added

- [PixelDock Connect](docs/connect.md): an optional LAN-only HTTPS port for
  Cinema sleep. Pair devices with a five-minute, single-use code issued on the
  Pi. Each device can start, renew or release only its own four-hour request.
- **Advanced → Integrations** controls pairing access, revocation and Cinema
  blackout. Regular sleep schedules, overrides and daytime brightness stay
  independent. Active requests survive restarts.
- **Record 5s GIF** on the dashboard captures the live preview, including
  transitions. Download the loop or save it to the library and open it in
  Pixel Studio. Recording never wakes the display or interrupts playback.

### Fixed

- Accept the panel lists from `.env.example` and existing JSON arrays.
- Start at night brightness during sleep, keep the clock static until the
  minute changes and retain the daytime value in the brightness controls.
- Prevent priority items from taking over playback. Show the scheduler's
  forecast on the dashboard and preserve disabled status when duplicating.
- Make **Play now** work during clock scenes, including with no enabled
  modules. Discard outdated asset loads when playback or sleep changes,
  including a skip while a GIF is loading.
- Keep live data current outside playlist playback, show Bitcoin price
  trends correctly and use consistent sample block and fee data in previews.
- Preserve exact GIF cut and loop boundaries, fit very thin images and
  keep the library available if an asset file is malformed.
- Apply optional temporal dithering to still content while awake.
- Avoid duplicate brightness commands on reconnect. The Uno parser also
  recovers from a stray `P` immediately before a packet.

### Upgrade

- Connect is off by default. With Connect configured, retain the private
  `data/connect/identity.pem` alongside the database in protected backups.
- The existing Uno firmware works with this version. Flash the updated sketch
  to get the packet recovery fix.

## [0.6.0] - 2026-12-11

### Added

- Change the web password from **Advanced → Web password**. The current
  password is required, the new one is stored as a bcrypt hash, and all web
  sessions are signed out after the change.
- A shorter GitHub README with a new banner, real LED scene previews and a
  dashboard screenshot.

### Upgrade

- Existing custom `.env` credentials continue to work until the first web
  password change. After that, the application's database holds the active
  password hash. Include the database in backups.
- See [changing the web password](docs/setup-and-operation.md#changing-the-web-password)
  for recovery and rollback instructions.

## [0.5.1] - 2026-12-11

### Fixed

- Keep the login form inside its card on phones, tablets and desktops.
- Restore login with existing bcrypt password hashes. Reject blank and previous
  example web credentials, including sessions signed with a previous example
  key.
- Reject direct messages, pixel drawing and diagnostic patterns during sleep so
  they cannot be queued for wake-up.
- Save playlist activation independently of other module settings, and clear
  stale playback progress when the last active module is disabled.
- Show brightness as saved only after the server acknowledges the change.
- Load saved LED mapping without rewriting it, and save mapping changes
  atomically so a failed write preserves the previous mapping.
- Allow the Python test suite to run with either standard discovery command.

### Upgrade

- Before upgrading from an example `.env`, set a unique `ADMIN_PASSWORD` and
  generate a `SECRET_KEY` with `openssl rand -hex 32`. Install the updated
  requirements. Custom web credentials, display schedules and saved content
  carry over; the Uno firmware does not need an update.

## [0.5.0] - 2026-11-08

### Clocks

- Sub-pixel motion for seconds indicators, runners, satellites, sand and sparks
  in the existing scenes; continuous minute progress bars.
- Six digit change styles (roll, split-flap, drop, fade, decode, morph) with a
  per-scene default and a global `digit_transition` override; animated seconds.
- Legible split-flap Flip Clock, alternating Roman hours/minutes, calm Block
  Time digits, fading binary bits.
- New scenes: Newton's Cradle, Live Sky, Nixie Tubes, Weather Clock, Aquarium.
- Glowing fireworks with gravity and smoother hourly ceremonies.

### Web interface redesign

- New design system for all pages (dark diagnostics pages included), round-LED
  live preview with slot progress, mobile tab bar and "More" sheet.
- Home as control centre: now playing, *Next* (`POST /api/display/skip`), live
  tiles with freshness, up-next list.
- Compact playlist rows with instant *Active* switch and on-demand save bar.
- Clock page in tabs with a two-handle sleep timeline, "New" badges and
  "Add new views".
- 24-hour time fields (`en-GB`), consistent English labels, formatted values.

### Removed

- Unrouted legacy pages `index.html` and `modules.html` and the classic clock
  module editor in the playlist (clocks live on the Clock page).

### Compatibility

- Saved modules, schedules, scene selections, assets and mapping are unchanged.
  New clock views are only added to the rotation on request.
- Uno firmware unchanged.

## [0.4.0] - 2026-11-07

### New

- Perceptual LED output stage on the Pi: gamma correction (`LED_GAMMA`, default
  2.2) that replicates the Uno's brightness scaling exactly, keeps dim pixels
  visible at low brightness and optionally dithers (`LED_TEMPORAL_DITHER`).
  No firmware change; `LED_GAMMA=1.0` restores the previous output.
- Shared effects toolkit (`fx.py`): linear-light float canvas, anti-aliased
  sub-pixel drawing, OKLab gradients, easing and deterministic noise.
- Nine eased module transitions: fade and dissolve (reworked), sub-pixel slide,
  push left/right, soft wipe, iris, pixel morph and glitch.
- Eight new animations: Aurora, Water Ripple, Fireflies, Sine Ribbons,
  Synthwave, Embers, Game of Life and Starfield; new palettes and `auto`.
- Time-Stage clocks: odometer-style digit roll at each minute and a softly
  breathing colon.
- Weather-Stage redesign: full-width weather scene, then a clear card with an
  animated icon and a colour-coded value (temperature scale, comfort and
  humidity colours), trend arrow and amber stale marker.
- `scripts/preview-animations.py` renders offline GIFs and contact sheets.

### Improved

- All seven existing animations reworked for smooth sub-pixel motion and
  softer edges.
- Cross-fades mix in linear light; dissolve uses an even Bayer order instead of
  visible diagonals; the slide no longer jumps in eight hard steps.

### Compatibility

- Saved modules, schedules, assets and mapping are unchanged. Existing palettes
  and transition names remain valid; new animation modules default to `auto`.
- Uno firmware unchanged.

## [0.3.0] - 2026-10-18

### Fixed

- Daily sleep settings and temporary overrides now have separate persistence.
  Saving or importing settings cannot revive, cancel, or replace a manual exception.
- Expired overrides resolve to automatic mode consistently in the API and renderer.
  Legacy exceptions without a deadline are ignored rather than renewed after reload.
- Sleep sliders update only their own time field. Adjusting the other slider cannot
  round an exact-minute entry. Sliders use five-minute steps with visible values.
- Saves verify the server acknowledgement and read back the stored sleep times.
  Mismatches are reported as errors; stale browser tabs are rejected with HTTP 409.
- Sleep status shows the effective policy, deadline, and timezone. Long daily sleep
  periods show their duration and require confirmation before saving.
- Bounded transition history and journal entries make policy changes traceable.

### Added

- Running server version in the shared navigation and passive `GET /api/version`.
- Sleep regression tests for save/reload, stale tabs, exact-minute inputs,
  acknowledgement mismatches, restarts, DST, and immediate brightness restoration.
- English documentation, interface, comments, and release conventions. Existing
  saved user names/content, schedules, modules, assets, and mapping are preserved.

### Deployment

- Separate Raspberry Pi deployment with a private data backup and rollback path.
- Uno firmware unchanged. No system reboot required.

## [0.2.1] - 2026-10-15

### New

- Five normal time stage views: Orbital Station, Pixel Greenhouse,
  Neon subway, lighthouse and clockwork factory.
- Second animations follow the actual time instead of the display duration;
  all 60 second states are distinct. Small local accents mark minute boundaries.
- Fixed, high-contrast HH:MM number field without overlap or flashing.
- Time stage with a total of 25 normal views, browser/LED previews and
  updated static gallery with 35 examples.

### Preservation and testing

- Existing scene selection, profiles, events, sleep mode, modules and assets
  remain unchanged. New views can be specifically added to the rotation.
- 243 local tests (optional weather metrics test skipped), 242 Pi tests as well
  Mobile browser and gallery checks successful.
- Current Pi status set up as a permanent systemd autostart; no
  Firmware change and no reboot required for release.

## [0.2.0] - 2026-10-14

### New

- Pixel Studio with GIF/PNG import, animation editor, variants and playlist management.
- Shorten GIFs by frame number or time range before import or in the editor;
  Thin frames in time, check selections in advance and undo changes.
- Import preparation for up to 4096 source frames; finished assets up to 512 frames.
- Three GIF playback modes: maximum duration, one full playthrough and
  Time limit with subsequent loop completion; Speed taken into account in the duration calculation.
- Time stage with 20 clock views, events, independent scheduling,
  Sleep mode and offline calculated sun/moon ceremonies.
- Bitcoin stage with ten styles, seven fair rotating info and block ceremonies.
- Weather Stage with four styles for Outdoor, Indoor, Humidity and Current Weather;
  Sun/moon/clouds/rain/snow/fog and muted thunderstorm motifs.
- Open Meteo weather code, day/night, precipitation and wind from a common query;
  Separate updates for external and sensor data as well as trends from real measured values.
- Compact mobile settings, collapsible persistent header and direct
  LED previews with unsaved options, no overlay dialog.
- Shared preview slot with replacement instead of queue and continuation
  paused performances without using up regular rotation slots.

### Corrected

- GIF display duration defaults to a true maximum duration instead of silent
  Extension to the next loop boundary; also applies to “Now”.
- Bitcoin and weather ideas use a unified automatic
  Duration calculation, without additional playlist minimum duration.
- No new old information labeling between reading phases.
- Fresh indoor measurements can no longer mark outdated outdoor data as fresh.
- Sleep protection also applies to previews; simulated data remains exclusively in the browser.

### Operation and testing

- Reworked data path for around 30 FPS, Uno firmware v3 and persistent brightness.
- Hardware-free API, renderer, controller, data, firmware and browser testing.
- Separate Pi installations with backup; Preserve existing settings and assets.
- Current Pi testing: 236 tests successful, local testing: 237 tests successful.
- Note: Indoor values ​​require valid DHT measurements. The sensor used reports
  currently reading error; missing values ​​appear correctly as `--`. Open-Meteo delivers
  Model-based conditions, no weather observation directly on the device.

## [0.1.0] - 2026-07-09

### Status

- First working version of the project marked as stable.
- Suitable as a return point before the next feature and UI improvements.

### Included

- FastAPI web interface to control the 32x8 pixel display.
- Modular rendering with clock, textbox, bitmap, weather and BTC modules.
- Debug, mapping and preview tools for panel setup and troubleshooting.
- USB serial transport to the Arduino UNO R3 including frame ACK support.
- Raspberry Pi systemd services, health check and autostart help.
- Project documentation for setup, hardware mapping, API, modules and roadmap.

### Note

This release is intentionally intended to be a visible GitHub snapshot. For permanent marking, a Git tag `v0.1.0` should also be set to this status after the merge.
