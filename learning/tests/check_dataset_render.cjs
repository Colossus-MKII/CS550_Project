// Deterministic render transactions with separately controlled load, decode and paint.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const [script, language = 'en'] = process.argv.slice(2);
const elements = new Map();
const pendingImages = [];
const images = [];
const paints = [];

class Element {
  constructor(id = '') {
    this.id = id;
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.children = [];
    this.hidden = false;
    this.disabled = false;
    this.value = '';
    const classes = new Set();
    this.classList = {
      add: value => classes.add(value),
      remove: value => classes.delete(value),
      contains: value => classes.has(value),
    };
    this.style = {};
  }
  setAttribute(key, value) { this.attributes[key] = value; }
  getAttribute(key) { return this.attributes[key]; }
  addEventListener(event, callback) { this.listeners[event] = callback; }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  add(child) { this.children.push(child); }
  replaceWith(element) { elements.set(this.id, element); }
  fire(event) { if (!this.disabled) this.listeners[event](); }
}

class Canvas extends Element {
  constructor(id = '') {
    super(id);
    this._width = 300;
    this._height = 150;
    this.resizes = 0;
    this.draws = 0;
    this.context = {
      drawImage: image => {
        this.draws++;
        if (image.src?.includes('/rgb/')) this.frameSource = image.src;
        else if (image instanceof Canvas && image.frameSource) this.frameSource = image.frameSource;
      },
      fillRect() {},
    };
  }
  get width() { return this._width; }
  set width(value) { this._width = value; this.resizes++; }
  get height() { return this._height; }
  set height(value) { this._height = value; this.resizes++; }
  getContext() { return this.context; }
}

class FrameImage extends Element {
  constructor() {
    super();
    images.push(this);
    this.decoded = new Promise(resolve => { this.finishDecode = resolve; });
  }
  set src(value) { this.path = value; pendingImages.push(this); }
  get src() { return this.path; }
  decode() { return this.decoded; }
}

for (const id of ['dataset-viewer', 'dataset-data', 'dataset-controls', 'sample-select', 'object-select',
  'view-select', 'dataset-frame', 'browse-speed', 'frame-play', 'dataset-panels',
  'dataset-rgb', 'dataset-status', 'language-toggle', 'frame-position', 'frame-prev',
  'frame-next', 'instance-details', 'dataset-shapes', 'dataset-poster', 'mask-caption', 'instance-rows']) {
  elements.set(id, new Element(id));
}
const get = id => elements.get(id);
get('dataset-viewer').dataset.language = language;
get('browse-speed').value = '5';
get('instance-details').hidden = true;
get('dataset-rgb').alt = 'Source frame';
get('dataset-data').textContent = JSON.stringify({samples: [{
  id: 2744, frames: 5, width: 2, height: 2, video_shape: [5, 2, 2, 3], mask_shape: [5, 2, 2, 1],
  channels: [{index: 0, category: 'dog', category_id: 9, color: [10, 20, 30], areas: [1, 2, 3, 4, 1]}],
}]});
elements.set('dataset-mask', new Canvas('dataset-mask'));
vm.runInNewContext(fs.readFileSync(script, 'utf8'), {
  document: {
    getElementById: get,
    createElement: tag => tag === 'canvas' ? new Canvas() : new Element(),
    addEventListener() {},
  },
  Image: FrameImage,
  Option: class extends Element {
    constructor(text, value) { super(); this.textContent = text; this.value = value; }
  },
  URLSearchParams, location: {search: '', pathname: '/dataset.html', hash: '#samples'},
  history: {replaceState() {}}, setTimeout, clearTimeout,
  requestAnimationFrame: callback => paints.push(callback),
}, {filename: script});

const tick = () => new Promise(resolve => setImmediate(resolve));
async function paint() {
  for (const callback of paints.splice(0)) callback(0);
  await tick();
}
async function finishAssets() {
  for (const image of pendingImages.splice(0)) image.onload();
  for (const image of images) image.finishDecode();
  await tick();
}
async function ready() { await finishAssets(); await paint(); }
function shown(frame) {
  assert.equal(get('dataset-panels').dataset.frame, String(frame));
  assert.match(get('dataset-rgb').src, new RegExp(`/rgb/0000${frame}\\.png$`));
  assert.equal(get('dataset-mask').frameSource, get('dataset-rgb').src);
  assert.equal(get('dataset-panels').getAttribute('aria-busy'), 'false');
  assert.equal(get('instance-details').hidden, false);
}

(async () => {
  await ready();
  shown(0);
  const resizes = get('dataset-mask').resizes;
  const draws = get('dataset-mask').draws;
  get('frame-next').fire('click');
  assert.equal(get('dataset-panels').getAttribute('aria-busy'), 'true');
  assert.equal(get('instance-details').hidden, false, 'Cold loads must keep the table layout stable');
  assert.equal(get('dataset-mask').draws, draws, 'Keep the previous complete image while loading');
  for (const image of pendingImages.splice(0)) image.onload();
  await tick();
  assert.equal(get('dataset-panels').dataset.frame, '0', 'Network load alone must not publish undecoded images');
  for (const image of images) image.finishDecode();
  await tick();
  assert.equal(get('dataset-panels').dataset.frame, '0', 'Commit both views on the next paint');
  await paint();
  shown(1);
  assert.equal(get('dataset-mask').resizes, resizes, 'Same-size frames must not reset the visible canvas');

  // A decoded older request waiting for paint must not overwrite the newest request.
  get('frame-next').fire('click');
  await finishAssets();
  get('frame-next').fire('click');
  await paint();
  assert.equal(get('dataset-panels').dataset.frame, '1');
  await ready();
  shown(3);
  get('frame-prev').fire('click');
  await tick();
  await paint();
  shown(2);
  get('frame-next').fire('click');
  await tick();
  await paint();
  shown(3);

  // Failed loads hide stale evidence, and a cached frame recovers on a later paint.
  get('frame-next').fire('click');
  for (const image of pendingImages.splice(0)) {
    if (image.src.includes('/rgb/')) image.onerror();
    else { image.onload(); image.finishDecode(); }
  }
  await tick();
  assert.equal(get('dataset-panels').classList.contains('failed'), true);
  assert.equal(get('instance-details').hidden, true);
  get('frame-prev').fire('click');
  assert.equal(get('dataset-panels').classList.contains('failed'), true, 'Do not reveal a failed frame while recovery is pending');
  await tick();
  await paint();
  shown(3);
  assert.equal(get('dataset-panels').classList.contains('failed'), false);
  console.log(JSON.stringify({status: 'passed', language, coldDecode: true, atomicPaint: true,
    stableLayout: true, warmCache: true, latestRequestWins: true, errorRecovery: true}));
})().catch(error => { console.error(error); process.exitCode = 1; });
