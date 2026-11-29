(() => {
  'use strict';
  const players = [...document.querySelectorAll('.project-video-player')];
  if (!players.length) return;
  const english = document.documentElement.lang === 'en';
  const toggle = document.getElementById('language-toggle');
  const storageKey = 'cs550-project-video-view-v1';
  let restored = {};
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    sessionStorage.removeItem(storageKey);
    if (saved && saved.target === location.pathname && Date.now() - saved.created < 300000) {
      restored = saved.videos || {};
    }
  } catch { /* Native playback remains available without browser storage. */ }

  const states = [];
  players.forEach((player, index) => {
    const video = player.querySelector('video');
    const controls = player.querySelector('.project-video-controls');
    const frameControls = player.querySelector('.project-frame-controls');
    const position = player.querySelector('.project-frame-position');
    const range = player.querySelector('.project-frame-range');
    const previous = player.querySelector('[data-video-frame-step="-1"]');
    const following = player.querySelector('[data-video-frame-step="1"]');
    const modes = [...player.querySelectorAll('[data-video-mode]')];
    const fps = Number(player.dataset.videoFrameRate);
    const source = video.getAttribute('src') || video.querySelector('source')?.getAttribute('src');
    const saved = restored[source];
    let restoreTime = saved?.time;
    let mode = 'playback';
    let frame = 0;
    let pendingFrame = null;
    let loading = false;
    let failed = false;
    if (!video.id) {
      let id = 'project-video-' + (index + 1);
      while (document.getElementById(id)) id += '-clip';
      video.id = id;
    }
    frameControls.id = video.id + '-frame-controls';
    range.id = video.id + '-frame-range';
    position.id = video.id + '-frame-position';
    range.setAttribute('aria-describedby', position.id);
    modes.forEach(button => button.setAttribute('aria-controls', video.id + ' ' + frameControls.id));
    previous.setAttribute('aria-controls', video.id);
    following.setAttribute('aria-controls', video.id);
    controls.hidden = false;

    function frameCount() {
      if (video.readyState < 1 || !Number.isFinite(video.duration) || video.duration <= 0) return 0;
      return Math.max(1, Math.round(video.duration * fps));
    }
    function update() {
      const count = frameCount();
      if (count && pendingFrame === null) {
        frame = Math.min(count - 1, Math.max(0, Math.floor(video.currentTime * fps + 0.00001)));
      }
      range.max = String(Math.max(0, count - 1));
      range.value = String(frame);
      range.disabled = !count || failed;
      previous.disabled = !count || failed || frame === 0;
      following.disabled = !count || failed || frame >= count - 1;
      if (failed) position.textContent = english ? 'Video could not be loaded.' : '视频加载失败。';
      else if (count) position.textContent = (english ? 'Video frame ' : '视频帧 ') + frame + ' / ' + (count - 1);
      else position.textContent = english ? 'Loading frame information…' : '正在读取视频帧信息…';
    }
    function loadMetadata() {
      if (video.readyState >= 1 || loading || failed) return;
      loading = true;
      video.preload = 'metadata';
      video.load();
    }
    function setMode(next) {
      mode = next;
      player.dataset.videoViewMode = mode;
      frameControls.hidden = mode !== 'frames';
      video.controls = mode !== 'frames';
      modes.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.videoMode === mode)));
      if (mode === 'frames') {
        video.pause();
        failed = false;
        loadMetadata();
      }
      update();
      // Reveal the complete player once when the reader changes viewing mode.
      // Metadata and individual frame seeks must never move the reading position.
      if (mode === 'frames' && player.contains(document.activeElement)) {
        player.scrollIntoView({block: 'start', behavior: 'instant'});
      }
    }
    function seekFrame(target) {
      const count = frameCount();
      if (!count || failed) return;
      video.pause();
      frame = Math.min(count - 1, Math.max(0, target));
      pendingFrame = frame;
      video.setAttribute('aria-busy', 'true');
      // Seek inside a frame so rounding at a timestamp boundary cannot show its predecessor.
      const time = Math.min((frame + 0.5) / fps, video.duration - 0.00001);
      video.currentTime = time;
      update();
    }
    modes.forEach(button => button.addEventListener('click', () => setMode(button.dataset.videoMode)));
    previous.addEventListener('click', () => seekFrame(frame - 1));
    following.addEventListener('click', () => seekFrame(frame + 1));
    range.addEventListener('input', () => seekFrame(Number(range.value)));
    function metadataReady() {
      loading = false;
      if (Number.isFinite(restoreTime)) {
        video.pause();
        video.currentTime = Math.min(Math.max(0, restoreTime), Math.max(0, video.duration - 0.00001));
        restoreTime = null;
      }
      update();
    }
    video.addEventListener('loadedmetadata', metadataReady);
    video.addEventListener('seeked', () => {
      if (video.seeking) return;
      if (pendingFrame !== null && Math.floor(video.currentTime * fps + 0.00001) !== pendingFrame) return;
      pendingFrame = null;
      video.setAttribute('aria-busy', 'false');
      update();
    });
    video.addEventListener('seeking', () => video.setAttribute('aria-busy', 'true'));
    video.addEventListener('timeupdate', update);
    video.addEventListener('ended', update);
    video.addEventListener('play', () => {
      if (mode === 'frames') setMode('playback');
    });
    video.addEventListener('error', () => {
      failed = true;
      loading = false;
      pendingFrame = null;
      video.setAttribute('aria-busy', 'false');
      update();
    });
    states.push({
      source,
      capture: () => ({mode, time: video.currentTime}),
    });
    if (saved) {
      setMode(saved.mode === 'frames' ? 'frames' : 'playback');
      if (video.readyState >= 1) metadataReady();
      else if (saved.time > 0) loadMetadata();
    } else update();
  });
  toggle?.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    try {
      const videos = Object.fromEntries(states.map(state => [state.source, state.capture()])
        .filter(([, state]) => state.mode === 'frames' || state.time > 0));
      sessionStorage.setItem(storageKey, JSON.stringify({
        target: new URL(toggle.href, location.href).pathname,
        created: Date.now(),
        videos,
      }));
    } catch { /* Viewing controls keep working without optional language-switch storage. */ }
  });
})();
