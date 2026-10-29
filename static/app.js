/**
 * Mermaid View 全功能前端控制器
 * 包含：双栏实时预览、本地文件读写与外改监视、语法诊断与一键纠正、AI 自动生成与自愈重试环。
 */

// 全局应用状态
const state = {
  currentFile: null,      // 当前打开的文件绝对路径
  currentMtime: null,     // 当前文件的服务端 mtime
  isDirty: false,         // 本地是否有未保存修改
  externalConflict: false,// 是否检测到外部修改冲突
  autoRender: true,       // 是否开启实时防抖渲染
  autoWatch: true,        // 是否开启外部文件监视
  watchTimer: null,       // 外改监视轮询定时器
  debounceTimer: null,    // 渲染防抖定时器
  lintDebounceTimer: null,// 语法检查防抖定时器
  aiConfig: null,         // 当前 AI 配置（脱敏）
  allowedRoots: [],       // 服务端允许的目录
  browseCurrentDir: null, // 目录浏览器当前路径
};

// DOM 元素引用
const el = {
  editor: document.getElementById('editor'),
  preview: document.getElementById('preview'),
  fileBadge: document.getElementById('fileBadge'),
  conflictBar: document.getElementById('conflictBar'),
  statusPill: document.getElementById('statusPill'),
  lineCount: document.getElementById('lineCount'),
  autoRenderCheck: document.getElementById('autoRenderCheck'),
  autoWatchCheck: document.getElementById('autoWatchCheck'),
  diagPanel: document.getElementById('diagPanel'),
  diagCount: document.getElementById('diagCount'),
  diagList: document.getElementById('diagList'),
  recentDropdown: document.getElementById('recentDropdown'),
  recentMenu: document.getElementById('recentMenu'),
  // 模态框
  browseModal: document.getElementById('browseModal'),
  browseList: document.getElementById('browseList'),
  browsePath: document.getElementById('browsePath'),
  fixModal: document.getElementById('fixModal'),
  fixDiffBefore: document.getElementById('fixDiffBefore'),
  fixDiffAfter: document.getElementById('fixDiffAfter'),
  fixAppliedList: document.getElementById('fixAppliedList'),
  aiModal: document.getElementById('aiModal'),
  aiPrompt: document.getElementById('aiPrompt'),
  aiType: document.getElementById('aiType'),
  aiResultWrap: document.getElementById('aiResultWrap'),
  aiResultCode: document.getElementById('aiResultCode'),
  aiPreview: document.getElementById('aiPreview'),
  aiStatus: document.getElementById('aiStatus'),
  aiInsertBtn: document.getElementById('aiInsertBtn'),
  settingsModal: document.getElementById('settingsModal'),
  aiBaseUrl: document.getElementById('aiBaseUrl'),
  aiApiKey: document.getElementById('aiApiKey'),
  aiModel: document.getElementById('aiModel'),
  aiProxy: document.getElementById('aiProxy'),
  aiTestStatus: document.getElementById('aiTestStatus'),
};

// 待应用的语法修复暂存与错误块缓存、并发渲染版本号
let pendingFixedMarkdown = null;
const errorBlockCache = new Map();
let currentRenderSeq = 0;

// ==========================================
// 1. 初始化与 Mermaid 配置
// ==========================================
function initMermaid() {
  if (typeof mermaid === 'undefined') {
    setStatus('✗ Mermaid 库未加载', '#f38ba8');
    return;
  }
  try {
    mermaid.initialize({
      startOnLoad: false,
      theme: 'default',
      securityLevel: 'strict',
      flowchart: { useMaxWidth: true, htmlLabels: true, curve: 'basis' },
      sequence: { useMaxWidth: true },
      er: { useMaxWidth: true },
    });
    setStatus('✓ 引擎已就绪', '#a6e3a1');
  } catch (err) {
    setStatus('✗ 初始化失败', '#f38ba8');
    console.error('Mermaid 初始化异常:', err);
  }
}

