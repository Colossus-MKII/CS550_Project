;(() => {
  'use strict';
  const payload = document.getElementById('pilot-data');
  if (!payload) return;
  const data = JSON.parse(payload.textContent), el = id => document.getElementById(id);
  const en = data.language === 'en', t = (zh, english) => en ? english : zh;
  const fps = data.fps || 5, media = el('baseline-video'), bench = el('baseline-workbench');
  const query = new URLSearchParams(location.search), legacy = location.hash.match(/^#video-(\d+)$/)?.[1];
  let video = data.videos.find(v => String(v.id) === (query.get('video') || legacy)) || data.videos[0];
  const clamp = (f, v = video) => Math.max(0, Math.min(v.frames - 1, Math.trunc(f) || 0));
  let frame = clamp(Number(query.get('frame'))), mode = query.get('view') === 'frames' ? 'frames' : 'playback';
  let token = 0, pending = null, callback = null, shownVideo = null, rendering = false;
  const cache = new Map();
  const reasons = {matched:t('已匹配','Matched'), matched_id_changed:t('匹配 ID 发生变化','Matched ID changed'), good_yolo_mask_but_no_matching_output:t('YOLO mask 足够好，但无匹配跟踪输出','Good YOLO mask, no matching track output'), yolo_box_ok_mask_or_propagation_poor:t('YOLO 框足够好，检查 mask／传播','Good YOLO box; inspect mask/propagation'), no_adequate_same_class_yolo_box:t('无足够准确的同类 YOLO 框','No adequate same-class YOLO box')};
  const framePath = (v, f) => `${v.asset_prefix ?? data.prefix}${v.id}/visuals/${String(f).padStart(5,'0')}.jpg`;
  const videoPath = v => `${v.asset_prefix ?? data.prefix}${v.id}/comparison.mp4`;
  function imageFor(path) {
    if (cache.has(path)) return cache.get(path);
    const image = new Image(); image.src = path;
    const promise = image.decode().then(() => image); cache.set(path,promise);
    promise.catch(() => cache.delete(path)); if (cache.size > 80) cache.delete(cache.keys().next().value);
    return promise;
  }
  function controls() {
    el('video-select').value = String(video.id); el('frame-range').max = String(video.frames - 1);
    el('frame-range').value = String(frame); el('position').value = `${frame} / ${video.frames - 1}`;
    el('prev').disabled = frame === 0; el('next').disabled = frame === video.frames - 1;
    document.querySelectorAll('[data-baseline-mode]').forEach(b => b.setAttribute('aria-pressed',String(b.dataset.baselineMode === mode)));
    document.querySelectorAll('[data-baseline-panel]').forEach(p => { p.hidden = p.dataset.baselinePanel !== String(video.id); });
    const params = new URLSearchParams(location.search);
    for (const [key,value] of Object.entries({video:String(video.id),frame:String(frame),view:mode})) params.set(key,value);
    el('language-toggle').search = params.toString();
    try { history.replaceState(null,'',`?${params}${location.hash}`); } catch { /* file:// */ }
  }
  function curveCursor(v,f) {
    const curve = document.querySelector(`svg[data-curve-video="${v.id}"]`); if (!curve) return;
    const x = 48 + 570 * f / Math.max(1,v.frames - 1), line = curve.querySelector('.baseline-curve-cursor');
    line.setAttribute('x1',String(x)); line.setAttribute('x2',String(x));
    for (const method of ['A0','B0']) {
      const p = curve.querySelector(`[data-curve-method="${method}"]`), value=v[method][f].mean_best_mask_iou;
      p.style.visibility=Number.isFinite(value)?'visible':'hidden';
      p.setAttribute('cx',String(x));if(Number.isFinite(value))p.setAttribute('cy',String(178-150*value));
    }
    curve.dataset.frame = String(f);
  }
  function present(v,f,image=null) {
    rendering=false; video=v; frame=f; controls();
    if (image) {
      const old=el('frame-image'); image.id=old.id; image.alt=old.alt; image.width=image.naturalWidth; image.height=image.naturalHeight;
      if (old!==image) old.replaceWith(image);
      image.dataset.frame=String(f); image.dataset.video=String(v.id); image.style.visibility='visible'; image.setAttribute('aria-busy','false');
    }
    el('frame-image').hidden=mode!=='frames'; media.hidden=mode==='frames'; el('baseline-frame-source').href=framePath(v,f);
    el('diagnostic-frame').textContent=t(`帧 ${f}`,`Frame ${f}`);
    const summary=el('frame-summary'), rows=el('diagnostic-rows'); summary.replaceChildren(); rows.replaceChildren();
    for (const method of ['A0','B0']) {
      const row=v[method][f]||{}, card=document.createElement('div'); card.className=`baseline-frame-metrics baseline-metrics-${method}`;
      const heading=document.createElement('strong'), quality=document.createElement('span'), fields=document.createElement('dl');
      heading.textContent=method; quality.textContent='IoU '+(Number.isFinite(row.mean_best_mask_iou)?row.mean_best_mask_iou.toFixed(3):'—');
      for (const [key,label] of [['TP',t('匹配','Matched')],['FN',t('漏检','Missed')],['FP',t('误检','Extra')],['diagnostic_id_changes',t('ID 变化标记','ID-change flags')]]) {
        const field=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=row[key]??'—';field.append(dt,dd);fields.append(field);
      }
      const extra=document.createElement('small'); extra.textContent=t('未匹配预测 ID：','Unmatched prediction IDs: ')+(row.unmatched_prediction_ids?.join(', ')||t('无','none'));
      card.append(heading,quality,fields,extra);summary.append(card);
      for (const target of row.targets||[]) {
        const tr=document.createElement('tr');
        for (const value of [method,`${target.gt_id} / ${target.category}`,target.matched_prediction_id??t('未匹配','Unmatched'),target.best_mask_iou.toFixed(3),reasons[target.reason]||target.reason]) { const td=document.createElement('td');td.textContent=value;tr.append(td); }
        if (el('baseline-id-target') && el('baseline-id-boxes')) {
          const button=document.createElement('button');
          button.type='button';button.className='identity-pick';button.dataset.pickGt=String(target.gt_id);
          button.textContent=tr.children[1].textContent;
          button.title=t('在画面中高亮该目标','Highlight this target in the picture');
          tr.children[1].replaceChildren(button);
        }
        const detail=document.createElement('small');detail.textContent=`YOLO box/mask IoU: ${target.yolo_box_iou.toFixed(3)} / ${target.yolo_mask_iou.toFixed(3)}`;tr.children[4].append(detail);rows.append(tr);
      }
    }
    el('diagnostic-table').hidden=false;
    const event=v.events[f]||{actions:[]}, actions={discover:t('发现','discover'),refresh:t('刷新','refresh'),retire:t('删除旧状态','retire'),suppress_duplicate:t('抑制重复','suppress duplicate')};
    el('baseline-events').textContent=(event.detector_called?t('B0 本帧使用 YOLO 框提示；','B0 uses YOLO box prompts on this frame; '):t('B0 本帧传播已有目标；','B0 propagates existing targets on this frame; '))+(event.actions||[]).map(a=>`${actions[a.action]||a.action} ${a.id??a.detector_index??''}`).join(', ');
    el('frame-status').textContent=`${t('视频','Video')} ${v.id} · ${t('导出帧','exported frame')} ${f} · A0: FP ${v.A0[f]?.FP??'—'}, FN ${v.A0[f]?.FN??'—'} · B0: FP ${v.B0[f]?.FP??'—'}, FN ${v.B0[f]?.FN??'—'}`;
    curveCursor(v,f);bench.dataset.video=String(v.id);bench.dataset.frame=String(f);bench.dataset.mode=mode;media.dataset.video=String(v.id);media.dataset.frame=String(f);
    bench.setAttribute('aria-busy','false');el('baseline-loading').hidden=true;el('baseline-media-status').textContent='';shownVideo=v.id;
    if (typeof CustomEvent==='function') bench.dispatchEvent(new CustomEvent('cs550-frame-ready',{bubbles:true, detail:{video:v, frame:f}}));
  }
  function cancelSeek() { if (pending) { pending.resolve(false);pending=null; } }
  function finishSeek() {
    const p=pending;if (!p||media.seeking||media.readyState<2) return;
    if (media.currentSrc&&!media.currentSrc.endsWith(`/${p.video.id}/comparison.mp4`)) return;
    if (clamp(Math.floor(media.currentTime*fps+.00001),p.video)!==p.frame) return;
    pending=null;media.dataset.frame=String(p.frame);media.setAttribute('aria-busy','false');p.resolve(true);
  }
  function applySeek() {
    if (!pending||media.readyState<1) return;
    const target=Math.min((pending.frame+.5)/fps,Math.max(0,media.duration-.00001));
    if (Math.abs(media.currentTime-target)<.00001&&media.readyState>=2&&!media.seeking) finishSeek();else media.currentTime=target;
  }
  function seek(v,f) {
    cancelSeek();media.pause();media.setAttribute('aria-busy','true');
    return new Promise((resolve,reject)=>{
      pending={video:v,frame:f,resolve,reject};const path=videoPath(v);
      if (media.getAttribute('src')!==path) {media.poster=framePath(v,f);media.setAttribute('src',path);media.load();}
      else if (media.readyState<1) {media.preload='metadata';media.load();}else applySeek();
    });
  }
  async function render() {
    const request=++token,v=video,f=frame;rendering=true;controls();media.pause();bench.setAttribute('aria-busy','true');el('frame-image').setAttribute('aria-busy','true');
    if (shownVideo!==v.id) el('baseline-loading').hidden=false;
    try {
      const [image,aligned]=await Promise.all([imageFor(framePath(v,f)),seek(v,f)]);
      if (!aligned||request!==token) return;
      await new Promise(resolve=>requestAnimationFrame(resolve));if (request!==token) return;
      present(v,f,image);
    } catch {
      if (request!==token) return;
      rendering=false;cancelSeek();bench.setAttribute('aria-busy','false');el('baseline-loading').hidden=true;
      el('frame-image').style.visibility='hidden';el('frame-image').setAttribute('aria-busy','false');el('diagnostic-table').hidden=true;
      el('baseline-media-status').textContent=t('当前帧或视频读取失败，请切换帧或重新加载。','This frame or video could not load. Change frame or reload.');
    }
  }
  function fromMedia(time) {
    if (rendering||pending||mode!=='playback'||media.readyState<2) return;
    const f=clamp(Math.floor(time*fps+.00001));
    if (bench.dataset.video===String(video.id)&&bench.dataset.frame===String(f)) return;
    ++token;present(video,f);
  }
  function stopWatching() {if (callback!==null&&media.cancelVideoFrameCallback) media.cancelVideoFrameCallback(callback);callback=null;}
  function watch() {
    if (!media.requestVideoFrameCallback||callback!==null||media.paused) return;
    callback=media.requestVideoFrameCallback((_now,info)=>{callback=null;fromMedia(info.mediaTime);watch();});
  }
  media.addEventListener('loadedmetadata',applySeek);media.addEventListener('loadeddata',finishSeek);media.addEventListener('canplay',finishSeek);
  media.addEventListener('seeked',()=>{if(pending)finishSeek();else fromMedia(media.currentTime);});
  media.addEventListener('play',()=>{cancelSeek();++token;rendering=false;mode='playback';el('frame-image').hidden=true;media.hidden=false;controls();bench.setAttribute('aria-busy','false');el('baseline-loading').hidden=true;watch();});
  media.addEventListener('pause',()=>{stopWatching();fromMedia(media.currentTime);});
  media.addEventListener('ended',()=>{stopWatching();fromMedia(media.currentTime);});
  media.addEventListener('timeupdate',()=>{if(!media.requestVideoFrameCallback)fromMedia(media.currentTime);});
  media.addEventListener('error',()=>{if(pending){const p=pending;pending=null;p.reject(new Error('media'));}});
  el('viewer-controls').hidden=false;
  el('video-select').addEventListener('change',()=>{media.pause();stopWatching();video=data.videos.find(v=>String(v.id)===el('video-select').value);frame=0;render();});
  el('frame-range').addEventListener('input',()=>{frame=clamp(Number(el('frame-range').value));render();});
  el('prev').addEventListener('click',()=>{frame=clamp(frame-1);render();});el('next').addEventListener('click',()=>{frame=clamp(frame+1);render();});
  document.querySelectorAll('[data-baseline-mode]').forEach(b=>b.addEventListener('click',()=>{mode=b.dataset.baselineMode;render();}));
  document.querySelectorAll('[data-jump-video]').forEach(link=>link.addEventListener('click',event=>{
    if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.button>0)return;
    event.preventDefault();media.pause();stopWatching();video=data.videos.find(v=>String(v.id)===link.dataset.jumpVideo);frame=Number(link.dataset.jumpFrame);
    try{history.replaceState(null,'',`${location.search}#viewer`);}catch{/* file:// */}
    render();
  }));
  document.querySelectorAll('[data-curve-video]').forEach(curve=>curve.addEventListener('click',event=>{const box=curve.getBoundingClientRect();frame=clamp(Math.round(((event.clientX-box.left)/box.width*640-48)/570*(video.frames-1)));render();}));
  el('language-toggle').addEventListener('click',event=>{if(!(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey))media.pause();});
  render();
})();
