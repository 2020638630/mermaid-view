/**
 * Mermaid Studio 前端控制器（纯原生 Vanilla JS，零第三方依赖）
 *
 * 模块目录：
 *   1.  全局状态与 DOM 引用
 *   2.  Toast 通知系统
 *   3.  Mermaid 引擎与图表主题
 *   4.  画布底色主题（白 / 暗 / 灰 / 蓝图网格）
 *   5.  可拖拽分栏 (Splitter)
 *   6.  画布平移与缩放 (Pan & Zoom)
 *   7.  图表导出（高清 PNG / SVG / 复制源码）
 *   8.  编辑器行号槽（软换行逐像素对齐）
 *   9.  诊断行脉冲高亮与光标统计
 *   10. 文件系统集成（打开 / 保存 / 浏览 / 外改监视）
 *   11. 渲染管线（版本号防竞态 + 耗时统计）
 *   12. 语法诊断与一键纠错
 *   13. AI 生成与自愈重试环
 *   14. 设置面板
 *   15. 快捷键、全局事件与初始化
 */

// ==========================================
// 1. 全局状态与 DOM 引用
// ==========================================
const LS_PREFIX = 'mvstudio.';
const lsKey = (k) => LS_PREFIX + k;

const CANVAS_THEMES = ['obsidian', 'white', 'slate', 'dark', 'blueprint'];
// 画布 → Mermaid 主题自动联动映射（用户在设置中手动指定后不再联动）
const CANVAS_THEME_LINK = {
  obsidian: 'dark',
  white: 'default',
  dark: 'dark',
  slate: 'default',
  blueprint: 'dark'
};
// PNG 导出底色与画布风格保持一致
const CANVAS_BG_COLOR = {
  obsidian: '#000000',
  white: '#ffffff',
  dark: '#1a1b26',
  slate: '#f1f5f9',
  blueprint: '#0a2139'
};
const MERMAID_THEMES = ['default', 'dark', 'neutral', 'forest'];

const state = {
  currentFile: null,       // 当前打开的文件绝对路径
  currentMtime: null,      // 当前文件的服务端 mtime
  documentId: 0,          // 每次切换文档递增，防止异步响应修改另一份文档
  saving: false,
  isDirty: false,          // 本地是否有未保存修改
  externalConflict: false, // 是否检测到外部修改冲突
  autoRender: true,        // 是否开启实时防抖渲染
  autoWatch: true,         // 是否开启外部文件监视
  watchTimer: null,        // 外改监视轮询定时器
  debounceTimer: null,     // 渲染防抖定时器
  lintDebounceTimer: null, // 语法检查防抖定时器
  aiConfig: null,          // 当前 AI 配置（脱敏）
  allowedRoots: [],        // 服务端允许的目录
  browseCurrentDir: null,  // 目录浏览器当前路径
  spaceHeld: false,        // 空格键按住（画布平移模式）
  canvasTheme: 'obsidian', // 画布底色主题（默认使用 ProcessOn 极夜黑）
  appThemeSetting: 'system', // 用户配置的界面视觉风格 ('system' | 'dark' | 'light' | 'blueprint' | 'slate')
  activeAppTheme: 'dark',  // 当前实际生效的界面主题 ('dark' | 'light' | 'blueprint' | 'slate')
  appTheme: 'dark',        // 兼容既有字段 ('dark' | 'light' | 'blueprint' | 'slate')
  mermaidTheme: 'default', // Mermaid 图表主题
  mermaidThemeManual: false, // 用户是否手动指定过 Mermaid 主题
  splitPct: { h: null, v: null }, // 分栏占比（水平 / 竖屏布局各记忆一份）
};

const el = {
  editor: document.getElementById('editor'),
  preview: document.getElementById('preview'),
  fileBadge: document.getElementById('fileBadge'),
  conflictBar: document.getElementById('conflictBar'),
  lineCount: document.getElementById('lineCount'),
  autoRenderCheck: document.getElementById('autoRenderCheck'),
  autoWatchCheck: document.getElementById('autoWatchCheck'),
  diagPanel: document.getElementById('diagPanel'),
  diagCount: document.getElementById('diagCount'),
  diagList: document.getElementById('diagList'),
  recentDropdown: document.getElementById('recentDropdown'),
  recentMenu: document.getElementById('recentMenu'),
  presetDropdown: document.getElementById('presetDropdown'),
  presetMenu: document.getElementById('presetMenu'),
  // 布局
  mainSplit: document.getElementById('mainSplit'),
  editorPane: document.getElementById('editorPane'),
  splitter: document.getElementById('splitter'),
  // 编辑器增强
  gutterInner: document.getElementById('gutterInner'),
  wrapMirror: document.getElementById('wrapMirror'),
  pulseLayer: document.getElementById('pulseLayer'),
  // 画布
  previewViewport: document.getElementById('previewViewport'),
  canvasStage: document.getElementById('canvasStage'),
  zoomReadout: document.getElementById('zoomReadout'),
  canvasThemePicker: document.getElementById('canvasThemePicker'),
  canvasHint: document.getElementById('canvasHint'),
  ctZoomIn: document.getElementById('ctZoomIn'),
  ctZoomOut: document.getElementById('ctZoomOut'),
  ctFit: document.getElementById('ctFit'),
  ctReset: document.getElementById('ctReset'),
  ctExport: document.getElementById('ctExport'),
  ctFullscreen: document.getElementById('ctFullscreen'),
  exportWrap: document.getElementById('exportWrap'),
  exportMenu: document.getElementById('exportMenu'),
  // 状态栏
  sbCursor: document.getElementById('sbCursor'),
  sbStats: document.getElementById('sbStats'),
  sbEngine: document.getElementById('sbEngine'),
  sbTime: document.getElementById('sbTime'),
  sbZoom: document.getElementById('sbZoom'),
  // Toast
  toastContainer: document.getElementById('toastContainer'),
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
  mermaidThemeSel: document.getElementById('mermaidThemeSel'),
  aiBaseUrl: document.getElementById('aiBaseUrl'),
  aiApiKey: document.getElementById('aiApiKey'),
  aiModel: document.getElementById('aiModel'),
  aiProxy: document.getElementById('aiProxy'),
  aiTestStatus: document.getElementById('aiTestStatus'),
  helpModal: document.getElementById('helpModal'),
};

// 待应用的语法修复暂存、错误块缓存、渲染版本号与当前渲染的图表源码
let pendingFixedMarkdown = null;
let pendingFixedSource = null;
let aiRepairTarget = null;
let aiResultTarget = null;
let aiSessionVersion = 0;
let aiRequestVersion = 0;
let aiPreviewVersion = 0;
let currentOpenSeq = 0;
const errorBlockCache = new Map();
let currentRenderSeq = 0;
let renderCodes = [];

// ==========================================
// 2. Toast 通知系统 (纯原生高质感 SVG 图标)
// ==========================================
const TOAST_ICONS = {
  info: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2.2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
  success: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="#34d399" stroke-width="2.2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
  error: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="#f43f5e" stroke-width="2.2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
  warn: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="#fbbf24" stroke-width="2.2"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
};

/**
 * 浮动 Toast 提示：多条自动堆叠、淡入淡出、点击可提前关闭。
 * @param {string} msg 提示文案
 * @param {'info'|'success'|'error'|'warn'} type 类型
 * @param {number} duration 停留时长 ms（最短 1200）
 */
function showToast(msg, type = 'info', duration = 3000) {
  if (!el.toastContainer) return;
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `<span class="toast-icon">${TOAST_ICONS[type] || TOAST_ICONS.info}</span><span class="toast-msg"></span>`;
  toast.querySelector('.toast-msg').textContent = msg;
  el.toastContainer.appendChild(toast);

  // 最多同时保留 6 条，超出时移除最旧的
  while (el.toastContainer.children.length > 6) el.toastContainer.firstElementChild.remove();

  requestAnimationFrame(() => toast.classList.add('show'));
  const dismiss = () => {
    if (toast.dataset.leaving) return;
    toast.dataset.leaving = '1';
    toast.classList.remove('show');
    toast.classList.add('hide');
    setTimeout(() => toast.remove(), 320);
  };
  const timer = setTimeout(dismiss, Math.max(1200, duration));
  toast.addEventListener('click', () => { clearTimeout(timer); dismiss(); });
}

// ==========================================
// 3. Mermaid 引擎与图表主题
// ==========================================
function buildMermaidConfig(theme) {
  const isDarkCanvas = isDarkCanvasTheme();
  const effectiveTheme = (theme === 'dark' || (theme === 'default' && isDarkCanvas)) ? 'dark' : theme;

  const config = {
    startOnLoad: false,
    theme: effectiveTheme,
    securityLevel: 'strict',
    flowchart: { useMaxWidth: true, htmlLabels: true, curve: 'basis' },
    sequence: { useMaxWidth: true },
    er: { useMaxWidth: true },
  };

  if (effectiveTheme === 'dark') {
    config.themeVariables = {
      darkMode: true,
      background: 'transparent',
      mainBkg: '#1e293b',
      nodeBorder: '#64748b',
      textColor: '#f8fafc',
      primaryColor: '#1e293b',
      primaryTextColor: '#f8fafc',
      primaryBorderColor: '#60a5fa',
      lineColor: '#cbd5e1',           // 高对比石板银白（彻底杜绝黑底看不清）
      secondaryColor: '#334155',
      tertiaryColor: '#0f172a',
      edgeLabelBackground: '#0f172a',
      clusterBkg: 'rgba(30, 41, 59, 0.45)',
      clusterBorder: '#475569',
      titleColor: '#f8fafc',
      actorBorder: '#60a5fa',
      actorBkg: '#1e293b',
      actorTextColor: '#f8fafc',
      actorLineColor: '#cbd5e1',
      signalColor: '#cbd5e1',
      signalTextColor: '#f8fafc',
      labelBoxBkgColor: '#0f172a',
      labelBoxBorderColor: '#475569',
      labelTextColor: '#f8fafc',
      loopTextColor: '#f8fafc',
      noteBorderColor: '#eab308',
      noteBkgColor: '#422006',
      noteTextColor: '#fef08a',
    };
  }

  return config;
}

function setEngineStatus(tone, text) {
  el.sbEngine.classList.remove('ok', 'warn', 'err', 'busy');
  el.sbEngine.classList.add(tone);
  el.sbEngine.innerHTML = '<i class="sb-dot"></i>';
  el.sbEngine.appendChild(document.createTextNode(text));
}

function applyMermaidTheme(theme, { silent = false, rerender = false } = {}) {
  state.mermaidTheme = theme;
  if (typeof mermaid !== 'undefined') {
    try {
      mermaid.initialize(buildMermaidConfig(theme));
      setEngineStatus('ok', `引擎就绪 · ${theme}`);
    } catch (err) {
      console.error('Mermaid 初始化异常:', err);
      setEngineStatus('err', '引擎初始化失败');
    }
  } else {
    setEngineStatus('err', 'Mermaid 库未加载');
  }
  el.mermaidThemeSel.value = theme;
  if (rerender) triggerRender();
  if (!silent) showToast(`Mermaid 主题已切换为 ${theme}`, 'success', 2200);
}

// ==========================================
// 4. 画布底色主题 (含 ProcessOn 极夜黑 & Segmented Control)
// ==========================================
// 深色系画布判定（鱼骨图等原生渲染组件据此切换明暗配色）
function isDarkCanvasTheme() {
  return ['obsidian', 'dark', 'blueprint'].includes(state.canvasTheme);
}

