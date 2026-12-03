"""Exercise the real offline SVG renderer using Node, with no GUI or service."""
import json
import copy
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
import shutil
import subprocess
import unittest

from fishbone_templates import load_library, serialize_template


@unittest.skipUnless(shutil.which('node'), 'Node is required for renderer geometry checks')
class FishboneRendererTests(unittest.TestCase):
    def run_js(self, script):
        source = Path(__file__).resolve().parents[1] / 'static' / 'fishbone.js'
        prelude = '''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = {window: {}};
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
const renderer = context.window.FishboneRenderer;
'''
        result = subprocess.run([shutil.which('node'), '-', str(source)],
                                input=prelude + script, text=True, encoding='utf-8', capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def render_xml(self, code, style='flagship', dark=False):
        clean = re.sub(r'^\s*%% style:.*$', '', code, flags=re.M)
        source = clean.replace('fishbone', f'fishbone\n  %% style: {style}', 1)
        output = self.run_js('const code = ' + json.dumps(source) + ';\n' +
                             'assert.equal(renderer.parse(code).style, ' + json.dumps(style) + ');\n' +
                             'process.stdout.write(renderer.render(code, ' + json.dumps({'dark': dark}) + '));')
        self.assertNotRegex(output, r'NaN|undefined|Infinity')
        return ET.fromstring(output)

    @staticmethod
    def groups(root, role):
        return [node for node in root.iter() if node.get('data-role') == role]

    @staticmethod
    def visible_text(node):
        # Read actual SVG text, not data-label/title metadata. Wrapping can use
        # separate text nodes or tspans without changing the semantic content.
        return ''.join(''.join(text.itertext()) for text in node.iter()
                       if text.tag == '{http://www.w3.org/2000/svg}text')

    @staticmethod
    def normalized(value):
        return re.sub(r'\s+', '', value)

    def assert_content(self, root, template, semantic=True):
        expected = [('head', template['title'])]
        for category in template['categories']:
            expected.append(('category-title', category['name']))
            for cause in category['causes']:
                expected.append(('cause', cause['label']))
                expected.extend(('subcause', child['label']) for child in cause['children'])
        all_text = self.normalized(self.visible_text(root))
        for role, label in expected:
            with self.subTest(role=role, label=label):
                self.assertIn(self.normalized(label), all_text)
                if semantic:
                    groups = [group for group in self.groups(root, role)
                              if self.normalized(group.get('data-label', '')) == self.normalized(label)]
                    self.assertTrue(groups, f'Missing semantic group for {role}: {label}')
                    self.assertTrue(any(self.normalized(label) in self.normalized(self.visible_text(group))
                                        for group in groups), f'Metadata exists but text is missing: {label}')

    def assert_bounds(self, root):
        _, _, width, height = map(float, root.get('viewBox').split())
        self.assertTrue(all(math.isfinite(n) and n > 0 for n in (width, height)))
        ns = '{http://www.w3.org/2000/svg}'
        parents = {child: parent for parent in root.iter() for child in parent}
        for rect in root.iter(ns + 'rect'):
            # Icon geometry is local to a translated group; test the native
            # panels/cards in canvas coordinates rather than treating icons as global.
            ancestor = parents.get(rect)
            local = False
            while ancestor is not None:
                local |= bool(ancestor.get('transform'))
                ancestor = parents.get(ancestor)
            if local:
                continue
            x, y, w, h = (float(rect.get(key, 0)) for key in ('x', 'y', 'width', 'height'))
            self.assertGreaterEqual(x, 1)
            self.assertGreaterEqual(y, 10)
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            self.assertLessEqual(x + w, width - 1)
            self.assertLessEqual(y + h, height - 10)
        for circle in root.iter(ns + 'circle'):
            ancestor = parents.get(circle)
            local = False
            while ancestor is not None:
                local |= bool(ancestor.get('transform'))
                ancestor = parents.get(ancestor)
            if local:
                continue
            x, y, radius = (float(circle.get(key, 0)) for key in ('cx', 'cy', 'r'))
            stroke = float(circle.get('stroke-width', 0)) / 2
            self.assertGreaterEqual(x - radius - stroke, 0)
            self.assertGreaterEqual(y - radius - stroke, 0)
            self.assertLessEqual(x + radius + stroke, width)
            self.assertLessEqual(y + radius + stroke, height)
        for text in root.iter(ns + 'text'):
            # Baseline bounds complement rect checks and catch bottom row spill.
            x, y = float(text.get('x', 0)), float(text.get('y', 0))
            self.assertGreaterEqual(x, 0)
            self.assertLess(x, width)
            self.assertGreater(y, 0)
            self.assertLess(y, height - 4)

    def test_catalog_text_and_bounds_in_both_styles_and_themes(self):
        for template in load_library()['templates']:
            for style in ('flagship', 'engineering'):
                for dark in (False, True):
                    with self.subTest(template=template['id'], style=style, dark=dark):
                        root = self.render_xml(serialize_template(template), style, dark)
                        self.assert_content(root, template, semantic=style == 'flagship')
                        self.assert_bounds(root)

    def test_six_categories_form_aligned_columns_with_compact_aspect_ratio(self):
        for template in load_library()['templates']:
            if len(template['categories']) != 6:
                continue
            root = self.render_xml(serialize_template(template))
            _, _, width, height = map(float, root.get('viewBox').split())
            self.assertLess(width / height, 2.8, template['id'])
            panels = {int(group.get('data-index')): next(iter(group))
                      for group in self.groups(root, 'category-panel')}
            titles = {int(group.get('data-index')): next(iter(group))
                      for group in self.groups(root, 'category-title')}
            self.assertEqual(set(panels), set(range(6)))
            for index in range(3):
                self.assertEqual(panels[index].get('x'), panels[index + 3].get('x'))
                self.assertEqual(panels[index].get('width'), panels[index + 3].get('width'))
                self.assertEqual(titles[index].get('x'), titles[index + 3].get('x'))
                top_bottom = float(titles[index].get('y')) + float(titles[index].get('height'))
                self.assertLess(top_bottom, float(titles[index + 3].get('y')))
            spans = sorted((float(panel.get('x')), float(panel.get('width')))
                           for index, panel in panels.items() if index < 3)
            self.assertTrue(all(x + w < spans[i + 1][0] for i, (x, w) in enumerate(spans[:-1])))

    def test_long_multiline_labels_and_xml_characters_remain_complete(self):
        template = {'title': '订单交付的关键问题 & Service reliability <baseline> ' * 4,
                    'categories': [{'name': '跨团队沟通及外部供应协作 ' * 4, 'causes': [
                        {'label': '需求澄清反复以及跨团队依赖等待造成关键路径持续变化 ' * 4,
                         'children': [{'label': 'OwnershipAndEscalationWithoutAnySpaces' * 5, 'children': []}]},
                        {'label': 'A & B <candidate> "not proven" ' * 5, 'children': []},
                    ]}]}
        for style in ('flagship', 'engineering'):
            for dark in (False, True):
                with self.subTest(style=style, dark=dark):
                    root = self.render_xml(serialize_template(template), style, dark)
                    self.assert_content(root, template, semantic=style == 'flagship')
                    self.assert_bounds(root)
                    if style == 'flagship':
                        for role in ('head', 'category-title', 'cause', 'subcause'):
                            self.assertTrue(any(len(list(group.iter('{http://www.w3.org/2000/svg}text'))) > 1
                                                for group in self.groups(root, role)), role)

    def test_empty_and_few_categories_keep_head_and_cards_inside_canvas(self):
        for code in ('fishbone\n  title 核心问题',
                     'fishbone\n  title 核心问题\n  人员',
                     'fishbone\n  title 核心问题\n  人员\n  设备',
                     'fishbone\n  title ' + '特别长的核心问题用于多行卡片验证' * 20):
            for style in ('flagship', 'engineering'):
                with self.subTest(code=code[:45], style=style):
                    root = self.render_xml(code, style)
                    self.assert_bounds(root)
                    if style == 'flagship':
                        self.assertEqual(len(self.groups(root, 'head')), 1)

    def test_dark_and_light_have_distinct_surfaces_and_legible_text(self):
        code = serialize_template(load_library()['templates'][0])
        light, dark = self.render_xml(code), self.render_xml(code, dark=True)
        ns = '{http://www.w3.org/2000/svg}'
        self.assertNotEqual(light.find(ns + 'rect').get('fill'), dark.find(ns + 'rect').get('fill'))
        def luminance(color):
            rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
            return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
        for root in (light, dark):
            background = luminance(root.find(ns + 'rect').get('fill'))
            for role, font_size in (('cause', '16'), ('subcause', '14')):
                for group in self.groups(root, role):
                    for text in group.iter(ns + 'text'):
                        self.assertEqual(text.get('font-size'), font_size)
                        ink = luminance(text.get('fill'))
                        self.assertGreater((max(ink, background) + 0.05) / (min(ink, background) + 0.05), 4.5)

    def test_image_presets_keep_selected_style_labels_and_bounds_in_both_themes(self):
        library = load_library()
        for style in ('blue-arc', 'color-nodes'):
            original = next(template for template in library['templates'] if template['id'] == style)
            for count in (1, 2, 5, 6, 7):
                template = copy.deepcopy(original)
                template['categories'] = template['categories'][:count]
                if count == 7:
                    template['categories'].append(copy.deepcopy(library['fragments'][0]['category']))
                for dark in (False, True):
                    with self.subTest(style=style, categories=count, dark=dark):
                        code = serialize_template(template)
                        root = self.render_xml(code, style, dark)
                        self.assertEqual(root.get('data-style'), style, 'Style silently fell back to another renderer')
                        self.assert_content(root, template)
                        self.assert_bounds(root)
                        titles = self.groups(root, 'category-title')
                        self.assertEqual(len(titles), len(template['categories']))
                        if style == 'blue-arc':
                            self.assertEqual(len(self.groups(root, 'arc-bone')), len(titles))
                            self.assertFalse(self.groups(root, 'colored-bone'))
                        else:
                            self.assertEqual(len(self.groups(root, 'colored-bone')), len(titles))
                            # Top/bottom categories in each column share a spine node.
                            self.assertEqual(len(self.groups(root, 'spine-node')), math.ceil(len(titles) / 2))
                            head = self.groups(root, 'head-shape')
                            self.assertEqual(len(head), 1)
                            self.assertEqual(head[0].tag, '{http://www.w3.org/2000/svg}circle')
                        if count == 6:
                            _, _, width, height = map(float, root.get('viewBox').split())
                            self.assertLess(width / height, 2.8)
                            by_index = {int(group.get('data-index')): next(iter(group)) for group in titles}
                            for index in range(3):
                                self.assertEqual(by_index[index].get('x'), by_index[index + 3].get('x'))

    def test_image_presets_wrap_long_chinese_and_english_without_losing_text(self):
        for style in ('blue-arc', 'color-nodes'):
            template = copy.deepcopy(next(template for template in load_library()['templates'] if template['id'] == style))
            template['title'] = '长期服务质量与交付体验的核心问题 ' * 5
            template['categories'][0]['name'] = '跨团队依赖与供应协作问题 ' * 4
            template['categories'][0]['causes'][0] = {
                'label': 'Process ownership & escalation <candidate> ' * 7,
                'children': [{'label': 'VeryLongUnbrokenEnglishEvidenceLabel' * 5, 'children': []}],
            }
            for dark in (False, True):
                with self.subTest(style=style, dark=dark):
                    root = self.render_xml(serialize_template(template), style, dark)
                    self.assert_content(root, template)
                    self.assert_bounds(root)
                    cause = next(group for group in self.groups(root, 'cause')
                                 if 'Process ownership' in group.get('data-label', ''))
                    self.assertGreater(len(list(cause.iter('{http://www.w3.org/2000/svg}text'))), 1)

    def test_native_depth_is_explicit(self):
        self.run_js("""
assert.throws(() => renderer.parse('fishbone\\n  分类\\n    原因\\n      细因\\n        不可静默丢弃'), /第 5 行.*三级/);
assert.throws(() => renderer.render('fishbone\\n  分类\\n    原因\\n      细因\\n        不可静默丢弃'), /三级/);
""")


if __name__ == '__main__':
    unittest.main()
