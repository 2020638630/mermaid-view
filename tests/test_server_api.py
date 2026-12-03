"""
md_server HTTP API 集成单元测试（包含路径穿越防护与 CORS 策略测试）。
"""

import json
import copy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import config as cfg_module
from md_server import MermaidHandler, FILE_SERVICE, ROOT, serve_browser_http


class TestServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.config_path = Path(cls.temp_dir.name) / 'config.json'
        cfg_module.save(copy.deepcopy(cfg_module.DEFAULTS), cls.config_path)
        load, update = cfg_module.load, cfg_module.update_config
        cls.patches = [
            patch.object(cfg_module, 'load', lambda path=None: load(cls.config_path)),
            patch.object(cfg_module, 'update_config', lambda fn, path=None: update(fn, cls.config_path)),
            patch.object(MermaidHandler, 'log_message', lambda *args: None),
        ]
        for p in cls.patches:
            p.start()
        cls.original_roots = list(FILE_SERVICE.allowed_roots)
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), MermaidHandler)
        cls.port = cls.server.server_port
        cls.server.daemon_threads = True
        FILE_SERVICE.set_allowed_roots([cls.temp_dir.name])
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        FILE_SERVICE.set_allowed_roots([str(p) for p in cls.original_roots])
        for p in reversed(cls.patches):
            p.stop()
        cls.temp_dir.cleanup()

    def _post_json(self, path: str, data: dict, headers: dict | None = None):
        url = f'http://127.0.0.1:{self.port}{path}'
        req_headers = {'Content-Type': 'application/json'}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode('utf-8'),
            headers=req_headers,
            method='POST',
        )
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8')), resp.headers

    def _get(self, path: str, headers: dict | None = None):
        url = f'http://127.0.0.1:{self.port}{path}'
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read(), resp.headers

    def test_render_endpoint(self):
        status, data, _ = self._post_json('/render', {'markdown': '# 测试\n```mermaid\nflowchart TD\n    A-->B\n```'})
        self.assertEqual(status, 200)
        self.assertIn('<pre class="mermaid">', data['html'])
        self.assertEqual(data['mermaid_count'], 1)

    def test_lint_endpoint(self):
        status, data, _ = self._post_json('/api/lint', {
            'markdown': '```mermaid\n# 这是注释\nA ——> B\n```',
            'fix': True
        })
        self.assertEqual(status, 200)
        self.assertIn('fixed_markdown', data)
        self.assertIn('%% 这是注释', data['fixed_markdown'])

    def test_config_endpoint_masking(self):
        status, raw_bytes, _ = self._get('/api/config')
        data = json.loads(raw_bytes.decode('utf-8'))
        self.assertEqual(status, 200)
        self.assertIn('has_key', data['ai'])
        self.assertNotIn('api_key', data['ai'])

    def test_head_request_no_body(self):
        url = f'http://127.0.0.1:{self.port}/api/config'
        req = urllib.request.Request(url, method='HEAD')
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), b'')  # HEAD 遵循 HTTP 语义，不得返回响应体
            self.assertIn('Content-Length', resp.headers)
            self.assertTrue(int(resp.headers['Content-Length']) > 0)

    def test_static_path_traversal_blocked(self):
        # 尝试通过 GET /../config.json 越界下载敏感配置文件
        url = f'http://127.0.0.1:{self.port}/../config.json'
        req = urllib.request.Request(url)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 404)

    def test_cors_policy_rejects_external_origin(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post_json('/api/config', {'ai': {'model': 'evil'}}, headers={'Origin': 'http://evil.com'})
        self.assertEqual(ctx.exception.code, 403)
        self.assertNotEqual(cfg_module.load()['ai']['model'], 'evil')

    def test_cors_policy_allows_local_origin(self):
        origin = f'http://127.0.0.1:{self.port}'
        status, _, headers = self._post_json('/render', {'markdown': 'hello'}, headers={'Origin': origin})
        self.assertEqual(headers.get('Access-Control-Allow-Origin'), origin)

    def test_other_local_port_and_rebinding_host_rejected(self):
        for headers in ({'Origin': 'http://localhost:3000'}, {'Host': f'evil.example:{self.port}'}, {'Origin': 'null'}):
            with self.subTest(headers=headers), self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post_json('/api/config', {}, headers=headers)
            self.assertEqual(ctx.exception.code, 403)

    def test_invalid_request_body_does_not_disconnect_or_truncate_file(self):
        target = Path(self.temp_dir.name) / 'keep.md'
        target.write_text('keep', encoding='utf-8')
        for data in ([], {'markdown': None}, {'path': str(target), 'content': []}):
            with self.subTest(data=data), self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post_json('/api/file', data)
            self.assertEqual(ctx.exception.code, 400)
            self.assertEqual(target.read_text(encoding='utf-8'), 'keep')

    def test_text_plain_write_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post_json('/api/config', {}, {'Content-Type': 'text/plain'})
        self.assertEqual(ctx.exception.code, 400)

    def test_config_save_and_masking_preserves_key(self):
        status, data, _ = self._post_json('/api/config', {'ai': {'model': 'test-model', 'api_key': 'unit-test-key'}})
        self.assertEqual(status, 200)
        self.assertTrue(data['ok'])
        self._post_json('/api/config', {'ai': {'model': 'another-model', 'api_key': ''}})
        self.assertEqual(cfg_module.load()['ai']['api_key'], 'unit-test-key')
        _, raw, _ = self._get('/api/config')
        self.assertNotIn(b'unit-test-key', raw)
        self.assertEqual(json.loads(raw)['ai']['model'], 'another-model')

    def test_invalid_config_update_is_atomic(self):
        before = cfg_module.load()
        for body in ({'ai': []}, {'ai': {'model': [], 'api_key': 'bad'}},
                     {'file': {'allowed_roots': 'C:/'}}, {'ai': {'temperature': float('nan')}}):
            with self.subTest(body=body), self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post_json('/api/config', body)
            self.assertEqual(ctx.exception.code, 400)
            self.assertEqual(cfg_module.load(), before)

    def test_file_save_as_conflict_uses_http_409(self):
        target = Path(self.temp_dir.name) / 'existing.md'
        target.write_text('original', encoding='utf-8')
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post_json('/api/file', {'path': str(target), 'content': 'replacement'})
        self.assertEqual(ctx.exception.code, 409)
        self.assertTrue(json.loads(ctx.exception.read())['conflict'])
        self.assertEqual(target.read_text(encoding='utf-8'), 'original')


class TestServerLifecycle(unittest.TestCase):
    def test_desktop_fallback_reuses_http_loop(self):
        server = Mock()
        thread = server._desktop_server_thread
        thread.is_alive.side_effect = [True, True, False]
        serve_browser_http(server)
        thread.join.assert_called_once_with(timeout=0.25)
        server.serve_forever.assert_not_called()

    def test_browser_starts_http_when_no_desktop_thread_exists(self):
        class Server:
            serve_forever = Mock()
        server = Server()
        serve_browser_http(server)
        server.serve_forever.assert_called_once()


if __name__ == '__main__':
    unittest.main()