function setStatus(text, bg) {
  el.statusPill.textContent = text;
  el.statusPill.style.background = bg;
}

// ==========================================
// 2. 文件系统集成与外改监视
// ==========================================
async function initApp() {
  initMermaid();

  // 获取初始配置与 CLI 传参
  try {
    const res = await fetch('/api/initial');
    const data = await res.json();
    state.allowedRoots = data.allowed_roots || [];

    if (data.cli_file) {
      await openFile(data.cli_file);
    } else {
      updateFileBadge();
      triggerRender();
      runLint();
    }
  } catch (err) {
    console.error('初始化数据加载失败:', err);
    triggerRender();
  }

  // 启动外部文件监视轮询（1.5 秒）
  startWatchPoll();
}

function updateFileBadge() {
  if (!state.currentFile) {
    el.fileBadge.textContent = '📄 未关联本地文件 (剪贴板模式)';
    el.fileBadge.classList.remove('dirty');
    return;
  }
  const name = state.currentFile.split(/[/\\]/).pop();
  el.fileBadge.textContent = (state.isDirty ? '● ' : '') + name;
  el.fileBadge.title = state.currentFile;
  el.fileBadge.classList.toggle('dirty', state.isDirty);
}

function markDirty(dirty = true) {
  state.isDirty = dirty;
  updateFileBadge();
}

async function openFile(filePath) {
  try {
    const res = await fetch(`/api/file?path=${encodeURIComponent(filePath)}`);
    const data = await res.json();
    if (data.error) {
      alert(`无法打开文件: ${data.error}`);
      return;
    }

    state.currentFile = data.path;
    state.currentMtime = data.mtime;
    state.isDirty = false;
    state.externalConflict = false;
    el.conflictBar.classList.remove('active');

    // 若是 .mmd 纯图文件，且不含 markdown 块，则包装为 markdown
    let content = data.content;
    if (data.is_mmd && !content.includes('```mermaid')) {
      content = '```mermaid\n' + content + '\n```';
    }

    el.editor.value = content;
    updateFileBadge();
    updateLineCount();
    triggerRender();
    runLint();
  } catch (err) {
    alert(`网络请求异常: ${err.message}`);
  }
}

async function saveFile(force = false) {
  if (!state.currentFile) {
    // 尚未关联文件时弹出另存为浏览器
    openBrowseModal(true);
    return;
  }

  const payload = {
    path: state.currentFile,
    content: el.editor.value,
    base_mtime: force ? null : state.currentMtime,
  };

  try {
    const res = await fetch('/api/file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (data.conflict) {
      state.externalConflict = true;
      el.conflictBar.classList.add('active');
      return;
    }

    if (data.error) {
      alert(`保存失败: ${data.error}`);
      return;
    }

    state.currentMtime = data.mtime;
    markDirty(false);
    state.externalConflict = false;
    el.conflictBar.classList.remove('active');
    setStatus('✓ 已保存至本地', '#a6e3a1');
    setTimeout(() => setStatus('✓ 引擎已就绪', '#313244'), 2000);
  } catch (err) {
    alert(`保存异常: ${err.message}`);
  }
}

function startWatchPoll() {
  if (state.watchTimer) clearInterval(state.watchTimer);
  state.watchTimer = setInterval(async () => {
    if (!state.autoWatch || !state.currentFile || state.externalConflict) return;

    try {
      const res = await fetch(`/api/file/stat?path=${encodeURIComponent(state.currentFile)}`);
      const data = await res.json();
      if (!data.exists) return;

      // 比对 mtime
      if (state.currentMtime && Math.abs(data.mtime - state.currentMtime) > 0.5) {
        if (!state.isDirty) {
          // 编辑器无未保存修改时，静默自动重载
          console.log('[Watch] 检测到外部修改，自动刷新内容');
          await openFile(state.currentFile);
        } else {
          // 有未保存修改时，激活冲突提示条
          state.externalConflict = true;
          el.conflictBar.classList.add('active');
        }
      }
    } catch (e) {
      // 忽略短暂网络失败
    }
  }, 1500);
}

