'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.join(__dirname, '..', 'extension-navigateur');
const detector = fs.readFileSync(path.join(root, 'detecteur.js'), 'utf8');
const popup = fs.readFileSync(path.join(root, 'popup.js'), 'utf8');

function video({ currentSrc = '', src = null, sources = [], mediaKeys = null } = {}) {
  return { currentSrc, mediaKeys, getAttribute: () => src,
    querySelectorAll: () => sources.map(url => ({ getAttribute: () => url })) };
}
function detect(videos, resources = []) {
  const document = { baseURI: 'https://page.example/watch', querySelectorAll: () => videos };
  const performance = { getEntriesByType: () => resources.map(name => ({ name })) };
  return JSON.parse(JSON.stringify(vm.runInNewContext(detector, { document, performance, URL })));
}

test('manifeste : activation explicite, sans permission globale ni stockage', () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(root, 'manifest.json'), 'utf8'));
  assert.equal(manifest.manifest_version, 3);
  assert.deepEqual(manifest.permissions.sort(), ['activeTab', 'clipboardWrite', 'scripting'].sort());
  assert.equal(manifest.host_permissions, undefined);
});

test('sources HTTPS, manifestes et déduplication ; identifiants et autres URL exclus', () => {
  const result = detect([
    video({ currentSrc: 'https://cdn.example/v.mp4?token=private',
      sources: ['https://cdn.example/v.mp4?token=private', '/playlist.m3u8',
        'https://user:password@cdn.example/secret.mp4', 'javascript:alert(1)'] }),
  ], ['https://cdn.example/v.mp4?token=private', 'https://cdn.example/master.mpd?x=1',
      'https://cdn.example/other.js']);
  assert.equal(result.candidates.length, 3);
  assert.deepEqual(result.candidates.map(x => x.type), ['MP4', 'HLS', 'DASH']);
  assert.equal(result.candidates[0].url, 'https://cdn.example/v.mp4?token=private');
  assert.equal(result.drmDetected, false);
});

test('lecteur DRM : aucun candidat, même si des ressources sont visibles', () => {
  const result = detect([video({ mediaKeys: {}, currentSrc: 'https://cdn.example/a.mp4' })],
    ['https://cdn.example/other.m3u8']);
  assert.equal(result.drmDetected, true);
  assert.deepEqual(result.candidates, []);
});

test('blob signalé, jamais présenté comme lien téléchargeable', () => {
  const result = detect([video({ currentSrc: 'blob:https://page.example/uuid' })]);
  assert.equal(result.blobDetected, true);
  assert.deepEqual(result.candidates, []);
});

function element() {
  return {
    children: [], listeners: {}, textContent: '', disabled: false,
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    addEventListener(type, callback) { this.listeners[type] = callback; },
    setAttribute() {},
  };
}
async function runPopup(frames, tab = { id: 42, url: 'https://page.example/video' }, failAllFrames = false) {
  const elements = { status: element(), results: element(), scan: element() };
  const document = { getElementById: id => elements[id], createElement: () => element() };
  const calls = [];
  const copied = [];
  const chrome = { tabs: { query: async query => { calls.push(['query', query]); return [tab]; } },
    scripting: { executeScript: async request => { calls.push(['executeScript', request]);
      if (failAllFrames && request.target.allFrames) throw new Error('cadre inaccessible');
      return frames; } } };
  const navigator = { clipboard: { writeText: async value => copied.push(value) } };
  const context = vm.createContext({ document, chrome, navigator });
  vm.runInContext(popup, context);
  await new Promise(resolve => setImmediate(resolve));
  return { elements, calls, copied };
}

test('popup : onglet actif seulement, déduplication et copie explicite', async () => {
  const item = { url: 'https://cdn.example/a.mp4?secret=1', host: 'cdn.example', type: 'MP4' };
  const { elements, calls, copied } = await runPopup([{ result: { candidates: [item] } },
    { result: { candidates: [item] } }]);
  assert.equal(calls[0][1].active, true);
  assert.equal(calls[1][1].target.tabId, 42);
  assert.deepEqual(Array.from(calls[1][1].files), ['detecteur.js']);
  assert.equal(elements.results.children.length, 1);
  assert.deepEqual(copied, []);
  const button = elements.results.children[0].children[1];
  await button.listeners.click();
  assert.deepEqual(copied, [item.url]);
  assert.match(elements.status.textContent, /copié/);
});

test('popup : une détection DRM bloque tous les cadres', async () => {
  const { elements } = await runPopup([{ result: { candidates: [{ url: 'https://x/a.mp4', type: 'MP4', host: 'x' }] } },
    { result: { drmDetected: true, candidates: [] } }]);
  assert.equal(elements.results.children.length, 0);
  assert.match(elements.status.textContent, /protégé/);
});

test('popup : page interne du navigateur non analysée', async () => {
  const { elements, calls } = await runPopup([], { id: 3, url: 'edge://settings' });
  assert.equal(calls.length, 1);
  assert.match(elements.status.textContent, /page web/);
});


test('popup : repli sur la page principale si des cadres sont inaccessibles', async () => {
  const item = { url: 'https://cdn.example/a.mp4', host: 'cdn.example', type: 'MP4' };
  const { elements, calls } = await runPopup([{ result: { candidates: [item] } }], undefined, true);
  assert.equal(calls.length, 3);
  assert.equal(calls[1][1].target.allFrames, true);
  assert.equal(calls[2][1].target.allFrames, undefined);
  assert.equal(elements.results.children.length, 1);
  assert.match(elements.status.textContent, /lecteurs intégrés/);
});
