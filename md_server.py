"""
Mermaid Markdown 实时预览与智能化全功能 HTTP 服务。

支持：
- ThreadingHTTPServer 多线程高并发支持
- 本地文件浏览、安全读写与外部修改轮询监听
- Mermaid 语法检查与一键自动修复
- AI 驱动的流程图自动生成、坏图修复与优化
- CLI 命令行直接打开文件预览

启动示例：
  python md_server.py
  python md_server.py ./docs/flow.md
  python md_server.py --port 8888 --host 127.0.0.1
"""

import argparse
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config as cfg_module
from ai_provider import AIProvider, AIProviderError
from file_service import FileService, FileServiceError
from md_parser import extract_mermaid_blocks, md_to_html
from mermaid_lint import fix_markdown, lint_markdown

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'

# 全局单例与初始状态
GLOBAL_CFG = cfg_module.load()
FILE_SERVICE = FileService(GLOBAL_CFG.get('file', {}).get('allowed_roots') or [str(ROOT)])
CLI_OPEN_FILE: str = ''


def get_ai_provider() -> AIProvider:
    cfg = cfg_module.load()
    return AIProvider(cfg.get('ai', {}))


class MermaidHandler(BaseHTTPRequestHandler):
    """处理静态文件分发与 RESTful API 路由。"""

    def log_message(self, format, *args):
        # 保持控制台日志清晰简短
        sys.stdout.write(f'[{self.log_date_time_string()}] {args[0]}\n')

    def _get_cors_origin(self) -> str | None:
        """安全 CORS 控制：仅对 localhost / 127.0.0.1 本地回环来源反射 Origin，杜绝 * 通配符。"""
        origin = self.headers.get('Origin', '')
        if not origin:
            return None
        parsed = urlparse(origin)
        if parsed.hostname in ('localhost', '127.0.0.1'):
            return origin
        return None

    def _send_json(self, data: dict, status: int = 200):
        resp = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(resp)))
        cors_origin = self._get_cors_origin()
        if cors_origin:
            self.send_header('Access-Control-Allow-Origin', cors_origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        self.wfile.write(resp)

    def _read_json_body(self) -> dict:
        content_length = int(self.headers.get('Content-Length', 0))
        if content_length == 0:
            return {}
        raw_bytes = self.rfile.read(content_length)
        try:
            raw = raw_bytes.decode('utf-8')
        except UnicodeDecodeError:
            try:
                raw = raw_bytes.decode('gbk')
            except UnicodeDecodeError:
                raw = raw_bytes.decode('utf-8', errors='replace')
        try:
            return json.loads(raw)
        except Exception as e:
            raise ValueError(f'无效的 JSON 请求体: {e}')

    def do_OPTIONS(self):
        """支持 CORS 预检请求（收紧为本地来源）。"""
        self.send_response(200)
        cors_origin = self._get_cors_origin()
        if cors_origin:
            self.send_header('Access-Control-Allow-Origin', cors_origin)
            self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_HEAD(self):
        """支持 HEAD 请求探测。"""
        self.do_GET()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # 首页
        if path in ('/', ''):
            self._serve_static('index.html', 'text/html; charset=utf-8')
            return

        # 初始环境数据（包含 CLI 传入的文件路径）
        if path == '/api/initial':
            cfg = cfg_module.load()
            self._send_json({
                'cli_file': CLI_OPEN_FILE,
                'allowed_roots': [str(r) for r in FILE_SERVICE.allowed_roots],
                'recent': cfg.get('recent', []),
            })
            return

        # 文件读取
        if path == '/api/file':
            target_path = query.get('path', [''])[0]
            try:
                res = FILE_SERVICE.read_file(target_path)
                # 读取成功记录最近打开
                cfg = cfg_module.load()
                cfg_module.update_recent(cfg, res['path'])
                cfg_module.save(cfg)
                self._send_json(res)
            except FileServiceError as e:
                self._send_json({'error': str(e)}, status=e.code)
            return

        # 文件状态查询（轮询外改）
        if path == '/api/file/stat':
            target_path = query.get('path', [''])[0]
            try:
                res = FILE_SERVICE.stat_file(target_path)
                self._send_json(res)
            except FileServiceError as e:
                self._send_json({'error': str(e), 'exists': False}, status=e.code)
            return

        # 目录浏览
        if path == '/api/browse':
            target_path = query.get('path', [None])[0]
            try:
                res = FILE_SERVICE.browse_dir(target_path)
                self._send_json(res)
            except FileServiceError as e:
                self._send_json({'error': str(e)}, status=e.code)
            return

        # 获取配置（脱敏返回）
        if path == '/api/config':
            cfg = cfg_module.load()
            safe_cfg = {
                'ai': {
                    'base_url': cfg['ai']['base_url'],
                    'model': cfg['ai']['model'],
                    'temperature': cfg['ai']['temperature'],
                    'timeout_s': cfg['ai']['timeout_s'],
                    'proxy': cfg['ai']['proxy'],
                    'has_key': bool(cfg['ai']['api_key']),
                },
                'file': cfg['file'],
                'server': cfg['server'],
                'recent': cfg.get('recent', []),
            }
            self._send_json(safe_cfg)
            return

        # 最近文件
        if path == '/api/recent':
            cfg = cfg_module.load()
            self._send_json({'recent': cfg.get('recent', [])})
            return

        # 静态资源请求（严格路径校验，防范 .. 穿越）
        try:
            static_file = (STATIC / path.lstrip('/')).resolve()
            if static_file.is_file() and static_file.is_relative_to(STATIC.resolve()):
                mime, _ = mimetypes.guess_type(str(static_file))
                mime = mime or 'application/octet-stream'
                self._serve_static(static_file, mime)
                return
        except Exception:
            pass

        self.send_error(404, 'Not Found')

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except ValueError as e:
            self._send_json({'error': str(e)}, status=400)
            return

        # 渲染预览
        if path == '/render':
            md_text = body.get('markdown', '')
            try:
                html = md_to_html(md_text)
                blocks = extract_mermaid_blocks(md_text)
                self._send_json({'html': html, 'mermaid_count': len(blocks)})
            except Exception as e:
                self._send_json({'error': f'Markdown 解析错误: {e}'}, status=500)
            return

        # 文件写入
        if path == '/api/file':
            target_path = body.get('path', '')
            content = body.get('content', '')
            base_mtime = body.get('base_mtime')
            try:
                res = FILE_SERVICE.write_file(target_path, content, base_mtime)
                if res.get('ok'):
                    cfg = cfg_module.load()
                    cfg_module.update_recent(cfg, res['path'])
                    cfg_module.save(cfg)
                self._send_json(res)
            except FileServiceError as e:
                self._send_json({'error': str(e)}, status=e.code)
            return

        # 语法检查与一键修复
        if path == '/api/lint':
            md_text = body.get('markdown', '')
            do_fix = bool(body.get('fix', False))
            try:
                blocks_lint = lint_markdown(md_text)
                resp_data = {'blocks': blocks_lint}
                if do_fix:
                    fixed_md, applied_summary = fix_markdown(md_text)
                    resp_data['fixed_markdown'] = fixed_md
                    resp_data['applied'] = applied_summary
                    resp_data['after_blocks'] = lint_markdown(fixed_md)
                self._send_json(resp_data)
            except Exception as e:
                self._send_json({'error': f'检查语法时发生错误: {e}'}, status=500)
            return

        # AI 生成 / 自动修复 / 结构优化
        if path == '/api/generate':
            action = body.get('action', 'generate')
            instruction = body.get('instruction', '')
            diagram_type = body.get('diagram_type', 'auto')
            current_code = body.get('current_code', '')
            error_context = body.get('error_context', '')

            provider = get_ai_provider()
            try:
                res = provider.generate(
                    action=action,
                    instruction=instruction,
                    diagram_type=diagram_type,
                    current_code=current_code,
                    error_context=error_context,
                )
                self._send_json(res)
            except AIProviderError as e:
                self._send_json({'error': str(e)}, status=e.status_code)
            except Exception as e:
                self._send_json({'error': f'AI 生成失败: {e}'}, status=500)
            return

        # AI 连接测试
        if path == '/api/test_ai':
            provider = get_ai_provider()
            try:
                res = provider.test_connection()
                self._send_json(res)
            except AIProviderError as e:
                self._send_json({'error': str(e)}, status=e.status_code)
            except Exception as e:
                self._send_json({'error': f'连接测试异常: {e}'}, status=500)
            return

        # 更新配置
        if path == '/api/config':
            cfg = cfg_module.load()
            if 'ai' in body and isinstance(body['ai'], dict):
                ai_data = body['ai']
                for k in ('base_url', 'model', 'temperature', 'timeout_s', 'proxy'):
                    if k in ai_data:
                        cfg['ai'][k] = ai_data[k]
                # api_key 仅在非空时覆盖，避免被空字符串清除原有 Key
                if ai_data.get('api_key'):
                    cfg['ai']['api_key'] = ai_data['api_key']

            if 'file' in body and isinstance(body['file'], dict):
                if 'allowed_roots' in body['file']:
                    cfg['file']['allowed_roots'] = body['file']['allowed_roots']
                    FILE_SERVICE.set_allowed_roots(cfg['file']['allowed_roots'] or [str(ROOT)])

            cfg_module.save(cfg)
            self._send_json({'ok': True, 'message': '配置已保存'})
            return

        # 添加最近打开记录
        if path == '/api/recent':
            recent_path = body.get('path', '')
            if recent_path:
                cfg = cfg_module.load()
                cfg_module.update_recent(cfg, recent_path)
                cfg_module.save(cfg)
            self._send_json({'ok': True})
            return

        self.send_error(404, 'Not Found')

    def _serve_static(self, filepath_or_name: Path | str, mime: str):
        filepath = filepath_or_name if isinstance(filepath_or_name, Path) else STATIC / filepath_or_name
        try:
            with open(filepath, 'rb') as f:
                content = f.read()
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
            self.end_headers()
            self.wfile.write(content)
        except FileNotFoundError:
            self.send_error(404, 'File Not Found')


def parse_args():
    parser = argparse.ArgumentParser(description='Mermaid Markdown 实时预览与智能辅助服务')
    parser.add_argument('file', nargs='?', default=None, help='要直接打开并监视预览的本地 .md 或 .mmd 文件路径')
    parser.add_argument('--port', type=int, default=None, help='指定服务监听端口（默认优先从 config.json 读取，兜底 8765）')
    parser.add_argument('--host', type=str, default=None, help='指定服务监听 IP（默认优先从 config.json 读取，兜底 127.0.0.1）')
    return parser.parse_args()


def main():
    global CLI_OPEN_FILE
    args = parse_args()

    cfg = cfg_module.load()
    host = args.host or cfg.get('server', {}).get('host', '127.0.0.1')
    port = args.port or cfg.get('server', {}).get('port', 8765)

    # 处理允许目录列表：确保包含项目根目录及传入文件所在目录
    roots = cfg.get('file', {}).get('allowed_roots', [])
    if not roots:
        roots = [str(ROOT)]

    if args.file:
        raw_file = Path(args.file).resolve()
        if raw_file.exists():
            CLI_OPEN_FILE = str(raw_file)
            file_dir = str(raw_file.parent)
            if file_dir not in roots:
                roots.append(file_dir)
            cfg_module.update_recent(cfg, CLI_OPEN_FILE)
            cfg_module.save(cfg)
            print(f'  [CLI] 目标文件: {CLI_OPEN_FILE}')
        else:
            print(f'  [CLI 警告] 指定的文件不存在: {args.file}')

    FILE_SERVICE.set_allowed_roots(roots)

    server = ThreadingHTTPServer((host, port), MermaidHandler)
    server.daemon_threads = True
    url_host = 'localhost' if host in ('127.0.0.1', '0.0.0.0') else host
    print('\n========================================')
    print('  📊 Mermaid Markdown Preview & AI')
    print(f'  → http://{url_host}:{port}')
    print(f'  → 安全白名单目录: {len(FILE_SERVICE.allowed_roots)} 个')
    print('========================================\n')

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n  服务已停止。')
        server.server_close()


if __name__ == '__main__':
    main()
