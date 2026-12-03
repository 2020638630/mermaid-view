// Run with Node.js: node tests/frontend_regression.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function harness() {
  const elements = new Map();
  const element = () => ({value: '', textContent: '', innerHTML: '', style: {}, dataset: {},
    classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
    querySelectorAll() { return []; }, addEventListener() {}, focus() {}});
  const context = vm.createContext({console, URLSearchParams, performance, confirm: () => true,
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    window: {addEventListener() {}, location: {search: ''}},
    document: {getElementById(id) { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); },
      body: element(), addEventListener() {}, querySelectorAll: () => []}});
  const source = fs.readFileSync(path.join(__dirname, '../static/app.js'), 'utf8');
  vm.runInContext(source + `
    showToast = () => {}; setEngineStatus = () => {}; updateFileBadge = () => {}; updateEditorStats = () => {};
    scheduleMeasure = () => {}; triggerRender = () => {}; runLint = () => {}; renderAiPreview = () => {};
    globalThis.subject = {state, el, saveFile, openFile, confirmSaveAs, editorFileContent,
      insertAiResult, renderPreview, requestAutoFix, applyPendingFix,
      openAiRepairForBlock, triggerAiGenerate, closeModal, calculateExportBounds, insertDiagramAtCursor,
      setRepairTarget(value) { aiRepairTarget = value; aiResultTarget = value; }};
  `, context);
  return {context, ...context.subject};
}

const reply = data => ({ok: true, status: 200, json: async () => data});

