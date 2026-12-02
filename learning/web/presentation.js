(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const en = document.documentElement.lang === 'en';
  const slides = [...document.querySelectorAll('.talk-slide')];
  const select = get('jump-slide'), lang = get('language-toggle');
  const themeKey = 'cs550-learning-handbook-v2';
  let preferences = {};
  const audience = document.documentElement.classList.contains('audience-view');
  let presenter;
  try { preferences = JSON.parse(localStorage.getItem(themeKey)) || {}; } catch {}
  function setTheme(light) {
    document.documentElement.dataset.theme = light ? 'light' : 'dark';
    get('theme-toggle').textContent = light ? (en ? 'Dark' : '深色') : (en ? 'Light' : '浅色');
    presenter?.publish();
  }
  setTheme(preferences.theme === 'light');
  get('theme-toggle').onclick = () => {
    setTheme(document.documentElement.dataset.theme !== 'light');
    try {
      preferences = JSON.parse(localStorage.getItem(themeKey)) || {};
      localStorage.setItem(themeKey, JSON.stringify({...preferences, theme: document.documentElement.dataset.theme}));
    } catch {}
  };

  let index = -1;
  const players = new Map();
  const t = (zh, english) => en ? english : zh;
  function syncLink(slide) {
    if (slide !== slides[index]) return;
    const player = players.get(slide.id);
    lang.search = player ? player.params().toString() : '';
  }
  function display(focus = false) {
    const next = Math.max(0, slides.findIndex(s => '#' + s.id === location.hash));
    if (next === index) return;
    if (index >= 0) players.get(slides[index].id)?.leave();
    index = next;
    slides.forEach((s, i) => s.hidden = i !== index);
    const slide = slides[index];
    select.value = slide.id;
    lang.hash = slide.id;
    players.get(slide.id)?.refresh();
    syncLink(slide);
    document.querySelector('.skip-link').href = '#' + slide.id;
    get('prev-slide').disabled = index === 0;
    get('next-slide').disabled = index === slides.length - 1;
    get('slide-count').textContent = (index + 1) + ' / ' + slides.length;
    if (focus) {
      const heading = slide.querySelector('h2');
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
    }
    window.scrollTo({top:0, behavior:'instant'});
    presenter?.slideChanged();
  }
  function go(next) {
    if (next < 0 || next >= slides.length || next === index) return;
    if (audience && window.opener) {
      presenter.requestSlide(slides[next].id);
      return;
    }
    const target = new URL(location.href);
    target.searchParams.delete('frame');
    target.searchParams.delete('step');
    target.searchParams.delete('target');
    target.searchParams.delete('view');
    target.hash = slides[next].id;
    history.pushState(null, '', target);
    display(true);
  }
  window.addEventListener('popstate', () => display(true));
  window.addEventListener('hashchange', () => display(true));
  select.onchange = () => go(select.selectedIndex);
  get('prev-slide').onclick = () => go(index - 1);
  get('next-slide').onclick = () => go(index + 1);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && players.get(slides[index].id)?.restore()) return;
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.target.closest('select, input, textarea, video, [contenteditable=true]')) return;
    const destinations = {ArrowRight:index+1, PageDown:index+1, ArrowLeft:index-1, PageUp:index-1, Home:0, End:slides.length-1};
    if (Object.hasOwn(destinations,e.key)) { e.preventDefault(); go(destinations[e.key]); }
  });
  get('print-talk').onclick = () => window.print();
  const full = get('full-talk');
  if (!document.fullscreenEnabled) full.hidden = true;
  full.onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { full.hidden = true; }
  };
  document.addEventListener('fullscreenchange', () => {
    full.textContent = document.fullscreenElement ? (en ? 'Exit fullscreen' : '退出全屏') : (en ? 'Fullscreen' : '全屏');
  });


  const clip = JSON.parse(get('dog-clip-data').textContent);
  const cat = JSON.parse(get('cat-clip-data').textContent);
  const events = JSON.parse(get('case-readout').textContent);
  const pair = get('dog-pair').getContext('2d');
  const targetSelect = get('dog-target');
  const marks = new Map();

  // Position readable labels in screen pixels, even when the projector or the player is resized.
  function marker(layer, key, col, box, label, missing, header = 0, geometry = clip, columns = 2) {
    if (!marks.has(key)) {
      const rect = document.createElement('i'), tag = document.createElement('span');
      rect.className = 'identity-box identity-'+key;
      tag.className = 'identity-tag identity-'+key;
      layer.append(rect, tag);
      marks.set(key, {rect,tag});
    }
    const {rect,tag} = marks.get(key);
    rect.hidden = tag.hidden = !box;
    if (!box) return;
    const w = layer.clientWidth / columns, h = layer.clientHeight;
    const sx = w/geometry.width, sy = h/(geometry.height+header);
    const x = w*col + sx*box[0], y = sy*(box[1]+header);
    Object.assign(rect.style,{left:x+'px',top:y+'px',width:(box[2]-box[0])*sx+'px',height:(box[3]-box[1])*sy+'px',
                              borderStyle:missing ? 'dashed' : 'solid'});
    tag.textContent = label;
    tag.style.left = Math.max(w*col,Math.min(x,w*(col+1)-tag.offsetWidth))+'px';
    tag.style.top = Math.max(0,y-tag.offsetHeight-1)+'px';
  }

  function showPair(film,n) {
    const id = targetSelect.value, row = clip.frames[n][id];
    const w = clip.width, h = clip.height;
    for (const [col, method] of ['A0','B0'].entries()) {
      pair.drawImage(film,0,(col+1)*(h+32)+32,w,h,col*w,0,w,h);
      const prediction = row?.[method];
      const matched = prediction?.id != null;
      const label = !row ? t('标注未出现','Out of view') :
        matched ? t('预测 #','Track #')+prediction.id : t('未匹配','No match');
      get('dog-id-'+method).textContent = label;
      marker(get('pair-layer'),method.toLowerCase(),col,matched ? prediction.box : row?.gt,
             matched ? '#'+prediction.id : t('漏检 · GT #','Miss · GT #')+id,!matched);
    }
  }

  // On an optional person track, move the bookmarks to events for that person.
  function targetStops(id) {
    const seen = clip.frames.flatMap((frame,i) => frame[id] ? [i] : []);
    const result = new Map();
    function add(n,label) {if (n != null && !result.has(n)) result.set(n,label);}
    add(seen[0],t('首次可见','First visible'));
    add(seen.find(i=>clip.frames[i][id].A0.id !== null && clip.frames[i][id].B0.id !== null),
        t('双方匹配','Both match'));
    add(seen.find(i=>(clip.frames[i][id].A0.id === null) !== (clip.frames[i][id].B0.id === null)),
        t('仅一方匹配','One match'));
    let previous = null;
    for (const i of seen) {
      const track = clip.frames[i][id].A0.id;
      if (track === null) continue;
      if (previous !== null && previous !== track) {add(i,t('ByteTrack 换号','ByteTrack ID change')); break;}
      previous = track;
    }
    add(seen.at(-1),t('最后可见','Last visible'));
    return [...result].sort((a,b)=>a[0]-b[0]);
  }

  function setupPlayer(fig) {
    const slide = fig.closest('.talk-slide'), video = fig.querySelector('video');
    const play = fig.querySelector('[data-play]'), expand = fig.querySelector('[data-expand]');
    const scrub = fig.querySelector('[data-scrub]'), pos = fig.querySelector('[data-position]');
    const [prev,next] = fig.querySelectorAll('[data-move]');
    const keys = fig.querySelector('.bookmarks');
    const first = Number(scrub.min), last = Number(scrub.max);
    const event = events[slide.id];
    const stepCells = slide.querySelectorAll('[data-offset]');
    const timelineAxis = slide.querySelector('.correction-axis');
    const timelinePosition = slide.querySelector('[data-timeline-position]');
    const isPair = slide.id === 'clip-2909';
    const isCat = slide.id === 'm4-cat';
    const initial = new URLSearchParams(location.hash === '#'+slide.id ? location.search : '');
    const requested = initial.get(fig.dataset.param);
    const saved = requested !== null && /^\d+$/.test(requested) ? Number(requested) : Number(fig.dataset.initial||first);
    const clamp = n => Math.max(first,Math.min(last,n));
    let current = clamp(saved);
    let pending = current;
    const fps = isCat ? cat.fps : clip.fps;
    const live = () => !video.paused && !video.ended;
    const timeFrame = time => clamp(first + Math.floor(time*fps + .00001));
    const defaultKeys = isPair ? [...keys.querySelectorAll('[data-jump]')].map(b=>b.cloneNode(true)) : [];

    function params() {
      const q = new URLSearchParams([[fig.dataset.param,current]]);
      if (isPair && targetSelect.value !== clip.target) q.set('target',targetSelect.value);
      return q;
    }
    function buttons() {
      prev.disabled = (pending ?? current) <= first;
      next.disabled = (pending ?? current) >= last;
      play.textContent = live() ? t('暂停','Pause') : t('播放','Play');
      play.setAttribute('aria-pressed',String(live()));
    }
    function draw() {
      const n = current;
      if (isPair && video.readyState >= 2 && !video.seeking) showPair(video,n);
      if (isCat) {
        for (const field of fig.querySelectorAll('[data-cat-id]')) {
          const ids = cat.frames[n][field.dataset.catId];
          field.textContent = ids.length ? ids.map(id=>'#'+id).join(', ') : t('无掩码','No mask');
        }
      }
      if (slide.id === 'question') marker(get('opening-id-layer'),'gt',1,clip.frames[n][clip.target].gt,
                                          t('狗 · GT #','Dog · GT #')+clip.target,false,32);
      if (event) {
        for (const group of ['H','R']) {
          const row = event.rows[group][n];
          fig.querySelector('[data-quality="'+group+'"]').textContent = !row ?
            (n===event.t0 ? t('纠正当步','Correction frame') : t('纠正前','Before correction')) :
            row[1] ? 'IoU '+row[0].toFixed(3) : t('原 ID 无输出','No original-ID mask');
        }
        const offset = n-event.t0;
        stepCells.forEach(cell=>cell.classList.toggle('current',+cell.dataset.offset === offset));
        if (timelineAxis) {
          timelineAxis.toggleAttribute('data-active',offset > 0);
          timelineAxis.style.setProperty('--current-step',Math.max(1,offset));
          const phase = offset > 0 ? t('纠正后第 '+offset+' 步','Step +'+offset) :
            offset === 0 ? t('纠正帧','Correction') : t('纠正前','Before correction');
          timelinePosition.textContent = t('当前帧 ','Current frame ')+n+' · '+phase;
        }
      }
      pos.textContent = t('帧 ','Frame ')+n+' / '+last;
      scrub.value = n;
      scrub.setAttribute('aria-valuetext',pos.textContent);
      keys.querySelectorAll('[data-jump]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.jump===n)));
      buttons();
      syncLink(slide);
      if (slide === slides[index]) presenter?.publish();
    }
    function stop() {
      video.pause();
      buttons();
    }
    function position(n) {
      n = clamp(n);
      pending=n;
      buttons();
      if (video.readyState >= 1) {
        const time=(n-first+.5)/fps;
        if (Math.abs(video.currentTime-time)<.00001 && !video.seeking && video.readyState>=2) settle(video.currentTime);
        else video.currentTime=time;
      }
    }
    function seek(n) {stop();position(n);}
    function settle(time) {
      if (video.readyState<2 || video.seeking) return;
      const n=timeFrame(time);
      if (pending !== null && pending !== n) return;
      pending=null;
      current=n;
      draw();
    }
    function playOrPause() {
      if (live()) {stop();return;}
      if (video.error) video.load();
      if ((pending ?? current)===last) seek(first);
      video.play().catch(err=>{if(err.name!=='AbortError') play.textContent=t('重试播放','Retry playback');});
    }
    function setExpanded(expanded) {
      slide.classList.toggle('media-expanded',expanded);
      expand.setAttribute('aria-pressed',String(expanded));
      expand.textContent=expanded?t('还原大小','Restore size'):t('放大对照','Enlarge view');
      if (slide === slides[index]) presenter?.publish();
    }
    function refresh() {
      if (video.readyState>=2 && pending===null && !video.seeking) settle(video.currentTime);
      else draw();
    }
    prev.onclick=()=>seek((pending??current)-1);
    next.onclick=()=>seek((pending??current)+1);
    play.onclick=playOrPause;
    scrub.oninput=()=>seek(+scrub.value);
    keys.onclick=e=>{const b=e.target.closest('[data-jump]');if(b) seek(+b.dataset.jump);};
    expand.onclick=()=>setExpanded(!slide.classList.contains('media-expanded'));
    if (isPair) {
      if ([...targetSelect.options].some(o=>o.value===initial.get('target'))) targetSelect.value=initial.get('target');
      function changeTarget() {
        keys.querySelectorAll('button').forEach(b=>b.remove());
        if (targetSelect.value === clip.target) keys.append(...defaultKeys);
        else for (const [n,label] of targetStops(targetSelect.value)) {
          const b=document.createElement('button'); b.type='button'; b.dataset.jump=n; b.textContent=n+' · '+label; keys.append(b);
        }
        draw();
      }
      changeTarget();
      targetSelect.onchange=()=>{stop();changeTarget();};
    }
    if (video) {
      if (video.readyState >= 1) position(current);
      else video.addEventListener('loadedmetadata',()=>position(pending??current),{once:true});
      for (const ev of ['seeked','loadeddata','ended','pause']) video.addEventListener(ev,()=>{settle(video.currentTime);buttons();});
      video.addEventListener('play',buttons);
      if (video.requestVideoFrameCallback) {
        const follow=(_,info)=>{if(live()) settle(info.mediaTime);video.requestVideoFrameCallback(follow);};
        video.requestVideoFrameCallback(follow);
      } else video.addEventListener('timeupdate',()=>settle(video.currentTime));
      video.addEventListener('error',()=>{play.textContent=t('重试播放','Retry playback');});
    }
    new ResizeObserver(()=>{if(!slide.hidden) refresh();}).observe(fig);
    draw();
    function snapshot() {
      return {frame:pending ?? current, target:isPair ? targetSelect.value : null, expanded:slide.classList.contains('media-expanded')};
    }
    function follow(state) {
      if (isPair && targetSelect.value !== state.target) {
        targetSelect.value=state.target;
        targetSelect.onchange();
      }
      if (slide.classList.contains('media-expanded') !== state.expanded) setExpanded(state.expanded);
      if (Number.isInteger(state.frame) && (pending ?? current) !== state.frame) seek(state.frame);
    }
    return {params, refresh, stop, snapshot, follow, leave(){stop();setExpanded(false);},
            restore(){if (!slide.classList.contains('media-expanded')) return false;setExpanded(false);expand.focus();return true;}};
  }
  document.querySelectorAll('.talk-player').forEach(fig=>players.set(fig.closest('.talk-slide').id,setupPlayer(fig)));
  presenter = setupPresenter();
  document.addEventListener('visibilitychange',()=>{if(document.hidden && !document.body.classList.contains('presenting')) players.get(slides[index]?.id)?.stop();});
  display();
  presenter.ready();

  function setupPresenter() {
    const channel = 'cs550-presenter';
    const button = get('present-talk'), panel = get('presenter-panel'), status = get('present-status');
    const originalTitle = document.title;
    const token = new URLSearchParams(location.search).get('audience');
    const sessionKey = 'cs550-active-projection';
    let session = null, projection = null, timer, changingLanguage = false;
    let queued = false, lastSent = '', lastScroll = null;

    function send(to, type, data = {}) {
      if (to && !to.closed) to.postMessage({channel, session:audience ? token : session, type, ...data},location.origin);
    }
    function notes() {
      if (!projection || index < 0) return;
      get('presenter-script').textContent = slides[index].querySelector('.talk-notes p').textContent;
      get('presenter-up-next').hidden = index + 1 === slides.length;
      get('presenter-next-title').textContent = slides[index+1]?.querySelector('h2').textContent ?? '';
      panel.scrollTop = 0;
    }
    function publish() {
      if (!projection || projection.closed || index < 0 || queued) return;
      queued = true;
      queueMicrotask(() => {
        queued = false;
        const slide = slides[index];
        const range = document.documentElement.scrollHeight - innerHeight;
        const state = {id:slide.id, media:players.get(slide.id)?.snapshot(), light:document.documentElement.dataset.theme === 'light',
                       scroll:range > 0 ? Math.min(1,Math.max(0,scrollY/range)) : 0};
        const serial = JSON.stringify(state);
        if (serial !== lastSent && !changingLanguage) {
          lastSent = serial;
          send(projection,'state',{state,language:document.documentElement.lang});
        }
      });
    }
    function mode(active) {
      document.body.classList.toggle('presenting',active);
      panel.hidden = !active;
      button.setAttribute('aria-pressed',String(active));
      button.textContent = active ? t('结束演讲者模式','End presenter view') : t('演讲者模式','Presenter view');
      document.title = active ? t('演讲者','Presenter')+' · '+originalTitle : originalTitle;
      status.hidden = true;
    }
    function end() {
      if (projection && !projection.closed) projection.close();
      projection = null; session = null; lastSent = '';
      try {sessionStorage.removeItem(sessionKey);} catch {}
      clearInterval(timer);
      mode(false);
    }
    function connect(win) {
      projection = win;
      mode(true); notes();
      clearInterval(timer);
      timer = setInterval(()=>{if (projection.closed) end();},500);
    }
    function apply(state) {
      if (!slides.some(s=>s.id === state.id)) return;
      if (slides[index]?.id !== state.id) {
        const url = new URL(location.href);
        url.hash = state.id;
        history.replaceState(null,'',url);
        display();
        lastScroll = null;
      }
      if ((document.documentElement.dataset.theme === 'light') !== state.light) setTheme(state.light);
      if (state.media) players.get(state.id)?.follow(state.media);
      if (state.scroll !== lastScroll) {
        window.scrollTo({top:state.scroll * (document.documentElement.scrollHeight - innerHeight),behavior:'instant'});
        lastScroll = state.scroll;
      }
    }
    window.addEventListener('message',e=>{
      const msg = e.data;
      if (e.origin !== location.origin || !msg || msg.channel !== channel) return;
      if (audience) {
        if (e.source !== window.opener || msg.session !== token) return;
        if (msg.type === 'state' && msg.language === document.documentElement.lang) {apply(msg.state); clearInterval(timer);}
        if (msg.type === 'language') location.replace(msg.url);
      } else {
        if (!session || msg.session !== session || !e.source) return;
        if (msg.type === 'ready' && !projection && e.source.opener === window) connect(e.source);
        if (e.source !== projection) return;
        if (msg.type === 'ready') {lastSent = ''; publish();}
        if (msg.type === 'goto') go(slides.findIndex(s=>s.id===msg.id));
      }
    });
    if (audience) {
      document.querySelectorAll('.talk-notes').forEach(el=>el.remove());
      panel.remove();
      document.title = t('观众投影','Audience')+' · '+originalTitle;
      get('project-full').onclick = async () => {
        try {await document.documentElement.requestFullscreen();}
        catch {get('projection-setup').querySelector('span').textContent=t('按 F11 进入投影全屏。','Press F11 for fullscreen.');}
      };
    } else {
      try {session = sessionStorage.getItem(sessionKey);} catch {}
      button.onclick = () => {
        if (projection && !projection.closed) {end();return;}
        session = Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
        const url = new URL(location.href);
        url.search = players.get(slides[index].id)?.params().toString() || '';
        url.searchParams.set('audience',session);
        url.hash = slides[index].id;
        const win = window.open(url.href,'_blank','popup,width=1120,height=760,resizable=yes,scrollbars=yes');
        if (!win) {
          end(); status.hidden = false;
          status.textContent=t('请允许此站点打开弹出窗口，再点一次“演讲者模式”。','Allow pop-ups for this site, then choose Presenter view again.');
          return;
        }
        connect(win);
      };
      lang.addEventListener('click',e=>{
        if (!projection || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        try {sessionStorage.setItem(sessionKey,session);} catch {return;}
        changingLanguage = true;
        const url = new URL(lang.href);
        url.searchParams.set('audience',session);
        send(projection,'language',{url:url.href});
      });
      window.addEventListener('scroll',publish,{passive:true});
      window.addEventListener('pagehide',()=>{if (!changingLanguage) end();});
      window.addEventListener('pageshow',()=>{changingLanguage = false;});
    }
    return {publish, slideChanged(){notes();publish();}, requestSlide(id){send(window.opener,'goto',{id});},
      ready(){
        if (audience && window.opener) {
          const hello = ()=>send(window.opener,'ready');
          hello(); timer = setInterval(hello,750);
        }
      }};
  }
})();
