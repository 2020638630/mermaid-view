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
import ipaddress
import json
import math
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

# Windows 控制台输出 UTF-8 自愈与防乱码/防崩溃保护
if sys.platform == 'win32':
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        if hasattr(sys.stderr, 'reconfigure'):
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import config as cfg_module
from ai_provider import AIProvider, AIProviderError
from fishbone_templates import get_template
from file_service import FileService, FileServiceError
from md_parser import extract_mermaid_blocks, md_to_html
from mermaid_lint import fix_markdown, lint_markdown

# 静态资产与用户数据路径（适配 PyInstaller _MEIPASS 冻结环境）
ROOT = cfg_module.ASSETS_DIR
STATIC = cfg_module.ASSETS_DIR / 'static'
USER_DATA_DIR = cfg_module.USER_DATA_DIR

# 全局单例与初始状态
GLOBAL_CFG = cfg_module.load()
_initial_roots = GLOBAL_CFG.get('file', {}).get('allowed_roots') or [str(ROOT)]
if str(USER_DATA_DIR) not in _initial_roots:
    _initial_roots.append(str(USER_DATA_DIR))
FILE_SERVICE = FileService(_initial_roots)
CLI_OPEN_FILE: str = ''


def log_startup(message: str):
    """Keep desktop failure reasons available for windowed executables."""
    if getattr(sys, 'frozen', False):
        try:
            with (USER_DATA_DIR / 'startup.log').open('a', encoding='utf-8') as log:
                log.write(message + '\n')
        except OSError:
            pass


def get_ai_provider() -> AIProvider:
    cfg = cfg_module.load()
    return AIProvider(cfg.get('ai', {}))


