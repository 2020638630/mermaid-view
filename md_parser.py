"""
Markdown 解析器 —— 块级 + 行内解析，输出 HTML。

支持的块级元素：
- 标题 (# ~ ######)
- 引用块 (>)
- 分隔线 (--- / *** / ___)
- 代码块 (``` ... ```)
- 表格
- 无序列表 (- / *)
- 空行(<br>)
- 段落

支持的行内元素：
- 粗体 (**text**)
- 斜体 (*text* / _text_)
- 行内代码 (`code`)
- 图片 (![alt](url))
- 链接 ([text](url))

Mermaid 代码块输出 <pre class="mermaid">，由前端 Mermaid.js 渲染。

扩展功能：
- extract_mermaid_blocks: 提取文档中所有 mermaid 块，记录起止行号
- replace_mermaid_block: 按块索引安全替换 mermaid 源码
- wrap_mmd_as_markdown: 将纯 .mmd 包装为 ```mermaid 块
"""

import re
from typing import Dict, List, Tuple


LIST_ITEM_RE = re.compile(r'^([ \t]*)[-*][ \t]+(.*)$')


class MarkdownParser:
    """将 Markdown 文本解析为 HTML 字符串。"""

    def __init__(self):
        self._reset()

    def _reset(self):
        self.lines: List[str] = []
        self.pos = 0

    def parse(self, text: str) -> str:
        """入口：给定 Markdown 字符串，返回完整 HTML。"""
        self._reset()
        self.lines = text.splitlines()
        html_parts: List[str] = []

        while self.pos < len(self.lines):
            line = self.lines[self.pos]

            # 空行
            if line.strip() == '':
                html_parts.append('<br>')
                self.pos += 1
                continue

            # 代码块（必须优先判断）
            if line.strip().startswith('```'):
                html_parts.append(self._parse_code_block())
                continue

            # 标题
            if re.match(r'^#{1,6}\s', line):
                html_parts.append(self._parse_heading(line))
                self.pos += 1
                continue

            # 引用块
            if line.strip().startswith('>'):
                html_parts.append(self._parse_blockquote())
                continue

            # 分隔线
            if re.match(r'^(\*\*\*|---|___)\s*$', line.strip()):
                html_parts.append('<hr>')
                self.pos += 1
                continue

            # 表格
            if '|' in line and self.pos + 1 < len(self.lines):
                next_line = self.lines[self.pos + 1]
                if re.match(r'^\|?[\s:-]+\|', next_line):
                    html_parts.append(self._parse_table())
                    continue

            # 无序列表
            if LIST_ITEM_RE.match(line):
                html_parts.append(self._parse_list())
                continue

            # 段落
            html_parts.append(self._parse_paragraph(line))
            self.pos += 1

        return ''.join(html_parts)

    # ---- 行内解析 ----

    @staticmethod
    def _sanitize_url(url: str) -> str:
        """净化 URL，阻止 javascript:/vbscript:/data: 等伪协议 XSS。"""
        # 浏览器会忽略协议内的制表符/换行等控制字符，须先按同样方式规范化。
        cleaned = re.sub(r'[\x00-\x1f\x7f]', '', url).strip()
        scheme = re.match(r'^([a-z][a-z0-9+.-]*):', cleaned, re.IGNORECASE)
        if scheme and scheme.group(1).lower() not in ('http', 'https', 'mailto'):
            return '#'
        return cleaned.replace('"', '&quot;').replace("'", '&#39;')

    @staticmethod
    def parse_inline(text: str) -> str:
        """行内元素解析：无条件转义 HTML 特殊字符，再安全解析粗体、代码、图片、链接等。"""
        # 无条件转义 HTML 实体，彻底防御外来文档的 XSS 攻击
        text = (text
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;'))

        # 行内代码（最高优先级，避免内部被进一步解析）
        text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)

        # 粗体
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)

        # 图片 ![alt](url)
        def _replace_img(m):
            alt = m.group(1).replace('"', '&quot;')
            url = MarkdownParser._sanitize_url(m.group(2))
            return f'<img src="{url}" alt="{alt}">'
        text = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', _replace_img, text)

        # 链接 [text](url)
        def _replace_link(m):
            link_text = m.group(1)
            url = MarkdownParser._sanitize_url(m.group(2))
            return f'<a href="{url}">{link_text}</a>'
        text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', _replace_link, text)

        # 斜体
        text = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'<em>\1</em>', text)

        return text

    # ---- 块级解析 ----

    def _parse_heading(self, line: str) -> str:
        m = re.match(r'^(#{1,6})\s(.+)$', line)
        if not m:
            return self.parse_inline(line)
        level = len(m.group(1))
        content = self.parse_inline(m.group(2).strip())
        return f'<h{level}>{content}</h{level}>'

    def _parse_blockquote(self) -> str:
        """收集连续的 > 行，合并为一个引用块。"""
        start = self.pos
        while self.pos < len(self.lines) and self.lines[self.pos].strip().startswith('>'):
            self.pos += 1

        parts = []
        for i in range(start, self.pos):
            line = self.lines[i]
            # 去掉 > 和可能的后续空格
            content = re.sub(r'^>\s?', '', line.strip())
            parts.append(self.parse_inline(content))
        content = '<br>'.join(parts)
        return f'<blockquote>{content}</blockquote>'

    def _parse_code_block(self) -> str:
        """解析围栏代码块。"""
        fence_line = self.lines[self.pos].strip()
        raw_lang = fence_line[3:].strip()
        lang = re.sub(r'[^a-zA-Z0-9_.-]', '', raw_lang)  # 净化语言标记，防止属性注入

        self.pos += 1
        code_lines = []
        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            if line.strip().startswith('```'):
                self.pos += 1  # 跳过结束围栏
                break
            code_lines.append(line)
            self.pos += 1

        code = '\n'.join(code_lines)
        escaped = code.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

        if is_probable_mermaid_block(lang, code_lines):
            # Mermaid 代码必须 HTML 转义，否则 <br/> 会被浏览器解析为真实标签
            return f'<pre class="mermaid">\n{escaped}\n</pre>'
        else:
            css_class = f' class="language-{lang}"' if lang else ''
            return f'<pre><code{css_class}>{escaped}</code></pre>'

    def _parse_table(self) -> str:
        """解析 Markdown 表格。"""
        if self.pos >= len(self.lines):
            return ''

        header_line = self.lines[self.pos]
        self.pos += 1
        if self.pos < len(self.lines):
            sep_line = self.lines[self.pos]
            self.pos += 1
            aligns = self._parse_table_aligns(sep_line)
        else:
            aligns = []

        data_rows = []
        while self.pos < len(self.lines) and '|' in self.lines[self.pos]:
            data_rows.append(self.lines[self.pos])
            self.pos += 1

        cells = [c.strip() for c in header_line.strip().split('|')]
        if cells and cells[0] == '':
            cells = cells[1:]
        if cells and cells[-1] == '':
            cells = cells[:-1]

        html = '<table>\n<thead>\n<tr>'
        for ci, cell in enumerate(cells):
            al = aligns[ci] if ci < len(aligns) else ''
            html += f'<th{al}>{self.parse_inline(cell)}</th>'
        html += '</tr>\n</thead>\n<tbody>'

        for row in data_rows:
            html += '\n<tr>'
            row_cells = [c.strip() for c in row.strip().split('|')]
            if row_cells and row_cells[0] == '':
                row_cells = row_cells[1:]
            if row_cells and row_cells[-1] == '':
                row_cells = row_cells[:-1]
            for ci, cell in enumerate(row_cells):
                al = aligns[ci] if ci < len(aligns) else ''
                html += f'<td{al}>{self.parse_inline(cell)}</td>'
            html += '</tr>'

        html += '\n</tbody>\n</table>'
        return html

    @staticmethod
    def _parse_table_aligns(sep_line: str) -> List[str]:
        """从分隔行提取对齐方式。"""
        cells = [c.strip() for c in sep_line.strip().split('|')]
        if cells and cells[0] == '':
            cells = cells[1:]
        if cells and cells[-1] == '':
            cells = cells[:-1]

        aligns = []
        for cell in cells:
            if cell.startswith(':') and cell.endswith(':'):
                aligns.append(' style="text-align:center;"')
            elif cell.endswith(':'):
                aligns.append(' style="text-align:right;"')
            else:
                aligns.append(' style="text-align:left;"')
        return aligns

    def _parse_list(self) -> str:
        """解析无序列表（支持嵌套）。"""
        items: List[Tuple[int, str]] = []

        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            m = LIST_ITEM_RE.match(line)
            if not m:
                break
            indent = len(m.group(1))
            content = m.group(2)
            items.append((indent, content))
            self.pos += 1

        return self._build_list_html(items)

    def _build_list_html(self, items: List[Tuple[int, str]]) -> str:
        """递归构建嵌套无序列表 HTML。"""
        if not items:
            return ''

        html = ''
        stack: List[int] = []

        for idx, (indent, content) in enumerate(items):
            while not stack or indent > stack[-1]:
                stack.append(indent)
                html += '\n<ul>'

            while stack and indent < stack[-1]:
                stack.pop()
                html += '\n</ul>'

            inline = self.parse_inline(content)
            html += f'\n<li>{inline}</li>'

        while stack:
            stack.pop()
            html += '\n</ul>'

        return html

    def _parse_paragraph(self, line: str) -> str:
        return f'<p>{self.parse_inline(line)}</p>'