// 冲突条响应
function reloadExternalFile() {
  if (confirm('重新加载将覆盖当前编辑器中未保存的内容，确认继续？')) {
    openFile(state.currentFile);
  }
}

function overwriteExternalFile() {
  saveFile(true);
}

// 目录浏览器
async function openBrowseModal(isSaveAs = false) {
  el.browseModal.classList.add('active');
  el.browseModal.dataset.mode = isSaveAs ? 'save' : 'open';
  document.getElementById('browseModalTitle').textContent = isSaveAs ? '📁 另存为本地文件' : '📁 打开本地文件';
  await browseDirectory(state.browseCurrentDir);
}

async function browseDirectory(dirPath) {
  try {
    const url = dirPath ? `/api/browse?path=${encodeURIComponent(dirPath)}` : '/api/browse';
    const res = await fetch(url);
    const data = await res.json();
    if (data.error) {
      alert(data.error);
      return;
    }

    state.browseCurrentDir = data.current;
    el.browsePath.textContent = data.current;
    el.browseList.innerHTML = '';

    // 上级目录
    if (data.parent) {
      const row = document.createElement('div');
      row.className = 'file-row dir';
      row.innerHTML = '<span class="icon">📁</span><span class="name">.. (上级目录)</span>';
      row.onclick = () => browseDirectory(data.parent);
      el.browseList.appendChild(row);
    }

    data.entries.forEach(item => {
      const row = document.createElement('div');
      row.className = `file-row ${item.is_dir ? 'dir' : 'file'}`;
      row.innerHTML = `
        <span class="icon">${item.is_dir ? '📁' : '📄'}</span>
        <span class="name">${escapeHtml(item.name)}</span>
        <span class="meta">${item.is_dir ? '目录' : (item.size ? Math.round(item.size/1024) + ' KB' : '')}</span>
      `;
      row.onclick = () => {
        if (item.is_dir) {
          browseDirectory(item.path);
        } else {
          closeModal('browseModal');
          openFile(item.path);
        }
      };
      el.browseList.appendChild(row);
    });
  } catch (err) {
    alert(`浏览目录失败: ${err.message}`);
  }
}

// 最近文件菜单
async function toggleRecentDropdown() {
  const isHidden = el.recentMenu.style.display !== 'flex';
  if (isHidden) {
    const res = await fetch('/api/recent');
    const data = await res.json();
    el.recentMenu.innerHTML = '';
    const list = data.recent || [];
    if (list.length === 0) {
      el.recentMenu.innerHTML = '<div style="padding:8px 12px;font-size:11px;color:#888;">暂无记录</div>';
    } else {
      list.forEach(p => {
        const item = document.createElement('button');
        item.className = 'dropdown-item';
        item.textContent = p.split(/[/\\]/).pop() + ` (${p})`;
        item.title = p;
        item.onclick = () => {
          el.recentMenu.classList.remove('active');
          el.recentMenu.style.display = 'none';
          openFile(p);
        };
        el.recentMenu.appendChild(item);
      });
    }
    el.recentMenu.classList.add('active');
    el.recentMenu.style.display = 'flex';
  } else {
    el.recentMenu.classList.remove('active');
    el.recentMenu.style.display = 'none';
  }
}

// ==========================================
// 3. 双栏实时渲染与权威验证
// ==========================================
function updateLineCount() {
  const count = el.editor.value.split('\n').length;
  el.lineCount.textContent = `${count} 行`;
}

function triggerRender() {
  renderPreview();
}

