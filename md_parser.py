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

Mermaid 代码块输出 <code class="language-mermaid">，由前端 Mermaid.js 渲染。
"""

import re
from typing import List, Tuple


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
            if re.match(r'^(\s*)[-*]\s', line):
                html_parts.append(self._parse_list())
                continue

            # 段落
            html_parts.append(self._parse_paragraph(line))
            self.pos += 1

        return ''.join(html_parts)

    # ---- 行内解析 ----

    @staticmethod
    def parse_inline(text: str) -> str:
        """行内元素解析：粗体 > 图片 > 链接 > 行内代码 > 斜体。"""
        # 转义 HTML 特殊字符（但要保留已存在的标签）
        if not re.search(r'<[^>]+>', text):
            text = (text
                    .replace('&', '&amp;')
                    .replace('<', '&lt;')
                    .replace('>', '&gt;'))

        # 行内代码（最高优先级，避免内部被进一步解析）
        text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)

        # 粗体
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)

        # 图片 ![alt](url)
        text = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', r'<img src="\2" alt="\1">', text)

        # 链接 [text](url)
        text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)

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
        lang = fence_line[3:].strip()  # 去掉 ``` 后的语言标记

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

        if lang.lower() == 'mermaid':
            # Mermaid 代码必须 HTML 转义，否则 <br/> 会被浏览器解析为真实标签
            return f'<pre class="mermaid">\n{escaped}\n</pre>'
        else:
            css_class = f' class="language-{lang}"' if lang else ''
            return f'<pre><code{css_class}>{escaped}</code></pre>'

    def _parse_table(self) -> str:
        """解析 Markdown 表格。"""
        # 收集表头和分隔行之后的所有行
        if self.pos >= len(self.lines):
            return ''

        # 表头
        header_line = self.lines[self.pos]
        self.pos += 1
        # 分隔行
        if self.pos < len(self.lines):
            sep_line = self.lines[self.pos]
            self.pos += 1
            # 解析对齐方式
            aligns = self._parse_table_aligns(sep_line)
        else:
            aligns = []

        # 数据行
        data_rows = []
        while self.pos < len(self.lines) and '|' in self.lines[self.pos]:
            data_rows.append(self.lines[self.pos])
            self.pos += 1

        cells = [c.strip() for c in header_line.strip().split('|')]
        # 去掉首尾可能为空的元素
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
        # 去掉首尾可能为空的伪元素（与表头解析保持一致）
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
        start = self.pos

        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            m = re.match(r'^(\s*)[-*]\s(.+)$', line)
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
        stack: List[int] = []  # 缩进栈

        for idx, (indent, content) in enumerate(items):
            # 新层级比栈顶深 → 开新的 <ul>
            while not stack or indent > stack[-1]:
                stack.append(indent)
                html += '\n<ul>'

            # 新层级比栈顶浅 → 关闭若干层
            while stack and indent < stack[-1]:
                stack.pop()
                html += '\n</ul>'

            # 同级继续
            inline = self.parse_inline(content)
            html += f'\n<li>{inline}</li>'

        # 关闭剩余的 <ul>
        while stack:
            stack.pop()
            html += '\n</ul>'

        return html

    def _parse_paragraph(self, line: str) -> str:
        return f'<p>{self.parse_inline(line)}</p>'


def md_to_html(md_text: str) -> str:
    """便捷函数：Markdown 转 HTML。"""
    parser = MarkdownParser()
    return parser.parse(md_text)
