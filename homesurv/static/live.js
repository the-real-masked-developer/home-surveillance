(() => {
  const $ = (id) => document.getElementById(id);
  const img = $('stream');
  const streamUrl = img.getAttribute('src');

  function api(path, body) {
    return fetch(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': window.CSRF},
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
    }).then((r) => {
      if (r.status === 401) { location.href = '/login?next=/live'; throw new Error('401'); }
      return r.json();
    });
  }

  function restartStream() {
    img.src = streamUrl + '?t=' + Date.now();
  }

  async function refresh() {
    try {
      const s = await api('/api/status');
      $('armed').checked = s.armed;
      $('armed-text').textContent = s.armed ? 'Activée' : 'Désactivée';
      $('armed-text').className = 'value ' + (s.armed ? 'on' : 'off');
      $('last').textContent = s.last_motion || '—';
      $('motion').textContent = s.armed ? s.motion.toFixed(1) + ' %' : '—';
      $('fps').textContent = s.fps;
      $('b-rec').hidden = !s.recording;
      $('offline').hidden = s.camera_ok;
    } catch (e) { /* network hiccup: retry on next tick */ }
  }

  $('armed').addEventListener('change', async (e) => {
    await api('/api/arm', {armed: e.target.checked});
    refresh();
  });

  $('test-notif').addEventListener('click', async () => {
    const r = await api('/api/test-notification', {});
    $('msg').textContent = r.ok ? 'Notification envoyée ✔' : (r.error || 'Erreur');
    setTimeout(() => ($('msg').textContent = ''), 4000);
  });

  // MJPEG streams stop when Safari goes to background: reconnect when visible again.
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') { restartStream(); refresh(); }
  });
  img.addEventListener('error', () => setTimeout(restartStream, 2000));

  refresh();
  setInterval(refresh, 2000);
})();