async function renderPreview() {
  const md = el.editor.value;
  if (!md.trim()) {
    el.preview.innerHTML = '<p style="color:#999;padding:20px;">在左侧输入 Markdown 或 Mermaid 源码…</p>';
    return;
  }

  // 递增当前渲染版本序列号，废弃所有更早启动但尚未完成的异步渲染循环
  const seq = ++currentRenderSeq;

  try {
    const res = await fetch('/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md }),
    });
    if (seq !== currentRenderSeq) return;

    const data = await res.json();
    if (seq !== currentRenderSeq) return;

    if (data.error) {
      el.preview.innerHTML = `<div class="mermaid-error-card"><h4>解析错误</h4><pre>${escapeHtml(data.error)}</pre></div>`;
      return;
    }

    el.preview.innerHTML = data.html;

    // 清理可能遗留在 document.body 中的 Mermaid 内部临时节点
    document.querySelectorAll('div[id^="dmermaid-"]').forEach(d => d.remove());

    // 逐块渲染 Mermaid
    const mermaidEls = el.preview.querySelectorAll('pre.mermaid');
    if (mermaidEls.length === 0) return;

    if (typeof mermaid === 'undefined') {
      el.preview.insertAdjacentHTML('beforeend',
        `<div class="mermaid-error-card">⚠ Mermaid 库未加载，无法渲染图表</div>`);
      return;
    }

    let idx = 0;
    let failed = 0;
    for (const pre of mermaidEls) {
      if (seq !== currentRenderSeq) return;
      const code = pre.textContent;
      const blockId = `mermaid-render-${Date.now()}-${idx++}`;
      try {
        const { svg } = await mermaid.render(blockId, code);
        if (seq !== currentRenderSeq) return;
        pre.innerHTML = svg;
      } catch (err) {
        if (seq !== currentRenderSeq) return;
        failed++;
        const rawErrMsg = err && err.message ? err.message : String(err);
        const blockIdx = idx - 1;
        errorBlockCache.set(blockIdx, { code, errMsg: rawErrMsg });
        const friendlyInfo = formatFriendlyMermaidError(rawErrMsg);

        // 清理失败时产生的临时节点
        document.querySelectorAll('div[id^="dmermaid-"]').forEach(d => d.remove());

        // 重置 pre 样式，杜绝 flex 居中与默认白底影响错误卡片全宽排版
        pre.style.display = 'block';
        pre.style.background = 'transparent';
        pre.style.padding = '0';
        pre.style.border = 'none';

        pre.innerHTML = `
          <div class="mermaid-error-card">
            <h4>
              <span>⚠ 图表 #${idx} 语法解析失败</span>
              <span style="font-size:11px;font-weight:normal;color:#be123c;">${escapeHtml(friendlyInfo.summary)}</span>
            </h4>
            <div style="font-size:12px;margin:6px 0;color:#881337;">${escapeHtml(friendlyInfo.detail)}</div>
            <pre style="max-height:120px;overflow:auto;margin:6px 0;">${escapeHtml(rawErrMsg)}</pre>
            <div class="error-actions">
              <button class="btn btn-ai" onclick="handleAiRepairClick(${blockIdx})">
                ✨ 让 AI 修复此图
              </button>
              <button class="btn" onclick="requestAutoFix()">
                ⚡ 一键语法纠错
              </button>
              <button class="btn" onclick="locateEditorBlock(${blockIdx})">
                🔍 定位代码
              </button>
            </div>
          </div>
        `;
      }
    }

    if (seq !== currentRenderSeq) return;
    if (failed === 0) {
      setStatus(`✓ 渲染 ${mermaidEls.length} 个图表`, '#a6e3a1');
    } else {
      setStatus(`⚠ ${failed}/${mermaidEls.length} 失败`, '#f38ba8');
    }
  } catch (err) {
    if (seq !== currentRenderSeq) return;
    el.preview.innerHTML = `<div class="mermaid-error-card"><h4>请求失败</h4><pre>${escapeHtml(err.message)}</pre></div>`;
  }
}

