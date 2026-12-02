(() => {
  'use strict';
  const payload = document.getElementById('current-hr-data');
  if (!payload) return;
  const data=JSON.parse(payload.textContent), get=id=>document.getElementById(id), en=data.language==='en', t=(z,e)=>en?e:z;
  const media=get('hr-video'), panel=get('hr-explorer'), params=new URLSearchParams(location.search), fps=5;
  let event=data.events.find(e=>e.job===params.get('hrEvent'))||data.events[0], box=params.get('hrBox')||'yolo', windowSize=['8','20','30'].includes(params.get('hrWindow'))?params.get('hrWindow'):'30';
  let frame=Number(params.get('hrFrame'))||0, mode=params.get('hrView')==='frames'?'frames':'playback', generation=0, pending=null, watching=null, rendering=false;
  const origin=()=>Math.max(0,event.event.frame-2), count=()=>event.event.frame+31-origin(), clamp=f=>Math.max(0,Math.min(count()-1,Math.trunc(f)||0));
  const condition=()=>event.conditions[box];
  function cell(row,value){const td=document.createElement('td');td.textContent=value;row.append(td);}
  function urlState(){
    const q=new URLSearchParams(location.search);for(const [k,v] of Object.entries({hrEvent:event.job,hrBox:box,hrWindow:windowSize,hrFrame:frame,hrView:mode}))q.set(k,String(v));
    history.replaceState(null,'',`?${q}${location.hash}`);get('language-toggle').search=q.toString();
  }
  function controls(){get('hr-event').value=event.job;get('hr-box').value=box;get('hr-window').value=windowSize;get('hr-frame-range').max=count()-1;get('hr-frame-range').value=frame;get('hr-prev').disabled=frame===0;get('hr-next').disabled=frame===count()-1;media.controls=mode!=='frames';document.querySelectorAll('[data-hr-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.hrMode===mode)));urlState();}
  function updateFrame(){
    const step=origin()+frame, offset=step-event.event.frame;
    get('hr-position').textContent=t(`视频帧 ${frame} / ${count()-1}`,`Video frame ${frame} / ${count()-1}`);
    get('hr-status').textContent=t(`导出步 ${step} · 相对 t0 ${offset>=0?'+':''}${offset} · ${offset<=0?'纠正前／纠正步，不计分':'后续计分步'}`,`Exported step ${step} · t0 ${offset>=0?'+':''}${offset} · ${offset<=0?'prefix/correction, unscored':'scored follow-up'}`);
    const table=get('hr-step-rows');table.replaceChildren();
    for(const method of ['A','B']){
      const svg=document.querySelector(`[data-hr-method="${method}"]`), cursor=svg.querySelector('.hr-cursor'),x=48+570*(Math.max(1,offset)-1)/29;cursor.setAttribute('x1',x);cursor.setAttribute('x2',x);cursor.style.visibility=offset>0?'visible':'hidden';
      for(const g of ['N','H','R']){const record=condition().curves[method+'-'+g].find(r=>r.offset===offset),row=document.createElement('tr');cell(row,method+'-'+g);cell(row,record?.mask_iou==null?'—':record.mask_iou.toFixed(3));cell(row,record?(record.output_present?t('存在','Present'):t('无输出','Absent')):'—');table.append(row);}
    }
    panel.dataset.event=event.job;panel.dataset.box=box;panel.dataset.frame=frame;panel.dataset.step=step;panel.dataset.offset=offset;
    get('hr-frame-range').value=frame;get('hr-prev').disabled=frame===0;get('hr-next').disabled=frame===count()-1;urlState();
  }
  function populate(){
    const e=event.event,c=condition();get('hr-title').textContent=`${e.name} · ${e.video_id}/GT${e.gt_id} · ${e.category}`;
    get('hr-description').textContent=`t0=${e.frame} · A0: ${e.new_labels.A0} · B0: ${e.new_labels.B0} · `+t('标签截至未纠正 N 的 t0；H/R 前史至 t0−1','Labels use uncorrected N through t0; H/R history ends at t0−1');
    get('hr-box-description').textContent=(box==='yolo'?'YOLO':t('GT 参考框','GT reference box'))+' · '+JSON.stringify(e.corrections[box].box.map(x=>Number(x.toFixed(2))))+' · '+(box==='yolo'?t('检测分数','Detection score')+' '+e.corrections[box].score.toFixed(4):t('由 GT 可见 mask 构造的几何框；无模型检测置信度','Geometric box from the visible GT mask; no model detection confidence'));
    const scores=get('hr-score-rows');scores.replaceChildren();
    for(const method of ['A','B'])for(const g of ['N','H','R']){const r=c.checkpoints[method+'-'+g][windowSize],row=document.createElement('tr');for(const value of [method+'-'+g,`${r.correct_visible_steps} / ${r.visible_steps}`,r.mean_visible_mask_iou.toFixed(3),r.recovery_confirmed_offset==null?'—':'+'+r.recovery_confirmed_offset,r.longest_correct_streak,r.relapses])cell(row,value);scores.append(row);}
    get('hr-differences').textContent=['A','B'].map(m=>{const r=g=>c.checkpoints[m+'-'+g][windowSize];return `${m}: H−N = ${r('H').correct_visible_steps-r('N').correct_visible_steps}; R−H = ${r('R').correct_visible_steps-r('H').correct_visible_steps}`;}).join(' · ')+t('（正确步数）',' (correct steps)');
    get('hr-prompts').textContent=t('SAM 下一计划刷新相对 t0：+','SAM next scheduled refresh relative to t0: +')+e.next_scheduled_refresh_offset+' · '+t('H/R 首次实际目标提示偏移：','H/R first actual target-prompt offset: ')+JSON.stringify(c.first_actual_target_prompt_offset)+' · '+t('首次提示输入差异：','First differing target-prompt input: ')+(c.first_different_target_prompt_offset??t('窗口内无差异','none in this window'));
    const history=get('hr-history-rows');history.replaceChildren();for(const m of ['A0','B0']){const h=e.pre_correction_history[m],row=document.createElement('tr');for(const value of [m,e.anchors[m].prediction_id,h.anchor_step,h.anchor_to_correction_steps,h.last_observation_to_correction_steps,e.labels_through_pre_correction?.[m]??'—'])cell(row,value);history.append(row);}
    for(const method of ['A','B'])for(const g of ['N','H','R']){let pen=false;const segments=[];for(const r of c.curves[method+'-'+g]){if(r.mask_iou===null){pen=false;continue;}segments.push(`${pen?'L':'M'}${48+570*(r.offset-1)/29},${178-150*r.mask_iou}`);pen=true;}document.querySelector(`[data-hr-group="${method}-${g}"]`).setAttribute('d',segments.join(' '));}
    get('hr-source').href=c.video;const records=get('hr-records');records.replaceChildren();for(const [path,label] of [['scores.csv','scores.csv'],['frame-curves.csv','frame-curves.csv'],['verification.json',t('事件验收','Event acceptance')]]){const a=document.createElement('a');a.href=`${event.asset_prefix ?? data.prefix}hr/${event.job}/${path}${path.endsWith('.csv')?'.txt':''}`;a.textContent=label;records.append(a);}for(const path of ['-checkpoints.json','-baseline.json']){const a=document.createElement('a');a.href=c[path];a.textContent=path.slice(1);records.append(a);}
  }
  function cancel(){if(pending){pending.resolve(false);pending=null;}}
  function finish(){if(!pending||media.seeking||media.readyState<2||Math.floor(media.currentTime*fps+.00001)!==pending.frame)return;if(media.currentSrc&&!media.currentSrc.endsWith(pending.source))return;const p=pending;pending=null;p.resolve(true);}
  function apply(){if(!pending||media.readyState<1)return;const target=Math.min((pending.frame+.5)/fps,media.duration-.00001);if(Math.abs(media.currentTime-target)<.00001)finish();else media.currentTime=target;}
  async function render(){
    ++generation;const request=generation;rendering=true;frame=clamp(frame);media.pause();cancel();controls();panel.setAttribute('aria-busy','true');
    if(media.getAttribute('src')!==condition().video)get('hr-loading').hidden=false;
    get('hr-source').href=condition().video;
    const aligned=new Promise(resolve=>{pending={resolve,frame,source:condition().video};if(media.getAttribute('src')!==condition().video){media.setAttribute('src',condition().video);media.load();}else if(media.readyState<1){media.preload='metadata';media.load();}else apply();});
    if(!await aligned||request!==generation)return;await new Promise(resolve=>requestAnimationFrame(resolve));if(request!==generation)return;
    rendering=false;populate();updateFrame();get('hr-loading').hidden=true;panel.setAttribute('aria-busy','false');
    if(typeof CustomEvent==='function')panel.dispatchEvent(new CustomEvent('cs550-frame-ready',{bubbles:true}));
  }
  function follow(){if(pending||rendering)return;frame=clamp(Math.floor(media.currentTime*fps+.00001));updateFrame();}
  function watch(){if(!media.paused&&typeof media.requestVideoFrameCallback==='function')watching=media.requestVideoFrameCallback(()=>{follow();watch();});}
  media.addEventListener('loadedmetadata',apply);media.addEventListener('loadeddata',finish);media.addEventListener('seeked',()=>{if(pending)finish();else follow();});media.addEventListener('play',watch);media.addEventListener('timeupdate',()=>{if(!media.requestVideoFrameCallback)follow();});media.addEventListener('pause',()=>{if(watching!==null&&media.cancelVideoFrameCallback)media.cancelVideoFrameCallback(watching);watching=null;if(!pending)follow();});media.addEventListener('error',()=>{cancel();panel.setAttribute('aria-busy','false');get('hr-loading').textContent=t('视频加载失败，请打开视频链接核查。','Video could not load; inspect the video link.');get('hr-loading').hidden=false;});
  function choose(){event=data.events.find(e=>e.job===get('hr-event').value)||event;const available=Object.keys(event.conditions);get('hr-box').querySelectorAll('option').forEach(o=>o.disabled=!available.includes(o.value));box=available.includes(get('hr-box').value)?get('hr-box').value:available[0];frame=0;render();}
  get('hr-event').addEventListener('change',choose);get('hr-box').addEventListener('change',choose);get('hr-window').addEventListener('change',()=>{windowSize=get('hr-window').value;populate();urlState();});get('hr-frame-range').addEventListener('input',()=>{frame=Number(get('hr-frame-range').value);render();});get('hr-prev').addEventListener('click',()=>{frame--;render();});get('hr-next').addEventListener('click',()=>{frame++;render();});document.querySelectorAll('[data-hr-mode]').forEach(b=>b.addEventListener('click',()=>{mode=b.dataset.hrMode;render();}));
  document.querySelectorAll('.hr-curve').forEach(svg=>svg.addEventListener('click',e=>{const r=svg.getBoundingClientRect(),offset=Math.max(1,Math.min(30,Math.round(((e.clientX-r.left)/r.width*640-48)/570*29)+1));frame=event.event.frame+offset-origin();render();}));
  get('language-toggle').addEventListener('click',e=>{if(!(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey))media.pause();});
  if(!event.conditions[box])box=Object.keys(event.conditions)[0];get('hr-box').querySelectorAll('option').forEach(o=>o.disabled=!event.conditions[o.value]);render();
})();