function applyCanvasTheme(theme, { silent = false, linkTheme = true } = {}) {
  if (!CANVAS_THEMES.includes(theme)) theme = 'obsidian';
  state.canvasTheme = theme;
  CANVAS_THEMES.forEach(t => el.previewViewport.classList.remove('canvas-' + t));
  el.previewViewport.classList.add('canvas-' + theme);

  // 原生鱼骨图配色随底色联动：存在鱼骨图时防抖重渲染
  if (window.FishboneRenderer && el.preview && el.preview.querySelector('svg.fishbone-svg')) {
    clearTimeout(state.fishboneThemeTimer);
    state.fishboneThemeTimer = setTimeout(triggerRender, 60);
  }

  // 同步高亮 Segmented Control 分段按钮与历史选择器
  if (el.canvasThemePicker) {
    el.canvasThemePicker.querySelectorAll('.seg-btn, .theme-dot').forEach(d =>
      d.classList.toggle('active', d.dataset.theme === theme));
  }
  localStorage.setItem(lsKey('canvasTheme'), theme);

  if (linkTheme && !state.mermaidThemeManual) {
    const linked = CANVAS_THEME_LINK[theme];
    if (linked && linked !== state.mermaidTheme) {
      applyMermaidTheme(linked, { silent: true });
      if (!silent) showToast(`画布已切换，Mermaid 主题联动为 ${linked}`, 'info', 2200);
      return;
    }
  }
  if (!silent) showToast(`已切换画布底板: ${theme === 'obsidian' ? 'ProcessOn 极夜黑' : theme}`, 'info', 1600);
}

// ==========================================
// 5. 可拖拽分栏 (Splitter 双向丝滑联动)
// ==========================================
function initSplitter() {
  let dragging = false;
  const clampPct = (p) => Math.min(0.88, Math.max(0.12, p));
  const currentAxis = () =>
    getComputedStyle(el.mainSplit).flexDirection === 'column' ? 'v' : 'h';

  const applyPctAxis = (axis, pct) => {
    if (typeof pct !== 'number' || isNaN(pct)) return;
    const v = clampPct(pct);
    const pctVal = (v * 100).toFixed(2);
    if (axis === 'h') {
      el.editorPane.style.flex = `0 0 calc(${pctVal}% - 3px)`;
      el.editorPane.style.width = `calc(${pctVal}% - 3px)`;
      el.editorPane.style.maxWidth = `calc(${pctVal}% - 3px)`;
      el.previewPane.style.flex = '1 1 0%';
      el.previewPane.style.width = 'auto';
    } else {
      el.editorPane.style.flex = `0 0 calc(${pctVal}% - 3px)`;
      el.editorPane.style.height = `calc(${pctVal}% - 3px)`;
      el.editorPane.style.maxHeight = `calc(${pctVal}% - 3px)`;
      el.previewPane.style.flex = '1 1 0%';
      el.previewPane.style.height = 'auto';
    }
    state.splitPct[axis] = v;
  };

  const applyStoredSplit = () => applyPctAxis(currentAxis(), state.splitPct[currentAxis()]);

  const pointerPct = (e) => {
    const rect = el.mainSplit.getBoundingClientRect();
    return currentAxis() === 'h'
      ? (e.clientX - rect.left) / rect.width
      : (e.clientY - rect.top) / rect.height;
  };

  const onSplitMove = (e) => {
    if (!dragging) return;
    applyPctAxis(currentAxis(), pointerPct(e));
  };

  const endDrag = (e) => {
    if (!dragging) return;
    dragging = false;
    el.splitter.classList.remove('dragging');
    document.body.classList.remove('splitting');
    try { el.splitter.releasePointerCapture(e.pointerId); } catch (_) { /* 忽略 */ }
    localStorage.setItem(lsKey(currentAxis() === 'h' ? 'splitH' : 'splitV'), state.splitPct[currentAxis()]);
    scheduleMeasure(true);
  };

  el.splitter.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    dragging = true;
    el.splitter.classList.add('dragging');
    document.body.classList.add('splitting');
    try { el.splitter.setPointerCapture(e.pointerId); } catch (_) { /* 忽略 */ }
  });

  // 全局 window 监听确保高速鼠标移动或滑出时不丢失拖拽事件
  window.addEventListener('pointermove', onSplitMove);
  window.addEventListener('pointerup', endDrag);
  window.addEventListener('pointercancel', endDrag);

  // 双击复位 50/50
  el.splitter.addEventListener('dblclick', () => {
    applyPctAxis(currentAxis(), 0.5);
    localStorage.setItem(lsKey(currentAxis() === 'h' ? 'splitH' : 'splitV'), 0.5);
    scheduleMeasure(true);
    showToast('分栏比例已复位 50/50', 'info', 1400);
  });

  // 恢复历史占比
  const savedH = parseFloat(localStorage.getItem(lsKey('splitH')));
  const savedV = parseFloat(localStorage.getItem(lsKey('splitV')));
  if (!isNaN(savedH)) state.splitPct.h = clampPct(savedH);
  if (!isNaN(savedV)) state.splitPct.v = clampPct(savedV);
  applyStoredSplit();

  // 跨响应式断点（横/竖布局切换）时重新应用当前轴向的记忆占比
  window.addEventListener('resize', applyStoredSplit);
}

// ==========================================
// 6. 画布平移与缩放 (Pan & Zoom 全区域长按拖拽)
// ==========================================
const view = { scale: 1, min: 0.25, max: 5, tx: 0, ty: 0 };
let panState = null;

// 排除浮动工具条、导出菜单、按钮等交互控件
const isInteractiveControl = (target) => {
  if (!target) return false;
  return !!target.closest('#canvasToolbar, .ct-menu, .modal, button, a, input, select, textarea, .switch-control');
};

function hideCanvasHint() { el.canvasHint.classList.add('faded'); }

function applyView() {
  el.canvasStage.style.transform =
    `translate(${view.tx}px, ${view.ty}px) scale(${view.scale})`;
  const pct = Math.round(view.scale * 100) + '%';
  el.zoomReadout.textContent = pct;
  el.sbZoom.textContent = pct;
}

function zoomAt(cx, cy, factor) {
  const next = Math.min(view.max, Math.max(view.min, view.scale * factor));
  if (next === view.scale) return;
  const k = next / view.scale;
  // 保持指针下的内容点不动
  view.tx = cx - (cx - view.tx) * k;
  view.ty = cy - (cy - view.ty) * k;
  view.scale = next;
  applyView();
  hideCanvasHint();
}

function zoomCenter(factor) {
  zoomAt(el.previewViewport.clientWidth / 2, el.previewViewport.clientHeight / 2, factor);
}

function resetView() {
  view.scale = 1;
  view.tx = 0;
  view.ty = 0;
  applyView();
  hideCanvasHint();
}

function fitCanvas() {
  const vp = el.previewViewport;
  const svg = el.preview.querySelector('svg');

  let contentW = el.canvasStage.scrollWidth;
  let contentH = el.canvasStage.scrollHeight;

  if (svg) {
    const bbox = svg.getBoundingClientRect();
    if (bbox.width > 20 && bbox.height > 20) {
      // 逆变换当前缩放比，获取图表未缩放真实像素物理宽高
      contentW = bbox.width / (view.scale || 1);
      contentH = bbox.height / (view.scale || 1);
    }
  }

  const pad = 48;
  const availW = Math.max(100, vp.clientWidth - pad * 2);
  const availH = Math.max(100, vp.clientHeight - pad * 2);

  let s = Math.min(availW / Math.max(1, contentW), availH / Math.max(1, contentH), 1.25);
  s = Math.min(view.max, Math.max(view.min, s));

  view.scale = s;
  view.tx = Math.round((vp.clientWidth - contentW * s) / 2);
  view.ty = Math.round((vp.clientHeight - contentH * s) / 2);
  applyView();
  hideCanvasHint();
}

function initPanZoom() {
  const vp = el.previewViewport;

  // 滚轮缩放（以指针为中心；触控板捏合 Ctrl+Wheel 同样生效）
  vp.addEventListener('wheel', (e) => {
    e.preventDefault();
    const rect = vp.getBoundingClientRect();
    const unit = e.deltaMode === 1 ? 0.05 : 0.0018; // Firefox 行模式兼容
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, Math.exp(-e.deltaY * unit));
  }, { passive: false });

  // 平移：全区域拖拽（中键 / 空格+左键 / 鼠标左键直接长按拖拽任意非按钮区域）
  vp.addEventListener('pointerdown', (e) => {
    // 排除工具条、菜单、链接等交互型组件
    if (isInteractiveControl(e.target)) return;

    const middlePan = e.button === 1;
    const spacePan = state.spaceHeld && e.button === 0;
    const leftDragPan = e.button === 0;

    if (!middlePan && !spacePan && !leftDragPan) return;

    e.preventDefault();
    panState = { id: e.pointerId, x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty };
    vp.classList.add('panning');
    try { vp.setPointerCapture(e.pointerId); } catch (_) { /* 忽略 */ }
    hideCanvasHint();
  });

  const onPanMove = (e) => {
    if (!panState) return;
    view.tx = panState.tx + (e.clientX - panState.x);
    view.ty = panState.ty + (e.clientY - panState.y);
    applyView();
  };

  const endPan = (e) => {
    if (!panState) return;
    panState = null;
    vp.classList.remove('panning');
  };

  // 全局 window 监听平移移动与释放，杜绝鼠标滑出视口中断拖拽
  window.addEventListener('pointermove', onPanMove);
  window.addEventListener('pointerup', endPan);
  window.addEventListener('pointercancel', endPan);

  // 双击非按钮区域（包括图表本身与空白处）自适应居中画布
  vp.addEventListener('dblclick', (e) => {
    if (!isInteractiveControl(e.target)) fitCanvas();
  });

  // 浮动工具条
  el.ctZoomIn.addEventListener('click', () => zoomCenter(1.25));
  el.ctZoomOut.addEventListener('click', () => zoomCenter(0.8));
  el.ctFit.addEventListener('click', fitCanvas);
  el.ctReset.addEventListener('click', resetView);
  el.ctFullscreen.addEventListener('click', toggleFullscreen);

  applyView();
}

function toggleFullscreen() {
  if (document.fullscreenElement) {
    document.exitFullscreen();
  } else if (el.previewViewport.requestFullscreen) {
    el.previewViewport.requestFullscreen().catch(() =>
      showToast('当前浏览器环境不支持全屏', 'error'));
  } else {
    showToast('当前浏览器不支持全屏 API', 'error');
  }
}

// ==========================================
// 7. 图表导出（PNG / SVG / 复制源码）
// ==========================================
function downloadBlob(filename, blob) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

function exportFileName(ext) {
  const base = state.currentFile
    ? state.currentFile.split(/[/\\]/).pop().replace(/\.[^.]+$/, '')
    : 'mermaid-diagram';
  return `${base}.${ext}`;
}

function cleanupMermaidTemp() {
  document.querySelectorAll('div[id^="dmermaid-"]').forEach(d => d.remove());
}