function formatFriendlyMermaidError(rawMsg) {
  let summary = '语法不符合规范';
  let detail = '请检查连线箭头、节点括号配对或首行图表类型声明。';

  const lineMatch = rawMsg.match(/line\s+(\d+)/i);
  const lineTip = lineMatch ? ` (第 ${lineMatch[1]} 行)` : '';

  if (/unknown diagram type|no diagram type/i.test(rawMsg)) {
    summary = '未知图表类型声明' + lineTip;
    detail = '首行图表类型可能有拼写错误，请检查如 flowchart / sequenceDiagram / erDiagram。';
  } else if (/expecting/i.test(rawMsg)) {
    summary = '符号或节点语法错误' + lineTip;
    detail = '此处包含无法识别的特殊符号、缺少连线目标或括号/引号未成对闭合。';
  } else if (/lexical error/i.test(rawMsg)) {
    summary = '词法字符错误' + lineTip;
    detail = '包含非法字符或全角标点，建议点击「⚡ 一键语法纠错」自动修复。';
  }

  return { summary, detail };
}

// ==========================================
// 4. 语法诊断与一键纠错
// ==========================================
async function runLint() {
  const md = el.editor.value;
  try {
    const res = await fetch('/api/lint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md }),
    });
    const data = await res.json();
    if (data.error) return;

    renderDiagnostics(data.blocks || []);
  } catch (e) {
    console.error('语法检查请求异常:', e);
  }
}

function renderDiagnostics(blocks) {
  el.diagList.innerHTML = '';
  let totalIssues = 0;

  blocks.forEach(blk => {
    (blk.diagnostics || []).forEach(d => {
      totalIssues++;
      const item = document.createElement('div');
      item.className = `diag-item ${d.severity}`;
      item.innerHTML = `
        <span class="diag-badge ${d.severity}">${d.severity}</span>
        <span class="diag-line">第 ${d.doc_line} 行</span>
        <span class="diag-msg">${escapeHtml(d.message)}</span>
        ${d.auto_fixable ? '<span class="diag-fixable">⚡可自动修复</span>' : ''}
      `;
      item.onclick = () => jumpToLine(d.doc_line);
      el.diagList.appendChild(item);
    });
  });

  el.diagCount.textContent = totalIssues > 0 ? `(${totalIssues} 个问题)` : '(正常)';
  el.diagCount.style.color = totalIssues > 0 ? 'var(--warning)' : 'var(--success)';
}

function jumpToLine(lineNum) {
  const lines = el.editor.value.split('\n');
  if (lineNum < 1 || lineNum > lines.length) return;

  let pos = 0;
  for (let i = 0; i < lineNum - 1; i++) {
    pos += lines[i].length + 1;
  }
  const endPos = pos + lines[lineNum - 1].length;

  el.editor.focus();
  el.editor.setSelectionRange(pos, endPos);

  // 滚动对应高度
  const lineHeight = 21; // 估算行高
  el.editor.scrollTop = Math.max(0, (lineNum - 5) * lineHeight);
}

function locateEditorBlock(blockIndex) {
  // 定位到第 blockIndex 个 ```mermaid
  const text = el.editor.value;
  let fromIndex = 0;
  let targetPos = -1;
  for (let i = 0; i <= blockIndex; i++) {
    targetPos = text.indexOf('```mermaid', fromIndex);
    if (targetPos === -1) break;
    fromIndex = targetPos + 10;
  }
  if (targetPos !== -1) {
    el.editor.focus();
    el.editor.setSelectionRange(targetPos, targetPos + 10);
    const lineNum = text.slice(0, targetPos).split('\n').length;
    el.editor.scrollTop = Math.max(0, (lineNum - 5) * 21);
  }
}

async function requestAutoFix() {
  const md = el.editor.value;
  try {
    const res = await fetch('/api/lint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md, fix: true }),
    });
    const data = await res.json();
    if (data.error) {
      alert(data.error);
      return;
    }

    if (!data.applied || data.applied.length === 0) {
      alert('当前 Mermaid 图表未发现可确切自动修复的规则问题。');
      return;
    }

    pendingFixedMarkdown = data.fixed_markdown;
    el.fixDiffBefore.textContent = md;
    el.fixDiffAfter.textContent = data.fixed_markdown;
    el.fixAppliedList.innerHTML = data.applied.map(a =>
      `<li>图表 #${a.block_index + 1}: ${escapeHtml(a.applied.join(', '))}</li>`
    ).join('');

    el.fixModal.classList.add('active');
  } catch (err) {
    alert(`修复请求失败: ${err.message}`);
  }
}

