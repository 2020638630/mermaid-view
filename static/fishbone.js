/**
 * Mermaid Studio · 原生因果鱼骨图 (Fishbone / Ishikawa) 渲染引擎
 * ---------------------------------------------------------------
 * 零外部依赖：纯原生 JavaScript + 手工计算几何 + 原生 SVG 字符串拼装。
 *
 * 支持语法（缩进层级，2 空格一级）：
 *   fishbone
 *     %% style: flagship | engineering | blue-arc | color-nodes
 *     title 系统线上宕机                  （核心问题 / 鱼头卡片，亦可写 head）
 *     人                                 （大骨：分类卡片，如 6M / 4P / 5M1E）
 *       运维操作失误                      （中骨：水平引线 + 实心圆点）
 *         夜班值守不足                    （小骨：短引线 + 空心圆点）
 *
 * flagship：商务信息图，上下配对分类、实色标题、层级文字与问题卡片。
 * engineering：传统工程骨架，保留简洁线条与鱼头鱼尾。
 * 两种样式均支持深浅主题、完整文字换行和独立 SVG 导出。
 */
(function () {
  'use strict';

  // ------------------------------------------------------------------
  // 调色板：深色 / 浅色画布自适应
  // ------------------------------------------------------------------
  const PALETTES = {
    dark: {
      spine: '#C3CEDC',
      bone: '#9FB0C6',
      row: '#8DA0B8',
      subRow: '#7187A0',
      textStrong: '#F8FAFC',
      text: '#DBE4EF',
      textDim: '#A9B8CB',
      cardText: '#FFFFFF',
      headFillOp: 0.20,
      headStroke: '#8B95F6',
      headText: '#FFFFFF',
      cardFillOp: 0.16,
      watermarkOp: 0.05,
      bgForHollow: 'rgba(0,0,0,0)',
    },
    light: {
      spine: '#33415C',
      bone: '#4A5A75',
      row: '#5E6F8C',
      subRow: '#7A8AA5',
      textStrong: '#0F172A',
      text: '#23324A',
      textDim: '#5C6C86',
      cardText: '#1E293B',
      headFillOp: 0.10,
      headStroke: '#4F46E5',
      headText: '#1E293B',
      cardFillOp: 0.14,
      watermarkOp: 0.06,
      bgForHollow: 'rgba(0,0,0,0)',
    },
  };

  // 莫兰迪低饱和分类色轮 (ProcessOn 粉彩系)
  const CAT_COLORS = [
    '#89A7C9', // 灰蓝
    '#C0A3C8', // 藕荷
    '#9DBB9A', // 豆绿
    '#D9BC8C', // 杏黄
    '#C99AA4', // 灰玫
    '#8FB8B4', // 青灰
    '#A5AEE0', // 鸢尾
    '#C8B29A', // 暖灰
  ];

  const TAN_56 = 1.4826; // tan(56°)：大骨标准斜角
  const ROW_H = { 2: 24, 3: 19 };
  const FS = { 2: 12.5, 3: 11 };
  const CARD_FS = 13.5;
  const HEAD_FS = 15;

  // ------------------------------------------------------------------
  // 工具函数
  // ------------------------------------------------------------------
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  let measureContext;
  const widthCache = new Map();
  function estWidth(s, fs) {
    if (measureContext === undefined) {
      measureContext = null;
      if (typeof document !== 'undefined' && document.createElement) {
        try { measureContext = document.createElement('canvas').getContext('2d'); } catch (_) { /* Node/offline fallback */ }
      }
    }
    const text = String(s);
    if (measureContext) {
      const key = fs + ':' + text;
      if (widthCache.has(key)) return widthCache.get(key);
      // 按最粗的正文/标题字重测量，为较轻文字留余量。W/M 等宽字符不可按平均字宽估算。
      measureContext.font = `700 ${fs}px 'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif`;
      const measured = measureContext.measureText(text).width * 1.04;
      if (widthCache.size >= 4000) widthCache.clear();
      if (text.length <= 200) widthCache.set(key, measured);
      return measured;
    }
    let w = 0;
    for (const ch of text) {
      w += ch.codePointAt(0) > 0x2e7f || /[MW@%]/.test(ch) ? fs : fs * 0.65;
    }
    return w * 1.04;
  }

  function wrapText(text, maxW, fs) {
    const out = [];
    let cur = '';
    for (const ch of String(text)) {
      if (estWidth(cur + ch, fs) > maxW && cur) {
        out.push(cur);
        cur = ch;
      } else {
        cur += ch;
      }
    }
    if (cur) out.push(cur);
    return out.length ? out : [''];
  }

  function rgba(hex, alpha) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return hex;
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
  }

  // ------------------------------------------------------------------
  // 语法解析器
  // ------------------------------------------------------------------
  function isFishboneCode(code) {
    const lines = String(code || '').split('\n');
    for (const raw of lines) {
      const s = raw.trim();
      if (!s || s.startsWith('%%') || s.startsWith('```')) continue;
      return /^fishbone\b/i.test(s);
    }
    return false;
  }

  function parseFishbone(src) {
    const lines = String(src || '').replace(/\r\n?/g, '\n').split('\n');
    const model = { title: '', style: 'flagship', categories: [] };
    const stack = [];
    let seenHeader = false;

    for (const [lineIndex, raw] of lines.entries()) {
      const line = raw.replace(/\t/g, '  ');
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('```')) continue;

      // %% 注释：跳过，但提取其中的 style 渲染风格指令
      if (trimmed.startsWith('%%')) {
        const sm = trimmed.match(/^%%\s*style\s*[:：]?\s*(engineering|flagship|blue-arc|color-nodes)\s*$/i);
        if (sm) model.style = sm[1].toLowerCase();
        continue;
      }

      if (!seenHeader) {
        const hm = trimmed.match(/^fishbone\b\s*(.*)$/i);
        if (hm) {
          seenHeader = true;
          const rest = hm[1].trim();
          if (rest) model.title = rest;
        }
        continue;
      }

      let m;
      if ((m = trimmed.match(/^(?:title|head|问题)\s*[:：]?\s+(.+)$/i))) {
        model.title = m[1].trim();
        continue;
      }
      if ((m = trimmed.match(/^style\s*[:：]\s*(engineering|flagship|blue-arc|color-nodes)\s*$/i))) {
        model.style = m[1].toLowerCase();
        continue;
      }
      if (/^(?:direction|config|accent)\b/i.test(trimmed)) continue;

      // 缩进级别换算：fishbone 行为 0 级，其后每 2 空格一级
      // 大骨顶格或缩进 2 空格均为 1 级，中骨 4 空格、小骨 6 空格。
      // 更深层级不能夹成同级，否则会悄悄改变因果关系。
      const lead = (line.match(/^ */) || [''])[0].length;
      const level = Math.max(1, Math.round(lead / 2));
      if (level > 3) {
        throw new Error(`鱼骨图第 ${lineIndex + 1} 行超过支持层级：最多为分类、原因、细因三级，请合并或拆分细因。`);
      }
      const node = { text: trimmed, children: [] };

      if (level <= 1 || model.categories.length === 0) {
        model.categories.push(node);
        stack.length = 0;
        stack[0] = node;
      } else {
        const parent = stack[level - 2] || stack[Math.max(0, level - 3)];
        if (!parent) {
          model.categories.push(node);
          stack.length = 0;
          stack[0] = node;
        } else {
          parent.children.push(node);
          stack[level - 1] = node;
          stack.length = level;
        }
      }
    }

    if (!model.title) model.title = '核心问题';
    return model;
  }

  // ------------------------------------------------------------------
  // 布局计算引擎
  // ------------------------------------------------------------------
  function layout(model) {
    const cats = model.categories.map((cat, i) => {
      const rows = [];
      for (const cause of cat.children || []) {
        rows.push({ lvl: 2, text: cause.text });
        for (const sub of cause.children || []) {
          rows.push({ lvl: 3, text: sub.text });
        }
      }
      let rowsH = 0;
      for (const r of rows) rowsH += ROW_H[r.lvl];

      const dy = Math.max(70, rowsH + 60);
      const dx = dy / TAN_56;
      const cardW = estWidth(cat.text, CARD_FS) + 30;
      const cardH = 30;

      let maxExt = 0;
      for (const r of rows) {
        const ext = estWidth(r.text, FS[r.lvl]) + (r.lvl === 2 ? 26 : 18);
        if (ext > maxExt) maxExt = ext;
      }
      const leftExtent = Math.max(maxExt + 8, cardW * 0.7, 56);

      // 逐行 y 坐标（相对脊柱的偏移，top 为负）
      let acc = 0;
      const placed = rows.map((r) => {
        const off = 38 + acc + ROW_H[r.lvl] / 2;
        acc += ROW_H[r.lvl];
        return { ...r, off };
      });

      return {
        name: cat.text,
        side: i % 2 === 0 ? 'top' : 'bottom', // 阅读顺序：左右交替上下，经典 6M 呈 3 上 3 下
        rows: placed,
        rowsH,
        dy,
        dx,
        cardW,
        cardH,
        leftExtent,
        color: CAT_COLORS[i % CAT_COLORS.length],
        ax: 0,
      };
    });

    const topCount = Math.ceil(cats.length / 2);
    // 经典排布：前一半在上方、后一半在下方（人机料在上 / 法环测在下）
    cats.forEach((c, i) => { c.side = i < topCount ? 'top' : 'bottom'; });

    // The category card extends beyond the sloping bone by cardH + 5.
    // Include it in the SVG bounds even for empty categories / small diagrams.
    const maxCategoryExtent = (side) => cats
      .filter((c) => c.side === side)
      .reduce((m, c) => Math.max(m, c.dy + c.cardH + 5), 0);

    // 鱼头问题卡片：按宽度换行
    const headLines = wrapText(model.title, 190, HEAD_FS);
    const headCardW = Math.max(...headLines.map((l) => estWidth(l, HEAD_FS))) + 36;
    const headCardH = headLines.length * 21 + 20;

    const topNeed = Math.max(maxCategoryExtent('top'), headCardH / 2 + 6) + 14;
    const bottomNeed = Math.max(maxCategoryExtent('bottom'), headCardH / 2 + 6) + 14;

    const TAIL_W = 34;
    const x0 = TAIL_W + 12; // 脊柱起点
    let cursor = x0 + 26;
    for (const c of cats) {
      c.ax = cursor + c.dx + c.leftExtent;
      cursor = c.ax + 28;
    }
    const spineEnd = cats.length ? cats[cats.length - 1].ax + 24 : x0 + 260;
    const headApex = spineEnd + 42;
    const headCardX = spineEnd + 56;

    const width = Math.max(560, headCardX + headCardW + 24);
    const C = topNeed + 10;
    const height = C + bottomNeed + 12;

    return { cats, x0, spineEnd, headApex, headCardX, headCardW, headCardH, headLines, C, width, height };
  }

  // ------------------------------------------------------------------
  // SVG 渲染器
  // ------------------------------------------------------------------
  // 旗舰样式：上下分类共用列，避免六个分类横向串排后文字缩成线稿。
  // 所有字体、图标和背景都包含在 SVG 内，导出不依赖网页 CSS 或远程图片。
  function renderPresentation(model, dark) {
    const colors = ['#316BC1', '#8260C8', '#18816F', '#A66A20', '#B34F68', '#38728F', '#6877CB', '#8A7760'];
    const ink = dark ? '#F0F4FA' : '#172A43';
    const muted = dark ? '#AABBD0' : '#5C708A';
    const surface = dark ? '#111D30' : '#FFFFFF';
    const border = dark ? '#2A3A50' : '#E0E7F0';
    const columns = Math.max(1, Math.ceil(model.categories.length / 2));
    const colW = 300;
    const gap = 20;
    const left = 44;
    const headW = 216;
    const headX = left + columns * (colW + gap) + 22;
    const width = headX + headW + 36;
    const headingLines = wrapText(model.title, width - 104, 25);
    const headerH = 62 + headingLines.length * 32;
    const headLines = wrapText(model.title, headW - 44, 17);
    const headH = Math.max(136, 76 + headLines.length * 24);
    const cats = model.categories.map((category, index) => {
      const titleLines = wrapText(category.text, colW - 90, 18);
      const cardH = Math.max(56, 24 + titleLines.length * 24);
      const rows = [];
      for (const cause of category.children || []) {
        rows.push({text: cause.text, level: 2});
        for (const child of cause.children || []) rows.push({text: child.text, level: 3});
      }
      let rowsH = 0;
      rows.forEach(row => {
        row.lines = wrapText(row.text, row.level === 2 ? 194 : 176, row.level === 2 ? 16 : 14);
        row.height = row.lines.length * (row.level === 2 ? 23 : 21) + (row.level === 2 ? 14 : 9);
        row.offset = rowsH;
        rowsH += row.height;
      });
      return {name: category.text, index, column: index % columns, top: index < columns,
        color: colors[index % colors.length], cardH, titleLines, rows, rowsH,
        extent: cardH + rowsH + 82};
    });
    const topNeed = Math.max(246, headH / 2 + 24, ...cats.filter(c => c.top).map(c => c.extent)) + 32;
    const bottomNeed = Math.max(200, headH / 2 + 24, ...cats.filter(c => !c.top).map(c => c.extent));
    const spineY = headerH + topNeed;
    const height = spineY + bottomNeed + 40;
    const uid = 'fbp' + Math.random().toString(36).slice(2, 10);
    const s = [`<svg xmlns="http://www.w3.org/2000/svg" class="fishbone-svg" data-style="presentation" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${esc(model.title)}" style="display:block;margin:0 auto;max-width:100%;height:auto;" font-family="'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif">`];
    s.push(`<title>${esc(model.title)} · 因果分析</title><defs><linearGradient id="${uid}" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#477ED6"/><stop offset="1" stop-color="#6355BB"/></linearGradient></defs>`);
    s.push(`<rect x="16" y="16" width="${width - 32}" height="${height - 32}" rx="22" fill="${surface}" stroke="${border}"/>`);
    s.push(`<text x="${left}" y="47" font-size="11" font-weight="700" letter-spacing="2" fill="${muted}">原因分析 / CAUSE &amp; EFFECT</text>`);
    headingLines.forEach((line, i) => s.push(`<text x="${left}" y="${82 + i * 32}" font-size="25" font-weight="700" fill="${ink}">${esc(line)}</text>`));
    s.push(`<line x1="${left}" y1="${headerH + 8}" x2="${width - 44}" y2="${headerH + 8}" stroke="${border}"/>`);

    // 分类区域与骨架先绘制，文字始终在连线上方，避免穿字。
    for (const cat of cats) {
      const x = left + cat.column * (colW + gap);
      cat.x = x;
      cat.cardY = cat.top ? headerH + 32 : spineY + bottomNeed - cat.cardH;
      cat.outerY = cat.top ? cat.cardY + cat.cardH + 8 : cat.cardY - 8;
      cat.anchorX = x + colW - 18;
      cat.outerX = x + colW - 94;
      cat.rowsY = cat.top ? cat.cardY + cat.cardH + 30 : spineY + 42;
      const panelY = cat.top ? cat.cardY - 6 : spineY + 20;
      const panelH = (cat.top ? topNeed - 32 : bottomNeed) - 14;
      s.push(`<g data-role="category-panel" data-index="${cat.index}"><rect x="${x - 6}" y="${panelY}" width="${colW + 4}" height="${panelH}" rx="14" fill="${rgba(cat.color, dark ? 0.10 : 0.045)}"/>`);
      s.push(`<path d="M ${cat.outerX},${cat.outerY} L ${cat.anchorX},${spineY}" fill="none" stroke="${cat.color}" stroke-width="5" stroke-linecap="round"/>`);
      for (const row of cat.rows) {
        row.y = cat.rowsY + row.offset;
        const lineY = row.y + row.lines.length * (row.level === 2 ? 23 : 21) - 7;
        const ratio = (lineY + 7 - cat.outerY) / (spineY - cat.outerY);
        const endX = cat.outerX + (cat.anchorX - cat.outerX) * ratio;
        const startX = x + (row.level === 2 ? 14 : 31);
        s.push(`<line x1="${startX}" y1="${lineY + 7}" x2="${endX}" y2="${lineY + 7}" stroke="${rgba(cat.color, row.level === 2 ? 0.45 : 0.22)}" stroke-width="${row.level === 2 ? 1.6 : 1}"/>`);
      }
      s.push('</g>');
    }
    s.push(`<path data-role="spine" d="M ${left},${spineY} H ${headX - 10}" fill="none" stroke="${dark ? '#7D9DD2' : '#527AB9'}" stroke-width="9" stroke-linecap="round"/>`);
    s.push(`<path d="M ${headX - 22},${spineY - 12} L ${headX - 3},${spineY} L ${headX - 22},${spineY + 12} Z" fill="#6355BB"/>`);
    for (const cat of cats) {
      const x = cat.x;
      s.push(`<circle cx="${cat.anchorX}" cy="${spineY}" r="7" fill="${cat.color}" stroke="${surface}" stroke-width="3"/>`);
      s.push(`<g data-role="category-title" data-index="${cat.index}" data-label="${esc(cat.name)}"><rect x="${x - 2}" y="${cat.cardY}" width="${colW - 4}" height="${cat.cardH}" rx="12" fill="${cat.color}"/>`);
      s.push(`<circle cx="${x + 27}" cy="${cat.cardY + cat.cardH / 2}" r="17" fill="#FFFFFF" fill-opacity="0.17"/>`);
      s.push(presentationIcon(cat.name, x + 15, cat.cardY + cat.cardH / 2 - 12));
      cat.titleLines.forEach((line, i) => s.push(`<text x="${x + 55}" y="${cat.cardY + cat.cardH / 2 + 6 + (i - (cat.titleLines.length - 1) / 2) * 24}" font-size="18" font-weight="700" fill="#FFFFFF">${esc(line)}</text>`));
      s.push('</g>');
      for (const row of cat.rows) {
        const main = row.level === 2;
        const textX = x + (main ? 14 : 32);
        s.push(`<g data-role="${main ? 'cause' : 'subcause'}" data-label="${esc(row.text)}">`);
        if (!main) s.push(`<path d="M ${x + 17},${row.y + 5} v 7 h 7" fill="none" stroke="${muted}" stroke-width="1.3"/>`);
        row.lines.forEach((line, i) => s.push(`<text x="${textX}" y="${row.y + 15 + i * (main ? 23 : 21)}" font-size="${main ? 16 : 14}" font-weight="${main ? 600 : 400}" fill="${main ? ink : muted}">${esc(line)}</text>`));
        s.push('</g>');
      }
    }
    const headY = spineY - headH / 2;
    s.push(`<g data-role="head" data-label="${esc(model.title)}"><rect x="${headX}" y="${headY}" width="${headW}" height="${headH}" rx="18" fill="url(#${uid})"/>`);
    s.push(`<text x="${headX + 22}" y="${headY + 31}" font-size="12" font-weight="600" letter-spacing="2" fill="#FFFFFF" fill-opacity="0.78">核心问题</text>`);
    headLines.forEach((line, i) => s.push(`<text x="${headX + 22}" y="${headY + 64 + i * 24}" font-size="17" font-weight="700" fill="#FFFFFF">${esc(line)}</text>`));
    s.push('</g></svg>');
    return s.join('\n');
  }

  // 一组统一笔画的原创 SVG 图标，按分类语义选择，不嵌入外部素材。
  function presentationIcon(name, x, y) {
    let paths = '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/>';
    if (/人|协作|团队|沟通|man|people/i.test(name)) paths = '<circle cx="12" cy="8" r="3"/><path d="M5 20v-3a7 7 0 0 1 14 0v3M4 9a3 3 0 0 0 0 6M20 9a3 3 0 0 1 0 6"/>';
    else if (/机|设备|资源|系统|machine/i.test(name)) paths = '<rect x="4" y="5" width="16" height="12" rx="2"/><path d="M8 21h8M12 17v4M8 9h2M14 9h2M8 13h8"/>';
    else if (/料|数据|材料|material/i.test(name)) paths = '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 5v9l9 5 9-5V8M12 13v9"/>';
    else if (/法|流程|方法|架构|process|method/i.test(name)) paths = '<rect x="8" y="2" width="8" height="6" rx="1"/><rect x="2" y="16" width="7" height="6" rx="1"/><rect x="15" y="16" width="7" height="6" rx="1"/><path d="M12 8v4M5 16v-4h14v4"/>';
    else if (/环|约束|environment/i.test(name)) paths = '<path d="m2 20 7-12 5 8 3-5 5 9H2Z"/><circle cx="17" cy="5" r="2"/>';
    else if (/测|验证|质量|观测|measurement/i.test(name)) paths = '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M6 10l3 3 5-6"/>';
    return `<g data-role="category-icon" transform="translate(${x} ${y})" fill="none" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${paths}</g>`;
  }

  // 图示预设：蓝色弧骨 / 彩色圆点。保留可编辑的原因树，不使用位图底图。
  function renderIllustrated(model, dark) {
    const arc = model.style === 'blue-arc';
    const blue = dark ? '#75B3F4' : '#4F92D6';
    const ink = dark ? '#F0F4FA' : '#30343B';
    const dim = dark ? '#B8C7DA' : '#637086';
    const surface = dark ? '#111D30' : '#FFFFFF';
    const categoryColors = arc
      ? ['#9BBB60', '#927EF1', '#FA4D54', '#F5B914', '#0AB596', '#4EA9C0']
      : ['#0AB596', '#F2B815', '#927EF1'];
    const columns = Math.max(1, Math.ceil(model.categories.length / 2));
    const colW = 340;
    const step = colW + 26;
    const left = 150;
    const headX = left + columns * step + 16;
    const headLines = wrapText(model.title, arc ? 126 : 166, 22);
    // 不规则鱼头的上下尖角不适合放字；长问题始终留在中间半高的安全区域。
    const headHalf = Math.max(110, headLines.length * (arc ? 30 : 15) + 36);
    const headW = arc ? 282 : headHalf * 2;
    const width = headX + headW + 36;
    const titleLines = wrapText(model.title, width - 120, 28);
    const headerH = 50 + titleLines.length * 36;
    const cats = model.categories.map((category, index) => {
      const titleLines = wrapText(category.text, 156, 20);
      const cardH = Math.max(56, titleLines.length * 26 + 24);
      const rows = [];
      for (const cause of category.children || []) {
        rows.push({text: cause.text, level: 2});
        for (const child of cause.children || []) rows.push({text: child.text, level: 3});
      }
      let rowsH = 0;
      rows.forEach(row => {
        row.lines = wrapText(row.text, arc ? (row.level === 2 ? 210 : 190) : (row.level === 2 ? 176 : 158), row.level === 2 ? 18 : 16);
        row.height = row.lines.length * (row.level === 2 ? 26 : 24) + 22;
        row.offset = rowsH;
        rowsH += row.height;
      });
      const column = index % columns;
      return {name: category.text, index, column, top: index < columns,
        color: categoryColors[(arc ? index : column) % categoryColors.length],
        titleLines, cardH, rows, rowsH, extent: cardH + rowsH + 90};
    });
    const upper = Math.max(290, headHalf + 28, ...cats.filter(c => c.top).map(c => c.extent));
    const lower = Math.max(260, headHalf + 28, ...cats.filter(c => !c.top).map(c => c.extent));
    const C = headerH + upper;
    const height = C + lower + 42;
    const s = [`<svg xmlns="http://www.w3.org/2000/svg" class="fishbone-svg" data-style="${model.style}" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${esc(model.title)}" style="display:block;margin:0 auto;max-width:100%;height:auto;" font-family="'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif">`];
    s.push(`<title>${esc(model.title)} · ${arc ? '蓝色弧骨' : '彩色圆点'}</title>`);
    s.push(`<rect x="16" y="16" width="${width - 32}" height="${height - 32}" rx="16" fill="${surface}"/>`);
    titleLines.forEach((line, i) => s.push(`<text x="${width / 2}" y="${58 + i * 36}" text-anchor="middle" font-size="28" font-weight="700" fill="${ink}">${esc(line)}</text>`));

    function textGroup(role, label, lines, x, firstY, fs, color, align = 'start') {
      s.push(`<g data-role="${role}" data-label="${esc(label)}">`);
      lines.forEach((line, i) => s.push(`<text x="${x}" y="${firstY + i * (fs + 8)}" text-anchor="${align}" font-size="${fs}" font-weight="${role === 'subcause' ? 400 : 600}" fill="${color}">${esc(line)}</text>`));
      s.push('</g>');
    }

    // 弧骨内沿的三次贝塞尔交点，用于让引线精确接到弯曲肋骨。
    function arcXAtY(cat, y) {
      const distance = Math.abs(cat.outerY - C);
      const target = Math.abs(y - C);
      let lo = 0, hi = 1;
      for (let n = 0; n < 24; n++) {
        const t = (lo + hi) / 2;
        const u = 1 - t;
        const value = u * u * u * distance + 3 * u * u * t * (distance - 26) + 3 * u * t * t * 70;
        if (value > target) lo = t; else hi = t;
      }
      const t = (lo + hi) / 2, u = 1 - t;
      return u * u * u * (cat.ax - 52) + 3 * u * u * t * (cat.ax - 8) + (3 * u * t * t + t * t * t) * (cat.ax + 6);
    }

    for (const cat of cats) {
      const x = left + cat.column * step;
      cat.ax = x + (arc ? 270 : 300);
      cat.cardY = cat.top ? headerH + 24 : C + lower - cat.cardH;
      cat.outerY = cat.top ? cat.cardY + cat.cardH + 16 : cat.cardY - 16;
      cat.outerX = arc ? cat.ax - 52 : cat.ax - 108;
      cat.cardX = arc ? cat.outerX - 78 : cat.outerX - 166;
      const rowsY = cat.top ? cat.cardY + cat.cardH + 50 : C + 62;
      s.push(`<g data-role="category-panel" data-index="${cat.index}">`);
      for (const row of cat.rows) {
        const fs = row.level === 2 ? 18 : 16;
        const lineH = fs + 8;
        const y = rowsY + row.offset;
        const lineY = y + row.lines.length * lineH + 8;
        const endX = arc ? arcXAtY(cat, lineY)
          : cat.outerX + (cat.ax - cat.outerX) * ((lineY - cat.outerY) / (C - cat.outerY));
        const textX = x + (row.level === 2 ? 8 : 26);
        s.push(`<line x1="${textX}" y1="${lineY}" x2="${endX + (arc ? 10 : 0)}" y2="${lineY}" stroke="${arc ? blue : cat.color}" stroke-opacity="${row.level === 2 ? 0.9 : 0.55}" stroke-width="${row.level === 2 ? 2 : 1.3}"/>`);
        textGroup(row.level === 2 ? 'cause' : 'subcause', row.text, row.lines, textX, y + fs, fs, row.level === 2 ? ink : dim);
      }
      s.push('</g>');
    }
    s.push(`<path data-role="spine" d="M 126,${C - 12} C ${width * 0.4},${C + 2} ${width * 0.65},${C - 4} ${headX + 24},${C - 13} L ${headX + 24},${C + 13} C ${width * 0.65},${C + 4} ${width * 0.4},${C + 2} 126,${C + 12} Z" fill="${blue}"/>`);
    for (const cat of cats) {
      const sign = cat.top ? -1 : 1;
      if (arc) {
        s.push(`<path data-role="arc-bone" data-index="${cat.index}" d="M ${cat.outerX},${cat.outerY} C ${cat.ax + 12},${cat.outerY - sign * 8} ${cat.ax + 42},${C + sign * 84} ${cat.ax + 42},${C} L ${cat.ax + 6},${C} C ${cat.ax + 6},${C + sign * 70} ${cat.ax - 8},${cat.outerY - sign * 26} ${cat.outerX},${cat.outerY} Z" fill="${blue}"/>`);
      } else {
        s.push(`<line data-role="colored-bone" data-index="${cat.index}" x1="${cat.outerX}" y1="${cat.outerY}" x2="${cat.ax}" y2="${C}" stroke="${cat.color}" stroke-width="3"/>`);
      }
      const cardW = 180;
      s.push(`<g data-role="category-title" data-index="${cat.index}" data-label="${esc(cat.name)}"><rect x="${cat.cardX}" y="${cat.cardY}" width="${cardW}" height="${cat.cardH}" rx="4" fill="${cat.color}"/>`);
      const cardInk = /#(9BBB60|F5B914|0AB596|4EA9C0|F2B815)/i.test(cat.color) ? '#17332F' : '#FFFFFF';
      cat.titleLines.forEach((line, i) => s.push(`<text x="${cat.cardX + cardW / 2}" y="${cat.cardY + cat.cardH / 2 + 7 + (i - (cat.titleLines.length - 1) / 2) * 26}" text-anchor="middle" font-size="20" font-weight="600" fill="${cardInk}">${esc(line)}</text>`));
      s.push('</g>');
    }
    if (!arc) {
      const seen = new Set();
      for (const cat of cats) {
        if (seen.has(cat.column)) continue;
        seen.add(cat.column);
        s.push(`<circle data-role="spine-node" cx="${cat.ax}" cy="${C}" r="22" fill="${surface}" stroke="${cat.color}" stroke-width="3"/>`);
      }
    }
    if (arc) {
      s.push(`<path data-role="tail" d="M 30,${C - 100} C 170,${C - 70} 170,${C + 70} 30,${C + 100} C 91,${C + 33} 91,${C - 33} 30,${C - 100} Z" fill="${blue}"/>`);
      s.push(`<path data-role="head-shape" d="M ${headX - 12},${C - headHalf} C ${headX + 112},${C - headHalf - 12} ${headX + 254},${C - headHalf * 0.64} ${headX + 268},${C - 12} L ${headX + 166},${C + 17} L ${headX + 252},${C + 39} C ${headX + 214},${C + headHalf} ${headX + 70},${C + headHalf + 12} ${headX - 28},${C + headHalf - 6} C ${headX + 38},${C + headHalf * 0.45} ${headX + 38},${C - headHalf * 0.52} ${headX - 12},${C - headHalf} Z" fill="${blue}"/>`);
    } else {
      s.push(`<path data-role="tail" d="M 30,${C - 38} L 67,${C - 55} Q 112,${C - 77} 129,${C - 12} L 143,${C} L 129,${C + 12} Q 112,${C + 77} 67,${C + 50} L 32,${C + 31} L 44,${C} Z" fill="${blue}"/>`);
      s.push(`<circle data-role="head-shape" cx="${headX + headHalf}" cy="${C}" r="${headHalf}" fill="${blue}"/>`);
    }
    textGroup('head', model.title, headLines, headX + (arc ? 98 : headHalf), C - (headLines.length - 1) * 30 / 2 + 8, 22, dark ? '#10243E' : '#FFFFFF', 'middle');
    s.push('</svg>');
    return s.join('\n');
  }

  function render(code, opts) {
    const options = opts || {};
    const model = parseFishbone(code);
    const presentationDark = options.dark !== undefined ? !!options.dark
      : ['obsidian', 'dark', 'blueprint'].includes(String(options.canvasTheme || ''));
    if (model.style === 'blue-arc' || model.style === 'color-nodes') return renderIllustrated(model, presentationDark);
    if (model.style !== 'engineering') return renderPresentation(model, presentationDark);
    const L = layout(model);
    const dark = options.dark !== undefined
      ? !!options.dark
      : ['obsidian', 'dark', 'blueprint'].includes(String(options.canvasTheme || ''));
    const P = dark ? PALETTES.dark : PALETTES.light;
    const flagship = model.style !== 'engineering';

    const s = [];
    const ff = `-apple-system,'Segoe UI','PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif`;
    const uid = 'fbg' + Math.random().toString(36).slice(2, 8);

    s.push(
      `<svg xmlns="http://www.w3.org/2000/svg" class="fishbone-svg" viewBox="0 0 ${L.width} ${L.height}" ` +
      `width="${L.width}" height="${L.height}" style="display:block;margin:0 auto;max-width:100%;height:auto;" ` +
      `font-family="${ff}">`,
    );

    if (flagship) {
      s.push(
        `<defs><linearGradient id="${uid}" x1="0" y1="0" x2="1" y2="0">` +
        `<stop offset="0" stop-color="${rgba(P.bone, 0.55)}"/><stop offset="1" stop-color="${P.spine}"/>` +
        `</linearGradient></defs>`,
      );
      renderBody(s, model, L, P, flagship, dark, `url(#${uid})`);
    } else {
      renderBody(s, model, L, P, flagship, dark, P.spine);
    }

    s.push('</svg>');
    return s.join('\n');
  }

  function renderBody(s, model, L, P, flagship, dark, spineStroke) {
    const C = L.C;

    // 1. 旗舰风：微透明鱼身剪影水印（紧贴脊柱的细长流线鱼身，淡雅不喧宾夺主）
    if (flagship) {
      const topDy = L.cats.filter(c => c.side === 'top').reduce((m, c) => Math.max(m, c.dy), 0);
      const botDy = L.cats.filter(c => c.side === 'bottom').reduce((m, c) => Math.max(m, c.dy), 0);
      const bodyTop = C - Math.max(46, topDy * 0.58);
      const bodyBot = C + Math.max(46, botDy * 0.58);
      const midX = L.x0 + (L.headApex - L.x0) * 0.42;
      s.push(
        `<path d="M ${L.x0 - 20},${C} C ${midX - (L.headApex - L.x0) * 0.18},${bodyTop} ` +
        `${L.headApex - (L.headApex - L.x0) * 0.3},${bodyTop} ${L.headApex - 6},${C - 5} ` +
        `L ${L.headApex - 6},${C + 5} C ${L.headApex - (L.headApex - L.x0) * 0.3},${bodyBot} ` +
        `${midX - (L.headApex - L.x0) * 0.18},${bodyBot} ${L.x0 - 20},${C} Z" ` +
        `fill="${rgba(CAT_COLORS[0], P.watermarkOp)}" stroke="none"/>`,
      );
    }

    // 2. 鱼尾（优雅三弧收尾）
    s.push(
      `<path d="M ${L.x0},${C} Q ${L.x0 - 16},${C - 5} ${L.x0 - 30},${C - 20}" fill="none" stroke="${P.bone}" stroke-width="2.2" stroke-linecap="round"/>` +
      `<path d="M ${L.x0},${C} Q ${L.x0 - 16},${C + 5} ${L.x0 - 30},${C + 20}" fill="none" stroke="${P.bone}" stroke-width="2.2" stroke-linecap="round"/>` +
      `<path d="M ${L.x0 - 30},${C - 20} Q ${L.x0 - 40},${C} ${L.x0 - 30},${C + 20}" fill="none" stroke="${rgba(P.bone, 0.75)}" stroke-width="1.6" stroke-linecap="round"/>` +
      `<circle cx="${L.x0 + 3}" cy="${C}" r="3" fill="${P.bone}"/>`,
    );

    // 3. 主脊柱
    s.push(
      `<line x1="${L.x0}" y1="${C}" x2="${L.spineEnd}" y2="${C}" stroke="${spineStroke}" stroke-width="3.2" stroke-linecap="round"/>`,
    );

    // 4. 鱼头楔形 + 鳃线 + 鱼眼 + 核心问题卡片
    s.push(
      `<path d="M ${L.spineEnd},${C - 17} Q ${L.spineEnd + 26},${C - 13} ${L.headApex},${C} Q ${L.spineEnd + 26},${C + 13} ${L.spineEnd},${C + 17} Z" ` +
      `fill="${rgba(P.headStroke, flagship ? P.headFillOp + 0.06 : 0.05)}" stroke="${P.headStroke}" stroke-width="2.4" stroke-linejoin="round"/>`,
    );
    if (flagship) {
      s.push(
        `<path d="M ${L.spineEnd + 12},${C - 11} Q ${L.spineEnd + 19},${C} ${L.spineEnd + 12},${C + 11}" fill="none" stroke="${rgba(P.headStroke, 0.65)}" stroke-width="1.4" stroke-linecap="round"/>` +
        `<circle cx="${L.spineEnd + 8}" cy="${C - 5}" r="2.4" fill="${P.headStroke}"/>`,
      );
    }

    const headRectY = C - L.headCardH / 2;
    s.push(
      `<rect x="${L.headCardX}" y="${headRectY}" width="${L.headCardW}" height="${L.headCardH}" rx="12" ` +
      `fill="${rgba(P.headStroke, P.headFillOp)}" stroke="${P.headStroke}" stroke-width="1.8"/>`,
    );
    L.headLines.forEach((ln, i) => {
      const ty = headRectY + L.headCardH / 2 + (i - (L.headLines.length - 1) / 2) * 21;
      s.push(
        `<text x="${L.headCardX + L.headCardW / 2}" y="${ty}" text-anchor="middle" dominant-baseline="middle" ` +
        `font-size="${HEAD_FS}" font-weight="700" fill="${P.headText}">${esc(ln)}</text>`,
      );
    });

    // 5. 大骨（斜肋）+ 分类卡片 + 中骨/小骨水平引线
    for (const cat of L.cats) {
      const isTop = cat.side === 'top';
      const dir = isTop ? -1 : 1;
      const tx = cat.ax - cat.dx; // 斜肋外端 x
      const ty = C + dir * cat.dy; // 斜肋外端 y

      // 斜肋骨
      s.push(
        `<line x1="${tx}" y1="${ty}" x2="${cat.ax}" y2="${C}" stroke="${P.bone}" stroke-width="2.4" stroke-linecap="round"/>`,
      );

      // 分类卡片（莫兰迪低饱和）：外端向外偏移，与斜肋自然衔接
      const cardX = tx - cat.cardW / 2 + 4;
      const cardY = isTop ? ty - cat.cardH - 5 : ty + 5;
      s.push(
        `<rect x="${cardX}" y="${cardY}" width="${cat.cardW}" height="${cat.cardH}" rx="10" ` +
        `fill="${rgba(cat.color, P.cardFillOp)}" stroke="${cat.color}" stroke-width="1.7"/>` +
        `<text x="${cardX + cat.cardW / 2}" y="${cardY + cat.cardH / 2 + 1}" text-anchor="middle" dominant-baseline="middle" ` +
        `font-size="${CARD_FS}" font-weight="700" fill="${P.cardText}">${esc(cat.name)}</text>`,
      );

      // 中骨 / 小骨：水平引线 + 圆点 + 文本
      // 行序自分类卡片端向脊柱端排布（首行最贴近卡片，符合阅读顺序）
      for (const row of cat.rows) {
        const ry = isTop ? ty + row.off : ty - row.off;
        if ((isTop && ry >= C - 8) || (!isTop && ry <= C + 8)) continue; // 越界保护
        const xg = tx + cat.dx * (row.off / cat.dy);
        const ext = estWidth(row.text, FS[row.lvl]) + (row.lvl === 2 ? 26 : 18);
        const outerX = xg - ext;

        if (row.lvl === 2) {
          if (flagship) {
            s.push(`<circle cx="${xg}" cy="${ry}" r="8.5" fill="${rgba(cat.color, dark ? 0.22 : 0.16)}"/>`);
          }
          s.push(
            `<line x1="${outerX}" y1="${ry}" x2="${xg}" y2="${ry}" stroke="${P.row}" stroke-width="1.5" stroke-linecap="round"/>` +
            `<circle cx="${xg}" cy="${ry}" r="4" fill="${cat.color}"/>` +
            `<text x="${outerX + 2}" y="${ry - 5.5}" font-size="${FS[2]}" fill="${P.text}" font-weight="500">${esc(row.text)}</text>`,
          );
        } else {
          s.push(
            `<line x1="${outerX}" y1="${ry}" x2="${xg}" y2="${ry}" stroke="${P.subRow}" stroke-width="1.1" stroke-linecap="round"/>` +
            `<circle cx="${xg}" cy="${ry}" r="2.8" fill="${P.bgForHollow}" stroke="${P.subRow}" stroke-width="1.3"/>` +
            `<text x="${outerX + 2}" y="${ry - 4.5}" font-size="${FS[3]}" fill="${P.textDim}">${esc(row.text)}</text>`,
          );
        }
      }
    }
  }

  // ------------------------------------------------------------------
  // 对外 API
  // ------------------------------------------------------------------
  window.FishboneRenderer = {
    isFishboneCode,
    render,
    parse: parseFishbone,
  };
})();
