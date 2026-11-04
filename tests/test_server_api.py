"""
md_server HTTP API 集成单元测试（包含路径穿越防护与 CORS 策略测试）。
"""

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import config as cfg_module
from md_server import MermaidHandler, FILE_SERVICE, ROOT


class TestServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = 8798
        cls.server = ThreadingHTTPServer(('127.0.0.1', cls.port), MermaidHandler)
        cls.server.daemon_threads = True
        FILE_SERVICE.set_allowed_roots([str(ROOT)])
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.3)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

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
        # 外部恶意站点发起跨域请求，不得输出 Access-Control-Allow-Origin: * 或外部域名
        status, _, headers = self._post_json('/render', {'markdown': 'hello'}, headers={'Origin': 'http://evil.com'})
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_cors_policy_allows_local_origin(self):
        # 本地开发来源正常支持
        status, _, headers = self._post_json('/render', {'markdown': 'hello'}, headers={'Origin': 'http://localhost:3000'})
        self.assertEqual(headers.get('Access-Control-Allow-Origin'), 'http://localhost:3000')


if __name__ == '__main__':
    unittest.main()