// SVG 的几何包围盒不包含描边、箭头和阴影；与原 viewBox 取并集后再留安全边距。
function calculateExportBounds(viewBox, contentBox, padding = 24) {
  const boxes = [viewBox, contentBox].filter(b => b &&
    [b.x, b.y, b.width, b.height].every(Number.isFinite) && b.width > 0 && b.height > 0);
  if (!boxes.length) throw new Error('无法确定图表导出尺寸');
  const left = Math.min(...boxes.map(b => b.x));
  const top = Math.min(...boxes.map(b => b.y));
  const right = Math.max(...boxes.map(b => b.x + b.width));
  const bottom = Math.max(...boxes.map(b => b.y + b.height));
  return {x: left - padding, y: top - padding,
    width: right - left + padding * 2, height: bottom - top + padding * 2};
}

async function fitSvgExportBounds(svgEl) {
  const vb = svgEl.viewBox && svgEl.viewBox.baseVal;
  const original = vb && vb.width > 0 && vb.height > 0
    ? {x: vb.x, y: vb.y, width: vb.width, height: vb.height}
    : {x: 0, y: 0, width: parseFloat(svgEl.getAttribute('width')) || 800,
      height: parseFloat(svgEl.getAttribute('height')) || 600};
  // 保留字体声明，移除仅服务于网页自适应的尺寸限制。
  svgEl.style.removeProperty('max-width');
  svgEl.style.removeProperty('width');
  svgEl.style.removeProperty('height');
  svgEl.setAttribute('width', String(original.width));
  svgEl.setAttribute('height', String(original.height));
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;left:-100000px;top:0;visibility:hidden;pointer-events:none;';
  const measured = document.importNode(svgEl, true);
  host.appendChild(measured);
  document.body.appendChild(host);
  try {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    const box = measured.getBBox();
    let padding = 24;
    measured.querySelectorAll('path,rect,circle,ellipse,line,polyline,polygon,text').forEach(node => {
      if (node.closest('defs')) return;
      const stroke = parseFloat(getComputedStyle(node).strokeWidth) || 0;
      padding = Math.max(padding, stroke * 2);
    });
    measured.querySelectorAll('marker').forEach(marker => {
      const extent = Math.max(parseFloat(marker.getAttribute('markerWidth')) || 0,
        parseFloat(marker.getAttribute('markerHeight')) || 0);
      padding = Math.max(padding, extent * 3);
    });
    measured.querySelectorAll('feGaussianBlur,feDropShadow').forEach(effect => {
      const blur = Math.max(...(effect.getAttribute('stdDeviation') || '0').split(/[ ,]+/).map(Number));
      const offset = Math.max(Math.abs(parseFloat(effect.getAttribute('dx')) || 0),
        Math.abs(parseFloat(effect.getAttribute('dy')) || 0));
      if (Number.isFinite(blur)) padding = Math.max(padding, blur * 3 + offset + 4);
    });
    const bounds = calculateExportBounds(original, box, padding);
    svgEl.setAttribute('viewBox', `${bounds.x} ${bounds.y} ${bounds.width} ${bounds.height}`);
    svgEl.setAttribute('width', String(bounds.width));
    svgEl.setAttribute('height', String(bounds.height));
    return bounds;
  } finally {
    host.remove();
  }
}

/**
 * 生成可直接分发的独立 SVG 文本。
 * 优先用原始源码关闭 htmlLabels 离屏重渲（foreignObject 在外部编辑器中兼容性差），
 * 失败时回退为序列化画布上现有的 SVG 节点。
 */
async function buildStandaloneSvg() {
  if (document.fonts && document.fonts.ready) await document.fonts.ready;
  const pres = [...el.preview.querySelectorAll('pre.mermaid')];
  const svgIdx = pres.findIndex(p => p.querySelector('svg'));
  if (svgIdx === -1) {
    showToast('当前画布没有已渲染的 Mermaid 图表', 'warn');
    return null;
  }

  let svgText = null;
  const code = renderCodes[svgIdx];
  // 【鱼骨图导出】fishbone 由本引擎直出成品 SVG，直接序列化画布节点即可（无需 mermaid 离屏重渲）
  if (window.FishboneRenderer && FishboneRenderer.isFishboneCode(code)) {
    const node = pres[svgIdx].querySelector('svg.fishbone-svg');
    if (node) svgText = new XMLSerializer().serializeToString(node);
  } else if (typeof code === 'string' && typeof mermaid !== 'undefined') {
    const directive =
      "%%{init: {'htmlLabels': false, 'flowchart': {'htmlLabels': false}, 'class': {'htmlLabels': false}, 'er': {'htmlLabels': false}}}%%\n";
    try {
      // 最后一个 init 指令生效，避免原图的 htmlLabels:true 覆盖导出配置。
      const { svg } = await mermaid.render('mv-export-' + Date.now(), code + '\n' + directive);
      svgText = svg;
    } catch (err) {
      console.warn('[Export] 离屏重渲失败，回退为画布内 SVG:', err);
    } finally {
      cleanupMermaidTemp();
    }
  }

  if (!svgText) {
    svgText = new XMLSerializer().serializeToString(pres[svgIdx].querySelector('svg'));
  }

  const doc = new DOMParser().parseFromString(svgText, 'image/svg+xml');
  const svgEl = doc.documentElement;
  if (!svgEl || svgEl.getElementsByTagName('parsererror').length) {
    showToast('SVG 序列化失败', 'error');
    return null;
  }
  svgEl.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  if (svgEl.querySelector('foreignObject')) {
    showToast('图表含 HTML 标签，部分外部软件可能无法显示；建议简化标签后再导出', 'warn');
  }
  if (isDarkCanvasTheme()) {
    const styleEl = doc.createElementNS('http://www.w3.org/2000/svg', 'style');
    styleEl.textContent = `
      .edgePath path, .flowchart-link { stroke: #cbd5e1 !important; stroke-width: 1.8px !important; }
      marker path, marker polygon { fill: #cbd5e1 !important; stroke: #cbd5e1 !important; }
      .edgeLabel { color: #f8fafc !important; }
      .edgeLabel rect { fill: #090d16 !important; stroke: #334155 !important; }
      .edgeLabel span, .edgeLabel text { color: #f8fafc !important; fill: #f8fafc !important; }
      .cluster rect { fill: rgba(30, 41, 59, 0.45) !important; stroke: #475569 !important; }
      .cluster text { fill: #e2e8f0 !important; }
    `;
    svgEl.insertBefore(styleEl, svgEl.firstChild);
  }
  let bounds;
  try {
    bounds = await fitSvgExportBounds(svgEl);
  } catch (err) {
    showToast('导出尺寸计算失败: ' + err.message, 'error');
    return null;
  }
  return {
    text: '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(svgEl),
    width: bounds.width,
    height: bounds.height,
    index: svgIdx,
    total: pres.length,
  };
}

async function exportSvgFile() {
  const result = await buildStandaloneSvg();
  if (!result) return;
  downloadBlob(exportFileName('svg'), new Blob([result.text], { type: 'image/svg+xml;charset=utf-8' }));
  showToast(result.total > 1
    ? `SVG 已导出（第 ${result.index + 1}/${result.total} 个图表）`
    : 'SVG 已导出', 'success');
}

async function exportPngFile() {
  const result = await buildStandaloneSvg();
  if (!result) return;
  const { text, width, height } = result;
  if (!width || !height) {
    showToast('图表尺寸解析失败', 'error');
    return;
  }

  // 高清导出：至少 2 倍，目标宽度约 1600px，上限 4 倍
  const scale = Math.min(4, Math.max(2, 1600 / width));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = CANVAS_BG_COLOR[state.canvasTheme] || '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const url = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml;charset=utf-8' }));
  try {
    const img = new Image();
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error('SVG 位图化失败'));
      img.src = url;
    });
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('PNG 编码失败');
    downloadBlob(exportFileName('png'), blob);
    showToast(result.total > 1
      ? `PNG 已导出 ${canvas.width}×${canvas.height}（第 ${result.index + 1}/${result.total} 个图表）`
      : `PNG 已导出 ${canvas.width}×${canvas.height}`, 'success');
  } catch (err) {
    showToast('PNG 导出失败: ' + err.message, 'error');
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function copySvgSource() {
  const result = await buildStandaloneSvg();
  if (!result) return;
  try {
    await navigator.clipboard.writeText(result.text);
    showToast('SVG 源码已复制到剪贴板', 'success');
  } catch (_) {
    // 非安全上下文回退方案
    const ta = document.createElement('textarea');
    ta.value = result.text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    showToast(ok ? 'SVG 源码已复制到剪贴板' : '复制失败，请手动选择复制', ok ? 'success' : 'error');
  }
}

function initExportMenu() {
  el.ctExport.addEventListener('click', (e) => {
    e.stopPropagation();
    el.exportMenu.classList.toggle('open');
  });
  el.exportMenu.addEventListener('click', (e) => {
    const item = e.target.closest('.ct-menu-item');
    if (!item) return;
    el.exportMenu.classList.remove('open');
    if (item.dataset.export === 'png') exportPngFile();
    else if (item.dataset.export === 'svg') exportSvgFile();
    else if (item.dataset.export === 'copy') copySvgSource();
  });
}

// ==========================================
// 8. 编辑器行号槽（软换行逐像素对齐）
// ==========================================
const lineMetrics = { tops: [], heights: [] };
let measureTimer = null;
let activeGutterLine = null;

function scheduleMeasure(immediate = false) {
  clearTimeout(measureTimer);
  if (immediate) measureLineMetrics();
  else measureTimer = setTimeout(measureLineMetrics, 120);
}

function measureLineMetrics() {
  const lines = el.editor.value.split('\n');
  const huge = lines.length > 4000;
  // 超长文件切换为不换行模式，行号按等高计算以保护性能
  el.editor.classList.toggle('no-wrap', huge);

  if (huge) {
    const lh = parseFloat(getComputedStyle(el.editor).lineHeight) || 22;
    lineMetrics.tops = lines.map((_, i) => i * lh);
    lineMetrics.heights = lines.map(() => lh);
  } else {
    const mirror = el.wrapMirror;
    mirror.style.width = el.editor.clientWidth + 'px';
    mirror.innerHTML = '';
    const frag = document.createDocumentFragment();
    const spans = lines.map(line => {
      const s = document.createElement('span');
      s.textContent = line.length ? line : '\u200b';
      frag.appendChild(s);
      return s;
    });
    mirror.appendChild(frag);
    lineMetrics.tops = spans.map(s => s.offsetTop);
    lineMetrics.heights = spans.map(s => s.offsetHeight);
  }

  renderGutter();
  repositionPulseBars();
  updateGutterActive();
}

function renderGutter() {
  const frag = document.createDocumentFragment();
  for (let i = 0; i < lineMetrics.tops.length; i++) {
    const row = document.createElement('div');
    row.className = 'gutter-line';
    const h = lineMetrics.heights[i] || 22;
    row.style.height = h + 'px';
    row.style.lineHeight = h + 'px';
    row.textContent = i + 1;
    frag.appendChild(row);
  }
  el.gutterInner.replaceChildren(frag);
  updateGutterActive();
}

function syncGutterScroll() {
  el.gutterInner.style.transform = `translateY(${-el.editor.scrollTop}px)`;
  repositionPulseBars();
}

function updateGutterActive(ln) {
  if (typeof ln !== 'number') {
    const before = el.editor.value.slice(0, el.editor.selectionStart || 0);
    ln = before.split('\n').length;
  }
  const rows = el.gutterInner.children;
  if (activeGutterLine && rows[activeGutterLine - 1]) {
    rows[activeGutterLine - 1].classList.remove('active');
  }
  if (rows[ln - 1]) rows[ln - 1].classList.add('active');
  activeGutterLine = ln;
}

function initGutter() {
  el.editor.addEventListener('scroll', syncGutterScroll);
  if (window.ResizeObserver) {
    new ResizeObserver(() => scheduleMeasure()).observe(el.editor);
  }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => scheduleMeasure(true));
  }
  scheduleMeasure(true);
}

