"""
Markdown + Mermaid 实时预览 HTTP 服务。

启动：python md_server.py
访问：http://localhost:8765
"""

import json
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

from md_parser import md_to_html

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'
PORT = 8765


class MermaidHandler(BaseHTTPRequestHandler):
    """处理 GET（页面）和 POST（渲染）请求。"""

    def log_message(self, format, *args):
        """简化日志输出。"""
        sys.stdout.write(f'[{self.log_date_time_string()}] {args[0]}\n')

    def do_GET(self):
        path = urlparse(self.path).path

        # 首页
        if path == '/' or path == '':
            self._serve_static('index.html', 'text/html; charset=utf-8')
            return

        # 静态文件
        static_file = STATIC / path.lstrip('/')
        if static_file.exists() and static_file.is_relative_to(STATIC):
            import mimetypes
            mime, _ = mimetypes.guess_type(str(static_file))
            mime = mime or 'application/octet-stream'
            self._serve_static(path.lstrip('/'), mime)
            return

        self.send_error(404, 'Not Found')

    def do_POST(self):
        path = urlparse(self.path).path

        if path == '/render':
            content_length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(content_length).decode('utf-8')
            try:
                data = json.loads(body)
                md_text = data.get('markdown', '')
                html = md_to_html(md_text)
                result = {'html': html}
            except Exception as e:
                result = {'error': str(e)}

            resp = json.dumps(result, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
            return

        self.send_error(404, 'Not Found')

    def _serve_static(self, filename: str, mime: str):
        filepath = STATIC / filename
        try:
            with open(filepath, 'rb') as f:
                content = f.read()
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(content)))
            # 禁用缓存，便于开发
            self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
            self.end_headers()
            self.wfile.write(content)
        except FileNotFoundError:
            self.send_error(404, 'File Not Found')


def main():
    server = HTTPServer(('0.0.0.0', PORT), MermaidHandler)
    print(f'\n  Mermaid Markdown Preview')
    print(f'  → http://localhost:{PORT}\n')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n  Shutting down...')
        server.server_close()


if __name__ == '__main__':
    main()
