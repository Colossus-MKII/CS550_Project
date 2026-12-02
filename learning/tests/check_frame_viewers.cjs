// Exercise real viewer scripts with network decoding and paint controlled independently.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const [kind, language = 'en'] = process.argv.slice(2);
const nodes = new Map(), images = [], paints = [], videos = [], steps = [];
let reviewLink, reviewScrolls = 0;
let projectPlayer;
class Element {
  constructor(id = '') {
    this.id = id; this.dataset = {}; this.attributes = {}; this.style = {};
    this.children = []; this.listeners = {}; this.value = '0'; this.hidden = false;
    this.classList = {add() {}, remove() {}, toggle() {}};
  }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k]; }
  addEventListener(k, fn) { (this.listeners[k] ||= []).push(fn); }
  fire(k, event = {}) { if (!this.disabled) for (const fn of this.listeners[k] || []) fn(event); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  replaceWith(node) { nodes.set(this.id, node); }
  getBoundingClientRect() { return {width: 640, top: 0, bottom: 78}; }
  get parentElement() { return get('parent'); }
  scrollIntoView() { throw Error('A frame operation must not scroll the page'); }
}
const get = id => { if (!nodes.has(id)) nodes.set(id, new Element(id)); return nodes.get(id); };
if (kind === 'results') {
  reviewLink = new Element();
  reviewLink.dataset = {jumpVideo: '2744', jumpFrame: '3'};
  reviewLink.setAttribute('href', 'results.html?video=2744&frame=3#viewer');
  get('viewer').scrollIntoView = () => { reviewScrolls++; };
}
class Image extends Element {
  constructor() { super(); this.naturalWidth = 640; this.naturalHeight = 360; images.push(this); }
  decode() { return new Promise((resolve, reject) => { this.finish = resolve; this.fail = reject; }); }
}
class Video extends Element {
  constructor(id) { super(id); this.readyState = 4; this.duration = 5; this.currentTime = 0; }
  pause() { this.paused = true; }
  load() { this.loads = (this.loads || 0) + 1; }
}
let baselineMedia;
if (kind === 'results') {
  baselineMedia = new Video('baseline-video'); baselineMedia.duration = 1;
  baselineMedia.setAttribute('src', 'saved/2744/comparison.mp4');
  nodes.set(baselineMedia.id, baselineMedia); videos.push(baselineMedia);
}
const target = {gt_id: 1, category: 'dog', matched_prediction_id: 2,
  best_mask_iou: 0.8, yolo_box_iou: 0.8, yolo_mask_iou: 0.8, reason: 'matched'};