// ==========================================
// 9. 诊断行脉冲高亮与光标统计
// ==========================================
function pulseLine(lineNum) {
  const idx = lineNum - 1;
  if (idx < 0 || idx >= lineMetrics.tops.length) return;
  const bar = document.createElement('div');
  bar.className = 'pulse-bar';
  bar.dataset.absTop = String(lineMetrics.tops[idx]);
  bar.style.height = (lineMetrics.heights[idx] || 22) + 'px';
  bar.style.top = (lineMetrics.tops[idx] - el.editor.scrollTop) + 'px';
  el.pulseLayer.appendChild(bar);
  // 0.55s × 3 次脉冲后清理
  setTimeout(() => bar.remove(), 1800);
}

function repositionPulseBars() {
  el.pulseLayer.querySelectorAll('.pulse-bar').forEach(bar => {
    bar.style.top = (parseFloat(bar.dataset.absTop) - el.editor.scrollTop) + 'px';
  });
}

function jumpToLine(lineNum) {
  const lines = el.editor.value.split('\n');
  if (lineNum < 1 || lineNum > lines.length) return;

  let pos = 0;
  for (let i = 0; i < lineNum - 1; i++) pos += lines[i].length + 1;
  const endPos = pos + lines[lineNum - 1].length;

  el.editor.focus();
  el.editor.setSelectionRange(pos, endPos);

  const top = lineMetrics.tops[lineNum - 1] ?? (lineNum - 1) * 21;
  const h = lineMetrics.heights[lineNum - 1] ?? 21;
  el.editor.scrollTop = Math.max(0, top - el.editor.clientHeight / 2 + h);
  syncGutterScroll();
  pulseLine(lineNum);
  updateEditorStats();
}

function updateEditorStats() {
  const value = el.editor.value;
  const lineTotal = value.split('\n').length;
  el.lineCount.textContent = `${lineTotal} 行`;

  const chars = value.replace(/\s/g, '').length;
  el.sbStats.textContent = `${chars} 字 · ${lineTotal} 行`;

  const pos = el.editor.selectionStart || 0;
  const before = value.slice(0, pos);
  const ln = before.split('\n').length;
  const col = pos - (before.lastIndexOf('\n') + 1) + 1;
  el.sbCursor.textContent = `Ln ${ln}, Col ${col}`;

  updateGutterActive(ln);
}

// ==========================================
// 10. 文件系统集成（打开 / 保存 / 浏览 / 外改监视）
// ==========================================
async function initApp() {
  loadPreferences();
  initSplitter();
  initPanZoom();
  initCanvasThemePicker();
  initExportMenu();
  initGutter();
  initDesktopWindowControls();
  bindGlobalEvents();

  applyCanvasTheme(state.canvasTheme, { silent: true, linkTheme: false });
  applyMermaidTheme(state.mermaidTheme, { silent: true });
  updateEditorStats();

  // 获取初始配置与 CLI 传参
  try {
    let controller = null;
    let timerId = null;
    if (typeof AbortController !== 'undefined') {
      controller = new AbortController();
      timerId = setTimeout(() => {
        try { controller.abort(); } catch (_) {}
      }, 2500);
    }
    const res = await fetch('/api/initial', controller ? { signal: controller.signal } : {});
    if (timerId) clearTimeout(timerId);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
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
    console.warn('初始化数据获取降级:', err);
    updateFileBadge();
    triggerRender();
    runLint();
  }

  // 启动外部文件监视轮询（1.5 秒）
  startWatchPoll();
  // 画布操作提示 6 秒后自动淡出
  setTimeout(() => el.canvasHint.classList.add('faded'), 6000);
}

function loadPreferences() {
  const canvas = localStorage.getItem(lsKey('canvasTheme'));
  state.canvasTheme = CANVAS_THEMES.includes(canvas) ? canvas : 'obsidian';

  // 读取用户设置的主题模式，未设置时默认跟随系统 ('system')
  const savedAppThemeSetting = localStorage.getItem(lsKey('appThemeSetting')) || localStorage.getItem(lsKey('appTheme')) || 'system';
  applyAppTheme(savedAppThemeSetting, false);

  const mermaidTheme = localStorage.getItem(lsKey('mermaidTheme'));
  state.mermaidThemeManual = localStorage.getItem(lsKey('themeManual')) === '1';
  if (state.mermaidThemeManual && MERMAID_THEMES.includes(mermaidTheme)) {
    state.mermaidTheme = mermaidTheme;
  } else {
    // 默认或自动联动：暗色画布默认联动使用 dark 主题
    state.mermaidTheme = isDarkCanvasTheme() ? 'dark' : 'default';
  }

  const lineContrast = localStorage.getItem(lsKey('lineContrast')) === '1';
  if (lineContrast && el.previewViewport) {
    el.previewViewport.classList.add('high-contrast-lines');
    const ctBtn = document.getElementById('ctLineContrast');
    if (ctBtn) {
      ctBtn.classList.add('active');
      ctBtn.setAttribute('aria-pressed', 'true');
    }
  }

  const savedH = parseFloat(localStorage.getItem(lsKey('splitH')));
  const savedV = parseFloat(localStorage.getItem(lsKey('splitV')));
  if (!isNaN(savedH)) state.splitPct.h = Math.min(0.88, Math.max(0.12, savedH));
  if (!isNaN(savedV)) state.splitPct.v = Math.min(0.88, Math.max(0.12, savedV));
}

window.toggleLineContrast = function() {
  if (!el.previewViewport) return;
  const active = el.previewViewport.classList.toggle('high-contrast-lines');
  const ctBtn = document.getElementById('ctLineContrast');
  if (ctBtn) {
    ctBtn.classList.toggle('active', active);
    ctBtn.setAttribute('aria-pressed', String(active));
  }
  localStorage.setItem(lsKey('lineContrast'), active ? '1' : '0');
  showToast(active ? '连线高亮已开启' : '连线高亮已关闭', 'info');
};

const VALID_APP_THEMES = ['system', 'dark', 'light', 'blueprint', 'slate'];

function resolveSystemTheme() {
  if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
    return 'dark';
  }
  return 'light';
}

function applyAppTheme(setting, save = true, linkCanvas = false) {
  if (!VALID_APP_THEMES.includes(setting)) setting = 'system';
  state.appThemeSetting = setting;

  // 解析当前实际应用的主题
  const resolved = setting === 'system' ? resolveSystemTheme() : setting;
  state.activeAppTheme = resolved;
  state.appTheme = resolved;

  // 切换主体 class 徽标
  document.body.classList.remove('theme-light', 'theme-blueprint', 'theme-slate');
  if (resolved === 'light') {
    document.body.classList.add('theme-light');
  } else if (resolved === 'blueprint') {
    document.body.classList.add('theme-blueprint');
  } else if (resolved === 'slate') {
    document.body.classList.add('theme-slate');
  }
  document.documentElement.setAttribute('data-app-theme', resolved);

  // 同步更新顶部工具栏切换按钮图标与提示文案
  const btnToggle = document.getElementById('btnThemeToggle');
  const sunIcon = document.querySelector('.theme-icon-sun');
  const moonIcon = document.querySelector('.theme-icon-moon');
  const text = document.getElementById('themeToggleText');

  const isLight = resolved === 'light';
  if (isLight) {
    if (sunIcon) sunIcon.style.display = 'none';
    if (moonIcon) moonIcon.style.display = 'inline-block';
    if (text) text.textContent = '深色';
    if (btnToggle) btnToggle.title = setting === 'system' ? '跟随系统 (浅色) · 单击切换为深色' : '当前清新纯白 · 单击切换至 ProcessOn 极夜黑';
    if (linkCanvas && state.canvasTheme === 'obsidian') {
      applyCanvasTheme('slate', { silent: true, linkTheme: true });
    }
  } else {
    if (sunIcon) sunIcon.style.display = 'inline-block';
    if (moonIcon) moonIcon.style.display = 'none';
    if (text) text.textContent = '浅色';
    const desc = resolved === 'blueprint' ? '暗夜蓝图' : (resolved === 'slate' ? '极简暗灰' : '极夜黑');
    if (btnToggle) btnToggle.title = setting === 'system' ? `跟随系统 (${desc}) · 单击切换为浅色` : `当前${desc} · 单击切换至清新浅色`;
    if (linkCanvas && (state.canvasTheme === 'slate' || state.canvasTheme === 'white')) {
      applyCanvasTheme('obsidian', { silent: true, linkTheme: true });
    }
  }

  // 同步设置面板下拉框状态
  const appThemeSel = document.getElementById('appThemeSel');
  if (appThemeSel && appThemeSel.value !== setting) {
    appThemeSel.value = setting;
  }

  if (save) {
    localStorage.setItem(lsKey('appThemeSetting'), setting);
    localStorage.setItem(lsKey('appTheme'), resolved);
  }
}

function toggleAppTheme() {
  const nextTheme = state.activeAppTheme === 'light' ? 'dark' : 'light';
  applyAppTheme(nextTheme, true, true);
  const name = nextTheme === 'light' ? '清新流线纯白' : 'ProcessOn 极夜黑';
  showToast(`已切换为「${name}」主题`, 'info', 1600);
}
window.toggleAppTheme = toggleAppTheme;

function onAppThemeSelChange(val) {
  applyAppTheme(val, true, false);
  const labels = {
    system: '跟随系统自动外观',
    dark: 'ProcessOn 极夜黑',
    light: '清新流线纯白',
    blueprint: '暗夜蓝图 (Cyber Blueprint)',
    slate: '极简暗灰 (Minimal Slate)',
  };
  showToast(`已应用「${labels[val] || val}」界面主题`, 'info', 1800);
}
window.onAppThemeSelChange = onAppThemeSelChange;

// 监听操作系统暗色/亮色偏好实时变更
if (window.matchMedia) {
  try {
    const sysMedia = window.matchMedia('(prefers-color-scheme: dark)');
    const sysListener = () => {
      if (state.appThemeSetting === 'system') {
        applyAppTheme('system', false, false);
      }
    };
    if (sysMedia.addEventListener) {
      sysMedia.addEventListener('change', sysListener);
    } else if (sysMedia.addListener) {
      sysMedia.addListener(sysListener);
    }
  } catch (err) {
    console.warn('System color scheme listener not supported', err);
  }
}

function initCanvasThemePicker() {
  if (el.canvasThemePicker) {
    el.canvasThemePicker.addEventListener('click', (e) => {
      const btn = e.target.closest('.seg-btn, .theme-dot');
      if (btn && btn.dataset.theme) applyCanvasTheme(btn.dataset.theme);
    });
  }
  if (el.mermaidThemeSel) {
    el.mermaidThemeSel.addEventListener('change', () => {
      state.mermaidThemeManual = true;
      localStorage.setItem(lsKey('themeManual'), '1');
      applyMermaidTheme(el.mermaidThemeSel.value, { rerender: true });
    });
  }
}