MERMAID_LANG_VARIANTS = {
    'mermaid', 'mmd', 'mernaid', 'mermiad', 'meramid', 'memaid', 'mermaild', 'mermaid-js'
}

# 单一事实来源：无语言标记代码块的内容探测直接复用 lint 引擎的类型清单，
# 避免 architecture-beta / quadrantchart 等新类型在两处清单间发生漂移遗漏
# （mermaid_lint 对本模块为函数内惰性导入，此处顶层导入不会构成循环依赖）
from mermaid_lint import MERMAID_DIAGRAM_TYPES as KNOWN_DIAGRAM_PREFIXES


def md_to_html(md_text: str) -> str:
    """便捷函数：Markdown 转 HTML。"""
    parser = MarkdownParser()
    return parser.parse(md_text)


def is_probable_mermaid_block(lang: str, code_lines: list[str]) -> bool:
    """智能判定一个代码块是否属于 Mermaid 图表（支持拼写笔误与内容特征探测）。"""
    norm_lang = lang.strip().lower()
    if norm_lang in MERMAID_LANG_VARIANTS or norm_lang.startswith('mermaid'):
        return True

    # 内容首行探测
    for line in code_lines:
        s = line.strip().lower()
        if s and not s.startswith('%%'):
            first_word = s.split()[0].rstrip(':')
            if first_word in KNOWN_DIAGRAM_PREFIXES:
                return True
            break
    return False