const diagnostics = Array.from({length: 5}, () => ({FP: 0, FN: 0, targets: [target]}));
const baselineFixture = {
  id: 2744, frames: 5, A0: diagnostics, B0: diagnostics,
  events: Array.from({length: 5}, () => ({detector_called: false, actions: []})),
};
get('pilot-data').textContent = JSON.stringify({language, prefix: 'saved/', videos: [baselineFixture, {...baselineFixture,id:2692,asset_prefix:'additional/'}]});
get('lesson-data').textContent = JSON.stringify({language, run: 'fixture', fps: 30,
  totalFrames: 150, frames: [0, 1, 2, 3, 4],
  yolo: [0, 1, 2, 3, 4].map(frame => ({frame, detections: [{class_name: 'dog', confidence: 0.8, mask_pixels: frame + 1}]})), sam: [],
});
get('identity-scenario').value = 'stable';
get('frame-range').value = '0';
if (kind === 'tutorial') {
  const v = new Video('lesson-video'); nodes.set(v.id, v); videos.push(v);
  for (const step of [-1, 1]) { const b = new Element(); b.dataset = {video: v.id, step: String(step)}; steps.push(b); }
}
if (kind === 'project-video') {
  const video = new Video('project-clip');
  video.setAttribute('src', 'saved.mp4');
  videos.push(video); nodes.set(video.id, video);
  projectPlayer = new Element('player'); projectPlayer.dataset.videoFrameRate = '5';
  projectPlayer.contains = () => false;
  projectPlayer.querySelector = selector => selector === 'video' ? video : get(selector);
  const modes = ['playback', 'frames'].map(mode => {
    const button = new Element(); button.dataset.videoMode = mode; return button;
  });
  projectPlayer.querySelectorAll = () => modes;
  steps.push(...modes);
}
const context = {
  document: {
    getElementById: get, createElement: () => new Element(),
    documentElement: {dataset: {}, scrollHeight: 10000, lang: language},
    querySelector: selector => selector.startsWith('svg[') ? null : get(selector),
    querySelectorAll: selector => selector === 'video' ? videos : selector === '[data-step]' ? steps : selector === '.project-video-player' ? [projectPlayer] : selector === '[data-jump-video]' ? [reviewLink] : [],
  },
  window: {addEventListener() {}, innerWidth: 1440},
  ResizeObserver: class { observe() {} }, getComputedStyle: () => ({scrollPaddingTop: '100px'}),
  Image, WeakMap, URLSearchParams, location: {search: '', hash: '#curves'},
  history: {replaceState(_state, _title, href) {
    const url = new URL(href, 'http://local/results.html');
    context.location.hash = url.hash;
    context.location.search = url.search;
  }}, localStorage: {getItem() {}, setItem() {}},
  sessionStorage: {getItem() {}, removeItem() {}, setItem() {}},
  requestAnimationFrame: callback => paints.push(callback), clearTimeout() {}, setTimeout() {},
  scrollY: 0, innerHeight: 900,
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web', kind + '.js'), 'utf8'), context);
const tick = () => new Promise(resolve => setImmediate(resolve));
async function paint() { for (const fn of paints.splice(0)) fn(); await tick(); }
function finishMedia() { if (baselineMedia) { baselineMedia.readyState = 4; baselineMedia.seeking = false; baselineMedia.fire('loadedmetadata'); baselineMedia.fire('seeked'); } }
async function ready(image = images.at(-1)) { image.finish(); finishMedia(); await tick(); await paint(); }
const imageId = kind === 'tutorial' ? 'source-frame' : 'frame-image';
const nextId = kind === 'tutorial' ? 'frame-next' : 'next';
const previousId = kind === 'tutorial' ? 'frame-prev' : 'prev';
const recordsId = kind === 'tutorial' ? 'frame-records' : 'diagnostic-rows';
const first = kind === 'tutorial' ? 2 : 0;
function shown(frame) {
  assert.match(get(imageId).src, new RegExp(`/0000${frame}\\.jpg$`));
  assert.ok(get(recordsId).children.length, 'A committed frame must have its records');
}
(async () => {
  if (kind === 'project-video') {
    const video = videos[0];
    steps[1].fire('click');
    const next = get('[data-video-frame-step="1"]'), previous = get('[data-video-frame-step="-1"]');
    next.fire('click'); next.fire('click');
    assert.equal(video.currentTime, 0.5, 'Rapid clicks advance two video frames');
    assert.equal(video.getAttribute('aria-busy'), 'true');
    video.seeking = true; video.fire('seeked');
    assert.equal(video.getAttribute('aria-busy'), 'true', 'A superseded seek cannot mark the latest frame ready');
    video.currentTime = 0.3; video.seeking = false; video.fire('seeked');
    next.fire('click'); assert.equal(video.currentTime, 0.7, 'An old seek cannot overwrite the newest requested index');
    video.fire('seeked'); assert.equal(video.getAttribute('aria-busy'), 'false');
    previous.fire('click'); assert.equal(video.currentTime, 0.5);
    video.fire('seeked'); next.fire('click'); assert.equal(video.currentTime, 0.7);
    video.fire('loadedmetadata'); // Must never scroll after metadata finishes.
    const range = get('.project-frame-range'); range.value = '100'; range.fire('input');
    assert.equal(video.currentTime, 4.9, 'Clamp last frame inside the media duration');
    video.fire('seeked'); assert.equal(next.disabled, true);
    range.value = '-5'; range.fire('input'); video.fire('seeked'); assert.equal(previous.disabled, true);
    console.log(JSON.stringify({viewer: kind, language, status: 'passed'}));
    return;
  }
  await ready(); shown(first);
  const original = get(imageId), records = get(recordsId).children;
  get(nextId).fire('click');
  assert.equal(get(imageId), original, 'Cold loads retain the complete decoded image');
  assert.equal(get(recordsId).children, records, 'Cold loads retain corresponding records');
  assert.equal(get('diagnostic-table').hidden, false, 'Do not collapse diagnostics during loading');
  images.at(-1).finish(); finishMedia(); await tick();
  assert.equal(get(imageId), original, 'Decoded images wait for an atomic paint commit');
  get(nextId).fire('click'); // Invalidate an already-ready paint.
  await paint(); shown(first);
  await ready(); shown(first + 2);
  get(previousId).fire('click'); await ready(); shown(first + 1);
  get(nextId).fire('click'); await ready(); shown(first + 2);
  if (kind === 'results') { get('frame-range').value = '4'; get('frame-range').fire('input'); }
  else get(previousId).fire('click');
  images.at(-1).fail(new Error('network')); await tick();
  assert.equal(get(imageId).style.visibility, 'hidden', 'Failed frames cannot display stale imagery as current');
  if (kind === 'results') { get('frame-range').value = String(first + 2); get('frame-range').fire('input'); }
  else get(nextId).fire('click');
  await ready(); shown(first + 2);
  assert.notEqual(get(imageId).style.visibility, 'hidden', 'Successful frame recovers after an error');
  if (kind === 'results') {
    reviewLink.fire('click', {ctrlKey: true, preventDefault() { throw Error('Modified review links must retain browser navigation'); }});
    shown(first + 2);
    let prevented = false;
    reviewLink.fire('click', {button: 0, preventDefault() { prevented = true; }});
    assert.equal(prevented, true);
    await ready(); shown(3);
    assert.equal(context.location.hash, '#viewer', 'Copyable URL must identify the displayed viewer section');
    assert.equal(new URLSearchParams(context.location.search).get('frame'), '3');
    assert.equal(reviewScrolls, 0, 'Review shortcuts stay inside the same clip explorer');
    assert.equal(baselineMedia.paused, true);
    assert.equal(baselineMedia.currentTime, 0.7, 'Review frame 3 aligns the video inside the same frame at 5 fps');
    baselineMedia.paused = false; baselineMedia.fire('play');
    baselineMedia.currentTime = 0.81; baselineMedia.fire('timeupdate');
    assert.equal(get('baseline-workbench').dataset.frame, '4', 'Native playback updates the diagnostic frame');
    reviewLink.fire('click', {button:0,preventDefault(){}}); await ready(); shown(3);
    assert.equal(baselineMedia.paused, true, 'A review shortcut pauses active playback');
    get('video-select').value = '2692'; get('video-select').fire('change');
    await ready();
    assert.equal(baselineMedia.getAttribute('src'),'additional/2692/comparison.mp4','Mixed-source clips load their own saved video');
    assert.equal(get('baseline-frame-source').href,'additional/2692/visuals/00000.jpg');
    get(nextId).fire('click');
    const oldSampleImage = images.at(-1);
    get('video-select').value = '2744'; get('video-select').fire('change');
    oldSampleImage.finish(); await ready(); shown(0);
    assert.equal(get('baseline-workbench').dataset.video, '2744', 'A delayed previous clip cannot replace the selected clip');
    assert.equal(baselineMedia.getAttribute('src'), 'saved/2744/comparison.mp4');
    assert.equal(baselineMedia.currentTime, 0.1);
  }
  if (kind === 'tutorial') {
    const v = videos[0];
    steps[1].fire('click'); steps[1].fire('click');
    assert.equal(v.currentTime, 2.5 / 30, 'Rapid clicks advance the latest requested frame');
    steps[0].fire('click'); assert.equal(v.currentTime, 1.5 / 30);
    v.fire('seeked'); steps[1].fire('click'); assert.equal(v.currentTime, 2.5 / 30, 'Frame center seeks must not skip a frame');
  }
  console.log(JSON.stringify({viewer: kind, language, status: 'passed'}));
})().catch(error => { console.error(error); process.exitCode = 1; });
