document.querySelectorAll('.refresh-btn').forEach((btn) => {
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    btn.textContent = '…';
    try {
      await fetch(`/api/servers/${btn.dataset.id}/refresh`, { method: 'POST' });
    } finally {
      location.reload();
    }
  });
});

const refreshAll = document.getElementById('refresh-all');
if (refreshAll) {
  refreshAll.addEventListener('click', async () => {
    refreshAll.disabled = true;
    refreshAll.textContent = 'Refreshing…';
    try {
      await fetch('/api/servers/poll-all', { method: 'POST' });
    } finally {
      location.reload();
    }
  });
}