async function run() {
  const results = [];
  async function test(name, body) { await body(); results.push(name); }

  await test('export bounds include negative text overflow and original viewBox plus padding', () => {
    const h = harness();
    const b = h.calculateExportBounds({x: -8, y: -8, width: 216, height: 116},
      {x: -27, y: -15, width: 250, height: 150});
    assert.deepEqual(JSON.parse(JSON.stringify(b)), {x: -51, y: -39, width: 298, height: 198});
    const fallback = h.calculateExportBounds({x: 0, y: 0, width: 100, height: 80}, {x: 0, y: 0, width: 0, height: 0});
    assert.equal(fallback.width, 148); assert.equal(fallback.height, 128);
    assert.throws(() => h.calculateExportBounds(null, {x: NaN, y: 0, width: 10, height: 10}));
  });

  await test('offline fishbone insertion preserves an unsaved diagram and avoids nested fences', () => {
    const h = harness();
    const original = '```mermaid\nflowchart TD\nA-->B\n```\n末尾记录';
    h.el.editor.value = original; h.el.editor.selectionStart = h.el.editor.selectionEnd = 20;
    h.insertDiagramAtCursor('fishbone\n  title 问题\n  人员\n    待验证原因');
    assert.ok(h.el.editor.value.startsWith('```mermaid\nflowchart TD\nA-->B\n```'));
    assert.ok(h.el.editor.value.endsWith('末尾记录'));
    assert.equal((h.el.editor.value.match(/```/g) || []).length, 4);
    assert.equal(h.state.isDirty, true);
  });

  await test('inserting into an unclosed fence closes it before adding a new diagram', () => {
    for (const fence of ['```', '~~~~']) {
      const h = harness();
      const original = fence + 'mermaid\nflowchart TD\nA-->B';
      h.el.editor.value = original; h.el.editor.selectionStart = h.el.editor.selectionEnd = original.length;
      h.insertDiagramAtCursor('fishbone\n  title 问题\n  分类');
      assert.ok(h.el.editor.value.startsWith(original + '\n' + fence + '\n'));
      assert.ok(h.el.editor.value.includes('\n```mermaid\nfishbone'));
    }
  });

  await test('AI retries retain the selected fishbone template from request start', async () => {
    const h = harness(); h.el.aiModal.dataset.mode = 'generate'; h.el.aiPrompt.value = '分析问题';
    h.el.aiType.value = 'fishbone'; h.context.document.getElementById('aiFishboneTemplate').value = 'manufacturing-6m';
    let calls = 0;
    h.context.mermaid = {parse: async () => { if (calls === 1) throw new Error('retry'); }};
    h.context.fetch = async (url, options) => {
      calls++; assert.equal(JSON.parse(options.body).fishbone_template_id, 'manufacturing-6m');
      h.context.document.getElementById('aiFishboneTemplate').value = 'delivery-delay';
      return reply({code: 'candidate'});
    };
    await h.triggerAiGenerate(); assert.equal(calls, 2);
  });

  await test('mmd saves code without Markdown fences and rejects multiple blocks', () => {
    const h = harness();
    assert.equal(h.editorFileContent('图.mmd', '```mermaid\nflowchart TD\nA-->B\n```'), 'flowchart TD\nA-->B\n');
    assert.throws(() => h.editorFileContent('图.mmd', '```mermaid\nA\n```\n```mermaid\nB\n```'));
  });
  await test('typing during save remains dirty', async () => {
    const h = harness(); let finish;
    h.state.currentFile = 'a.md'; h.state.currentMtime = 1; h.state.isDirty = true; h.el.editor.value = 'sent';
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const saving = h.saveFile(); h.el.editor.value = 'sent plus new edit'; finish(reply({ok: true, mtime: 2}));
    await saving; assert.equal(h.state.isDirty, true); assert.equal(h.state.currentMtime, 2);
  });
  await test('late save response cannot alter a different document', async () => {
    const h = harness(); let finish;
    h.state.currentFile = 'a.md'; h.el.editor.value = 'A';
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const saving = h.saveFile(); h.state.documentId++; h.state.currentFile = 'b.md'; h.state.currentMtime = 8; h.state.isDirty = true;
    finish(reply({ok: true, mtime: 2})); await saving;
    assert.equal(h.state.currentMtime, 8); assert.equal(h.state.isDirty, true);
  });
  await test('cancel open preserves editor and does not fetch', async () => {
    const h = harness(); h.state.isDirty = true; h.el.editor.value = 'keep'; h.context.confirm = () => false;
    h.context.fetch = () => { throw new Error('Unexpected fetch'); };
    await h.openFile('b.md'); assert.equal(h.el.editor.value, 'keep');
  });
  await test('editing while open is pending preserves new edits', async () => {
    const h = harness(); let finish; h.el.editor.value = 'original';
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const opening = h.openFile('b.md'); h.el.editor.value = 'new edit';
    finish(reply({path: 'b.md', content: 'B', mtime: 2})); await opening;
    assert.equal(h.el.editor.value, 'new edit'); assert.equal(h.state.currentFile, null);
  });
  await test('save as asks before overwriting an existing target', async () => {
    const h = harness(); h.state.browseCurrentDir = 'D:/docs'; h.el.editor.value = 'new'; h.state.isDirty = true;
    h.context.document.getElementById('saveAsFileName').value = 'existing.md';
    let calls = 0; h.context.fetch = async (url, options) => { calls++; assert.equal(JSON.parse(options.body).force, false); return reply({conflict: true}); };
    h.context.confirm = () => false; await h.confirmSaveAs();
    assert.equal(calls, 1); assert.equal(h.state.currentFile, null); assert.equal(h.state.isDirty, true);
  });
  await test('AI repair changes the selected duplicate block and preserves dollar tokens', () => {
    const h = harness(); const source = '```mermaid\nflowchart TD\nA-->B\n```\n\n```mermaid\nflowchart TD\nA-->B\n```';
    h.el.editor.value = source; h.el.aiModal.dataset = {mode: 'repair', blockIdx: '1'};
    h.el.aiResultCode.value = 'flowchart LR\nX["$&"]-->Y';
    h.setRepairTarget({source, documentId: 0, block: {code_start_line: 7, end_line: 9}});
    h.insertAiResult();
    assert.equal(h.el.editor.value, '```mermaid\nflowchart TD\nA-->B\n```\n\n```mermaid\nflowchart LR\nX["$&"]-->Y\n```');
  });
  await test('stale AI repair cannot replace edited content', () => {
    const h = harness(); h.el.editor.value = 'new'; h.el.aiModal.dataset = {mode: 'repair', blockIdx: '0'}; h.el.aiResultCode.value = 'fixed';
    h.setRepairTarget({source: 'old', documentId: 0}); h.insertAiResult(); assert.equal(h.el.editor.value, 'new');
  });
  await test('cancel new canvas preserves unsaved edits', () => {
    const h = harness(); h.state.isDirty = true; h.el.editor.value = 'keep'; h.context.confirm = () => false;
    h.context.window.handleDesktopWakeup({action: 'new'}); assert.equal(h.el.editor.value, 'keep'); assert.equal(h.state.isDirty, true);
  });
  await test('cancel desktop close keeps unsaved state and does not call bridge', () => {
    const h = harness(); h.state.isDirty = true; h.context.confirm = () => false;
    h.context.window.pywebview = {api: {close_app() { throw new Error('Unexpected close'); }}};
    h.context.window.closeDesktopApp(); assert.equal(h.state.isDirty, true);
  });
  await test('clearing editor invalidates an earlier pending render', async () => {
    const h = harness(); let finish; h.el.editor.value = 'old';
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const rendering = h.renderPreview(); h.el.editor.value = ''; await h.renderPreview();
    const empty = h.el.preview.innerHTML; finish(reply({html: 'stale', blocks: []})); await rendering;
    assert.equal(h.el.preview.innerHTML, empty);
  });
  await test('a pending automatic fix cannot discard newer edits', async () => {
    const h = harness(); let finish; h.el.editor.value = 'old';
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const fixing = h.requestAutoFix(); h.el.editor.value = 'new';
    finish(reply({fixed_markdown: 'fixed old', applied: [{block_index: 0, applied: ['rule']}]}));
    await fixing; h.applyPendingFix(); assert.equal(h.el.editor.value, 'new');
  });
  await test('late AI response from a closed session cannot become the new target result', async () => {
    const h = harness(); let finish;
    h.el.editor.value = 'document B'; h.el.aiType.value = 'auto';
    h.openAiRepairForBlock(0, 'A', 'error A');
    h.setRepairTarget({source: 'document A', documentId: 0, block: {code_start_line: 2, end_line: 3}});
    h.context.fetch = () => new Promise(resolve => { finish = resolve; });
    const generating = h.triggerAiGenerate();
    h.closeModal('aiModal'); h.openAiRepairForBlock(1, 'B', 'error B');
    h.setRepairTarget({source: 'document B', documentId: 0, block: {code_start_line: 2, end_line: 3}});
    h.el.aiResultCode.value = '';
    finish(reply({code: 'fixed A'})); await generating;
    assert.equal(h.el.aiResultCode.value, ''); h.insertAiResult();
    assert.equal(h.el.editor.value, 'document B');
  });
  return {passed: results.length, tests: results};
}

module.exports = run;
if (require.main === module) run().then(result => console.log(JSON.stringify(result, null, 2))).catch(error => { console.error(error); process.exitCode = 1; });