function applyPendingFix() {
  if (pendingFixedMarkdown !== null) {
    el.editor.value = pendingFixedMarkdown;
    markDirty(true);
    closeModal('fixModal');
    triggerRender();
    runLint();
    setStatus('✓ 已应用语法修复', '#a6e3a1');
  }
}

// ==========================================
// 5. AI 流程图生成、自愈重试环与设置
// ==========================================
function openAiModal() {
  el.aiPrompt.value = '';
  el.aiResultWrap.style.display = 'none';
  el.aiStatus.textContent = '';
  el.aiInsertBtn.style.display = 'none';
  el.aiModal.classList.add('active');
}

function handleAiRepairClick(blockIdx) {
  const cached = errorBlockCache.get(blockIdx);
  if (!cached) return;
  openAiRepairForBlock(blockIdx, cached.code, cached.errMsg);
}

function openAiRepairForBlock(blockIdx, code, errContext) {
  el.aiPrompt.value = `修复该图表的语法错误并优化排版`;
  el.aiModal.dataset.mode = 'repair';
  el.aiModal.dataset.currentCode = code;
  el.aiModal.dataset.errorContext = errContext;
  el.aiModal.dataset.blockIdx = blockIdx;

  el.aiResultWrap.style.display = 'none';
  el.aiStatus.textContent = `已载入图表 #${blockIdx + 1} 报错上下文，点击下方按钮开始修复。`;
  el.aiInsertBtn.style.display = 'none';
  el.aiModal.classList.add('active');
}

/**
 * 核心：调用 AI 并进入【自愈重试环】
 */
async function triggerAiGenerate() {
  const mode = el.aiModal.dataset.mode || 'generate';
  const prompt = el.aiPrompt.value.trim();
  const diagramType = el.aiType.value;
  const currentCode = el.aiModal.dataset.currentCode || '';
  const errorContext = el.aiModal.dataset.errorContext || '';

  if (mode === 'generate' && !prompt) {
    alert('请填写需求描述');
    return;
  }

  el.aiStatus.textContent = '🤖 正在向 AI 模型发起请求，请稍候...';
  el.aiResultWrap.style.display = 'none';
  el.aiInsertBtn.style.display = 'none';

  let maxAttempts = 2; // 最多自动自愈修复 2 次
  let attempt = 0;
  let codeCandidate = '';
  let lastError = '';

  while (attempt <= maxAttempts) {
    attempt++;
    const isRetry = attempt > 1;
    if (isRetry) {
      el.aiStatus.textContent = `🔄 第 ${attempt - 1} 次尝试解析未通过，正在启动自愈修复...`;
    }

    try {
      const payload = {
        action: isRetry ? 'repair' : mode,
        instruction: prompt,
        diagram_type: diagramType,
        current_code: isRetry ? codeCandidate : currentCode,
        error_context: isRetry ? lastError : errorContext,
      };

      const res = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (data.error) {
        el.aiStatus.textContent = `❌ ${data.error}`;
        return;
      }

      codeCandidate = data.code;

      // 权威终审：在前端运行 mermaid.parse(codeCandidate)
      try {
        if (typeof mermaid !== 'undefined' && mermaid.parse) {
          await mermaid.parse(codeCandidate);
        }
        // 校验通过！跳出循环
        el.aiStatus.textContent = `🎉 生成成功！${isRetry ? `(已通过 ${attempt - 1} 次自愈纠错)` : ''}`;
        break;
      } catch (parseErr) {
        lastError = parseErr && parseErr.message ? parseErr.message : String(parseErr);
        console.warn(`[Self-Healing] Candidate parse failed on attempt ${attempt}:`, lastError);
        if (attempt > maxAttempts) {
          el.aiStatus.textContent = `⚠ 经历 ${maxAttempts} 次尝试，仍存在语法警告，可手动微调。`;
        }
      }
    } catch (netErr) {
      el.aiStatus.textContent = `❌ 网络连接失败: ${netErr.message}`;
      return;
    }
  }

  // 展示生成结果与即时预览
  el.aiResultCode.value = codeCandidate;
  el.aiResultWrap.style.display = 'flex';
  el.aiInsertBtn.style.display = 'inline-flex';

  // 在弹窗右侧做预览
  renderAiPreview(codeCandidate);
}

