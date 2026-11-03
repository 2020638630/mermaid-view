"""
Mermaid 语法检查与自动纠正引擎。

重构加固重点：
1. 彻底隔离双引号与括号内标签内容，绝不穿透误伤合法文本（如 A["开始[系统]"]）。
2. 安全改写中文裸节点 ID：开始[开始] -> node_1["开始"]，保留标签内容，仅替换外部引用。
3. 全角引号智能转义：引号内的全角引号转义为 &quot;，避免破坏外层字符串闭合。
4. 连线规则类型隔离：单短线 -> 标准化仅限定在 flowchart / graph，严禁污染 sequenceDiagram。
5. 采用 Python 3.12 现代语法与类型注解。
"""

import difflib
import re
from typing import Any

MERMAID_DIAGRAM_TYPES = (
    'flowchart',
    'graph',
    'sequencediagram',
    'classdiagram',
    'statediagram',
    'statediagram-v2',
    'erdiagram',
    'journey',
    'gantt',
    'pie',
    'gitgraph',
    'c4context',
    'mindmap',
    'fishbone',
    'timeline',
    'quadrantchart',
    'sankey-beta',
    'xychart-beta',
    'block-beta',
    'packet-beta',
    'kanban',
    'architecture-beta',
)

FLOWCHART_DIRECTIONS = {'TB', 'TD', 'BT', 'RL', 'LR'}

RESERVED_NODE_IDS = {'end', 'subgraph', 'direction', 'class', 'style', 'click', 'linkstyle'}

# 支持配对的形状标记：由长到短优先匹配
SHAPE_PAIRS = (
    ('([', '])'),  # 体育场形
    ('[(', ')]'),  # 数据库圆柱形
    ('((', '))'),  # 圆形
    ('{{', '}}'),  # 六角形
    ('[[', ']]'),  # 子程序
    ('[', ']'),    # 矩形
    ('(', ')'),    # 圆角矩形
    ('{', '}'),    # 菱形
)

# 语法结构层面的全角标点替换（排除了可能在文本中正常使用的引号）
STRUCTURAL_FULLWIDTH = {
    '：': ':',
    '；': ';',
    '，': ',',
    '（': '(',
    '）': ')',
    '【': '[',
    '】': ']',
    '｛': '{',
    '｝': '}',
    '《': '<',
    '》': '>',
    '。': '.',
    '—': '--',
    '–': '-',
    '\u3000': ' ',
}


class Diagnostic:
    def __init__(
        self,
        rule_id: str,
        severity: str,  # 'error' | 'warning' | 'info'
        line: int,
        col: int,
        message: str,
        suggestion: str = '',
        auto_fixable: bool = False,
    ):
        self.rule_id = rule_id
        self.severity = severity
        self.line = line
        self.col = col
        self.message = message
        self.suggestion = suggestion
        self.auto_fixable = auto_fixable

    def to_dict(self, doc_line_offset: int = 0) -> dict[str, Any]:
        return {
            'rule_id': self.rule_id,
            'severity': self.severity,
            'line': self.line,
            'doc_line': self.line + doc_line_offset,
            'col': self.col,
            'message': self.message,
            'suggestion': self.suggestion,
            'auto_fixable': self.auto_fixable,
        }


def mask_double_quotes(line: str) -> tuple[str, list[str]]:
    """
    将行内所有双引号字符串替换为安全占位符 __STR_0__，
    返回屏蔽后的行和原始字符串列表，用于保护标签文本不被语法规则误伤。
    """
    strings: list[str] = []

    def repl(m: re.Match) -> str:
        idx = len(strings)
        strings.append(m.group(0))
        return f'__STR_{idx}__'

    # 匹配合法的双引号字符串（包含转义引号）
    masked = re.sub(r'"(?:[^"\\]|\\.)*"', repl, line)
    return masked, strings


def unmask_double_quotes(line: str, strings: list[str]) -> str:
    """恢复被占位符屏蔽的双引号字符串。"""
    res = line
    for idx, s in enumerate(strings):
        res = res.replace(f'__STR_{idx}__', s)
    return res


