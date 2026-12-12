(() => {
  'use strict';
  if (!window.PixelDock) return;

  const endpoint = '/api/admin/integrations';
  const enabled = document.getElementById('connectEnabled');
  const blackout = document.getElementById('connectBlackout');
  const refresh = document.getElementById('refreshConnect');
  const devices = document.getElementById('connectDevices');
  const message = document.getElementById('connectStatus');
  let saved;

  function showDevices(data) {
    saved = data;
    enabled.checked = data.enabled;
    blackout.checked = data.blackout;
    document.getElementById('connectAddress').textContent = data.url
      ? `Local HTTPS · ${data.url}` : 'HTTPS listener unavailable. See setup below.';
    devices.replaceChildren();
    for (const device of data.devices) {
      const row = document.createElement('div'), info = document.createElement('div');
      row.className = 'mini-item'; info.className = 'grow';
      const name = document.createElement('strong'), detail = document.createElement('small');
      name.textContent = device.name;
      const date = stamp => new Date(stamp * 1000).toLocaleString('en-GB');
      detail.textContent = `Last activity: ${date(device.last_seen)}${device.active_until ? ` · Cinema until ${date(device.active_until)}` : ''}`;
      info.append(name, document.createElement('br'), detail);
      const revoke = document.createElement('button');
      revoke.type = 'button'; revoke.className = 'danger'; revoke.textContent = 'Revoke';
      revoke.onclick = () => {
        if (confirm(`Revoke ${device.name}? Its Cinema request will end immediately.`)) {
          update('DELETE', `/${device.id}`);
        }
      };
      row.append(info, revoke);
      devices.append(row);
    }
    if (data.enabled && !data.devices.length) devices.textContent = 'No paired devices yet.';
  }

  async function update(method = 'GET', suffix = '') {
    refresh.disabled = enabled.disabled = blackout.disabled = true;
    devices.querySelectorAll('button').forEach(button => { button.disabled = true; });
    message.textContent = method === 'GET' ? 'Loading…' : 'Saving…';
    try {
      const body = method === 'PUT' ? JSON.stringify({enabled:enabled.checked, blackout:blackout.checked}) : undefined;
      showDevices(await window.PixelDock.api(endpoint + suffix, {method, body}));
      message.textContent = method === 'GET' ? '' : method === 'DELETE' ? 'Device revoked.' : 'Saved.';
    } catch (error) {
      if (saved) showDevices(saved);
      message.textContent = error.message;
    } finally {
      refresh.disabled = false;
      enabled.disabled = !saved?.url && !saved?.enabled;
      blackout.disabled = !saved?.url;
    }
  }
  refresh.onclick = () => update();
  enabled.onchange = () => {
    if (!enabled.checked && !confirm('Disable Cinema and end all Cinema requests? Paired devices will be kept.')) {
      enabled.checked = true;
      return;
    }
    update('PUT');
  };
  blackout.onchange = () => update('PUT');
  update();

  const form = document.getElementById('changePassword');
  const current = document.getElementById('currentPassword');
  const next = document.getElementById('newPassword');
  const confirmation = document.getElementById('confirmPassword');
  const feedback = document.getElementById('passwordStatus');
  const button = form.querySelector('button[type="submit"]');

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (button.disabled) return;
    if (next.value !== confirmation.value) {
      feedback.textContent = 'The new passwords do not match.';
      confirmation.focus();
      return;
    }

    button.disabled = true;
    feedback.textContent = 'Changing password…';
    try {
      await window.PixelDock.api('/api/auth/password', {
        method: 'POST',
        body: JSON.stringify({ current_password:current.value, new_password:next.value }),
      });
      form.reset();
      localStorage.removeItem('token');
      location.replace('/login?password=changed');
    } catch (error) {
      feedback.textContent = error.message;
      button.disabled = false;
    }
  });
})();