class MermaidHandler(BaseHTTPRequestHandler):
    """处理静态文件分发与 RESTful API 路由。"""
    timeout = 5

    def log_message(self, format, *args):
        # 保持控制台日志清晰简短，捕获潜在编码异常
        try:
            with open(USER_DATA_DIR / 'server_access.log', 'a', encoding='utf-8') as f:
                f.write(f'[{self.log_date_time_string()}] {args[0]}\n')
        except Exception:
            pass

    def _trusted_host(self, value: str) -> bool:
        try:
            parsed = urlparse('http://' + value)
            if parsed.port != self.server.server_port or parsed.username or parsed.password:
                return False
            host = parsed.hostname
            bound_host = self.server.server_address[0]
            if host in {'localhost', '127.0.0.1', '::1', bound_host}:
                return True
            if bound_host in ('0.0.0.0', '::'):
                ipaddress.ip_address(host)
                return True
        except (ValueError, TypeError):
            pass
        return False

    def _get_cors_origin(self) -> str | None:
        origin = self.headers.get('Origin', '')
        try:
            parsed = urlparse(origin)
            if (parsed.scheme == 'http' and not parsed.path and not parsed.query
                    and not parsed.fragment and self._trusted_host(parsed.netloc)
                    and parsed.netloc.lower() == self.headers.get('Host', '').lower()):
                return origin
        except ValueError:
            pass
        return None

    def _validate_browser_request(self) -> bool:
        # CORS 响应头本身不会阻止跨站写入；执行任何 API 前先拒绝外站来源和 DNS 重绑定。
        if (not self._trusted_host(self.headers.get('Host', ''))
                or (self.headers.get('Origin') is not None and not self._get_cors_origin())):
            # Drain a bounded body so closing the connection does not reset the
            # socket before the browser can receive the rejection on Windows.
            try:
                length = int(self.headers.get('Content-Length', 0))
                if 0 < length <= 4 * 1024 * 1024:
                    self.rfile.read(length)
            except (ValueError, OSError):
                pass
            self._send_json({'error': '不允许来自其他站点的请求'}, status=403)
            return False
        return True

    def _send_json(self, data: dict, status: int = 200):
        resp = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(resp)))
        self.send_header('Connection', 'close')
        cors_origin = self._get_cors_origin()
        if cors_origin:
            self.send_header('Access-Control-Allow-Origin', cors_origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(resp)
        self.close_connection = True

    def _read_json_body(self) -> dict:
        content_length = int(self.headers.get('Content-Length', 0))
        if content_length < 0 or content_length > 4 * 1024 * 1024:
            raise ValueError('请求体大小必须在 0 至 4 MB 之间')
        if content_length == 0:
            return {}
        raw_bytes = self.rfile.read(content_length)
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('请求必须使用 application/json')
        try:
            raw = raw_bytes.decode('utf-8')
        except UnicodeDecodeError:
            try:
                raw = raw_bytes.decode('gbk')
            except UnicodeDecodeError:
                raw = raw_bytes.decode('utf-8', errors='replace')
        try:
            body = json.loads(raw)
        except Exception as e:
            raise ValueError(f'无效的 JSON 请求体: {e}')
        if not isinstance(body, dict):
            raise ValueError('JSON 请求体必须是对象')
        for key in ('markdown', 'path', 'content', 'action', 'instruction',
                    'diagram_type', 'current_code', 'error_context', 'fishbone_template_id'):
            if key in body and not isinstance(body[key], str):
                raise ValueError(f'{key} 必须是字符串')
        for key in ('force', 'fix'):
            if key in body and not isinstance(body[key], bool):
                raise ValueError(f'{key} 必须是布尔值')
        return body

    def do_OPTIONS(self):
        """支持 CORS 预检请求（收紧为本地来源）。"""
        if not self._validate_browser_request():
            return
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
        if not self._validate_browser_request():
            return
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
                # 读取成功原子记录最近打开
                cfg_module.record_recent(res['path'])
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
        if not self._validate_browser_request():
            return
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
                self._send_json({'html': html, 'mermaid_count': len(blocks), 'blocks': blocks})
            except Exception as e:
                self._send_json({'error': f'Markdown 解析错误: {e}'}, status=500)
            return

        # 文件写入
        if path == '/api/file':
            target_path = body.get('path', '')
            content = body.get('content', '')
            base_mtime = body.get('base_mtime')
            force = bool(body.get('force', False))
            try:
                res = FILE_SERVICE.write_file(target_path, content, base_mtime, force=force)
                if res.get('ok'):
                    cfg_module.record_recent(res['path'])
                self._send_json(res, status=409 if res.get('conflict') else 200)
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
            fishbone_template_id = body.get('fishbone_template_id', '')
            if fishbone_template_id:
                try:
                    get_template(fishbone_template_id)
                except ValueError as e:
                    self._send_json({'error': str(e)}, status=400)
                    return

            provider = get_ai_provider()
            try:
                res = provider.generate(
                    action=action,
                    instruction=instruction,
                    diagram_type=diagram_type,
                    current_code=current_code,
                    error_context=error_context,
                    fishbone_template_id=fishbone_template_id,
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
            try:
                self._validate_config_update(body)
            except ValueError as e:
                self._send_json({'error': str(e)}, status=400)
                return
            def _update_cfg(c: dict[str, Any]):
                if 'ai' in body and isinstance(body['ai'], dict):
                    ai_data = body['ai']
                    for k in ('base_url', 'model', 'temperature', 'timeout_s', 'proxy'):
                        if k in ai_data:
                            c['ai'][k] = ai_data[k]
                    # api_key 仅在非空时覆盖，避免被空字符串清除原有 Key
                    if ai_data.get('api_key'):
                        c['ai']['api_key'] = ai_data['api_key']

                if 'file' in body and isinstance(body['file'], dict):
                    if 'allowed_roots' in body['file']:
                        c['file']['allowed_roots'] = body['file']['allowed_roots']

            try:
                updated = cfg_module.update_config(_update_cfg)
            except OSError:
                self._send_json({'error': '配置写入失败，请检查目录写入权限'}, status=500)
                return
            if 'file' in body:
                FILE_SERVICE.set_allowed_roots(updated['file']['allowed_roots'] or [str(USER_DATA_DIR)])
            self._send_json({'ok': True, 'message': '配置已保存'})
            return

        # 添加最近打开记录
        if path == '/api/recent':
            recent_path = body.get('path', '')
            if recent_path:
                cfg_module.record_recent(recent_path)
            self._send_json({'ok': True})
            return

        self.send_error(404, 'Not Found')

    @staticmethod
    def _validate_config_update(body: dict):
        for section in ('ai', 'file'):
            if section in body and not isinstance(body[section], dict):
                raise ValueError(f'{section} 必须是对象')
        ai = body.get('ai', {})
        for key in ('base_url', 'model', 'api_key', 'proxy'):
            if key in ai and not isinstance(ai[key], str):
                raise ValueError(f'ai.{key} 必须是字符串')
        if ai.get('base_url'):
            url = urlparse(ai['base_url'])
            if url.scheme not in ('http', 'https') or not url.hostname:
                raise ValueError('AI 服务地址必须是 HTTP 或 HTTPS 地址')
        for key, low, high in (('temperature', 0, 2), ('timeout_s', 1, 300)):
            if key in ai:
                value = ai[key]
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not low <= value <= high):
                    raise ValueError(f'ai.{key} 必须在 {low} 至 {high} 之间')
        roots = body.get('file', {}).get('allowed_roots', [])
        if not isinstance(roots, list) or any(not isinstance(r, str) for r in roots):
            raise ValueError('allowed_roots 必须是路径字符串数组')

    def _serve_static(self, filepath_or_name: Path | str, mime: str):
        filepath = filepath_or_name if isinstance(filepath_or_name, Path) else STATIC / filepath_or_name
        try:
            with open(filepath, 'rb') as f:
                content = f.read()
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
            self.send_header('Connection', 'close')
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(content)
            self.close_connection = True
        except FileNotFoundError:
            self.send_error(404, 'File Not Found')


def parse_args():
    parser = argparse.ArgumentParser(description='Mermaid Markdown 实时预览与智能辅助服务')
    parser.add_argument('file', nargs='?', default=None, help='要直接打开并监视预览的本地 .md 或 .mmd 文件路径')
    parser.add_argument('--port', type=int, default=None, help='指定服务监听端口（默认优先从 config.json 读取，兜底 8765）')
    parser.add_argument('--host', type=str, default=None, help='指定服务监听 IP（默认优先从 config.json 读取，兜底 127.0.0.1）')
    parser.add_argument('--desktop', action='store_true', help='显式启用原生桌面双窗口模式（默认自动优先启用）')
    parser.add_argument('--browser', action='store_true', help='强制使用传统浏览器服务模式（跳过原生桌面客户端）')
    parser.add_argument('--mini', action='store_true', help='以桌面轻量贴边悬浮球模式启动')
    parser.add_argument('--no-browser', action='store_true', help='仅启动后台 HTTP 服务，不打开任何桌面窗口或浏览器')
    return parser.parse_args()


def create_server_with_fallback(host: str, initial_port: int, max_attempts: int = 10) -> tuple[ThreadingHTTPServer, int]:
    """尝试绑定端口；若被占用则顺延递增探测可用端口，避免直接闪退。"""
    current_port = initial_port
    for attempt in range(max_attempts):
        try:
            server = ThreadingHTTPServer((host, current_port), MermaidHandler)
            server.daemon_threads = True
            return server, current_port
        except OSError as e:
            if attempt < max_attempts - 1:
                print(f'  [提示] 端口 {current_port} 已被占用，正在尝试顺延端口 {current_port + 1}...')
                current_port += 1
            else:
                raise OSError(f'在 {host}:{initial_port}~{current_port} 范围内均未找到可用端口: {e}')
    raise OSError('未找到可用端口')


def serve_browser_http(server):
    """Reuse an HTTP loop that was started before desktop initialization failed."""
    thread = getattr(server, '_desktop_server_thread', None)
    if thread is not None and thread.is_alive():
        while thread.is_alive():
            thread.join(timeout=0.25)
    else:
        server.serve_forever()


def main():
    global CLI_OPEN_FILE
    args = parse_args()

    cfg = cfg_module.load()
    host = args.host or cfg.get('server', {}).get('host', '127.0.0.1')
    initial_port = args.port or cfg.get('server', {}).get('port', 8765)

    # 处理允许目录列表：确保包含静态资源根、用户数据目录及传入文件所在目录
    roots = cfg.get('file', {}).get('allowed_roots', [])
    if not roots:
        roots = [str(ROOT)]
    if str(USER_DATA_DIR) not in roots:
        roots.append(str(USER_DATA_DIR))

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

    # 端口占用探测与自愈
    server, actual_port = create_server_with_fallback(host, initial_port)

    url_host = '127.0.0.1' if host in ('127.0.0.1', '0.0.0.0') else host
    target_url = f'http://{url_host}:{actual_port}'

    print('\n============================================================')
    print('  [Mermaid Studio] Markdown 实时预览与智能辅助工作台')
    print(f'  * 本地访问: {target_url}')
    if CLI_OPEN_FILE:
        print(f'  * 关联文件: {CLI_OPEN_FILE}')
    print(f'  * 安全白名单: {len(FILE_SERVICE.allowed_roots)} 个目录')
    print('  * 控制台提示: 按 Ctrl+C 即可安全退出服务')
    print('============================================================\n')

    # 模式调度与原生双窗口协同 (优先尝试原生桌面端，环境不支持或指定 --browser 时自动降级)
    if not args.browser and not args.no_browser:
        try:
            from app_desktop import launch_desktop_app, can_use_desktop_mode
            desktop_available, desktop_reason = can_use_desktop_mode()
            log_startup(f'Desktop available: {desktop_available}; {desktop_reason}')
            launched = launch_desktop_app(
                server=server,
                base_url=target_url,
                start_in_floating=args.mini,
            )
            if launched:
                return
        except Exception as e:
            log_startup(f'Desktop startup failed: {type(e).__name__}: {e}')
            print(f'  [桌面引擎启动异常] {e}，自动降级为浏览器服务模式')

    # 降级或指定浏览器服务模式：异步自动打开浏览器（除非显式指定 --no-browser）
    if not args.no_browser:
        def _open_browser(url: str):
            try:
                webbrowser.open(url)
            except Exception as e:
                print(f'  [提示] 自动唤起浏览器失败: {e}，请手动访问 {url}')

        timer = threading.Timer(0.8, _open_browser, args=(target_url,))
        timer.daemon = True
        timer.start()

    try:
        serve_browser_http(server)
    except KeyboardInterrupt:
        print('\n  服务已安全退出。')
    finally:
        thread = getattr(server, '_desktop_server_thread', None)
        if thread is not None and thread.is_alive():
            server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
