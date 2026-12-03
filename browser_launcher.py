"""Standard-library-only entry point for the browser source distribution."""
import argparse
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 10)


def server_arguments(argv=None):
    parser = argparse.ArgumentParser(description='Mermaid Studio 浏览器源码版')
    parser.add_argument('file', nargs='?', help='可将 Markdown / Mermaid 文件拖到启动脚本上')
    parser.add_argument('--port', type=int, default=8765, help='本机端口，默认 8765')
    parser.add_argument('--no-browser', action='store_true', help='启动服务但不自动打开浏览器')
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65526:
        parser.error('端口必须在 1 至 65526 之间')
    result = ['--browser', '--host', '127.0.0.1', '--port', str(args.port)]
    if args.no_browser:
        result.append('--no-browser')
    if args.file:
        # Resolve before switching the working directory, so command-line paths
        # remain relative to the caller rather than the application directory.
        target = Path(args.file).resolve()
        if not target.is_file():
            parser.error('要打开的文件不存在，请确认已经完整解压分享包')
        if target.suffix.lower() not in {'.md', '.markdown', '.mmd', '.txt'}:
            parser.error('仅支持 .md / .markdown / .mmd / .txt 文件')
        result.append(str(target))
    return result


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    if sys.version_info < MIN_PYTHON:
        print('需要 Python 3.10 或以上版本，请查看「先看这里.txt」。')
        return 1
    arguments = server_arguments(argv)
    os.chdir(ROOT)
    # -I deliberately excludes the script folder; add only our own source folder.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.dont_write_bytecode = True
    try:
        # Use a unique temporary file so a real user file can never be replaced.
        import tempfile
        with tempfile.TemporaryFile(dir=ROOT):
            pass
        print('正在启动 Mermaid Studio 浏览器版…', flush=True)
        print('浏览器会自动打开；请保留这个窗口，关闭它即可停止服务。', flush=True)
        print('未自动打开时，请复制下方“本地访问”地址到浏览器。', flush=True)
        print('本模式不需要 pip 安装，也不启用桌面悬浮球。\n', flush=True)
        import md_server
        previous_argv = sys.argv
        try:
            sys.argv = ['md_server.py', *arguments]
            md_server.main()
        finally:
            sys.argv = previous_argv
        return 0
    except PermissionError:
        print('当前目录无法写入。请完整解压到“文档”或其他可写目录后重试。', flush=True)
        return 1
    except Exception:
        print('启动失败，请把下面的错误信息发给提供这个包的人：', flush=True)
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
