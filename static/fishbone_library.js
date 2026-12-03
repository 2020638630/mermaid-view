/* Offline catalog shared with the Python prompt builder. */
window.FishboneLibrary = (() => {
  let catalogPromise;
  let draft;
  let aiOptionsVersion = 0;
  let previewZoom = 1;
  let previewFit = false;
  const byId = id => document.getElementById(id);
  const clone = value => JSON.parse(JSON.stringify(value));

  async function load() {
    if (!catalogPromise) {
      catalogPromise = fetch('/fishbone_templates.json').then(async response => {
        if (!response.ok) throw new Error('模板库加载失败');
        const data = await response.json();
        if (data.version !== 1 || !Array.isArray(data.templates) || !Array.isArray(data.fragments)) {
          throw new Error('模板库格式无效');
        }
        return data;
      }).catch(error => { catalogPromise = null; throw error; });
    }
    return catalogPromise;
  }

  function serialize(model, style = model.style || 'flagship') {
    const singleLine = text => String(text).replace(/[\r\n\t]+/g, ' ').trim();
    const supportedStyles = ['flagship', 'engineering', 'blue-arc', 'color-nodes'];
    const lines = ['fishbone', `  %% style: ${supportedStyles.includes(style) ? style : 'flagship'}`,
      '  title ' + (singleLine(model.title) || '待分析的问题')];
    function emit(node, level) {
      lines.push('  '.repeat(level) + singleLine(node.label));
      (node.children || []).forEach(child => emit(child, level + 1));
    }
    model.categories.forEach(category => {
      lines.push('  ' + singleLine(category.name));
      category.causes.forEach(cause => emit(cause, 2));
    });
    return lines.join('\n');
  }

  function refresh() {
    draft.title = byId('fishboneTitle').value;
    const code = serialize(draft, byId('fishboneStyle').value);
    byId('fishboneSource').value = code;
    byId('fishboneTemplatePreview').style.background = CANVAS_BG_COLOR[state.canvasTheme] || '#ffffff';
    byId('fishboneTemplatePreview').innerHTML = FishboneRenderer.render(code, {dark: isDarkCanvasTheme()});
    applyPreviewZoom();
    const list = byId('fishboneCategories');
    list.replaceChildren();
    draft.categories.forEach((category, index) => {
      const row = document.createElement('div');
      row.className = 'fishbone-category';
      const name = document.createElement('span');
      name.textContent = category.name + ` · ${category.causes.length} 项原因`;
      const remove = document.createElement('button');
      remove.className = 'btn';
      remove.textContent = '移除';
      remove.disabled = draft.categories.length <= 1;
      remove.setAttribute('aria-label', '移除分类 ' + category.name);
      remove.onclick = () => { draft.categories.splice(index, 1); refresh(); };
      row.append(name, remove);
      list.appendChild(row);
    });
  }

  async function chooseTemplate() {
    const catalog = await load();
    const selected = catalog.templates.find(item => item.id === byId('fishboneTemplate').value);
    if (!selected) return;
    draft = clone(selected);
    previewZoom = 1;
    previewFit = false;
    byId('fishboneTitle').value = draft.title;
    byId('fishboneStyle').value = draft.style || 'flagship';
    byId('fishboneDescription').textContent = selected.description;
    refresh();
  }

  async function open() {
    try {
      const catalog = await load();
      const select = byId('fishboneTemplate');
      if (!select.options.length) {
        catalog.templates.forEach(item => select.add(new Option(item.name, item.id)));
        catalog.fragments.forEach(item => byId('fishboneFragment').add(new Option(item.name, item.id)));
      }
      if (!draft) await chooseTemplate();
      else refresh();
      byId('fishboneModal').classList.add('active');
      requestAnimationFrame(applyPreviewZoom);
    } catch (error) { showToast(error.message, 'error'); }
  }

  async function addFragment() {
    const catalog = await load();
    const fragment = catalog.fragments.find(item => item.id === byId('fishboneFragment').value);
    if (!fragment || !draft) return;
    const existing = draft.categories.find(category => category.name === fragment.category.name);
    if (existing) {
      const labels = new Set(existing.causes.map(cause => cause.label));
      const additions = fragment.category.causes.filter(cause => !labels.has(cause.label));
      if (!additions.length) { showToast('该图块已在当前骨架中', 'info'); return; }
      existing.causes.push(...clone(additions));
    } else {
      if (draft.categories.length >= 10) { showToast('建议最多保留 10 个分类以保证可读性', 'warn'); return; }
      draft.categories.push(clone(fragment.category));
    }
    refresh();
  }

  function insert() {
    insertDiagramAtCursor(byId('fishboneSource').value);
    closeModal('fishboneModal');
    showToast('鱼骨模板已插入，可在编辑器填写具体原因', 'success');
  }

  function syncAiType() {
    byId('aiFishboneTemplateRow').hidden = el.aiType.value !== 'fishbone' || el.aiModal.dataset.mode === 'repair';
  }

  async function configureAi(templateId = '') {
    const version = ++aiOptionsVersion;
    syncAiType();
    try {
      const catalog = await load();
      if (version !== aiOptionsVersion) return;
      const select = byId('aiFishboneTemplate');
      if (select.options.length <= 1) catalog.templates.forEach(item => select.add(new Option(item.name, item.id)));
      select.value = templateId;
    } catch (error) { showToast(error.message, 'error'); }
  }

  async function fillWithAi() {
    const code = byId('fishboneSource').value;
    const templateId = byId('fishboneTemplate').value;
    closeModal('fishboneModal');
    openAiModal();
    el.aiType.value = 'fishbone';
    el.aiModal.dataset.currentCode = code;
    el.aiPrompt.value = '请根据以下实际情况，填充我组装的鱼骨图骨架。保留分类与层级，将缺乏证据的原因标注为待验证。\n实际情况：';
    await configureAi(templateId);
    syncAiType();
    el.aiPrompt.focus();
  }

  function aiTemplateChanged() {
    // 用户切换成品骨架后，不再沿用前一次从工坊带入的组装源码。
    delete el.aiModal.dataset.currentCode;
  }

  function applyPreviewZoom() {
    const svg = byId('fishboneTemplatePreview').querySelector('svg');
    if (!svg) return;
    const host = byId('fishboneTemplatePreview');
    const box = svg.viewBox.baseVal;
    if (!host.clientWidth || !box.width || !box.height) return;
    const fitWidth = (host.clientWidth - 24) / box.width;
    const fit = previewFit ? Math.min(fitWidth, (host.clientHeight - 24) / box.height) : Math.max(0.85, fitWidth);
    svg.style.maxWidth = 'none';
    svg.style.width = `${box.width * fit * previewZoom}px`;
  }

  function zoomPreview(direction) {
    if (direction === 0 || direction === 2) {
      previewFit = direction === 0;
      previewZoom = 1;
    } else previewZoom = Math.min(3, Math.max(0.5, previewZoom * (direction > 0 ? 1.25 : 0.8)));
    applyPreviewZoom();
  }

  return {load, serialize, open, chooseTemplate, refresh, addFragment, insert, configureAi, syncAiType, fillWithAi, aiTemplateChanged, zoomPreview};
})();
