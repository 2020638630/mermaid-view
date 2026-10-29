"""
mermaid_lint 单元测试：包含严格的边界测试、中文标签防误伤、全角引号转义、时序图连线隔离
以及复合节点形状、ER图基数符号豁免、带尾随注释的end、带冒号图表类型；
另覆盖类图 namespace/全部六种 UML 连线保护与未闭合大括号补齐、mindmap 鱼骨图缩进与异形节点
预检、漏闭合形状拦截，以及时序图/甘特图花括号文本不被块级补齐误伤的审计回归。
"""

import unittest
from mermaid_lint import fix, lint, lint_markdown, fix_markdown


class TestMermaidLint(unittest.TestCase):
    def test_fullwidth_char_detection_and_fix(self):
        bad_code = "flowchart TD\n    A[开始] ——> B；"
        diags = lint(bad_code)
        rule_ids = [d.rule_id for d in diags]
        self.assertIn('fullwidth-char', rule_ids)

        fixed_code, applied = fix(bad_code)
        self.assertNotIn('；', fixed_code)
        self.assertNotIn('——', fixed_code)
        self.assertTrue(any('全角字符' in a for a in applied))

    def test_hash_comment_fix(self):
        code = "flowchart TD\n    # 这是一个注释\n    A --> B"
        diags = lint(code)
        self.assertTrue(any(d.rule_id == 'hash-comment' for d in diags))

        fixed_code, applied = fix(code)
        self.assertIn('%% 这是一个注释', fixed_code)
        self.assertNotIn('# 这是一个注释', fixed_code)

    def test_missing_diagram_type_fix(self):
        code = "    A --> B\n    B --> C"
        diags = lint(code)
        self.assertTrue(any(d.rule_id == 'no-diagram-type' for d in diags))

        fixed_code, applied = fix(code)
        self.assertTrue(fixed_code.startswith('flowchart TD'))

    def test_chinese_node_id_rewrite_preserves_label(self):
        # 边界 1：开始[开始] 同名标签必须安全保留，绝不能变成 node_1[node_1]
        code = "flowchart TD\n    开始[开始] --> 结束[结束]"
        fixed_code, applied = fix(code)
        self.assertIn('node_1["开始"]', fixed_code)
        self.assertIn('node_2["结束"]', fixed_code)
        self.assertNotIn('node_1[node_1]', fixed_code)

    def test_chinese_node_id_does_not_corrupt_quoted_labels(self):
        # 边界 2：单字符 Lookbehind 穿透防范，绝不误伤 A["开始[系统]"]
        code = 'flowchart TD\n    A["开始[系统]"] --> B["用户(管理员)"]'
        fixed_code, applied = fix(code)
        self.assertIn('A["开始[系统]"]', fixed_code)
        self.assertIn('B["用户(管理员)"]', fixed_code)
        self.assertNotIn('开node_', fixed_code)
        self.assertNotIn('用node_', fixed_code)

    def test_fullwidth_quotes_inside_labels_safe(self):
        # 边界 3：全角引号在标签内部转义为 &quot;，杜绝破坏外层双引号闭合
        code = 'flowchart TD\n    A["请点击“确认”按钮"] --> B'
        fixed_code, applied = fix(code)
        self.assertIn('A["请点击&quot;确认&quot;按钮"]', fixed_code)
        self.assertNotIn('A["请点击"确认"按钮"]', fixed_code)

    def test_sequence_diagram_arrows_untouched(self):
        # 边界 4：sequenceDiagram 里的 -> 消息连线绝不能被强行替换为 -->
        code = "sequenceDiagram\n    Alice->Bob: Hello Bob\n    Bob-->Alice: Response"
        fixed_code, applied = fix(code)
        self.assertIn("Alice->Bob: Hello Bob", fixed_code)
        self.assertNotIn("Alice-->Bob: Hello Bob", fixed_code)

    def test_compound_node_shapes_preserved(self):
        # 盲区 1 专项测试：复合/异形节点形状定界符成对改写
        code = """flowchart TD
    开始([开始流程]) --> 存储[(用户数据库)]
    存储 --> 节点((圆形状态))
    节点 --> 条件{{六角判断}}
    条件 --> 子程序[[外部模块]]
"""
        fixed_code, applied = fix(code)
        self.assertIn('node_1(["开始流程"])', fixed_code)
        self.assertIn('node_2[("用户数据库")]', fixed_code)
        self.assertIn('node_3(("圆形状态"))', fixed_code)
        self.assertIn('node_4{{"六角判断"}}', fixed_code)
        self.assertIn('node_5[["外部模块"]]', fixed_code)
        # 绝不产生括号错乱
        self.assertNotIn('node_1("[开始流程"))', fixed_code)
        self.assertNotIn('node_2["(用户数据库)"]]', fixed_code)

    def test_er_diagram_exempts_cardinality_braces(self):
        # 盲区 2 专项测试：erDiagram 基数符号 { } 豁免括号成对检查
        code = """erDiagram
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--|{ LINE-ITEM : contains
"""
        diags = lint(code)
        unmatched = [d for d in diags if d.rule_id == 'unmatched-bracket']
        self.assertEqual(unmatched, [], f"erDiagram 不应报括号不匹配: {unmatched}")

    def test_subgraph_trailing_comment_and_semicolon(self):
        # 盲区 3 专项测试：end 带有行尾注释时不被误判未闭合
        code = """flowchart TD
    subgraph 模块
        A --> B
    end %% 模块结束
"""
        diags = lint(code)
        self.assertFalse(any(d.rule_id == 'unclosed-subgraph' for d in diags))
        fixed_code, applied = fix(code)
        self.assertNotIn('为未闭合的 subgraph 补充', ' '.join(applied))

    def test_diagram_header_with_colon(self):
        # 盲区 4 专项测试：gitGraph: 带有冒号不被误判缺失声明
        code = """gitGraph:
    commit
    branch develop
    checkout develop
    commit
"""
        diags = lint(code)
        self.assertFalse(any(d.rule_id == 'no-diagram-type' for d in diags))
        fixed_code, applied = fix(code)
        self.assertFalse(fixed_code.startswith('flowchart TD'))

    def test_unclosed_subgraph_fix(self):
        code = "flowchart TD\n    subgraph 模块一\n    A --> B"
        diags = lint(code)
        self.assertTrue(any(d.rule_id == 'unclosed-subgraph' for d in diags))

        fixed_code, applied = fix(code)
        self.assertIn('end', fixed_code)

    def test_unclosed_state_brace_fix(self):
        # 测试 stateDiagram 包含未闭合复合状态 { 时能被自动识别并闭合 }
        code = "stateDiagram-v2\n    state 处理中 {\n        [*] --> 调查定位"
        diags = lint(code)
        self.assertTrue(any(d.rule_id == 'unmatched-bracket' and d.auto_fixable for d in diags))

        fixed_code, applied = fix(code)
        self.assertTrue(fixed_code.strip().endswith('}'))
        self.assertTrue(any('大括号' in a or '}' in a for a in applied))

    def test_class_diagram_namespace_and_uml_relations_untouched(self):
        # 任务专项 1：classDiagram 包含 namespace 与全部六种标准 UML 关系连线
        # （<|-- 继承、..|> 实现、o-- 聚合、*-- 组合、..> 依赖、--> 关联）时，
        # 连线纠错规则（-> --> 仅限 flowchart）绝不能污染任何一种类图关系符号
        code = """classDiagram
    namespace OrderDomain {
        class OrderService {
            -IOrderRepository repo
            +createOrder(userId: string) Order
        }
        class Order {
            -string orderId
            +pay() void
        }
        class IOrderRepository {
            <<interface>>
            +save(order: Order) void
        }
        class MemoryRepo {
            +save(order: Order) void
        }
    }
    BaseOrder <|-- Order : 继承
    OrderService "1" o-- "N" Order : 聚合订单
    OrderService ..> IOrderRepository : 依赖抽象
    Order "1" *-- "N" OrderItem : 组合明细
    MemoryRepo ..|> IOrderRepository : 实现接口
    OrderService --> Order : 关联查询
"""
        diags = lint(code)
        self.assertFalse(any(d.rule_id == 'arrow-syntax' for d in diags), "类图不应触发 -> 箭头规则")
        self.assertFalse(any(d.rule_id == 'unmatched-bracket' for d in diags), "合法类图不应报括号不匹配")

        fixed_code, applied = fix(code)
        self.assertIn('<|--', fixed_code)
        self.assertIn('o--', fixed_code)
        self.assertIn('..>', fixed_code)
        self.assertIn('..|>', fixed_code)
        self.assertIn('*--', fixed_code)
        self.assertIn('namespace OrderDomain {', fixed_code)
        # --> 是类图合法的标准 UML 关联箭头，必须原样保留（既不能被改写也不能被删除）
        self.assertIn('OrderService --> Order : 关联查询', fixed_code)
        self.assertEqual(
            fixed_code.replace('\r\n', '\n').rstrip('\n'),
            code.replace('\r\n', '\n').rstrip('\n'),
            "合法类图应原样通过 fix (fix 返回值不含尾随换行)",
        )

    def test_class_diagram_namespace_unclosed_brace_autofix(self):
        # 任务专项 2：classDiagram 中 namespace { 与 class { 未闭合时能自动识别并补齐 }
        code = """classDiagram
    namespace OrderDomain {
        class OrderService {
            +createOrder() Order
"""
        diags = lint(code)
        self.assertTrue(any(d.rule_id == 'unmatched-bracket' and d.auto_fixable for d in diags))

        fixed_code, applied = fix(code)
        self.assertEqual(fixed_code.count('{'), fixed_code.count('}'), "修复后大括号必须平衡")
        self.assertTrue(fixed_code.rstrip().endswith('}'))
        self.assertTrue(any('namespace' in a for a in applied), applied)

    def test_mindmap_fishbone_shapes_and_indent_pass_lint(self):
        # 任务专项 3：mindmap 鱼骨图各层级缩进与不同节点形状（(( ))、[ ]、( )、)) ((）均能通过语法预检
        # 合法形状在单行上的括号计数天然对称，恢复单行配对检查后依旧零误报
        code = """mindmap
  root((系统线上宕机))
    人
      (运维操作失误)
      未按 SOP 执行
    机
      [磁盘写满]
      ((连接池耗尽))
      ))进程崩溃((
    料
      配置文件错误
    法
      缺少灰度发布
    环
      机房网络抖动
    测
      监控告警缺失
"""
        diags = lint(code)
        errors = [d for d in diags if d.severity == 'error']
        self.assertEqual(errors, [], f"合法 mindmap 不应报 error: {errors}")
        self.assertFalse(any(d.rule_id == 'unmatched-bracket' for d in diags), "mindmap 合法异形形状不应报括号不匹配")

        fixed_code, applied = fix(code)
        self.assertIn('))进程崩溃((', fixed_code)
        self.assertIn('((连接池耗尽))', fixed_code)
        self.assertFalse(fixed_code.rstrip().endswith('}'), "mindmap 严禁被追加块级闭合符 }")

    def test_mindmap_unclosed_shape_flagged(self):
        # 审计回归 1：mindmap 漏闭合形状笔误必须被单行括号检查拦截，而非静默放过
        code = "mindmap\n  root((核心问题\n    人\n      操作失误"
        diags = lint(code)
        bracket_diags = [d for d in diags if d.rule_id == 'unmatched-bracket']
        self.assertTrue(bracket_diags, "root((核心问题 漏闭合应报括号不匹配")
        self.assertEqual(bracket_diags[0].line, 2, "诊断应定位到第 2 行")

    def test_sequence_and_gantt_brace_text_not_corrupted(self):
        # 审计回归 2 (P1)：时序图/甘特图消息与标签中的花括号不是块作用域，
        # 严禁报未闭合大括号，更严禁被 fix 在末尾追加 } 破坏语法
        seq_code = "sequenceDiagram\n    Alice->>Bob: Request payload {missing closing"
        diags = lint(seq_code)
        self.assertFalse(any(d.rule_id == 'unmatched-bracket' for d in diags))
        fixed_seq, applied_seq = fix(seq_code)
        self.assertFalse(fixed_seq.rstrip().endswith('}'))
        self.assertFalse(any('补充' in a for a in applied_seq), applied_seq)
        self.assertIn('Request payload {missing closing', fixed_seq)

        gantt_code = "gantt\n    title 项目计划 {2026\n    section 阶段一\n    任务A :done, a1, 2026-01-01, 3d"
        diags_g = lint(gantt_code)
        self.assertFalse(any(d.rule_id == 'unmatched-bracket' for d in diags_g))
        fixed_g, applied_g = fix(gantt_code)
        self.assertFalse(fixed_g.rstrip().endswith('}'))
        self.assertFalse(any('补充' in a for a in applied_g), applied_g)

    def test_fullwidth_in_mindmap_and_class_signature_converted(self):
        # 任务专项 4：mindmap 文本与类图方法签名中的全角冒号/括号安全转义为半角
        mindmap_code = 'mindmap\n  root((宕机：核心问题))\n    人\n      (培训不足，操作失误)\n'
        fixed_mindmap, _ = fix(mindmap_code)
        self.assertIn('root((宕机:核心问题))', fixed_mindmap)
        self.assertIn('(培训不足,操作失误)', fixed_mindmap)
        # mindmap 节点形状定界符本身绝不能被破坏
        self.assertIn('mindmap', fixed_mindmap)

        class_code = 'classDiagram\n    class UserService {\n        +getUser(id：int) User\n    }\n'
        fixed_class, _ = fix(class_code)
        self.assertIn('+getUser(id:int) User', fixed_class)
        self.assertIn('class UserService {', fixed_class)

    def test_lint_and_fix_markdown(self):
        md = "# 测试\n\n```mermaid\n# 注释\nA[开始] ——> B\n```\n"
        results = lint_markdown(md)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['has_errors'])

        fixed_md, summary = fix_markdown(md)
        self.assertEqual(len(summary), 1)
        self.assertIn('%% 注释', fixed_md)


if __name__ == '__main__':
    unittest.main()