def get_diagram_type(lines: list[str]) -> tuple[str, int]:
    """返回首个非空非注释行所声明的图表类型（小写）与行索引。"""
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if s and not s.startswith('%%'):
            tokens = s.split()
            if tokens:
                # 剥离末尾的冒号（如 gitGraph: 或 gitGraph LR:）
                header_token = tokens[0].lower().rstrip(':')
                return header_token, idx
    return '', -1


def lint(code: str) -> list[Diagnostic]:
    """对单段 Mermaid 源码进行全规则检查。"""
    diagnostics: list[Diagnostic] = []
    lines = code.splitlines()
    if not lines or not any(l.strip() for l in lines):
        return [Diagnostic('empty-diagram', 'warning', 1, 1, 'Mermaid 图表内容为空', '请输入有效的 Mermaid 语法', False)]

    diagram_type, first_meaningful_idx = get_diagram_type(lines)

    if first_meaningful_idx == -1 or diagram_type not in MERMAID_DIAGRAM_TYPES:
        line_no = 1 if first_meaningful_idx == -1 else first_meaningful_idx + 1
        curr = diagram_type or '空'
        suggestion = '可添加声明如: flowchart TD 或 sequenceDiagram'
        if diagram_type:
            close = difflib.get_close_matches(diagram_type, MERMAID_DIAGRAM_TYPES, n=1, cutoff=0.5)
            if close:
                suggestion = f'未知图表类型 "{curr}"，您是否想要输入: {close[0]}？'
        diagnostics.append(
            Diagnostic(
                'no-diagram-type',
                'error',
                line_no,
                1,
                f'首行缺少已知 Mermaid 图表类型声明 (当前为: "{curr}")',
                suggestion,
                True,
            )
        )
    elif diagram_type in ('flowchart', 'graph'):
        tokens = lines[first_meaningful_idx].strip().split()
        if len(tokens) > 1:
            direction = tokens[1].upper()
            if direction not in FLOWCHART_DIRECTIONS:
                diagnostics.append(
                    Diagnostic(
                        'invalid-direction',
                        'warning',
                        first_meaningful_idx + 1,
                        len(tokens[0]) + 2,
                        f'未知布局方向 "{tokens[1]}"，有效方向为: {", ".join(sorted(FLOWCHART_DIRECTIONS))}',
                        '建议使用 TD (上至下) 或 LR (左至右)',
                        True,
                    )
                )

    subgraph_stack: list[int] = []

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        if stripped.startswith('#') and not stripped.startswith('#!'):
            diagnostics.append(
                Diagnostic(
                    'hash-comment',
                    'error',
                    line_no,
                    raw_line.find('#') + 1,
                    'Mermaid 注释格式为 %%，而非 #',
                    '将 # 替换为 %%',
                    True,
                )
            )
            continue

        if stripped.startswith('%%'):
            continue

        # fishbone 为纯文本缩进层级语法（中文标签直接书写，无连线/括号/节点形状）：
        # 仅保留上方 # 注释检查，跳过结构层全角标点、括号配对、连线与中文 ID 等
        # Mermaid 专属规则，既不误报也绝不篡改用户的标签文本
        if diagram_type == 'fishbone':
            continue

        # 屏蔽双引号字符串后再做语法检查
        masked_line, _ = mask_double_quotes(raw_line)

        # 检查结构层全角标点
        for char, repl in STRUCTURAL_FULLWIDTH.items():
            if char in masked_line:
                col = raw_line.find(char) + 1
                diagnostics.append(
                    Diagnostic(
                        'fullwidth-char',
                        'error',
                        line_no,
                        col,
                        f'在语法结构中检测到全角字符 "{char}"，可能导致解析失败',
                        f'将 "{char}" 替换为半角 "{repl}"',
                        True,
                    )
                )

        # 括号配对检查
        # 1) [] 和 () 在任何图表中均为行内闭合
        # 2) {} 仅在 flowchart / graph 中作为菱形节点定界符在行内闭合；在 stateDiagram / classDiagram / erDiagram 等跨行块作用域图表中允许跨行
        # 3) mindmap 的异形节点标记（(( ))、)) ((、) (、[ ]）在单行上的左右计数天然对称，
        #    可安全纳入本检查：既能拦截 root((核心问题 这类漏闭合笔误，又不会误报合法形状；
        #    其层级结构由缩进决定，与括号无关
        bracket_pairs = [('[', ']'), ('(', ')')]
        if diagram_type in ('flowchart', 'graph', ''):
            bracket_pairs.append(('{', '}'))

        for pair_left, pair_right in bracket_pairs:
            left_cnt = masked_line.count(pair_left)
            right_cnt = masked_line.count(pair_right)
            if left_cnt != right_cnt:
                diagnostics.append(
                    Diagnostic(
                        'unmatched-bracket',
                        'error',
                        line_no,
                        1,
                        f'括号不匹配: "{pair_left}" 出现 {left_cnt} 次，"{pair_right}" 出现 {right_cnt} 次',
                        '请闭合相应的括号',
                        False,
                    )
                )

        # subgraph / end 匹配：严格限定在流程图 (flowchart / graph)，绝不误伤 sequenceDiagram 的 alt...end 等
        if diagram_type in ('flowchart', 'graph', ''):
            if re.match(r'^\s*subgraph\b', masked_line):
                subgraph_stack.append(line_no)
            elif re.match(r'^\s*end(?:\s*%%.*|\s*;)?\s*$', masked_line):
                if not subgraph_stack:
                    diagnostics.append(
                        Diagnostic(
                            'extra-end',
                            'error',
                            line_no,
                            1,
                            '多余的 end 语句，未找到匹配的 subgraph',
                            '移除该 end 语句',
                            True,
                        )
                    )
                else:
                    subgraph_stack.pop()

        # flowchart 专用规则
        if diagram_type in ('flowchart', 'graph', ''):
            if re.search(r'(?<![-<])->(?!>)', masked_line):
                diagnostics.append(
                    Diagnostic(
                        'arrow-syntax',
                        'warning',
                        line_no,
                        1,
                        '检测到 "->" 连线，建议使用标准的 "-->"',
                        '将 -> 改为 -->',
                        True,
                    )
                )

            # 裸中文节点 ID（不在引号字符串内）
            chinese_id_match = re.search(r'(?:^|[\s;&|])([\u4e00-\u9fa5]+)\s*(\[|\(|\{|\-\-|\-\>)', masked_line)
            if chinese_id_match:
                chinese_word = chinese_id_match.group(1)
                diagnostics.append(
                    Diagnostic(
                        'chinese-node-id',
                        'warning',
                        line_no,
                        raw_line.find(chinese_word) + 1,
                        f'节点 ID "{chinese_word}" 包含中文字符，建议使用英文 ID 并加中文标签',
                        f'改用规范英文 ID，如: id1["{chinese_word}"]',
                        True,
                    )
                )

            for reserved in RESERVED_NODE_IDS:
                if re.search(rf'\b{reserved}\s*(\-\-|\-\>)', masked_line):
                    diagnostics.append(
                        Diagnostic(
                            'reserved-word-id',
                            'error',
                            line_no,
                            raw_line.find(reserved) + 1,
                            f'"{reserved}" 是 Mermaid 保留字，不应直接作为节点 ID',
                            f'改用如 "{reserved}_node" 或加上括号与引号',
                            False,
                        )
                    )

    if subgraph_stack:
        for open_line in subgraph_stack:
            diagnostics.append(
                Diagnostic(
                    'unclosed-subgraph',
                    'error',
                    open_line,
                    1,
                    f'第 {open_line} 行声明的 subgraph 未闭合（缺少 end）',
                    '在子图末尾补充 end',
                    True,
                )
            )

    # 全局大括号平衡检查采用【正向白名单】，仅覆盖真正拥有跨行块作用域语法的图表：
    # - stateDiagram(-v2) 的复合状态 state X { ... }
    # - classDiagram 的 class C { ... } 与 namespace N { ... }
    # 严禁使用负向黑名单扩展：sequenceDiagram / gantt / timeline 等图表的花括号
    # 仅出现在消息文本或标签中（如 Alice->>Bob: payload {x），并非块作用域，
    # 对其补齐 } 会直接造成渲染语法错误；erDiagram 的 { 则是基数符号，计数本身不可靠
    if diagram_type in ('statediagram', 'statediagram-v2', 'classdiagram'):
        total_open_brace = sum(mask_double_quotes(l)[0].count('{') for l in lines)
        total_close_brace = sum(mask_double_quotes(l)[0].count('}') for l in lines)
        if total_open_brace != total_close_brace:
            is_fixable = total_open_brace > total_close_brace
            diagnostics.append(
                Diagnostic(
                    'unmatched-bracket',
                    'error',
                    len(lines),
                    1,
                    f'代码块中包含未闭合的大括号: "{{" 出现 {total_open_brace} 次，"}}" 出现 {total_close_brace} 次',
                    '自动在末尾闭合未完成的大括号' if is_fixable else '请检查并闭合相应的块定义大括号',
                    is_fixable,
                )
            )

    return diagnostics


