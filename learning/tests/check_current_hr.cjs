// Deterministic delayed-media checks for the actual current H/R controller.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const language=process.argv[2]||'en',nodes=new Map(),paints=[];
class Element{
  constructor(){this.dataset={};this.attrs={};this.listeners={};this.children=[];this.style={};this.value='';}
  setAttribute(k,v){this.attrs[k]=String(v);}getAttribute(k){return this.attrs[k];}
  addEventListener(k,f){(this.listeners[k]||=[]).push(f);}fire(k,e={}){if(!this.disabled)for(const f of this.listeners[k]||[])f(e);}
  append(...v){this.children.push(...v);}replaceChildren(...v){this.children=v;}
  querySelector(s){return get('child:'+s);}querySelectorAll(s){return s==='option'?options:[];}
  getBoundingClientRect(){return {left:0,width:640};}
  scrollIntoView(){throw Error('Changing H/R frames must not scroll');}
}
const get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
const options=['yolo','reference'].map(value=>Object.assign(new Element(),{value}));
const modes=['playback','frames'].map(value=>{const e=new Element();e.dataset.hrMode=value;return e;});
const curves=['A','B'].map(value=>get(`[data-hr-method="${value}"]`));
const groups=['A-N','A-H','A-R','B-N','B-H','B-R'];
function event(job,t0,referenceOnly=false){
  const conditions={};for(const box of referenceOnly?['reference']:['yolo','reference']){
    const checkpoints={},curves={};for(const group of groups){checkpoints[group]={};for(const w of [8,20,30])checkpoints[group][w]={correct_visible_steps:w,visible_steps:w,mean_visible_mask_iou:.8,recovery_confirmed_offset:3,longest_correct_streak:w,relapses:0};curves[group]=Array.from({length:30},(_,i)=>({offset:i+1,mask_iou:.8,visible:true,correct:true,output_present:true}));}
    curves['B-N'][4]={...curves['B-N'][4],mask_iou:null,visible:false,correct:false};
    conditions[box]={checkpoints,curves,video:`saved/${job}/${box}.mp4`,'-checkpoints.json':'saved/checkpoints.json','-baseline.json':'saved/baseline.json'};
  }
  return {job,conditions,event:{frame:t0,name:job,video_id:2783,gt_id:1,category:'cat',new_labels:{A0:'maintenance',B0:'maintenance'},corrections:{yolo:{box:[1,2,3,4],score:.8},reference:{box:[2,3,4,5],score:1}},next_scheduled_refresh_offset:4,pre_correction_history:{A0:{anchor_step:0,anchor_to_correction_steps:t0,last_observation_to_correction_steps:1},B0:{anchor_step:0,anchor_to_correction_steps:t0,last_observation_to_correction_steps:1}},anchors:{A0:{prediction_id:2},B0:{prediction_id:1}}}};
}
const media=get('hr-video');media.duration=6.6;media.readyState=4;media.currentTime=0;media.pause=()=>{media.paused=true;media.fire('pause');};media.load=()=>{media.readyState=0;};
get('current-hr-data').textContent=JSON.stringify({language,prefix:'saved/',events:[event('first',21),{...event('second',7,true),asset_prefix:'additional/'}]});
const location={search:'?video=2783&frame=21',hash:'#events'};
const context={document:{getElementById:get,createElement:()=>new Element(),querySelector:get,querySelectorAll:s=>s==='[data-hr-mode]'?modes:s==='.hr-curve'?curves:[]},location,history:{replaceState(a,b,url){const u=new URL(url,'http://local/');location.search=u.search;location.hash=u.hash;}},URLSearchParams,requestAnimationFrame:f=>paints.push(f)};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../web/current-hr.js'),'utf8'),context);
const flush=async()=>{await Promise.resolve();while(paints.length)paints.shift()();await Promise.resolve();};
async function ready(){media.readyState=4;media.currentSrc='http://local/'+media.getAttribute('src');media.fire('loadedmetadata');media.fire('seeked');await flush();}
(async()=>{
  await ready();assert.equal(get('hr-explorer').dataset.frame,0);assert.equal(media.currentTime,.1);
  assert.equal((get('[data-hr-group="B-N"]').getAttribute('d').match(/M/g)||[]).length,2,'Invisible GT must split the HR curve');
  const oldRows=get('hr-step-rows').children;
  get('hr-next').fire('click');get('hr-next').fire('click');get('hr-next').fire('click');
  assert.equal(media.currentTime,.7);assert.equal(get('hr-step-rows').children,oldRows);
  media.currentTime=.3;media.fire('seeked');await flush();assert.equal(get('hr-explorer').getAttribute('aria-busy'),'true');
  media.currentTime=.7;media.fire('seeked');await flush();assert.equal(get('hr-explorer').dataset.offset,1);assert.equal(get('hr-explorer').getAttribute('aria-busy'),'false');
  get('hr-prev').fire('click');await ready();assert.equal(media.currentTime,.5);
  get('hr-event').value='second';get('hr-event').fire('change');assert.equal(get('hr-box').value,'reference');assert.equal(options[0].disabled,true);
  media.currentSrc='http://local/saved/first/yolo.mp4';media.readyState=4;media.fire('loadedmetadata');media.fire('seeked');await flush();assert.equal(get('hr-explorer').getAttribute('aria-busy'),'true');
  await ready();assert.equal(get('hr-explorer').dataset.event,'second');assert.equal(get('hr-explorer').dataset.box,'reference');
  assert.equal(get('hr-records').children[0].href,'additional/hr/second/scores.csv.txt','Event downloads retain their source in the unified selector');
  assert.ok(!get('hr-box-description').textContent.includes('1.0000'),'Reference boxes do not have a model confidence');
  get('hr-frame-range').value='32';get('hr-frame-range').fire('input');await ready();assert.equal(get('hr-explorer').dataset.offset,30);assert.equal(get('hr-next').disabled,true);
  get('hr-window').value='8';get('hr-window').fire('change');assert.equal(get('hr-score-rows').children[0].children[1].textContent,'8 / 8');
  assert.match(get('language-toggle').search,/video=2783/);assert.match(get('language-toggle').search,/frame=21/);assert.match(get('language-toggle').search,/hrFrame=32/);assert.match(get('language-toggle').search,/hrBox=reference/);
  media.currentTime=.9;media.fire('seeked');assert.equal(get('hr-explorer').dataset.frame,4);assert.equal(get('hr-explorer').dataset.offset,2);
  console.log(JSON.stringify({viewer:'current-hr',language,status:'passed'}));
})().catch(e=>{console.error(e);process.exitCode=1;});
