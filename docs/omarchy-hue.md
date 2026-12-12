# omarchy-hue → PixelDock32 Cinema (v1)

Optional client integration. [Set up Connect on the Pi](connect.md) first.
The panel needs only the Pi’s IPv4 address, HTTPS port (default `8443`),
SHA-256 certificate pin and a one-time pairing code. No PixelDock login.

## Pair once

1. Follow `hue.py`’s `PinnedConnection` pattern with a separate port, pin and
   credentials. Compare SHA-256 of the **DER leaf certificate** (lowercase hex)
   with the Pi terminal on the **same TLS socket before sending any secret**.
   On mismatch stop; never auto-trust a changed pin, follow redirects or use HTTP.
2. `POST /api/integrations/v1/pair` with `{"code":"<single-use code>"}` →
   `200 {"token":"pd32_..."}`. Code lifetime: five minutes. Both endpoints
   require `Content-Type: application/json`.
3. Store the token and pin separately from Hue credentials (`0600`, scoped to
   the bridge). Never put secrets in URLs, process arguments, logs or IPC status.

## Follow Cinema

```http
PUT /api/integrations/v1/cinema HTTP/1.1
Host: 192.168.1.23:8443
Authorization: Bearer pd32_…
Content-Type: application/json

{"active":true}
```

- After `update_cinema()` confirms `phase == "active"`, send `true`. Renew
  every **30 minutes** while active, including with the panel closed. Use a
  persistent shell timer; `hue.py` is a short-lived helper.
- On Restore/Stop (`off`) send `{"active":false}`. Reconcile on shell restart.
  Ignore intermediate phases. Serialize requests so an old retry cannot undo
  a newer change. Cover both panel and keyboard actions.
- `200 {"ok":true,"active":true}` confirms **this device’s request**. Repeating
  `true` resets the four-hour expiry. `false` releases only this device; the
  response echoes `false` even if the night schedule keeps the display asleep.
  Manual sleep and wake on PixelDock32 take priority over all Cinema requests,
  including renewals. Keep syncing the desired state as usual.
- Keep Hue independent: short timeout, non-blocking warning, retry only the
  latest desired state with backoff. `401` invalid/disabled/revoked; `403`
  outside LAN; `422` invalid JSON fields; `429` respect `Retry-After`.
  No status endpoint: show the last acknowledgement, not assumed LED state.