function updateFileBadge() {
  const fileSvg = '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/></svg>';
  if (!state.currentFile) {
    el.fileBadge.innerHTML = `${fileSvg} <span class="file-badge-text">未关联本地文件 (剪贴板模式)</span>`;
    el.fileBadge.classList.remove('dirty');
    return;
  }
  const name = state.currentFile.split(/[/\\]/).pop();
  el.fileBadge.innerHTML = `${fileSvg} <span class="file-badge-text"></span>`;
  const textSpan = el.fileBadge.querySelector('.file-badge-text');
  if (textSpan) textSpan.textContent = name;
  el.fileBadge.title = state.currentFile;
  el.fileBadge.classList.toggle('dirty', state.isDirty);
}

// ==========================================
// 莫兰迪粉彩 (Morandi Pastel) 与设计系统样式宏
// ==========================================
const STYLE_PRESETS = {
  morandi: `
    %% --- ProcessOn 经典莫兰迪粉彩设计宏 --- %%
    classDef morandiStart fill:#FCE7F3,stroke:#F472B6,stroke-width:2px,color:#831843;
    classDef morandiNode fill:#E0F2FE,stroke:#38BDF8,stroke-width:2px,color:#0369A1;
    classDef morandiDecision fill:#FEF3C7,stroke:#FBBF24,stroke-width:2px,color:#92400E;
    classDef morandiInterface fill:#F8FAFC,stroke:#94A3B8,stroke-width:2px,color:#1E293B;
    classDef morandiAlert stroke:#FB7185,stroke-width:2.5px,stroke-dasharray: 5 5;
    class start,finish,S,E morandiStart;
    class query,cache,node1,node2,A,B,C,D morandiNode;
    class auth,judge,decide morandiDecision;
    class err,fail,alert morandiAlert;
    linkStyle default stroke:#A5B4FC,stroke-width:1.8px;`,

  minimal: `
    %% --- Linear 极简黑白高级灰设计宏 --- %%
    classDef minimalNode fill:#181825,stroke:#45475a,stroke-width:1.5px,color:#cdd6f4;
    classDef minimalKey fill:#262637,stroke:#89b4fa,stroke-width:1.5px,color:#89b4fa;
    classDef minimalMuted fill:#11111b,stroke:#313244,stroke-width:1px,color:#6c7086;
    class start,finish,S,E,auth minimalKey;
    class query,cache,node1,node2,A,B,C,D,err minimalNode;
    linkStyle default stroke:#94A3B8,stroke-width:1.8px;`,

  ocean: `
    %% --- 云原生深海商务拓扑设计宏 --- %%
    classDef oceanStart fill:#0C4A6E,stroke:#38BDF8,stroke-width:2px,color:#E0F2FE;
    classDef oceanNode fill:#075985,stroke:#0284C7,stroke-width:1.5px,color:#F0F9FF;
    classDef oceanDecide fill:#164E63,stroke:#06B6D4,stroke-width:2px,color:#ECFEFF;
    classDef oceanAlert stroke:#F43F5E,stroke-width:2px,stroke-dasharray: 4 4;
    class start,finish,S,E oceanStart;
    class query,cache,node1,node2,A,B,C,D oceanNode;
    class auth,judge,decide oceanDecide;
    class err,fail,alert oceanAlert;
    linkStyle default stroke:#38BDF8,stroke-width:2px;`
};

function togglePresetDropdown() {
  if (el.presetMenu) {
    el.presetMenu.classList.toggle('active');
  }
}