async function renderAiPreview(code) {
  el.aiPreview.innerHTML = '<span style="color:#888;">正在渲染预览...</span>';
  try {
    const id = `mermaid-ai-preview-${Date.now()}`;
    const { svg } = await mermaid.render(id, code);
    el.aiPreview.innerHTML = svg;
  } catch (e) {
    el.aiPreview.innerHTML = `<div class="mermaid-error-card">预览失败: ${escapeHtml(e.message)}</div>`;
  }
}

function findEnclosingCodeBlock(text, cursorPos) {
  const lines = text.split('\n');
  let offset = 0;
  let inBlock = false;
  let blockStart = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const isFence = line.trim().startsWith('```');
    const lineStart = offset;
    const lineEnd = offset + line.length;

    if (isFence) {
      if (!inBlock) {
        inBlock = true;
        blockStart = lineStart;
      } else {
        inBlock = false;
        // 若光标落在已有代码块内部（从起点围栏到闭合围栏）
        if (cursorPos >= blockStart && cursorPos <= lineEnd) {
          return {
            startOffset: blockStart,
            endOffset: lineEnd,
            // 安全插入点：跳到该代码块之后
            insertAfterOffset: lineEnd + (i < lines.length - 1 ? 1 : 0),
          };
        }
      }
    }
    offset = lineEnd + 1;
  }
  return null;
}

function insertAiResult() {
  const code = el.aiResultCode.value.trim();
  if (!code) return;

  const mode = el.aiModal.dataset.mode;
  if (mode === 'repair' && el.aiModal.dataset.blockIdx !== undefined) {
    // 替换指定块
    const blockIdx = parseInt(el.aiModal.dataset.blockIdx, 10);
    // 简单全文匹配替换或重新插回
    const currentCode = el.aiModal.dataset.currentCode;
    if (el.editor.value.includes(currentCode)) {
      el.editor.value = el.editor.value.replace(currentCode, code);
    } else {
      el.editor.value += `\n\n\`\`\`mermaid\n${code}\n\`\`\`\n`;
    }
  } else {
    // 智能防嵌套插入：光标若在已有代码块内，自动跳出并追加在其后，防止劈裂损坏原图表
    const text = el.editor.value;
    let start = el.editor.selectionStart ?? text.length;
    let end = el.editor.selectionEnd ?? text.length;

    const enclosing = findEnclosingCodeBlock(text, start);
    if (enclosing) {
      start = enclosing.insertAfterOffset;
      end = enclosing.insertAfterOffset;
    }

    const insertSnippet = `\n\n\`\`\`mermaid\n${code}\n\`\`\`\n`;
    el.editor.value = text.slice(0, start) + insertSnippet + text.slice(end);
  }

  markDirty(true);
  closeModal('aiModal');
  triggerRender();
  runLint();
  setStatus('✓ 已插入生成图表', '#a6e3a1');
}

// AI 设置
async function openSettingsModal() {
  try {
    const res = await fetch('/api/config');
    const data = await res.json();
    state.aiConfig = data.ai || {};

    el.aiBaseUrl.value = state.aiConfig.base_url || '';
    el.aiModel.value = state.aiConfig.model || '';
    el.aiProxy.value = state.aiConfig.proxy || '';
    el.aiApiKey.placeholder = state.aiConfig.has_key ? '●●●●●●●● (已配置，留空保留)' : '请输入 API Key';
    el.aiApiKey.value = '';
    el.aiTestStatus.textContent = '';

    el.settingsModal.classList.add('active');
  } catch (e) {
    alert('加载配置失败: ' + e.message);
  }
}

