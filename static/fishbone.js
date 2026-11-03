/**
 * Mermaid Studio · 原生因果鱼骨图 (Fishbone / Ishikawa) 渲染引擎
 * ---------------------------------------------------------------
 * 零外部依赖：纯原生 JavaScript + 手工计算几何 + 原生 SVG 字符串拼装。
 *
 * 支持语法（缩进层级，2 空格一级）：
 *   fishbone
 *     %% style: flagship | engineering   （渲染风格，默认 flagship）
 *     title 系统线上宕机                  （核心问题 / 鱼头卡片，亦可写 head）
 *     人                                 （大骨：分类卡片，如 6M / 4P / 5M1E）
 *       运维操作失误                      （中骨：水平引线 + 实心圆点）
 *         夜班值守不足                    （小骨：短引线 + 空心圆点）
 *
 * 设计还原 ProcessOn / BoardMix 专业鱼骨图规范：
 * - 水平主脊柱贯穿中央，右端鱼头楔形 + 核心问题卡片，左端优雅鱼尾；
 * - 大骨以 56° 标准斜角汇聚脊柱，莫兰迪低饱和分类卡片；
 * - 中骨/小骨水平引出，节点带精致圆点，文本紧凑对齐；
 * - 深色 (极夜黑/暗黑/蓝图) 与浅色 (纯白/极简灰) 底色自适应；
 * - flagship 旗舰风带微透明鱼身剪影水印，engineering 工程骨架风极简利落。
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

  function estWidth(s, fs) {
    let w = 0;
    for (const ch of String(s)) {
      w += ch.codePointAt(0) > 0x2e7f ? fs : fs * 0.56;
    }
    return w * 1.04;
  }

  function wrapText(text, maxW, fs) {
    const out = [];
    let cur = '';
    let curW = 0;
    for (const ch of String(text)) {
      const cw = (ch.codePointAt(0) > 0x2e7f ? fs : fs * 0.56) * 1.04;
      if (curW + cw > maxW && cur) {
        out.push(cur);
        cur = ch;
        curW = cw;
      } else {
        cur += ch;
        curW += cw;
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

    for (const raw of lines) {
      const line = raw.replace(/\t/g, '  ');
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('```')) continue;

      // %% 注释：跳过，但提取其中的 style 渲染风格指令
      if (trimmed.startsWith('%%')) {
        const sm = trimmed.match(/^%%\s*style\s*[:：]?\s*(engineering|flagship)\s*$/i);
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
      if ((m = trimmed.match(/^style\s*[:：]\s*(engineering|flagship)\s*$/i))) {
        model.style = m[1].toLowerCase();
        continue;
      }
      if (/^(?:direction|config|accent)\b/i.test(trimmed)) continue;

      // 缩进级别换算：fishbone 行为 0 级，其后每 2 空格一级
      // （大骨顶格或缩进 2 空格均为 1 级，中骨 4 空格为 2 级，小骨 6+ 空格为 3 级）
      const lead = (line.match(/^ */) || [''])[0].length;
      const level = Math.min(3, Math.max(1, Math.round(lead / 2)));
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

    const maxDy = (side) => cats
      .filter((c) => c.side === side)
      .reduce((m, c) => Math.max(m, c.dy), 0);

    // 鱼头问题卡片：按宽度换行
    const headLines = wrapText(model.title, 190, HEAD_FS);
    const headCardW = Math.max(...headLines.map((l) => estWidth(l, HEAD_FS))) + 36;
    const headCardH = headLines.length * 21 + 20;

    const topNeed = Math.max(maxDy('top'), headCardH / 2 + 6) + 14;
    const bottomNeed = Math.max(maxDy('bottom'), headCardH / 2 + 6) + 14;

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
  function render(code, opts) {
    const options = opts || {};
    const model = parseFishbone(code);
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
