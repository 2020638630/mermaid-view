"""
ai_provider 提示词模板单元测试：
验证 SYSTEM_PROMPT_BASE 的图表类型清单、类图/包图 UML 规范、鱼骨 mindmap 规范，
以及 FEW_SHOT_EXAMPLE 覆盖类图与因果分析导图两类新场景。
"""

import unittest

import ai_provider


class TestAIPromptTemplates(unittest.TestCase):
    def test_system_prompt_declares_new_diagram_types(self):
        # 类型清单必须覆盖 AI 弹窗下拉新增的全部高频类型
        prompt = ai_provider.SYSTEM_PROMPT_BASE
        for t in ('flowchart', 'sequenceDiagram', 'classDiagram', 'stateDiagram-v2',
                  'erDiagram', 'mindmap', 'quadrantchart', 'architecture-beta',
                  'gantt', 'timeline'):
            self.assertIn(t, prompt)

    def test_system_prompt_contains_uml_and_mindmap_rules(self):
        # 类图与包图规范：namespace 包裹 + 标准 UML 连线符号 + 可见性标记
        prompt = ai_provider.SYSTEM_PROMPT_BASE
        for token in ('namespace', '<|--', '<|..', '*--', 'o--', '..>', '-->',
                      '+', '-', '#', '<<interface>>'):
            self.assertIn(token, prompt)
        # 鱼骨/因果分析规范：root(( )) 根节点与 6M 主维度（人机料法环测）
        for token in ('root((', '人', '机', '料', '法', '环', '测', 'mindmap'):
            self.assertIn(token, prompt)

    def test_few_shot_examples_cover_class_and_mindmap(self):
        # Few-Shot 必须包含：A) 类图与包图（namespace、接口、实现、私有属性、公有方法）
        #                    B) 鱼骨因果分析导图（root((核心问题)) + 多层级分支）
        example = ai_provider.FEW_SHOT_EXAMPLE
        self.assertIn('classDiagram', example)
        self.assertIn('namespace ', example)
        self.assertIn('<<interface>>', example)
        self.assertIn('-int maxLoginRetry', example.replace('\r\n', '\n'), "示例 A 应含私有属性")
        self.assertIn('+login(', example.replace('\r\n', '\n'), "示例 A 应含公有方法")
        self.assertIn('..|>', example, "示例 A 应含接口实现连线")
        self.assertIn('mindmap', example)
        self.assertIn('root((', example, "示例 B 应含 mindmap 根节点")
        for m in ('人', '机', '料', '法', '环', '测'):
            self.assertIn(m, example, f"示例 B 应包含 6M 维度 {m}")

    def test_extract_mermaid_code_keeps_new_types(self):
        # extract_mermaid_code 对新类型回复的提取不应破坏代码
        reply = '好的，以下是类图：\n```mermaid\nclassDiagram\n    namespace A {\n        class B\n    }\n```\n'
        code = ai_provider.AIProvider.extract_mermaid_code(reply)
        self.assertTrue(code.startswith('classDiagram'))
        self.assertIn('namespace A {', code)


if __name__ == '__main__':
    unittest.main()