function applyStylePreset(presetName) {
  if (el.presetMenu) el.presetMenu.classList.remove('active');
  const snippet = STYLE_PRESETS[presetName];
  if (!snippet) return;

  let text = el.editor.value;
  const mermaidEndIdx = text.lastIndexOf('```');
  if (mermaidEndIdx !== -1) {
    const before = text.slice(0, mermaidEndIdx);
    const after = text.slice(mermaidEndIdx);
    const cleanedBefore = before.replace(/\n\s*%% --- [^%]+设计宏 --- %%[\s\S]*?(?=\n\s*(?:```|$))/g, '');
    el.editor.value = cleanedBefore.trimEnd() + '\n' + snippet.trim() + '\n' + after;
  } else {
    el.editor.value = text.trimEnd() + '\n' + snippet.trim() + '\n';
  }

  handleEditorChange();
  triggerRender();
  const labelMap = { morandi: 'ProcessOn 莫兰迪粉彩', minimal: 'Linear 极简黑白', ocean: '深海商务拓扑' };
  showToast(`已注入「${labelMap[presetName] || presetName}」样式宏`, 'success', 2400);
}

function clearStylePresets() {
  if (el.presetMenu) el.presetMenu.classList.remove('active');
  let text = el.editor.value;
  const cleaned = text
    .replace(/\n\s*%% --- [^%]+设计宏 --- %%[\s\S]*?(?=\n\s*(?:```|$))/g, '')
    .replace(/\n\s*classDef\s+[^\n;]+;?/g, '')
    .replace(/\n\s*class\s+[^\n;]+;?/g, '')
    .replace(/\n\s*linkStyle\s+[^\n;]+;?/g, '');
  el.editor.value = cleaned;
  handleEditorChange();
  triggerRender();
  showToast('已清除文档中自定义样式宏', 'info');
}

function markDirty(dirty = true) {
  state.isDirty = dirty;
  updateFileBadge();
}

function confirmDiscardChanges() {
  return !state.isDirty || confirm('当前内容尚未保存，继续将放弃这些修改。确认继续？');
}

function editorFileContent(path, text) {
  if (!/\.mmd$/i.test(path)) return text;
  const block = text.match(/^\s*```(?:mermaid|mmd)\s*\r?\n([\s\S]*?)\r?\n```\s*$/i);
  if (block && !/^\s*```/m.test(block[1])) return block[1] + '\n';
  if (/^\s*```/m.test(text)) throw new Error('.mmd 只支持单个图表，请将完整文档另存为 .md');
  return text;
}

async function openFile(filePath, discardConfirmed = false) {
  if (!discardConfirmed && !confirmDiscardChanges()) return false;
  const before = el.editor.value;
  const documentId = state.documentId;
  const seq = ++currentOpenSeq;
  try {
    const res = await fetch(`/api/file?path=${encodeURIComponent(filePath)}`);
    const data = await res.json();
    if (data.error) {
      showToast(`无法打开文件: ${data.error}`, 'error');
      return;
    }
    if (seq !== currentOpenSeq || state.documentId !== documentId) return false;
    if (el.editor.value !== before) {
      showToast('打开期间内容已更改，请保存后重新打开', 'warn');
      return false;
    }

    state.documentId++;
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
    updateEditorStats();
    scheduleMeasure(true);
    triggerRender();
    runLint();
    showToast(`已打开 ${data.path.split(/[/\\]/).pop()}`, 'success', 1800);
    return true;
  } catch (err) {
    showToast(`网络请求异常: ${err.message}`, 'error');
  }
}

async function saveFile(force = false) {
  if (state.saving) return;
  if (!state.currentFile) {
    // 尚未关联文件时弹出另存为浏览器
    openBrowseModal(true);
    return;
  }

  const filePath = state.currentFile;
  const documentId = state.documentId;
  const text = el.editor.value;
  state.saving = true;
  try {
    const payload = {
      path: filePath, content: editorFileContent(filePath, text),
      base_mtime: force ? null : state.currentMtime, force: !!force,
    };
    const res = await fetch('/api/file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (state.documentId !== documentId || state.currentFile !== filePath) return;

    if (data.conflict) {
      state.externalConflict = true;
      el.conflictBar.classList.add('active');
      showToast('检测到外部修改冲突，请选择重新加载或覆盖', 'warn');
      return;
    }

    if (data.error) {
      showToast(`保存失败: ${data.error}`, 'error');
      return;
    }

    state.currentMtime = data.mtime;
    markDirty(el.editor.value !== text);
    state.externalConflict = false;
    el.conflictBar.classList.remove('active');
    showToast(force ? '已强制覆盖并保存文件' : '已保存至本地文件', 'success');
  } catch (err) {
    showToast(`保存异常: ${err.message}`, 'error');
  } finally {
    state.saving = false;
  }
}

function startWatchPoll() {
  if (state.watchTimer) clearInterval(state.watchTimer);
  state.watchTimer = setInterval(async () => {
    if (!el.autoWatchCheck.checked || !state.currentFile || state.externalConflict || state.saving) return;

    try {
      const path = state.currentFile;
      const documentId = state.documentId;
      const res = await fetch(`/api/file/stat?path=${encodeURIComponent(path)}`);
      const data = await res.json();
      if (state.currentFile !== path || state.documentId !== documentId || state.saving) return;
      if (!data.exists) return;

      // 比对 mtime
      if (state.currentMtime !== null && data.mtime !== state.currentMtime) {
        if (!state.isDirty) {
          // 编辑器无未保存修改时，静默自动重载
          await openFile(state.currentFile);
        } else {
          // 有未保存修改时，激活冲突提示条
          state.externalConflict = true;
          el.conflictBar.classList.add('active');
          showToast('文件已在编辑器外部被修改', 'warn');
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
    openFile(state.currentFile, true);
  }
}

function overwriteExternalFile() {
  saveFile(true);
}

// 目录浏览器
async function openBrowseModal(isSaveAs = false) {
  el.browseModal.classList.add('active');
  el.browseModal.dataset.mode = isSaveAs ? 'save' : 'open';

  const titleTextEl = document.getElementById('browseModalTitleText');
  if (titleTextEl) {
    titleTextEl.textContent = isSaveAs ? '另存为本地文件' : '打开本地文件';
  }

  const saveBox = document.getElementById('browseSaveAsBox');
  const saveBtn = document.getElementById('browseSaveBtn');
  const fileNameInput = document.getElementById('saveAsFileName');

  if (isSaveAs) {
    if (saveBox) saveBox.style.display = 'block';
    if (saveBtn) saveBtn.style.display = 'inline-flex';
    if (fileNameInput) {
      if (state.currentFile) {
        fileNameInput.value = state.currentFile.split(/[/\\]/).pop();
      } else if (!fileNameInput.value) {
        fileNameInput.value = 'diagram.md';
      }
      setTimeout(() => {
        fileNameInput.focus();
        fileNameInput.select();
      }, 50);
    }
  } else {
    if (saveBox) saveBox.style.display = 'none';
    if (saveBtn) saveBtn.style.display = 'none';
  }

  await browseDirectory(state.browseCurrentDir);
}

async function confirmSaveAs() {
  if (state.saving) return;
  const input = document.getElementById('saveAsFileName');
  let filename = (input ? input.value : '').trim();
  if (!filename) {
    showToast('请输入要保存的文件名', 'warn');
    if (input) input.focus();
    return;
  }
  if (/[\\/]/.test(filename) || filename === '.' || filename === '..') {
    showToast('请输入文件名，不要包含目录路径', 'warn');
    return;
  }

  // 默认补充 .md 扩展名
  if (!/\.[a-zA-Z0-9]+$/.test(filename)) {
    filename += '.md';
  }

  if (!state.browseCurrentDir) {
    showToast('无法获取当前目标保存目录', 'error');
    return;
  }

  const separator = state.browseCurrentDir.includes('/') ? '/' : '\\';
  const fullPath = state.browseCurrentDir.endsWith(separator)
    ? `${state.browseCurrentDir}${filename}`
    : `${state.browseCurrentDir}${separator}${filename}`;

  const text = el.editor.value;
  const documentId = state.documentId;
  state.saving = true;
  try {
    const payload = {path: fullPath, content: editorFileContent(fullPath, text), force: false};
    const write = async () => fetch('/api/file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    let res = await write();
    let data = await res.json();
    if (state.documentId !== documentId) return;
    if (data.conflict) {
      if (!confirm(`“${filename}”已存在，确认覆盖？`)) return;
      payload.force = true;
      res = await write();
      data = await res.json();
      if (state.documentId !== documentId) return;
    }
    if (data.error) {
      showToast(`另存为失败: ${data.error}`, 'error');
      return;
    }

    closeModal('browseModal');
    state.currentFile = data.path;
    state.currentMtime = data.mtime;
    markDirty(el.editor.value !== text);
    state.externalConflict = false;
    if (el.conflictBar) el.conflictBar.classList.remove('active');
    updateFileBadge();
    showToast(`文件已成功另存为: ${filename}`, 'success');
  } catch (err) {
    showToast(`另存为异常: ${err.message}`, 'error');
  } finally {
    state.saving = false;
  }
}

async function browseDirectory(dirPath) {
  try {
    const url = dirPath ? `/api/browse?path=${encodeURIComponent(dirPath)}` : '/api/browse';
    const res = await fetch(url);
    const data = await res.json();
    if (data.error) {
      showToast(data.error, 'error');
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
        <span class="name"></span>
        <span class="meta">${item.is_dir ? '目录' : (item.size ? Math.round(item.size / 1024) + ' KB' : '')}</span>
      `;
      row.querySelector('.name').textContent = item.name;
      row.onclick = () => {
        if (item.is_dir) {
          browseDirectory(item.path);
        } else {
          if (el.browseModal.dataset.mode === 'save') {
            const input = document.getElementById('saveAsFileName');
            if (input) input.value = item.name;
          } else {
            closeModal('browseModal');
            openFile(item.path);
          }
        }
      };
      el.browseList.appendChild(row);
    });
  } catch (err) {
    showToast(`浏览目录失败: ${err.message}`, 'error');
  }
}

// 最近文件菜单
async function toggleRecentDropdown() {
  if (el.recentMenu.classList.contains('active')) {
    el.recentMenu.classList.remove('active');
    return;
  }
  try {
    const res = await fetch('/api/recent');
    const data = await res.json();
    el.recentMenu.innerHTML = '';
    const list = data.recent || [];
    if (list.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'dropdown-empty';
      empty.textContent = '暂无历史记录';
      el.recentMenu.appendChild(empty);
    } else {
      list.forEach(p => {
        const item = document.createElement('button');
        item.className = 'dropdown-item';
        item.textContent = p.split(/[/\\]/).pop() + ` (${p})`;
        item.title = p;
        item.onclick = () => {
          el.recentMenu.classList.remove('active');
          openFile(p);
        };
        el.recentMenu.appendChild(item);
      });
    }
    el.recentMenu.classList.add('active');
  } catch (err) {
    showToast('获取历史记录失败', 'error');
  }
}

// ==========================================
// 11. 渲染管线（版本号防竞态 + 耗时统计）
// ==========================================
function triggerRender() {
  renderPreview();
}

async function renderPreview() {
  const md = el.editor.value;
  const documentId = state.documentId;
  const seq = ++currentRenderSeq;
  errorBlockCache.clear();
  const t0 = performance.now();
  setEngineStatus('busy', '渲染中…');

  if (!md.trim()) {
    renderCodes = [];
    el.preview.innerHTML = '<p class="preview-empty">在左侧输入 Markdown 或 Mermaid 源码，即可实时预览…</p>';
    el.sbTime.textContent = '⏱ --';
    setEngineStatus('ok', '引擎就绪 · ' + state.mermaidTheme);
    return;
  }

  // 递增当前渲染版本序列号，废弃所有更早启动但尚未完成的异步渲染循环
  try {
    let controller = null;
    let timerId = null;
    if (typeof AbortController !== 'undefined') {
      controller = new AbortController();
      timerId = setTimeout(() => {
        try { controller.abort(); } catch (_) {}
      }, 4000);
    }
    const res = await fetch('/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md }),
      signal: controller ? controller.signal : undefined,
    });
    if (timerId) clearTimeout(timerId);
    if (seq !== currentRenderSeq) return;
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const data = await res.json();
    if (seq !== currentRenderSeq) return;

    if (data.error) {
      el.preview.innerHTML = `<div class="mermaid-error-card"><h4>解析错误</h4><pre class="mec-raw">${escapeHtml(data.error)}</pre></div>`;
      renderCodes = [];
      el.sbTime.textContent = `⏱ ${Math.round(performance.now() - t0)} ms`;
      setEngineStatus('err', '解析错误');
      return;
    }

    el.preview.innerHTML = data.html;
    renderCodes = [];

    // 清理可能遗留在 document.body 中的 Mermaid 内部临时节点
    cleanupMermaidTemp();

    // 逐块渲染 Mermaid
    const mermaidEls = el.preview.querySelectorAll('pre.mermaid');
    if (mermaidEls.length === 0) {
      el.sbTime.textContent = `⏱ ${Math.round(performance.now() - t0)} ms`;
      setEngineStatus('ok', '引擎就绪 · 纯 Markdown');
      return;
    }

    if (typeof mermaid === 'undefined') {
      el.preview.insertAdjacentHTML('beforeend',
        '<div class="mermaid-error-card">⚠ Mermaid 库未加载，无法渲染图表</div>');
      setEngineStatus('err', 'Mermaid 库未加载');
      return;
    }

    let idx = 0;
    let failed = 0;
    let fishboneCount = 0;
    for (const pre of mermaidEls) {
      if (seq !== currentRenderSeq) return;
      const code = pre.textContent;
      const blockIdx = idx++;
      renderCodes[blockIdx] = code;

      // 【原生鱼骨图拦截】fishbone 代码块交由内置 Fishbone 渲染引擎，
      // 避开 mermaid.render() 的 "unknown diagram type" 语法报错
      if (window.FishboneRenderer && FishboneRenderer.isFishboneCode(code)) {
        try {
          pre.innerHTML = FishboneRenderer.render(code, { dark: isDarkCanvasTheme() });
          pre.classList.add('fishbone-block');
          fishboneCount++;
        } catch (fbErr) {
          failed++;
          pre.innerHTML = `<div class="mermaid-error-card"><h4>⚠ 鱼骨图 #${blockIdx + 1} 渲染失败</h4><pre class="mec-raw">${escapeHtml(fbErr && fbErr.message ? fbErr.message : String(fbErr))}</pre></div>`;
        }
        continue;
      }

      try {
        const blockId = `mermaid-render-${Date.now()}-${blockIdx}`;
        const { svg } = await mermaid.render(blockId, code);
        if (seq !== currentRenderSeq) return;
        pre.innerHTML = svg;
      } catch (err) {
        if (seq !== currentRenderSeq) return;
        failed++;
        const rawErrMsg = err && err.message ? err.message : String(err);
        errorBlockCache.set(blockIdx, { code, errMsg: rawErrMsg, source: md,
          documentId, block: (data.blocks || [])[blockIdx] });
        const friendlyInfo = formatFriendlyMermaidError(rawErrMsg);

        // 清理失败时产生的临时节点
        cleanupMermaidTemp();

        // 重置 pre 样式，杜绝 flex 居中与默认白底影响错误卡片全宽排版
        pre.style.display = 'block';
        pre.style.background = 'transparent';
        pre.style.padding = '0';
        pre.style.border = 'none';

        pre.innerHTML = `
          <div class="mermaid-error-card">
            <div class="mec-head">
              <h4>⚠ 图表 #${blockIdx + 1} 语法解析失败</h4>
              <span class="mec-sub">${escapeHtml(friendlyInfo.summary)}</span>
            </div>
            <div class="mec-detail">${escapeHtml(friendlyInfo.detail)}</div>
            <pre class="mec-raw">${escapeHtml(rawErrMsg)}</pre>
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
    el.sbTime.textContent = `⏱ ${Math.round(performance.now() - t0)} ms`;
    const fishboneTag = fishboneCount > 0 ? ` · 含 ${fishboneCount} 张鱼骨图` : '';
    if (failed === 0) {
      setEngineStatus('ok', `渲染 ${mermaidEls.length} 个图表${fishboneTag}`);
    } else {
      setEngineStatus('warn', `${failed}/${mermaidEls.length} 图表失败`);
    }
  } catch (err) {
    if (seq !== currentRenderSeq) return;
    el.preview.innerHTML = `<div class="mermaid-error-card"><h4>请求失败</h4><pre class="mec-raw">${escapeHtml(err.message)}</pre></div>`;
    el.sbTime.textContent = '⏱ --';
    setEngineStatus('err', '网络请求失败');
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
// 12. 语法诊断与一键纠错
// ==========================================
async function runLint() {
  const md = el.editor.value;
  try {
    let controller = null;
    let timerId = null;
    if (typeof AbortController !== 'undefined') {
      controller = new AbortController();
      timerId = setTimeout(() => {
        try { controller.abort(); } catch (_) {}
      }, 4000);
    }
    const res = await fetch('/api/lint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md }),
      signal: controller ? controller.signal : undefined,
    });
    if (timerId) clearTimeout(timerId);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (data.error) return;

    if (md === el.editor.value) renderDiagnostics(data.blocks || []);
  } catch (e) {
    console.warn('语法检查请求异常:', e);
    renderDiagnostics([]);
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
        <span class="diag-msg"></span>
        ${d.auto_fixable ? '<span class="diag-fixable">⚡可自动修复</span>' : ''}
      `;
      item.querySelector('.diag-msg').textContent = d.message;
      item.onclick = () => jumpToLine(d.doc_line);
      el.diagList.appendChild(item);
    });
  });

  el.diagCount.textContent = totalIssues > 0 ? `(${totalIssues} 个问题)` : '(正常)';
  el.diagCount.style.color = totalIssues > 0 ? 'var(--warning)' : 'var(--success)';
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
    const lineNum = text.slice(0, targetPos).split('\n').length;
    jumpToLine(lineNum);
  }
}

async function requestAutoFix() {
  const md = el.editor.value;
  const documentId = state.documentId;
  try {
    const res = await fetch('/api/lint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markdown: md, fix: true }),
    });
    const data = await res.json();
    if (state.documentId !== documentId || el.editor.value !== md) {
      showToast('文档已变化，请重新检查后修复', 'warn');
      return;
    }
    if (data.error) {
      showToast(data.error, 'error');
      return;
    }

    if (!data.applied || data.applied.length === 0) {
      showToast('未发现可确切自动修复的语法问题', 'info');
      return;
    }

    pendingFixedMarkdown = data.fixed_markdown;
    pendingFixedSource = {text: md, documentId};
    el.fixDiffBefore.textContent = md;
    el.fixDiffAfter.textContent = data.fixed_markdown;
    el.fixAppliedList.innerHTML = data.applied.map(a =>
      `<li>图表 #${a.block_index + 1}: ${escapeHtml(a.applied.join(', '))}</li>`
    ).join('');

    el.fixModal.classList.add('active');
  } catch (err) {
    showToast(`修复请求失败: ${err.message}`, 'error');
  }
}

function applyPendingFix() {
  if (pendingFixedMarkdown !== null) {
    if (!pendingFixedSource || pendingFixedSource.documentId !== state.documentId || pendingFixedSource.text !== el.editor.value) {
      closeModal('fixModal');
      showToast('文档已变化，请重新检查后修复', 'warn');
      return;
    }
    el.editor.value = pendingFixedMarkdown;
    markDirty(true);
    closeModal('fixModal');
    updateEditorStats();
    scheduleMeasure(true);
    triggerRender();
    runLint();
    showToast('已应用语法修复', 'success');
  }
}

// ==========================================
// 13. AI 生成与自愈重试环
// ==========================================
function openAiModal() {
  aiSessionVersion++;
  aiPreviewVersion++;
  aiRepairTarget = null;
  aiResultTarget = null;
  el.aiPrompt.value = '';
  el.aiResultWrap.style.display = 'none';
  el.aiStatus.textContent = '';
  el.aiInsertBtn.style.display = 'none';
  el.aiModal.dataset.mode = 'generate';
  delete el.aiModal.dataset.blockIdx;
  delete el.aiModal.dataset.currentCode;
  delete el.aiModal.dataset.errorContext;
  el.aiModal.classList.add('active');
  if (window.FishboneLibrary) FishboneLibrary.configureAi();
}

function handleAiRepairClick(blockIdx) {
  const cached = errorBlockCache.get(blockIdx);
  if (!cached) return;
  if (cached.source !== el.editor.value || cached.documentId !== state.documentId || !cached.block) {
    showToast('文档已变化，请重新渲染后选择修复', 'warn');
    return;
  }
  aiRepairTarget = cached;
  openAiRepairForBlock(blockIdx, cached.code, cached.errMsg);
}

function openAiRepairForBlock(blockIdx, code, errContext) {
  aiSessionVersion++;
  aiPreviewVersion++;
  aiResultTarget = null;
  el.aiPrompt.value = '修复该图表的语法错误并优化排版';
  el.aiModal.dataset.mode = 'repair';
  el.aiModal.dataset.currentCode = code;
  el.aiModal.dataset.errorContext = errContext;
  el.aiModal.dataset.blockIdx = blockIdx;

  el.aiResultWrap.style.display = 'none';
  el.aiStatus.textContent = `已载入图表 #${blockIdx + 1} 报错上下文，点击下方按钮开始修复。`;
  el.aiInsertBtn.style.display = 'none';
  el.aiModal.classList.add('active');
  if (window.FishboneLibrary) FishboneLibrary.syncAiType();
}

/**
 * 核心：调用 AI 并进入【自愈重试环】
 */
async function triggerAiGenerate() {
  const sessionVersion = aiSessionVersion;
  const requestVersion = ++aiRequestVersion;
  const repairTarget = aiRepairTarget;
  const isCurrent = () => sessionVersion === aiSessionVersion && requestVersion === aiRequestVersion;
  const mode = el.aiModal.dataset.mode || 'generate';
  const prompt = el.aiPrompt.value.trim();
  const diagramType = el.aiType.value;
  const fishboneTemplateId = diagramType === 'fishbone'
    ? (document.getElementById('aiFishboneTemplate').value || '') : '';
  const currentCode = el.aiModal.dataset.currentCode || '';
  const errorContext = el.aiModal.dataset.errorContext || '';

  if (mode === 'generate' && !prompt) {
    showToast('请先填写需求描述', 'warn');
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
        fishbone_template_id: fishboneTemplateId,
      };

      const res = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!isCurrent()) return;

      if (data.error) {
        el.aiStatus.textContent = `❌ ${data.error}`;
        showToast('AI 生成失败: ' + data.error, 'error');
        return;
      }

      codeCandidate = data.code;

      // 权威终审：在前端运行语法校验
      try {
        if (window.FishboneRenderer && FishboneRenderer.isFishboneCode(codeCandidate)) {
          // 鱼骨图原生语法校验与分支模型合法性验证
          const fbModel = FishboneRenderer.parse(codeCandidate);
          if (!fbModel || !fbModel.categories || fbModel.categories.length === 0) {
            throw new Error('鱼骨图解析未发现有效分类（需至少包含 1 个大骨分类）');
          }
        } else if (typeof mermaid !== 'undefined' && mermaid.parse) {
          await mermaid.parse(codeCandidate);
        }
        if (!isCurrent()) return;
        // 校验通过！跳出循环
        el.aiStatus.textContent = `🎉 生成成功！${isRetry ? `(已通过 ${attempt - 1} 次自愈纠错)` : ''}`;
        showToast('AI 生成完成并通过语法校验', 'success');
        break;
      } catch (parseErr) {
        if (!isCurrent()) return;
        lastError = parseErr && parseErr.message ? parseErr.message : String(parseErr);
        console.warn(`[Self-Healing] Candidate parse failed on attempt ${attempt}:`, lastError);
        if (attempt > maxAttempts) {
          el.aiStatus.textContent = `⚠ 自动修复 ${maxAttempts} 次后仍存在语法警告，可手动微调。`;
          showToast('AI 结果仍存在语法问题，可手动微调', 'warn');
        }
      }
    } catch (netErr) {
      if (!isCurrent()) return;
      el.aiStatus.textContent = `❌ 网络连接失败: ${netErr.message}`;
      showToast('网络连接失败: ' + netErr.message, 'error');
      return;
    }
  }

  // 展示生成结果与即时预览
  if (!isCurrent()) return;
  aiResultTarget = repairTarget;
  el.aiResultCode.value = codeCandidate;
  el.aiResultWrap.style.display = 'flex';
  el.aiInsertBtn.style.display = 'inline-flex';

  // 在弹窗右侧做预览
  renderAiPreview(codeCandidate);
}

