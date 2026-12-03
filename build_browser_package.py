"""Build the dependency-free browser source package from an explicit allowlist."""
import argparse
import copy
import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from config import DEFAULTS

ROOT = Path(__file__).resolve().parent
PACKAGE_NAME = 'MermaidStudio-Browser-Source'
PORTABLE_PACKAGE_NAME = 'MermaidStudio-Browser-Portable-Windows-x64'
PYTHON_VERSION = '3.13.17'
RUNTIME_FILENAME = f'python-{PYTHON_VERSION}-embed-amd64.zip'
RUNTIME_URL = f'https://www.python.org/ftp/python/{PYTHON_VERSION}/{RUNTIME_FILENAME}'
RUNTIME_SHA256 = '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'
SOURCE_FILES = (
    'browser_launcher.py', 'md_server.py', 'md_parser.py', 'mermaid_lint.py',
    'file_service.py', 'ai_provider.py', 'config.py', 'fishbone_templates.py',
    'static/index.html', 'static/style.css', 'static/app.js',
    'static/fishbone.js', 'static/fishbone_library.js', 'static/fishbone_templates.json', 'static/mermaid.min.js',
)
GENERATED_FILES = ('Start.bat', '双击启动.bat', '先看这里.txt',
                   '我的文档/示例.md', 'config.example.json', '文件清单.sha256')
MANIFEST_NAME = '文件清单.sha256'


def is_unchanged_package(package, expected):
    files = {}
    for item in package.rglob('*'):
        relative = item.relative_to(package).as_posix()
        if item.is_symlink() or item.resolve() != item:
            return False
        if not item.is_dir():
            if not item.is_file() or relative not in expected:
                return False
            files[relative] = item
    if not files:
        return True
    manifest = files.pop(MANIFEST_NAME, None)
    if manifest is None:
        return False
    try:
        recorded = {}
        for line in manifest.read_text(encoding='utf-8').splitlines():
            digest, name = line.split('  ', 1)
            if name in recorded:
                return False
            recorded[name] = digest
        return files.keys() == recorded.keys() and all(
            hashlib.sha256(item.read_bytes()).hexdigest() == recorded[name]
            for name, item in files.items()
        )
    except (OSError, ValueError):
        return False


def runtime_files(runtime_zip):
    runtime_zip = Path(runtime_zip)
    if hashlib.sha256(runtime_zip.read_bytes()).hexdigest() != RUNTIME_SHA256:
        raise ValueError('Python 运行环境校验失败，拒绝打包')
    with zipfile.ZipFile(runtime_zip) as bundle:
        names = bundle.namelist()
        # The pinned official distribution contains only flat, ordinary files.
        if (len(names) != len(set(names)) or any(
                not name or '/' in name or '\\' in name or ':' in name or name in ('.', '..')
                for name in names)):
            raise ValueError('Python 运行环境包含非法路径')
        required = {'python.exe', 'python313.dll', 'python313.zip', 'python313._pth', 'LICENSE.txt'}
        if not required.issubset(names):
            raise ValueError('Python 运行环境不完整')
        return {f'runtime/{name}': bundle.read(name) for name in names}


def download_runtime():
    cache = ROOT / 'build' / 'python-embed' / RUNTIME_FILENAME
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        partial = cache.with_suffix('.zip.part')
        try:
            with urllib.request.urlopen(RUNTIME_URL, timeout=60) as response, partial.open('wb') as target:
                shutil.copyfileobj(response, target)
            if hashlib.sha256(partial.read_bytes()).hexdigest() != RUNTIME_SHA256:
                raise ValueError('Python 官网下载文件校验失败')
            partial.replace(cache)
        finally:
            partial.unlink(missing_ok=True)
    runtime_files(cache)
    return cache