def fix(code: str) -> tuple[str, list[str]]:
    """
    自动修复 Mermaid 代码中的语法问题。
    返回: (fixed_code, applied_rules)
    """
    applied: list[str] = []
    lines = code.splitlines()
    if not lines:
        return code, applied

    diagram_type, first_meaningful_idx = get_diagram_type(lines)

    if diagram_type == 'fishbone':
        # fishbone 纯文本缩进语法：仅执行 # 注释替换，其余全角标点/连线/结构修复
        # 一律不触碰（标签内的中文标点属于用户文案，替换会破坏语义）
        new_lines = []
        has_hash = False
        for l in lines:
            stripped = l.strip()
            if stripped.startswith('#') and not stripped.startswith('#!'):
                indent = l[:len(l) - len(l.lstrip())]
                rest = stripped.lstrip('#').lstrip()
                new_lines.append(f'{indent}%% {rest}')
                has_hash = True
            else:
                new_lines.append(l)
        if has_hash:
            applied.append('将 # 注释替换为 %%')
        return '\n'.join(new_lines), applied

    # 1. 结构层标点替换与全角引号安全转义
    has_fullwidth = False
    new_lines = []
    for l in lines:
        # 保护双引号字符串内部，仅处理结构层全角字符
        masked, str_tokens = mask_double_quotes(l)
        fixed_masked = masked
        for char, repl in STRUCTURAL_FULLWIDTH.items():
            if char in fixed_masked:
                fixed_masked = fixed_masked.replace(char, repl)
                has_fullwidth = True

        # 对字符串内部的全角引号（“ 与 ”）转义为 &quot;，避免破坏外层闭合
        safe_str_tokens = []
        for s in str_tokens:
            if '“' in s or '”' in s:
                s = s.replace('“', '&quot;').replace('”', '&quot;')
                has_fullwidth = True
            safe_str_tokens.append(s)

        new_lines.append(unmask_double_quotes(fixed_masked, safe_str_tokens))

    if has_fullwidth:
        applied.append('替换全角字符为标准半角字符 (安全保护文本标签)')
    lines = new_lines

    # 2. # 注释替换为 %%
    has_hash_comment = False
    new_lines = []
    for l in lines:
        stripped = l.strip()
        if stripped.startswith('#') and not stripped.startswith('#!'):
            indent = l[:len(l) - len(l.lstrip())]
            rest = stripped.lstrip('#').lstrip()
            new_lines.append(f'{indent}%% {rest}')
            has_hash_comment = True
        else:
            new_lines.append(l)
    if has_hash_comment:
        applied.append('将 # 注释替换为 %%')
    lines = new_lines

    # 3. 补充图表类型声明
    diagram_type, first_meaningful_idx = get_diagram_type(lines)
    if first_meaningful_idx == -1:
        lines.insert(0, 'flowchart TD')
        diagram_type = 'flowchart'
        applied.append('补充图表声明: flowchart TD')
    elif diagram_type not in MERMAID_DIAGRAM_TYPES:
        close = difflib.get_close_matches(diagram_type, MERMAID_DIAGRAM_TYPES, n=1, cutoff=0.5)
        if close:
            orig_line = lines[first_meaningful_idx]
            # 替换行首的拼写错误
            fixed_line = re.sub(rf'^\s*{re.escape(diagram_type)}\b', close[0], orig_line, flags=re.IGNORECASE)
            lines[first_meaningful_idx] = fixed_line
            diagram_type = close[0].lower()
            applied.append(f'修正图表类型声明拼写: {orig_line.strip()} -> {close[0]}')
        else:
            lines.insert(first_meaningful_idx, 'flowchart TD')
            diagram_type = 'flowchart'
            applied.append('补充缺失的图表类型声明: flowchart TD')

    # 4. 单短线 -> 替换为 -->（严格限定在 flowchart / graph，绝不污染 sequenceDiagram 等）
    if diagram_type in ('flowchart', 'graph', ''):
        has_arrow_fix = False
        new_lines = []
        for l in lines:
            masked, str_tokens = mask_double_quotes(l)
            fixed_masked = re.sub(r'(?<![-<])->(?!>)', '-->', masked)
            if fixed_masked != masked:
                has_arrow_fix = True
            new_lines.append(unmask_double_quotes(fixed_masked, str_tokens))
        if has_arrow_fix:
            applied.append('将 flowchart 中非标准 "->" 连线标准化为 "-->"')
        lines = new_lines

    # 5. 安全改写中文裸节点 ID（使用精确语法树切分，彻底避免误伤标签）
    if diagram_type in ('flowchart', 'graph', ''):
        lines, id_fixes = _safe_rewrite_chinese_node_ids(lines)
        if id_fixes:
            applied.append(f'自动转换中文节点 ID ({", ".join(id_fixes)} -> 安全英文字标)')

    # 6. 未闭合 subgraph 补充 end（仅限 flowchart / graph）
    if diagram_type in ('flowchart', 'graph', ''):
        sub_count = 0
        end_count = 0
        for l in lines:
            masked, _ = mask_double_quotes(l)
            if re.match(r'^\s*subgraph\b', masked):
                sub_count += 1
            elif re.match(r'^\s*end(?:\s*%%.*|\s*;)?\s*$', masked):
                end_count += 1

        if sub_count > end_count:
            missing = sub_count - end_count
            for _ in range(missing):
                lines.append('    end')
            applied.append(f'为未闭合的 subgraph 补充 {missing} 个 end')

    # 未闭合块自动补齐 } 同样采用【正向白名单】（与 lint 诊断口径一致）：
    # 仅 stateDiagram(-v2) 的复合状态与 classDiagram 的 class / namespace 块允许补齐，
    # 其余图表追加 } 会破坏语法（时序图消息文本、mindmap 节点形状等均非块作用域）
    if diagram_type in ('statediagram', 'statediagram-v2', 'classdiagram'):
        total_open_brace = sum(mask_double_quotes(l)[0].count('{') for l in lines)
        total_close_brace = sum(mask_double_quotes(l)[0].count('}') for l in lines)
        if total_open_brace > total_close_brace:
            missing = total_open_brace - total_close_brace
            for _ in range(missing):
                lines.append('    }')
            applied.append(f'为未闭合的复合状态/类/namespace 定义补充 {missing} 个 "}}"')

    result_code = '\n'.join(lines)
    return result_code, applied


