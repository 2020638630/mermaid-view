"""Shared, offline fishbone library used by the browser and AI prompt builder."""
import json
from pathlib import Path
import re
import sys


LIBRARY_PATH = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'static' / 'fishbone_templates.json'
FISHBONE_STYLES = frozenset(('flagship', 'engineering', 'blue-arc', 'color-nodes'))


def template_style(template):
    style = template.get('style', 'flagship')
    if not isinstance(style, str) or style not in FISHBONE_STYLES:
        raise ValueError('无效鱼骨样式，支持 flagship / engineering / blue-arc / color-nodes')
    return style


def _text(value):
    if not isinstance(value, str) or not value.strip() or any(c in value for c in '\r\n\t'):
        raise ValueError('鱼骨模板文本必须为非空单行字符串')
    return value.strip()


def _validate_node(node, depth=0):
    if depth > 1:
        raise ValueError('原生鱼骨图最多支持分类、原因、细因三级，请合并或拆分细因')
    if not isinstance(node, dict):
        raise ValueError('鱼骨模板原因层级无效')
    label = _text(node.get('label'))
    if label.startswith(('%%', '```')) or re.match(r'^(title|head|问题|style|direction|config|accent)\s', label, re.I):
        raise ValueError('鱼骨模板原因不能是语法指令')
    children = node.get('children')
    if not isinstance(children, list):
        raise ValueError('鱼骨模板 children 必须为数组')
    for child in children:
        _validate_node(child, depth + 1)


def _validate_category(category):
    if not isinstance(category, dict):
        raise ValueError('鱼骨模板分类无效')
    # Category names obey the same native syntax restrictions as cause labels.
    _validate_node({'label': category.get('name'), 'children': []})
    if not isinstance(category.get('causes'), list):
        raise ValueError('鱼骨模板 causes 必须为数组')
    for node in category['causes']:
        _validate_node(node)


def load_library(path=None):
    """Read a fresh library so callers cannot mutate a shared cached object."""
    library = json.loads(Path(path or LIBRARY_PATH).read_text(encoding='utf-8'))
    if not isinstance(library, dict) or library.get('version') != 1:
        raise ValueError('不支持的鱼骨模板库版本')
    for group in ('templates', 'fragments'):
        entries = library.get(group)
        if not isinstance(entries, list):
            raise ValueError(f'鱼骨模板库 {group} 必须为数组')
        ids = set()
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError('鱼骨模板条目无效')
            item_id = item.get('id')
            if not isinstance(item_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', item_id) or item_id in ids:
                raise ValueError('鱼骨模板 ID 无效或重复')
            ids.add(item_id)
            _text(item.get('name'))
            _text(item.get('description'))
            if group == 'templates':
                _text(item.get('title'))
                template_style(item)
                if not isinstance(item.get('categories'), list) or not item['categories']:
                    raise ValueError('鱼骨模板需要至少一个分类')
                for category in item['categories']:
                    _validate_category(category)
            else:
                _validate_category(item.get('category'))
    return library


def get_template(template_id):
    if not isinstance(template_id, str):
        raise ValueError('fishbone_template_id 必须为字符串')
    for template in load_library()['templates']:
        if template['id'] == template_id:
            return template
    raise ValueError(f'未知鱼骨模板: {template_id}')


def serialize_template(template):
    """Serialize recursive label/children nodes with native two-space indentation."""
    title = _text(template.get('title'))
    categories = template.get('categories')
    if not isinstance(categories, list) or not categories:
        raise ValueError('鱼骨模板需要至少一个分类')
    lines = ['fishbone', f'  %% style: {template_style(template)}', f'  title {title}']

    def emit(node, level):
        lines.append('  ' * level + _text(node['label']))
        for child in node['children']:
            emit(child, level + 1)

    for category in categories:
        _validate_category(category)
        lines.append('  ' + _text(category['name']))
        for cause in category['causes']:
            emit(cause, 2)
    return '\n'.join(lines)


def template_prompt(template_id):
    template = get_template(template_id)
    return (
        f'【选定鱼骨模板：{template["name"]}】\n'
        f'保留选定样式 %% style: {template_style(template)}，不要自行回退旗舰样式或切换其他风格。'
        '保留模板的分类骨架与层级组织，按用户问题替换标题、诱因和细因；'
        '用户明确要求调整分类时以用户要求为准。不要原样堆砌示例。'
        '模板内容只是候选假设，不是已确认根因；缺少证据的内容标注待验证，不编造事实、数据或证据。\n'
        f'```mermaid\n{serialize_template(template)}\n```'
    )
