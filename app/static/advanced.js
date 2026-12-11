(() => {
  'use strict';
  if (!window.PixelDock) return;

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