def _safe_rewrite_chinese_node_ids(lines: list[str]) -> tuple[list[str], list[str]]:
    """
    高精度安全改写中文裸节点 ID：
    - 全面支持 8 种常规与复合节点形状：
      ([ ... ]) 体育场形
      [( ... )] 圆柱体形
      (( ... )) 圆形
      {{ ... }} 六角形
      [[ ... ]] 子程序
      [ ... ]   矩形
      ( ... )   圆角矩形
      { ... }   菱形
    - 绝不改写双引号内的内容（如 A["开始[系统]"] 中的汉字绝不会被提取或破坏）
    - 将 开始([开始流程]) 改写为 node_1(["开始流程"])，形状括号完整保留并自动补双引号
    - 将纯引用处的 开始 改写为 node_1
    """
    node_map: dict[str, str] = {}
    counter = 1

    # 步骤 1：精确搜集定义处的中文 ID
    # 构造能够匹配任一定界符开头的模式
    open_tokens_pattern = r'(?:\(\[|\[\(|\(\(|\{\{|\[\[|\[|\(|\{)'

    for l in lines:
        masked, _ = mask_double_quotes(l)
        matches = re.finditer(rf'(?:^|[\s;&|])([\u4e00-\u9fa5]+)\s*({open_tokens_pattern})', masked)
        for m in matches:
            cn_id = m.group(1)
            if cn_id not in node_map:
                node_map[cn_id] = f'node_{counter}'
                counter += 1

    if not node_map:
        return lines, []

    # 步骤 2：对每一行进行替换，先剥离双引号字符串，只在结构区执行替换
    new_lines = []
    for l in lines:
        masked, str_tokens = mask_double_quotes(l)

        # 2.1 优先替换节点定义处：由长到短尝试 8 种形状对匹配
        for cn_id, safe_id in node_map.items():
            for open_delim, close_delim in SHAPE_PAIRS:
                # 构造针对该定界符对的精准正则
                # 例如 开始\(\[(.*?)\]\)
                def make_def_replacer(op: str, cl: str):
                    def repl(m: re.Match) -> str:
                        prefix = m.group(1) or ''
                        raw_inner = m.group(2)
                        inner_stripped = raw_inner.strip()
                        if inner_stripped.startswith('"') and inner_stripped.endswith('"'):
                            formatted_inner = inner_stripped
                        elif inner_stripped.startswith('__STR_'):
                            formatted_inner = inner_stripped
                        else:
                            formatted_inner = f'"{inner_stripped}"'
                        return f'{prefix}{safe_id}{op}{formatted_inner}{cl}'
                    return repl

                shape_pattern = (
                    rf'(^|[\s;&|]){re.escape(cn_id)}\s*'
                    + re.escape(open_delim)
                    + r'(.*?)'
                    + re.escape(close_delim)
                )
                if re.search(shape_pattern, masked):
                    masked = re.sub(shape_pattern, make_def_replacer(open_delim, close_delim), masked, count=1)
                    break

            # 2.2 替换纯连线引用处：如 "--> 开始" 或 "开始 -->"
            ref_pattern_after = rf'((?:-->|---|==>|\-\.>)(?:\|[^|]*\|)?\s*){re.escape(cn_id)}(?=[\s;&|]|$)'
            masked = re.sub(ref_pattern_after, rf'\1{safe_id}', masked)

            ref_pattern_before = rf'(^|[\s;&|]){re.escape(cn_id)}(\s*(?:-->|---|==>|\-\.>))'
            masked = re.sub(ref_pattern_before, rf'\1{safe_id}\2', masked)

        new_lines.append(unmask_double_quotes(masked, str_tokens))

    return new_lines, list(node_map.keys())


