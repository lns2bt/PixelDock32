# PixelDock Connect

Connect lets a paired device put PixelDock32 to sleep during a film. It is
disabled by default. The separate HTTPS listener serves only pairing and
Cinema control. For the client contract see [omarchy-hue](omarchy-hue.md).

## Set up the Pi

Use the PixelDock32 service account, working directory and `.env` on the Pi
or over trusted SSH. Use one PixelDock32 worker. Reserve the Pi's LAN address
in DHCP and use its actual IPv4 prefix; only peers on that subnet are accepted.

1. Set these values in `.env`, substituting the Pi’s own address:

   ```dotenv
   CONNECT_BIND=192.168.1.23/24
   CONNECT_PORT=8443
   ```

2. Run `.venv/bin/python -m app.connect init` once. It creates a private
   self-signed TLS identity and refuses to overwrite an existing one.
   Restart PixelDock32, then open **Advanced → Integrations** and enable
   **Cinema integration**. Choose **Completely dark** (default) or turn it
   off to use the normal dim night clock.
3. Run `.venv/bin/python -m app.connect pair "Omarchy Hue"`. The terminal
   shows the URL, certificate fingerprint and a five-minute, single-use code.
   Verify the fingerprint in the panel **before** sending the code. A new
   code cancels the previous one. Refresh **Integrations** to see paired devices.
4. Start and stop Cinema from the paired client. Stopping Cinema releases only
   that device's request. A lost stop request expires four hours after the last
   renewal.

## Override Cinema on PixelDock32

Use the moon button in the header or **Time-Stage → Wake up** to wake the
display without stopping Cinema on the paired device. Manual wake and sleep
take priority over Cinema, including renewals, until the next schedule change
or the selected duration ends. Select **Automatic** to end the override early.
PixelDock32 then follows any active Cinema request, otherwise the daily schedule.

## Access and recovery

- Connect requires TLS 1.2 or newer. It binds to the specified private IP,
  ignores forwarding headers and limits requests to 30/minute per IP and
  120/minute overall. Do not port-forward it or proxy it through the web UI.
- The normal web server is separate. Connect does not encrypt or close the
  existing HTTP port. To expose **only** Cinema on the LAN, bind the web
  server to `127.0.0.1` (`uvicorn ... --host 127.0.0.1`), restrict any other
  web proxy, and administer through an SSH tunnel, for example
  `ssh -L 18000:127.0.0.1:8000 pi@192.168.1.23` → `http://127.0.0.1:18000`.
- **Revoke** removes a device and its request immediately. Disabling the
  integration clears all requests and pending codes but keeps paired devices.
  To close the listener too, clear `CONNECT_BIND` and restart the service.
- The database stores only SHA-256 digests of random codes and device keys,
  plus labels, activity and deadlines. Back it up with `data/connect/identity.pem`
  (or `CONNECT_DIRECTORY/identity.pem`, mode `0600`). Keep that private file
  on the Pi. Confirm a pin with `.venv/bin/python -m app.connect fingerprint`.
  If the private key is lost or compromised, revoke devices, provision a fresh
  identity, restart, verify the new pin and pair again.