def build_package(output_dir=None, runtime_zip=None):
    binaries = runtime_files(runtime_zip) if runtime_zip else {}
    package_name = PORTABLE_PACKAGE_NAME if runtime_zip else PACKAGE_NAME
    output = Path(output_dir or ROOT / 'dist').resolve()
    output.mkdir(parents=True, exist_ok=True)
    package = output / package_name
    if package.is_symlink() or package.resolve() != package:
        raise ValueError('输出目录超出预期范围')
    if package.exists():
        # Never erase receiver state if someone has already used this folder.
        expected = set(SOURCE_FILES) | set(GENERATED_FILES)
        expected.update(binaries)
        if runtime_zip:
            expected.add('Python运行环境说明.txt')
        if not is_unchanged_package(package, expected):
            raise RuntimeError('输出目录已被使用，请保留原目录并用 --output-dir 选择另一个目录')
        shutil.rmtree(package)
    package.mkdir()
    included = []

    def write(name, content, encoding='utf-8'):
        target = package / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding=encoding)
        included.append(name)

    for name in SOURCE_FILES:
        target = package / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
        included.append(name)

    launcher = (ROOT / 'StartBrowser.bat').read_text(encoding='utf-8').replace('\r\n', '\n')
    # cmd.exe needs CRLF; the first ASCII lines switch to UTF-8 before Chinese text.
    for name in ('Start.bat', '双击启动.bat'):
        target = package / name
        target.write_bytes(launcher.replace('\n', '\r\n').encode('utf-8'))
        included.append(name)
    readme = 'BROWSER_PORTABLE_README.txt' if runtime_zip else 'BROWSER_SOURCE_README.txt'
    write('先看这里.txt', (ROOT / readme).read_text(encoding='utf-8'), 'utf-8-sig')
    write('我的文档/示例.md', (ROOT / 'demo.md').read_text(encoding='utf-8'))
    example = copy.deepcopy(DEFAULTS)
    example['ai']['api_key'] = ''
    example['file']['allowed_roots'] = []
    example['recent'] = []
    write('config.example.json', json.dumps(example, ensure_ascii=False, indent=2) + '\n')
    for name, content in binaries.items():
        target = package / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        included.append(name)
    if runtime_zip:
        write('Python运行环境说明.txt',
              f'官方 Python 嵌入式运行环境\n版本: {PYTHON_VERSION} Windows x64\n'
              f'来源: {RUNTIME_URL}\n官方 ZIP SHA-256: {RUNTIME_SHA256}\n\n'
              'runtime 目录中的文件均原样取自此官方 ZIP，未修改解释器、标准库或路径配置。\n'
              '许可与版权信息见 runtime/LICENSE.txt。\n', 'utf-8-sig')

    manifest = '\n'.join(f'{hashlib.sha256((package / name).read_bytes()).hexdigest()}  {name}'
                         for name in sorted(included)) + '\n'
    write(MANIFEST_NAME, manifest)
    archive = output / f'{package_name}.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(included):
            bundle.write(package / name, f'{package_name}/{name}')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='ascii')
    return package, archive


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description='构建 Mermaid Studio 浏览器源码分享包')
    parser.add_argument('--output-dir', type=Path, help='输出目录，默认 dist')
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument('--with-python', action='store_true', help='下载并内置官方 Windows x64 Python，生成免安装包')
    runtime.add_argument('--runtime-zip', type=Path, help='使用已经下载的官方 Python 嵌入式 ZIP')
    args = parser.parse_args()
    runtime_zip = args.runtime_zip or (download_runtime() if args.with_python else None)
    package, archive = build_package(args.output_dir, runtime_zip)
    print(f'源码目录: {package}')
    print(f'分享 ZIP: {archive} ({archive.stat().st_size / 1024 / 1024:.2f} MB)')
    print('接收者完整解压后双击“双击启动.bat”。' +
          ('已内置官方 Python，无需安装。' if runtime_zip else '首次使用需要安装 Python 3.10+。'))


if __name__ == '__main__':
    main()