def extract_mermaid_blocks(md_text: str) -> List[Dict]:
    """
    提取 Markdown 中所有 ```mermaid 代码块，统一行号与位置索引。

    返回格式：
    [
        {
            'index': 0,
            'start_line': 3,     # 1-based, 对应 ```mermaid 所在行
            'end_line': 7,       # 1-based, 对应闭合 ``` 所在行
            'code_start_line': 4,# 1-based, 对应代码第1行
            'code': 'flowchart TD\\n    A --> B',
            'fence': '```mermaid'
        }, ...
    ]
    """
    lines = md_text.splitlines()
    blocks = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith('```'):
            lang = stripped[3:].strip()
            # 预读内部代码行判断是否属于 mermaid
            peek_j = i + 1
            peek_lines = []
            while peek_j < total and not lines[peek_j].strip().startswith('```'):
                peek_lines.append(lines[peek_j])
                peek_j += 1

            if is_probable_mermaid_block(lang, peek_lines):
                start_line = i + 1  # 1-based
                code_start_line = i + 2
                code_lines = []
                i += 1
                while i < total:
                    cur = lines[i]
                    if cur.strip().startswith('```'):
                        end_line = i + 1
                        blocks.append({
                            'index': len(blocks),
                            'start_line': start_line,
                            'end_line': end_line,
                            'code_start_line': code_start_line,
                            'code': '\n'.join(code_lines),
                            'fence': stripped,
                            'lang': lang,
                        })
                        break
                    code_lines.append(cur)
                    i += 1
        i += 1

    return blocks


def replace_mermaid_block(md_text: str, block_index: int, new_code: str) -> str:
    """
    安全替换第 block_index 个 ```mermaid 块的内部代码。
    若 block_index 越界，抛出 IndexError。
    """
    blocks = extract_mermaid_blocks(md_text)
    if block_index < 0 or block_index >= len(blocks):
        raise IndexError(f'Mermaid 块索引 {block_index} 越界 (共 {len(blocks)} 个)')

    target = blocks[block_index]
    lines = md_text.splitlines()

    # target.start_line - 1 对应 ```mermaid 行
    # target.end_line - 1 对应闭合 ``` 行
    prefix_lines = lines[:target['start_line']]  # 包含 ```mermaid
    suffix_lines = lines[target['end_line'] - 1:]  # 包含闭合 ```

    new_code_lines = new_code.strip('\r\n').splitlines()

    combined = prefix_lines + new_code_lines + suffix_lines
    has_trailing_newline = md_text.endswith('\n') or md_text.endswith('\r\n')
    result = '\n'.join(combined)
    if has_trailing_newline:
        result += '\n'
    return result


def wrap_mmd_as_markdown(mmd_code: str) -> str:
    """将纯 .mmd 源码包裹为标准的 Markdown ```mermaid 格式。"""
    clean = mmd_code.strip()
    return f"```mermaid\n{clean}\n```\n"
