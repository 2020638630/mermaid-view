"""Shared fishbone data, native prompting and endpoint contracts; no real AI or server."""
import copy
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
import ai_provider
from fishbone_templates import FISHBONE_STYLES, get_template, load_library, serialize_template
from mermaid_lint import lint


class FishboneLibraryTests(unittest.TestCase):
    def test_image_presets_have_six_categories_three_causes_and_keep_style(self):
        names = {'blue-arc': '蓝色弧骨·图示预设', 'color-nodes': '彩色圆点·图示预设'}
        for style, name in names.items():
            template = get_template(style)
            self.assertEqual(template['style'], style)
            self.assertEqual(template['name'], name)
            self.assertEqual(len(template['categories']), 6)
            self.assertTrue(all(len(category['causes']) == 3 for category in template['categories']))
            self.assertIn(f'  %% style: {style}\n', serialize_template(template))

    def test_style_whitelist_and_default_compatibility(self):
        template = get_template('manufacturing-6m')
        self.assertIn('%% style: flagship', serialize_template(template))
        for style in FISHBONE_STYLES:
            template['style'] = style
            self.assertIn(f'%% style: {style}', serialize_template(template))
        for invalid in ('unknown', '', None, [], 'blue-arc\n  title injected'):
            with self.subTest(style=invalid):
                template['style'] = invalid
                with self.assertRaisesRegex(ValueError, '无效鱼骨样式'):
                    serialize_template(template)

    def test_shared_library_has_finished_examples_and_reusable_fragments(self):
        library = load_library()
        self.assertEqual(library['version'], 1)
        self.assertGreaterEqual(len(library['templates']), 5)
        self.assertGreaterEqual(len(library['fragments']), 6)
        for template in library['templates']:
            code = serialize_template(template)
            self.assertTrue(code.startswith('fishbone\n'))
            self.assertFalse(lint(code), code)
            self.assertGreaterEqual(len(template['categories']), 3)
        self.assertEqual(len(get_template('manufacturing-6m')['categories']), 6)

    def test_serializer_preserves_children_and_two_space_indentation(self):
        template = {'title': '问题', 'categories': [{'name': '人员', 'causes': [
            {'label': '交接遗漏', 'children': [{'label': '记录不完整', 'children': []}]},
        ]}]}
        self.assertEqual(serialize_template(template),
            'fishbone\n  %% style: flagship\n  title 问题\n  人员\n    交接遗漏\n      记录不完整')

    def test_template_rejects_depth_not_supported_by_native_renderer(self):
        template = get_template('blank-skeleton')
        cause = template['categories'][0]['causes'][0]
        cause['children'][0]['children'].append({'label': '过深原因', 'children': []})
        with self.assertRaisesRegex(ValueError, '最多支持分类、原因、细因三级'):
            serialize_template(template)

    def test_library_rejects_duplicate_ids_and_syntax_injection(self):
        library = load_library()
        for mutate in (
            lambda data: data['templates'].append(copy.deepcopy(data['templates'][0])),
            lambda data: data['templates'][0]['categories'][0]['causes'][0].update(label='诱因\n  注入分类'),
            lambda data: data['templates'][0]['categories'][0].update(name='title 伪标题'),
            lambda data: data['templates'][0].update(style='unsupported'),
        ):
            data = copy.deepcopy(library)
            mutate(data)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'library.json'
                path.write_text(json.dumps(data), encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_library(path)


class FishbonePromptTests(unittest.TestCase):
    def test_returned_code_retains_selected_style_when_model_omits_or_changes_it(self):
        for expected in ('blue-arc', 'color-nodes'):
            for model_style in ('', '  %% style: flagship\n', '  style: engineering\n',
                                '  %% style engineering\n',
                                '  %% style: unsupported\n', f'  %% style: {expected}\n',
                                f'  %% style: {expected}\n  %% style: engineering\n',
                                '  %% style engineering\n  style: color-nodes\n  %% style：flagship\n'):
                with self.subTest(expected=expected, reply=model_style):
                    provider = self.provider()
                    model_code = f'fishbone\n{model_style}  title 模型生成问题\n  人员\n    候选原因'
                    provider._call_chat.return_value = f'```mermaid\n{model_code}\n```'
                    result = provider.generate('generate', '生成鱼骨图', fishbone_template_id=expected)
                    self.assertEqual(result['code'],
                        f'fishbone\n  %% style: {expected}\n  title 模型生成问题\n  人员\n    候选原因')
                    self.assertEqual(result['original_extracted'], model_code)
                    self.assertFalse(result['diagnostics'])
                    if model_style == f'  %% style: {expected}\n':
                        self.assertEqual(result['code'], model_code)

    def test_returned_code_uses_assembled_style_in_generate_repair_and_optimize(self):
        for action in ('generate', 'repair', 'optimize'):
            provider = self.provider()
            result = provider.generate(action, '补充原因', fishbone_template_id='blue-arc',
                current_code='fishbone\n  %% style: color-nodes\n  title 自定义问题')
            self.assertIn('%% style: color-nodes', result['code'])
            self.assertNotIn('%% style: blue-arc', result['code'])

    def test_assembled_optional_colon_comment_style_uses_last_native_directive(self):
        for directives in ('  %% style color-nodes',
                           '  style: engineering\n  %% style color-nodes',
                           '  %% style: blue-arc\n  %% style color-nodes'):
            provider = self.provider()
            result = provider.generate('generate', '填充原因', fishbone_template_id='blue-arc',
                current_code=f'fishbone\n{directives}\n  title 用户问题')
            self.assertIn('%% style: color-nodes', result['code'])
        # Bare style without a colon is not a native directive and must not win.
        provider = self.provider()
        result = provider.generate('generate', '填充原因', fishbone_template_id='color-nodes',
                                  current_code='fishbone\n  style engineering\n  title 用户问题')
        self.assertIn('%% style: color-nodes', result['code'])

    def test_negated_style_changes_with_spaces_and_optional_style_label_are_ignored(self):
        for instruction in ('不要 使用蓝色弧骨', '不要改成风格：蓝色弧骨',
                            '不要 改成 样式：blue-arc', 'do not use blue-arc'):
            with self.subTest(instruction=instruction):
                self.assertIsNone(ai_provider.requested_fishbone_style(instruction))
                provider = self.provider()
                result = provider.generate('generate', instruction, fishbone_template_id='color-nodes')
                self.assertIn('%% style: color-nodes', result['code'])

    def test_explicit_style_change_is_applied_to_returned_code(self):
        for request, expected in (
            ('改成蓝色弧骨', 'blue-arc'), ('请使用 blue-arc 样式', 'blue-arc'),
            ('switch to blue-arc', 'blue-arc'), ('换成彩色圆点/color-nodes', 'color-nodes'),
            ('使用蓝色弧骨/blue-arc', 'blue-arc'), ('改成工程风/engineering', 'engineering'),
            ('改商务风/flagship', 'flagship'),
        ):
            provider = self.provider()
            result = provider.generate('generate', request, fishbone_template_id='color-nodes',
                                      current_code='fishbone\n  %% style: color-nodes\n  title 核心问题')
            self.assertIn(f'%% style: {expected}', result['code'])
        self.assertIsNone(ai_provider.requested_fishbone_style('不要改成蓝色弧骨'))
        self.assertIsNone(ai_provider.requested_fishbone_style('蓝色弧骨和彩色圆点有哪些区别'))

    def test_unselected_style_keeps_model_legal_choice(self):
        provider = self.provider()
        model_code = 'fishbone\n  %% style: blue-arc\n  title 核心问题\n  人员\n    待验证原因'
        provider._call_chat.return_value = f'```mermaid\n{model_code}\n```'
        result = provider.generate('generate', '生成鱼骨图')
        self.assertEqual(result['code'], model_code)

    def test_engineering_method_request_does_not_change_selected_visual_style(self):
        provider = self.provider()
        instruction = '使用工程方法分析原因'
        self.assertIsNone(ai_provider.requested_fishbone_style(instruction))
        result = provider.generate('generate', instruction, fishbone_template_id='color-nodes')
        self.assertIn('%% style: color-nodes', result['code'])

    def test_style_postprocessing_does_not_relabel_other_diagram_types(self):
        provider = self.provider()
        provider._call_chat.return_value = '```mermaid\nmindmap\n  root((核心问题))\n```'
        result = provider.generate('generate', '鱼骨分析', fishbone_template_id='blue-arc')
        self.assertEqual(result['code'], 'mindmap\n  root((核心问题))')

    def test_selected_preset_style_is_explicit_in_ai_prompt(self):
        for style in ('blue-arc', 'color-nodes', 'engineering'):
            provider = self.provider()
            kwargs = {'fishbone_template_id': style} if style != 'engineering' else {
                'current_code': 'fishbone\n  %% style: engineering\n  title 示例'}
            provider.generate('generate', '生成鱼骨图', **kwargs)
            messages = provider._call_chat.call_args.args[0]
            self.assertIn(f'【最终样式约束】：输出必须保留 %% style: {style}', messages[1]['content'])

    def test_assembled_style_takes_precedence_over_retained_template_id(self):
        for action in ('generate', 'repair', 'optimize'):
            provider = self.provider()
            code = 'fishbone\n  %% style: color-nodes\n  title 用户问题\n  自定义分类\n    待验证原因'
            provider.generate(action, '补充原因', current_code=code, fishbone_template_id='blue-arc')
            user = provider._call_chat.call_args.args[0][1]['content']
            self.assertIn(code, user)
            self.assertIn('【最终样式约束】：输出必须保留 %% style: color-nodes', user)
            self.assertTrue(user.rstrip().endswith('只有用户明确要求更换样式时才调整。'))

    def provider(self):
        provider = ai_provider.AIProvider({})
        provider._call_chat = Mock(return_value='```mermaid\nfishbone\n  title 待验证问题\n  人员\n    待验证原因\n```')
        return provider

    def test_auto_selection_and_explicit_mindmap(self):
        for request in ('生成鱼骨图', '石川图', 'Ishikawa diagram', 'fishbone', '鱼骨图，不要mindmap'):
            with self.subTest(request=request):
                self.assertEqual(ai_provider.resolve_diagram_type(request), 'fishbone')
        self.assertEqual(ai_provider.resolve_diagram_type('根因分析', 'mindmap'), 'mindmap')
        self.assertEqual(ai_provider.resolve_diagram_type('用mindmap表达鱼骨原因'), 'mindmap')
        self.assertEqual(ai_provider.resolve_diagram_type('修复根因分析', current_code='mindmap\n  root((问题))'), 'mindmap')
        self.assertEqual(ai_provider.resolve_diagram_type('画流程', 'flowchart TD'), 'flowchart TD')

    def test_fishbone_prompt_excludes_unrelated_long_examples(self):
        provider = self.provider()
        provider.generate('generate', '请生成系统故障鱼骨图')
        messages = provider._call_chat.call_args.args[0]
        system = messages[0]['content']
        self.assertIn('首行 fishbone', system)
        self.assertIn('```mermaid\nfishbone', system)
        self.assertNotIn('namespace UserDomain', system)
        self.assertNotIn('flowchart TD\n', system)
        self.assertNotIn('mindmap\n', system)
        self.assertIn('图表类型偏好: fishbone', messages[1]['content'])

    def test_selected_template_keeps_skeleton_without_claiming_proven_causes(self):
        provider = self.provider()
        provider.generate('generate', '分析交付延期', fishbone_template_id='delivery-delay')
        messages = provider._call_chat.call_args.args[0]
        user = messages[1]['content']
        self.assertIn(serialize_template(get_template('delivery-delay')), user)
        for phrase in ('保留模板的分类骨架', '按用户问题替换', '不要原样堆砌示例', '不是已确认根因'):
            self.assertIn(phrase, user)
        self.assertNotIn('线上服务不可用', messages[0]['content'])

    def test_repair_keeps_native_rules_and_error_context(self):
        provider = self.provider()
        provider.generate('repair', '', current_code='fishbone\n  title 示例', error_context='诊断内容')
        messages = provider._call_chat.call_args.args[0]
        self.assertIn('首行 fishbone', messages[0]['content'])
        self.assertIn('诊断内容', messages[1]['content'])

    def test_generate_prioritizes_user_assembled_skeleton_over_template(self):
        provider = self.provider()
        assembled = 'fishbone\n  title 自定义问题\n  外部供应图块\n    待填充诱因\n      待补充证据'
        provider.generate('generate', '填充原因', current_code=assembled,
                          fishbone_template_id='delivery-delay')
        user = provider._call_chat.call_args.args[0][1]['content']
        self.assertIn(assembled, user)
        self.assertIn('优先于内置模板示例', user)
        self.assertIn('不要用内置模板覆盖用户组装结果', user)
        self.assertIn('分类骨架', user)

    def test_invalid_template_fails_before_any_ai_call(self):
        for template_id, diagram_type in (('missing', 'auto'), ([], 'auto'), ('delivery-delay', 'mindmap')):
            provider = self.provider()
            with self.subTest(template_id=template_id), self.assertRaises(ai_provider.AIProviderError) as error:
                provider.generate('generate', '分析问题', diagram_type=diagram_type, fishbone_template_id=template_id)
            self.assertEqual(error.exception.status_code, 400)
            provider._call_chat.assert_not_called()


class FishboneEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Importing the real module normally loads local config. Keep tests isolated
        # from the user's settings and secrets, even on first import.
        with patch.object(config, 'load', return_value=copy.deepcopy(config.DEFAULTS)):
            cls.server_module = importlib.import_module('md_server')

    def handler(self, body):
        handler = object.__new__(self.server_module.MermaidHandler)
        handler.path = '/api/generate'
        handler._validate_browser_request = Mock(return_value=True)
        handler._read_json_body = Mock(return_value=body)
        handler._send_json = Mock()
        return handler

    def test_endpoint_forwards_template_id(self):
        provider = Mock()
        handler = self.handler({'instruction': '交付延期', 'fishbone_template_id': 'delivery-delay'})
        with patch.object(self.server_module, 'get_ai_provider', return_value=provider):
            handler.do_POST()
        self.assertEqual(provider.generate.call_args.kwargs['fishbone_template_id'], 'delivery-delay')

    def test_endpoint_rejects_unknown_id_without_loading_provider(self):
        handler = self.handler({'fishbone_template_id': 'missing'})
        with patch.object(self.server_module, 'get_ai_provider') as provider:
            handler.do_POST()
        provider.assert_not_called()
        self.assertEqual(handler._send_json.call_args.kwargs['status'], 400)


if __name__ == '__main__':
    unittest.main()