async function renderAiPreview(code) {
  const version = ++aiPreviewVersion;
  const sessionVersion = aiSessionVersion;
  el.aiPreview.innerHTML = '<span style="color:#888;">正在渲染预览...</span>';
  if (!code || !code.trim()) {
    el.aiPreview.innerHTML = '<span style="color:#888;">暂无图表内容</span>';
    return;
  }

  // 剔除前后可能携带的 markdown 代码块标记
  let cleanCode = code.trim();
  const fenceMatch = cleanCode.match(/^```(?:mermaid|fishbone)?\s*([\s\S]*?)```$/i);
  if (fenceMatch) {
    cleanCode = fenceMatch[1].trim();
  }

  // 【原生鱼骨图拦截】fishbone 代码块交由内置 Fishbone 渲染引擎
  if (window.FishboneRenderer && FishboneRenderer.isFishboneCode(cleanCode)) {
    try {
      el.aiPreview.innerHTML = FishboneRenderer.render(cleanCode, { dark: isDarkCanvasTheme() });
      cleanupMermaidTemp();
    } catch (fbErr) {
      el.aiPreview.innerHTML = `<div class="mermaid-error-card">鱼骨图预览失败: ${escapeHtml(fbErr.message || String(fbErr))}</div>`;
      cleanupMermaidTemp();
    }
    return;
  }

  try {
    const id = `mermaid-ai-preview-${Date.now()}`;
    const { svg } = await mermaid.render(id, cleanCode);
    if (version !== aiPreviewVersion || sessionVersion !== aiSessionVersion) return;
    el.aiPreview.innerHTML = svg;
    cleanupMermaidTemp();
  } catch (e) {
    if (version !== aiPreviewVersion || sessionVersion !== aiSessionVersion) return;
    el.aiPreview.innerHTML = `<div class="mermaid-error-card">预览失败: ${escapeHtml(e.message)}</div>`;
    cleanupMermaidTemp();
  }
}