async function saveSettings(closeOnSave = true) {
  const payload = {
    ai: {
      base_url: el.aiBaseUrl.value.trim(),
      model: el.aiModel.value.trim(),
      proxy: el.aiProxy.value.trim(),
    }
  };
  if (el.aiApiKey.value.trim()) {
    payload.ai.api_key = el.aiApiKey.value.trim();
  }

  try {
    const res = await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (data.ok) {
      if (closeOnSave) {
        closeModal('settingsModal');
        setStatus('✓ 设置已保存', '#a6e3a1');
      }
      return true;
    }
    return false;
  } catch (e) {
    alert('保存设置失败: ' + e.message);
    return false;
  }
}

async function testAiConnection() {
  el.aiTestStatus.textContent = '⏳ 正在连接测试，请稍候...';
  el.aiTestStatus.style.color = 'var(--accent)';

  // 先暂存当前界面的最新配置，但绝不关闭弹窗！
  const saved = await saveSettings(false);
  if (!saved) {
    el.aiTestStatus.textContent = '✗ 保存临时配置失败，请重试';
    el.aiTestStatus.style.color = 'var(--danger)';
    return;
  }

  try {
    const res = await fetch('/api/test_ai', { method: 'POST' });
    const data = await res.json();
    if (data.ok) {
      el.aiTestStatus.textContent = `✓ 连通成功! 模型回复: "${data.reply}"`;
      el.aiTestStatus.style.color = 'var(--success)';
    } else {
      el.aiTestStatus.textContent = `✗ 连通失败: ${data.error}`;
      el.aiTestStatus.style.color = 'var(--danger)';
    }
  } catch (e) {
    el.aiTestStatus.textContent = `✗ 测试请求异常: ${e.message}`;
    el.aiTestStatus.style.color = 'var(--danger)';
  }
}

// ==========================================
// 6. 通用辅助与事件绑定
// ==========================================
function closeModal(modalId) {
  document.getElementById(modalId).classList.remove('active');
}

function escapeHtml(s) {
  if (!s) return '';
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

// 编辑器全事件监听（input、keyup撤销、paste粘贴、cut剪切全覆盖）
function handleEditorChange(e) {
  // 忽略纯光标导航键
  if (e && e.type === 'keyup') {
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Shift', 'Alt', 'Control', 'CapsLock', 'Meta'].includes(e.key)) {
      return;
    }
  }

  markDirty(true);
  updateLineCount();

  if (el.autoRenderCheck.checked) {
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(triggerRender, 300);
  }

  clearTimeout(state.lintDebounceTimer);
  state.lintDebounceTimer = setTimeout(runLint, 500);
}

['input', 'keyup', 'paste', 'cut'].forEach(evt => {
  el.editor.addEventListener(evt, handleEditorChange);
});

// 快捷键 Ctrl+S / Cmd+S
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault();
    saveFile();
  }
});

// 未保存离开拦截
window.addEventListener('beforeunload', (e) => {
  if (state.isDirty) {
    e.preventDefault();
    e.returnValue = '';
  }
});

// 文件拖拽加载
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('drop', (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (file) {
    const reader = new FileReader();
    reader.onload = (evt) => {
      el.editor.value = evt.target.result;
      state.currentFile = null;
      markDirty(true);
      updateFileBadge();
      updateLineCount();
      triggerRender();
      runLint();
    };
    reader.readAsText(file, 'utf-8');
  }
});

// 点击空白关闭下拉菜单
window.addEventListener('click', (e) => {
  if (!e.target.closest('#recentDropdown')) {
    el.recentMenu.classList.remove('active');
    el.recentMenu.style.display = 'none';
  }
});

// 页面载入即启动
window.addEventListener('DOMContentLoaded', initApp);