def lint_markdown(md_text: str) -> list[dict[str, Any]]:
    """对 Markdown 文档中所有 mermaid 块进行语法检查，并附带文档全局行号。"""
    from md_parser import extract_mermaid_blocks

    blocks = extract_mermaid_blocks(md_text)
    results = []

    for blk in blocks:
        diag_list = lint(blk['code'])
        offset = blk['code_start_line'] - 1
        serialized = [d.to_dict(doc_line_offset=offset) for d in diag_list]
        results.append({
            'index': blk['index'],
            'start_line': blk['start_line'],
            'end_line': blk['end_line'],
            'code_start_line': blk['code_start_line'],
            'diagnostics': serialized,
            'has_errors': any(d['severity'] == 'error' for d in serialized),
        })

    return results


def fix_markdown(md_text: str) -> tuple[str, list[dict[str, Any]]]:
    """
    自动修复 Markdown 文档中所有 mermaid 块。
    返回: (fixed_markdown, fixes_summary)
    """
    from md_parser import extract_mermaid_blocks, replace_mermaid_block

    blocks = extract_mermaid_blocks(md_text)
    current_md = md_text
    summary = []

    for blk in reversed(blocks):
        fixed_code, applied = fix(blk['code'])
        if applied:
            current_md = replace_mermaid_block(current_md, blk['index'], fixed_code)
            summary.append({
                'block_index': blk['index'],
                'applied': applied,
                'fixed_code': fixed_code,
            })

    summary.reverse()
    return current_md, summary
