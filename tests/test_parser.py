"""
md_parser 单元测试：测试 Markdown 解析、HTML 输出、Mermaid 块提取与替换。
"""

import unittest
from md_parser import (
    MarkdownParser,
    extract_mermaid_blocks,
    md_to_html,
    replace_mermaid_block,
    wrap_mmd_as_markdown,
)


class TestMarkdownParser(unittest.TestCase):
    def test_basic_heading_and_paragraph(self):
        md = "# 标题一\n\n这是一段测试文字。"
        html = md_to_html(md)
        self.assertIn("<h1>标题一</h1>", html)
        self.assertIn("<p>这是一段测试文字。</p>", html)

    def test_mermaid_block_escaped(self):
        md = "```mermaid\nflowchart TD\n    A[\"Hello<br/>World\"] --> B\n```"
        html = md_to_html(md)
        self.assertIn('<pre class="mermaid">', html)
        # 验证 <br/> 被转义，防止被浏览器误解析
        self.assertIn('&lt;br/&gt;', html)

    def test_xss_injection_defused(self):
        # 验证恶意的 script 与 img onerror 不会被渲染为原始标签
        md = "# 攻击标题 <script>alert('xss')</script>\n\n<img src=x onerror=alert(1)>\n\n[点击跳转](javascript:alert(1))"
        html = md_to_html(md)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;alert(\'xss\')&lt;/script&gt;', html)
        self.assertNotIn('<img src=x onerror=alert(1)>', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)
        self.assertNotIn('href="javascript:', html)
        self.assertIn('href="#"', html)

    def test_empty_list_items_advance_and_preserve_following_content(self):
        for line in ('- ', '* \t', '  - \t', '\t* '):
            with self.subTest(line=line):
                parser = MarkdownParser()
                parser.lines = [line]
                self.assertIn('<li></li>', parser._parse_list())
                # 检查推进后再调用完整解析，避免回归时测试自身无限挂起。
                self.assertEqual(parser.pos, 1)
                html = md_to_html(line + '\n- item\nparagraph')
                self.assertIn('<li>item</li>', html)
                self.assertIn('<p>paragraph</p>', html)

    def test_control_char_obfuscated_url_schemes_are_blocked(self):
        for url in ('java\tscript:window.__probe=1', 'JaVa\r\nScRiPt:1',
                    '\x00vbscript:1', 'da\tta:text/html,x', 'file:///C:/private.txt'):
            with self.subTest(url=url):
                self.assertEqual(MarkdownParser._sanitize_url(url), '#')
        html = md_to_html('[click](java\tscript:window.__probe=1)\n![image](da\tta:text/html,x)')
        self.assertIn('<a href="#">click</a>', html)
        self.assertIn('<img src="#" alt="image">', html)

    def test_safe_absolute_and_relative_urls_are_preserved(self):
        for url in ('https://example.com/doc?q=1', 'http://localhost:8765/',
                    'mailto:user@example.com', '../guide.md', '#section'):
            with self.subTest(url=url):
                self.assertEqual(MarkdownParser._sanitize_url(url), url)

    def test_extract_mermaid_blocks(self):
        md = """# 文档

```mermaid
flowchart TD
    A --> B
```

正文中间段落。

```mermaid
sequenceDiagram
    Alice->>Bob: Hello
```
"""
        blocks = extract_mermaid_blocks(md)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]['index'], 0)
        self.assertIn('flowchart TD', blocks[0]['code'])
        self.assertEqual(blocks[1]['index'], 1)
        self.assertIn('sequenceDiagram', blocks[1]['code'])

    def test_replace_mermaid_block(self):
        md = "# 标题\n\n```mermaid\nflowchart TD\n    A --> B\n```\n\n结尾段落。"
        new_code = "flowchart LR\n    X --> Y"
        new_md = replace_mermaid_block(md, 0, new_code)
        self.assertIn("flowchart LR", new_md)
        self.assertNotIn("A --> B", new_md)
        self.assertIn("结尾段落。", new_md)

    def test_wrap_mmd(self):
        mmd = "graph TD\n    A --> B"
        wrapped = wrap_mmd_as_markdown(mmd)
        self.assertTrue(wrapped.startswith("```mermaid\n"))
        self.assertTrue(wrapped.strip().endswith("```"))


if __name__ == '__main__':
    unittest.main()
