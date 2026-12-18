const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

function refreshNotifications() {
  fetch('/api/notifications/count', { headers: { 'Accept': 'application/json' } })
    .then(response => response.ok ? response.json() : null)
    .then(data => {
      if (!data) return;
      document.querySelectorAll('.sidebar a[href$="/messages"] .count').forEach(el => {
        el.textContent = data.messages;
        el.hidden = data.messages === 0;
      });
    })
    .catch(() => {});
}

if (csrfToken) setInterval(refreshNotifications, 30000);

window.confirmAction = message => window.confirm(message || 'Are you sure?');
