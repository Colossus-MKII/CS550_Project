(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const en = document.documentElement.lang === 'en';
  const t = (zh, english) => en ? english : zh;
  // Each saved tile has its own 32-pixel title strip above the source image.
  function paint(layer, clip, rowCount, marks) {
    const rowHeight = clip.height + 32;
    const scale = Math.min(layer.clientWidth / (2 * clip.width), layer.clientHeight / (rowCount * rowHeight));
    layer.replaceChildren();
    if (!scale) return;
    const left = (layer.clientWidth - 2 * clip.width * scale) / 2;
    const top = (layer.clientHeight - rowCount * rowHeight * scale) / 2;
    for (const {method, label, box} of marks) {
      if (!box) continue;
      const col = method === 'GT' ? 1 : 0;
      const row = {GT: 0, A0: 1, B0: 2}[method];
      const tileLeft = left + col * clip.width * scale;
      const tileTop = top + row * rowHeight * scale;
      const x = tileLeft + box[0] * scale;
      const y = tileTop + (32 + box[1]) * scale;
      const outline = document.createElement('span');
      const tag = document.createElement('span');
      outline.className = 'identity-box identity-' + method.toLowerCase();
      tag.className = 'identity-tag identity-' + method.toLowerCase();
      Object.assign(outline.style, {left:x+'px', top:y+'px', width:(box[2]-box[0])*scale+'px', height:(box[3]-box[1])*scale+'px'});
      tag.textContent = label;
      layer.append(outline, tag);
      tag.style.left = Math.max(tileLeft, Math.min(x, tileLeft + clip.width * scale - tag.offsetWidth)) + 'px';
      tag.style.top = Math.max(tileTop, y - tag.offsetHeight - 1) + 'px';
    }
  }

  const opener = el('opening-id-data');
  if (opener) {
    const dog = JSON.parse(opener.textContent);
    const film = el('opening-film'), layer = el('opening-id-layer');
    let step = 0;
    function draw() {
      paint(layer, dog, 1, [{method:'GT', label:t('狗','Dog') + ' · GT #' + dog.id, box:dog.boxes[step]}]);
    }
    function sync(time) {
      step = Math.min(dog.boxes.length - 1, Math.max(0, Math.floor(time * 5 + .00001)));
      draw();
    }
    if (film.requestVideoFrameCallback) {
      function watch(now, info) {sync(info.mediaTime); film.requestVideoFrameCallback(watch);}
      film.requestVideoFrameCallback(watch);
    } else film.addEventListener('timeupdate', () => sync(film.currentTime));
    film.addEventListener('seeked', () => sync(film.currentTime));
    new ResizeObserver(draw).observe(layer);
    draw();
    return;
  }

  const bench = el('baseline-workbench'), select = el('baseline-id-target'), layer = el('baseline-id-layer');
  const geometry = JSON.parse(el('baseline-id-boxes').textContent);
  const names = {dog:'狗', person:'人', horse:'马', cat:'猫', car:'汽车'};
  const full = el('baseline-id-fullscreen');
  const player = el('baseline-id-player');
  if (document.fullscreenEnabled || player.showPopover) {
    full.hidden = false;
    const film = el('baseline-video');
    film.controlsList?.add('nofullscreen');
    function fullLabel() {
      const expanded = document.fullscreenElement === player || player.hasAttribute('popover');
      full.textContent = expanded ? t('退出全屏', 'Exit fullscreen') : t('全屏对照','Fullscreen comparison');
      full.setAttribute('aria-pressed',String(expanded));
    }
    function closeExpanded() {
      player.hidePopover();
      player.removeAttribute('popover');
      fullLabel();
      full.focus({preventScroll:true});
    }
    full.addEventListener('click', async () => {
      if (player.hasAttribute('popover')) return closeExpanded();
      if (document.fullscreenElement === player) return document.exitFullscreen();
      if (document.fullscreenEnabled) {
        try {await player.requestFullscreen(); return;} catch { /* An embedded browser may allow expansion only inside its tab. */ }
      }
      if (player.showPopover) {
        player.setAttribute('popover','manual');
        player.showPopover();
        fullLabel();
        full.focus({preventScroll:true});
      } else {
        film.controlsList?.remove('nofullscreen');
        full.hidden = true;
      }
    });
    document.addEventListener('fullscreenchange', fullLabel);
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && player.hasAttribute('popover')) closeExpanded();
    });
  }
  let lastClip, video, f;
  function sync() {
    const clipId = bench.dataset.video, clip = geometry[clipId];
    if (!video || !clip) return;
    if (clipId !== lastClip) {
      const targets = new Map();
      for (const frame of video.A0) for (const target of frame.targets) targets.set(String(target.gt_id), target.category);
      select.replaceChildren(new Option(t('关闭高亮','Hide highlight'), 'off'));
      for (const [id, category] of targets) select.add(new Option((en ? category : names[category] || category) + ' · GT #' + id, id));
      const initial = video.A0[f].targets.find(v => v.category === video.focus) || video.A0[f].targets[0];
      const saved = new URLSearchParams(location.search).get('idTarget')?.split('.');
      select.value = saved?.[0] === clipId && (saved[1] === 'off' || targets.has(saved[1])) ? saved[1] : String(initial?.gt_id ?? targets.keys().next().value ?? 'off');
      lastClip = clipId;
      rememberTarget();
    }
    const id = select.value, boxes = clip.frames[f];
    const marks = [], readouts = [];
    if (id !== 'off') {
      if (boxes.GT[id]) {
        marks.push({method:'GT', label:'GT #' + id, box:boxes.GT[id]});
        for (const [method, name] of [['A0','ByteTrack'], ['B0','SAM']]) {
          const target = video[method][f].targets.find(target => String(target.gt_id) === id);
          const prediction = target?.matched_prediction_id;
          if (prediction != null) marks.push({method, label:method + ' #' + prediction, box:boxes[method][prediction]});
          readouts.push(name + ' ' + (prediction == null ? t('未匹配','unmatched') : '#' + prediction));
        }
      } else readouts.push(t('此帧标注不可见','Target not visible in this frame'));
    }
    el('baseline-id-readout').textContent = readouts.join(' · ');
    paint(layer, clip, 3, marks);
    for (const button of bench.querySelectorAll('[data-pick-gt]')) button.setAttribute('aria-pressed',String(button.dataset.pickGt === id));
  }
  function rememberTarget() {
    const params = new URLSearchParams(location.search);
    params.set('idTarget', bench.dataset.video + '.' + select.value);
    el('language-toggle').search = params.toString();
    try {history.replaceState(null,'','?' + params + location.hash);} catch { /* Standalone file viewing. */ }
  }
  function pick() {
    rememberTarget();
    sync();
  }
  select.addEventListener('change', pick);
  el('diagnostic-rows').addEventListener('click', event => {
    const button = event.target.closest('[data-pick-gt]');
    if (!button) return;
    el('baseline-video').pause();
    select.value = button.dataset.pickGt;
    pick();
  });
  bench.addEventListener('cs550-frame-ready', event => {
    video = event.detail.video;
    f = event.detail.frame;
    sync();
  });
  new ResizeObserver(sync).observe(layer);
})();