function findEnclosingCodeBlock(text, cursorPos) {
  const lines = text.split('\n');
  let offset = 0;
  let inBlock = false;
  let blockStart = 0;
  let fence = '';

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const match = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    const lineStart = offset;
    const lineEnd = offset + line.length;

    if (match) {
      if (!inBlock) {
        inBlock = true;
        blockStart = lineStart;
        fence = match[1];
      } else if (match[1][0] === fence[0] && match[1].length >= fence.length && !match[2].trim()) {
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
  if (inBlock && cursorPos >= blockStart) {
    return {startOffset: blockStart, endOffset: text.length,
      insertAfterOffset: text.length, closingFence: fence};
  }
  return null;
}

function insertAiResult() {
  const code = el.aiResultCode.value.trim();
  if (!code) return;

  const mode = el.aiModal.dataset.mode;
  if (mode === 'repair' && el.aiModal.dataset.blockIdx !== undefined) {
    if (!aiResultTarget || aiResultTarget.source !== el.editor.value || aiResultTarget.documentId !== state.documentId) {
      showToast('原文已变化，请重新选择需要修复的图表', 'warn');
      return;
    }
    const lines = el.editor.value.split('\n');
    const block = aiResultTarget.block;
    lines.splice(block.code_start_line - 1, block.end_line - block.code_start_line, ...code.split('\n'));
    el.editor.value = lines.join('\n');
  } else {
    insertDiagramAtCursor(code);
    closeModal('aiModal');
    showToast('已插入生成图表', 'success');
    return;
  }

  markDirty(true);
  closeModal('aiModal');
  updateEditorStats();
  scheduleMeasure(true);
  triggerRender();
  runLint();
  showToast('已插入生成图表', 'success');
}

function insertDiagramAtCursor(code) {
  const text = el.editor.value;
  let start = el.editor.selectionStart ?? text.length;
  let end = el.editor.selectionEnd ?? text.length;
  const enclosing = findEnclosingCodeBlock(text, start);
  if (enclosing) start = end = enclosing.insertAfterOffset;
  const closeIncomplete = enclosing && enclosing.closingFence ? `\n${enclosing.closingFence}\n` : '';
  const snippet = closeIncomplete + `\n\n\`\`\`mermaid\n${code}\n\`\`\`\n`;
  el.editor.value = text.slice(0, start) + snippet + text.slice(end);
  el.editor.selectionStart = el.editor.selectionEnd = start + snippet.length;
  markDirty(true);
  updateEditorStats();
  scheduleMeasure(true);
  triggerRender();
  runLint();
}

// ==========================================
// 14. 设置面板
// ==========================================
async function openSettingsModal() {
  el.mermaidThemeSel.value = state.mermaidTheme;
  const appThemeSel = document.getElementById('appThemeSel');
  if (appThemeSel) appThemeSel.value = state.appThemeSetting || 'system';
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
    showToast('加载配置失败: ' + e.message, 'error');
  }
}

async function saveSettings(closeOnSave = true) {
  const appThemeSel = document.getElementById('appThemeSel');
  if (appThemeSel) {
    applyAppTheme(appThemeSel.value, true, false);
  }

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
        showToast('设置已保存', 'success');
      }
      return true;
    }
    showToast('保存设置失败: ' + (data.error || `HTTP ${res.status}`), 'error');
    return false;
  } catch (e) {
    showToast('保存设置失败: ' + e.message, 'error');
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
// 15. 快捷键、全局事件与初始化
// ==========================================
function closeModal(modalId) {
  if (modalId === 'aiModal') {
    aiSessionVersion++;
    aiPreviewVersion++;
    aiResultTarget = null;
  }
  document.getElementById(modalId).classList.remove('active');
}

function openHelpModal() {
  el.helpModal.classList.add('active');
}

function anyModalOpen() {
  return document.querySelector('.modal-overlay.active') !== null;
}

function isTypingTarget(target) {
  return !!target && (
    target.tagName === 'INPUT' ||
    target.tagName === 'TEXTAREA' ||
    target.tagName === 'SELECT' ||
    target.isContentEditable
  );
}

function closeTopOverlay() {
  if (el.exportMenu && el.exportMenu.classList.contains('open')) {
    el.exportMenu.classList.remove('open');
    return;
  }
  if (el.recentMenu && el.recentMenu.classList.contains('active')) {
    el.recentMenu.classList.remove('active');
    return;
  }
  if (el.presetMenu && el.presetMenu.classList.contains('active')) {
    el.presetMenu.classList.remove('active');
    return;
  }
  const open = [...document.querySelectorAll('.modal-overlay.active')].pop();
  if (open) closeModal(open.id);
}

function escapeHtml(s) {
  if (!s) return '';
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

function handleEditorChange(e) {
  // 忽略纯光标导航键
  if (e && e.type === 'keyup') {
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Shift', 'Alt', 'Control', 'CapsLock', 'Meta'].includes(e.key)) {
      return;
    }
  }

  markDirty(true);
  updateEditorStats();
  scheduleMeasure();

  if (el.autoRenderCheck.checked) {
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(triggerRender, 300);
  }

  clearTimeout(state.lintDebounceTimer);
  state.lintDebounceTimer = setTimeout(runLint, 500);
}

function bindGlobalEvents() {
  // 编辑器全事件监听（input、keyup撤销、paste粘贴、cut剪切全覆盖）
  ['input'].forEach(evt => {
    el.editor.addEventListener(evt, handleEditorChange);
  });

  // 光标位置联动状态栏与行号槽
  document.addEventListener('selectionchange', () => {
    if (document.activeElement === el.editor) updateEditorStats();
  });
  el.editor.addEventListener('click', updateEditorStats);

  // 另存为输入框回车快捷确认
  const saveAsInput = document.getElementById('saveAsFileName');
  if (saveAsInput) {
    saveAsInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        confirmSaveAs();
      }
    });
  }

  // 统一快捷键
  window.addEventListener('keydown', (e) => {
    const mod = e.ctrlKey || e.metaKey;
    const key = (e.key || '').toLowerCase();

    if (mod && !e.shiftKey && !e.altKey && key === 's') { e.preventDefault(); saveFile(); return; }
    if (mod && e.shiftKey && !e.altKey && key === 's') { e.preventDefault(); openBrowseModal(true); return; }
    if (mod && !e.shiftKey && !e.altKey && key === 'r') { e.preventDefault(); triggerRender(); return; }
    if (mod && !e.shiftKey && !e.altKey && key === 'b') { e.preventDefault(); openBrowseModal(false); return; }
    if (mod && e.altKey && !e.shiftKey && key === 'a') { e.preventDefault(); openAiModal(); return; }
    if (mod && e.shiftKey && !e.altKey && key === 'f') { e.preventDefault(); requestAutoFix(); return; }

    if (e.key === 'Escape') { closeTopOverlay(); return; }

    if (e.key === '?' && !isTypingTarget(e.target)) {
      e.preventDefault();
      openHelpModal();
      return;
    }

    // 空格按住 → 画布平移模式
    if (e.code === 'Space' && !isTypingTarget(e.target) && !anyModalOpen()) {
      if (!state.spaceHeld) {
        state.spaceHeld = true;
        el.previewViewport.classList.add('space-pan');
      }
      e.preventDefault();
    }
  });

  window.addEventListener('keyup', (e) => {
    if (e.code === 'Space') {
      state.spaceHeld = false;
      el.previewViewport.classList.remove('space-pan');
    }
  });
  window.addEventListener('blur', () => {
    state.spaceHeld = false;
    el.previewViewport.classList.remove('space-pan');
  });

  // 全屏状态联动
  document.addEventListener('fullscreenchange', () => {
    el.ctFullscreen.title = document.fullscreenElement ? '退出全屏 (Esc)' : '全屏预览 (Esc 退出)';
  });

  // 点击空白关闭下拉/导出菜单
  window.addEventListener('click', (e) => {
    if (!e.target.closest('#recentDropdown')) el.recentMenu.classList.remove('active');
    if (!e.target.closest('#presetDropdown') && el.presetMenu) el.presetMenu.classList.remove('active');
    if (!e.target.closest('#exportWrap')) el.exportMenu.classList.remove('open');
  });

  // AI 弹窗代码编辑区输入联动即时右侧预览
  if (el.aiResultCode) {
    let aiCodeTimer = null;
    el.aiResultCode.addEventListener('input', () => {
      clearTimeout(aiCodeTimer);
      aiCodeTimer = setTimeout(() => {
        renderAiPreview(el.aiResultCode.value);
      }, 240);
    });
  }

  // 未保存离开拦截
  window.addEventListener('beforeunload', (e) => {
    if (state.isDirty) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  // 文件拖拽加载（带悬浮遮罩）
  let dragDepth = 0;
  window.addEventListener('dragenter', (e) => {
    e.preventDefault();
    dragDepth++;
    document.body.classList.add('drag-hover');
  });
  window.addEventListener('dragover', (e) => e.preventDefault());
  window.addEventListener('dragleave', () => {
    if (--dragDepth <= 0) {
      dragDepth = 0;
      document.body.classList.remove('drag-hover');
    }
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dragDepth = 0;
    document.body.classList.remove('drag-hover');
    const file = e.dataTransfer.files[0];
    if (file) {
      if (!confirmDiscardChanges()) return;
      const before = el.editor.value;
      const documentId = state.documentId;
      const reader = new FileReader();
      reader.onload = (evt) => {
        if (state.documentId !== documentId || el.editor.value !== before) {
          showToast('读取期间内容已变化，请重新拖入文件', 'warn');
          return;
        }
        let content = evt.target.result;
        if (/\.mmd$/i.test(file.name) && !/^\s*```/m.test(content)) content = '```mermaid\n' + content + '\n```';
        state.documentId++;
        el.editor.value = content;
        state.currentFile = null;
        markDirty(true);
        updateFileBadge();
        updateEditorStats();
        scheduleMeasure(true);
        triggerRender();
        runLint();
        showToast(`已加载 ${file.name}`, 'success', 2000);
      };
      reader.readAsText(file, 'utf-8');
    }
  });
}

// ==========================================
// 16. 原生桌面窗口与悬浮球协同联动
// ==========================================
function isDesktopEnvironment() {
  const urlParams = new URLSearchParams(window.location.search);
  return !!(window.pywebview || urlParams.get('desktop') === '1');
}

function initDesktopWindowControls() {
  if (!isDesktopEnvironment()) return;
  document.body.classList.add('desktop-mode');

  // 获取桌面初始状态（若已最大化同步 UI）
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.get_desktop_state().then((res) => {
      if (res && res.is_maximized) {
        document.body.classList.add('is-maximized');
        const btn = document.getElementById('btnToggleMax');
        if (btn) btn.title = '向下还原';
      }
    }).catch(() => {});
  }

  // 工具栏无边框平滑拖拽与双击最大化
  const toolbar = document.querySelector('.toolbar');
  if (toolbar) {
    let isMoving = false;
    let lastScreenX = 0, lastScreenY = 0;

    toolbar.addEventListener('pointerdown', (e) => {
      // 排除可点击交互元素
      if (e.target.closest('button, input, select, textarea, .dropdown-menu, a, label, .segmented-control, .ct-btn')) {
        return;
      }
      if (e.button !== 0) return;
      toolbar.setPointerCapture(e.pointerId);
      isMoving = true;
      lastScreenX = e.screenX;
      lastScreenY = e.screenY;
    });

    toolbar.addEventListener('pointermove', (e) => {
      if (!isMoving || !toolbar.hasPointerCapture(e.pointerId)) return;
      const dx = e.screenX - lastScreenX;
      const dy = e.screenY - lastScreenY;
      lastScreenX = e.screenX;
      lastScreenY = e.screenY;
      if ((dx !== 0 || dy !== 0) && window.pywebview && window.pywebview.api) {
        window.pywebview.api.move_main_by(dx, dy).catch(() => {});
      }
    });

    const endMove = (e) => {
      if (!isMoving) return;
      isMoving = false;
      try { toolbar.releasePointerCapture(e.pointerId); } catch (_) {}
    };

    toolbar.addEventListener('pointerup', endMove);
    toolbar.addEventListener('pointercancel', endMove);

    // 双击工具栏空白处最大化 / 还原
    toolbar.addEventListener('dblclick', (e) => {
      if (e.target.closest('button, input, select, textarea, .dropdown-menu, a, label, .segmented-control, .ct-btn')) return;
      toggleDesktopMaximize();
    });
  }
}

// 暴露给 index.html 顶部控制胶囊的原生调用
window.minimizeToFloating = function() {
  if (window.pywebview && window.pywebview.api) {
    document.body.classList.add('desktop-leaving');
    setTimeout(() => {
      window.pywebview.api.minimize_to_floating().catch(() => {});
      document.body.classList.remove('desktop-leaving');
    }, 180);
  }
};

window.minimizeDesktopWindow = function() {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.minimize_main_window().catch(() => {});
  }
};

window.toggleDesktopMaximize = function() {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.toggle_maximize_main().then((res) => {
      if (res && typeof res.is_maximized === 'boolean') {
        const btn = document.getElementById('btnToggleMax');
        if (res.is_maximized) {
          document.body.classList.add('is-maximized');
          if (btn) btn.title = '向下还原';
        } else {
          document.body.classList.remove('is-maximized');
          if (btn) btn.title = '最大化';
        }
      }
    }).catch(() => {});
  }
};

window.closeDesktopApp = function() {
  if (!confirmDiscardChanges()) return;
  state.isDirty = false;
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.close_app().catch(() => {});
  }
};

// 悬浮球跨窗口唤起与动作调度核心通道
window.handleDesktopWakeup = function(data) {
  // 0.28s 流畅弹簧减速入场放大过渡
  document.body.classList.add('desktop-entering');
  setTimeout(() => document.body.classList.remove('desktop-entering'), 300);

  if (!data || !data.action) return;
  const { action, payload } = data;

  if (action === 'new') {
    if (!confirmDiscardChanges()) return;
    state.documentId++;
    el.editor.value = "# 新建流程图\n\n```mermaid\nflowchart TD\n    start([开始]) --> step1[核心业务处理]\n    step1 --> finish([结束])\n```\n";
    state.currentFile = null;
    markDirty(true);
    updateFileBadge();
    updateEditorStats();
    scheduleMeasure(true);
    triggerRender();
    runLint();
    showToast('✨ 已新建空白流程图画板', 'success');
  } else if (action === 'clipboard') {
    if (payload && payload.markdown) {
      if (!confirmDiscardChanges()) return;
      state.documentId++;
      el.editor.value = payload.markdown;
      state.currentFile = null;
      markDirty(true);
      updateFileBadge();
      updateEditorStats();
      scheduleMeasure(true);
      triggerRender();
      runLint();
      showToast('📋 已从剪贴板一键转图并完成渲染', 'success');
    }
  } else if (action === 'quick_ai') {
    const prompt = (payload && payload.instruction) ? payload.instruction.trim() : '';
    openAiModal();
    if (prompt) {
      el.aiPrompt.value = prompt;
      setTimeout(() => triggerAiGenerate(), 120);
    }
  } else if (action === 'open') {
    showToast('🖥 工作台已就绪', 'info', 1600);
  }
};

// 页面载入即启动
window.addEventListener('DOMContentLoaded', initApp);
