#!/usr/bin/env python3
"""
Mermaid Studio Windows 绿色便携包与可执行程序自动化打包脚本。

功能：
1. 环境预检（PyInstaller 与依赖检测）；
2. 历史产物安全清理（build/ 与 dist/）；
3. 规范化构建（支持 --onedir 文件夹绿色包 与 --onefile 单文件模式）；
4. 便携分发包组装（打包可执行程序、批处理脚本、右键关联脚本、说明文档、示例文件）；
5. 自动生成 ZIP 压缩分发归档包（dist/MermaidStudio-Windows-x64.zip）。

用法：
  python build_exe.py                 # 默认便携文件夹模式（启动秒开，推荐）
  python build_exe.py --mode onefile  # 单文件可执行程序模式
  python build_exe.py --clean         # 仅执行深度清理
"""

import argparse
import hashlib
from importlib.metadata import distribution
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

# Windows 控制台输出 UTF-8 自愈与防乱码/防崩溃保护
if sys.platform == 'win32':
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        if hasattr(sys.stderr, 'reconfigure'):
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / 'dist'
BUILD_DIR = ROOT / 'build'
ASSETS_DIR = ROOT / 'assets'
SPEC_FILE = ROOT / 'MermaidStudio.spec'
PACKAGE_NAME = 'MermaidStudio-Windows-x64'
DESKTOP_ASSETS = (
    'pythonnet/runtime/Python.Runtime.dll',
    'clr_loader/ffi/dlls/amd64/ClrLoader.dll',
    'webview/lib/Microsoft.Web.WebView2.Core.dll',
    'webview/lib/Microsoft.Web.WebView2.WinForms.dll',
    *(f'webview/lib/runtimes/{arch}/native/WebView2Loader.dll'
      for arch in ('win-arm64', 'win-x64', 'win-x86')),
)


def log(msg: str, tag: str = 'INFO'):
    colors = {
        'INFO': '\033[94m',
        'SUCCESS': '\033[92m',
        'WARN': '\033[93m',
        'ERROR': '\033[91m',
        'RESET': '\033[0m'
    }
    c_start = colors.get(tag, '')
    c_end = colors.get('RESET', '')
    print(f'{c_start}[{tag}]{c_end} {msg}')


def clean_artifacts():
    """安全清理旧构建产物。"""
    log('正在清理历史构建产物...', 'INFO')
    for d in (BUILD_DIR, DIST_DIR / 'MermaidStudio', DIST_DIR / PACKAGE_NAME):
        _validate_output_path(d)
        if d.exists():
            shutil.rmtree(d)
            log(f'  已清理目录: {d.name}', 'INFO')
    log('历史产物清理完成。', 'SUCCESS')


def _validate_output_path(path: Path):
    resolved = path.resolve()
    if resolved == ROOT or not resolved.is_relative_to(ROOT):
        raise ValueError(f'拒绝清理项目目录以外的路径: {path}')


def check_prerequisites():
    """环境依赖检测。"""
    log('检查打包构建环境...', 'INFO')
    try:
        import PyInstaller
        log(f'PyInstaller 已安装 (版本: {PyInstaller.__version__})', 'SUCCESS')
    except ImportError:
        log('未检测到 PyInstaller，请运行: pip install pyinstaller', 'ERROR')
        sys.exit(1)

    icon_path = ASSETS_DIR / 'icon.ico'
    if not icon_path.exists():
        log('未找到 assets/icon.ico，尝试自动生成...', 'WARN')
        subprocess.check_call([sys.executable, '-c', '''
from PIL import Image
Image.new("RGBA", (64, 64), (56, 189, 248, 255)).save("assets/icon.ico", format="ICO")
'''])
    log('图标文件就绪: assets/icon.ico', 'SUCCESS')


def run_pyinstaller(mode: str):
    """调用 PyInstaller 进行可执行程序构建。"""
    log(f'开始使用 PyInstaller 构建可执行程序 (模式: {mode})...', 'INFO')
    t0 = time.time()

    if mode == 'onedir':
        cmd = [
            sys.executable, '-m', 'PyInstaller',
            '--noconfirm',
            '--clean',
            str(SPEC_FILE)
        ]
    else:
        # onefile 模式
        cmd = [
            sys.executable, '-m', 'PyInstaller',
            '--noconfirm',
            '--clean',
            '--onefile',
            '--windowed',
            '--noupx',
            '--specpath', str(BUILD_DIR / 'onefile'),
            '--name', 'MermaidStudio',
            '--icon', str(ASSETS_DIR / 'icon.ico'),
            '--add-data', f'static{os.pathsep}static',
            '--add-data', f'demo.md{os.pathsep}.',
            '--add-data', f'assets{os.pathsep}assets',
            '--collect-data', 'webview',
            '--collect-data', 'pythonnet',
            '--collect-data', 'clr_loader',
            '--collect-binaries', 'pythonnet',
            '--collect-binaries', 'clr_loader',
            '--hidden-import', 'app_desktop',
            '--hidden-import', 'config',
            '--hidden-import', 'ai_provider',
            '--hidden-import', 'file_service',
            '--hidden-import', 'md_parser',
            '--hidden-import', 'mermaid_lint',
            '--hidden-import', 'clr',
            '--hidden-import', 'pythonnet',
            '--hidden-import', 'clr_loader',
            '--hidden-import', 'webview',
            '--hidden-import', 'webview.platforms.winforms',
            '--exclude-module', 'unittest',
            '--exclude-module', 'pytest',
            '--exclude-module', 'matplotlib',
            '--exclude-module', 'pandas',
            '--exclude-module', 'numpy',
            '--exclude-module', 'webview.platforms.qt',
            '--exclude-module', 'webview.platforms.gtk',
            '--exclude-module', 'webview.platforms.cocoa',
            '--exclude-module', 'webview.platforms.android',
            'md_server.py'
        ]

    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        log('PyInstaller 打包失败！请检查上方输出日志。', 'ERROR')
        sys.exit(result.returncode)

    elapsed = time.time() - t0
    log(f'PyInstaller 构建完成！耗时: {elapsed:.1f} 秒', 'SUCCESS')


def validate_desktop_bundle(source_dir: Path):
    missing = [asset for asset in DESKTOP_ASSETS if not (source_dir / '_internal' / asset).is_file()]
    if missing:
        raise RuntimeError('桌面依赖不完整，拒绝发布: ' + ', '.join(missing))


def assemble_package(mode: str) -> Path:
    """组装最终绿色分发包。"""
    log('组装 Windows 绿色便携分发包...', 'INFO')
    if mode == 'onedir':
        validate_desktop_bundle(DIST_DIR / 'MermaidStudio')
    dest_dir = DIST_DIR / PACKAGE_NAME
    if dest_dir.exists():
        _validate_output_path(dest_dir)
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if mode == 'onedir':
        source_dir = DIST_DIR / 'MermaidStudio'
        # 复制所有 onedir 产物到分发根目录
        for item in source_dir.iterdir():
            target = dest_dir / item.name
            if item.is_dir():
                shutil.copytree(item, target)
            else:
                shutil.copy2(item, target)
    else:
        source_exe = DIST_DIR / 'MermaidStudio.exe'
        shutil.copy2(source_exe, dest_dir / 'MermaidStudio.exe')

    # 复制辅助文件与脚本
    aux_files = [
        'Start.bat',
        '启动程序.vbs',
        'register_context_menu.bat',
        'unregister_context_menu.bat',
        'demo.md',
        'RELEASE_NOTES.md',
    ]
    for fn in aux_files:
        src = ROOT / fn
        if src.exists():
            shutil.copy2(src, dest_dir / fn)
            log(f'  [+] 包含脚本: {fn}', 'INFO')

    # 复制说明文档
    doc_file = ROOT / 'RELEASE_WINDOWS.md'
    if doc_file.exists():
        shutil.copy2(doc_file, dest_dir / '使用说明.md')
        shutil.copy2(doc_file, dest_dir / 'RELEASE_WINDOWS.md')
        log('  [+] 包含说明: RELEASE_WINDOWS.md (使用说明.md)', 'INFO')

    (dest_dir / '开始使用.txt').write_text(
        'Mermaid Studio Windows 便携版\n\n'
        '请先完整解压此文件夹，再双击 MermaidStudio.exe。\n'
        '无需安装 Python；请保留 _internal 文件夹，不要只分享 EXE。\n'
        '原生桌面界面需要 Microsoft Edge WebView2 Runtime 和 .NET Framework 4.8。\n'
        '缺少桌面组件时自动使用系统浏览器。\n'
        'AI 功能需在设置中填写自己的服务地址、模型和密钥；本包不含私人配置。\n'
        '详细用法请查看 使用说明.md。\n', encoding='utf-8-sig')

    # 复制 assets 目录
    dest_assets = dest_dir / 'assets'
    if not dest_assets.exists() and ASSETS_DIR.exists():
        shutil.copytree(ASSETS_DIR, dest_assets)
        log('  [+] 包含资产: assets/', 'INFO')

    license_dir = dest_dir / 'third_party_licenses'
    license_dir.mkdir(exist_ok=True)
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if python_license.exists():
        shutil.copy2(python_license, license_dir / 'Python-LICENSE.txt')
    for name in ('pywebview', 'pythonnet', 'clr_loader', 'bottle', 'cffi', 'pycparser', 'typing_extensions'):
        dependency = distribution(name)
        for item in dependency.files or []:
            if item.name.lower().startswith(('license', 'copying')):
                shutil.copy2(dependency.locate_file(item), license_dir / f'{name}-{item.name}.txt')

    log(f'绿色分发包目录已组装就绪: {dest_dir}', 'SUCCESS')
    return dest_dir


def create_zip_archive(target_dir: Path) -> Path:
    """将绿色分发包压缩为 ZIP 归档。"""
    zip_path = DIST_DIR / f'{PACKAGE_NAME}.zip'
    log(f'生成便携压缩归档: {zip_path.name}...', 'INFO')

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for file in target_dir.rglob('*'):
            if file.is_file():
                rel_path = file.relative_to(target_dir)
                # 在 zip 内部包裹顶层文件夹名称，解压时保持整洁
                arcname = Path(PACKAGE_NAME) / rel_path
                zf.write(file, arcname)

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    log(f'ZIP 压缩归档完成: {zip_path.name} (大小: {size_mb:.2f} MB)', 'SUCCESS')
    checksum = hashlib.sha256()
    with zip_path.open('rb') as archive:
        for chunk in iter(lambda: archive.read(1024 * 1024), b''):
            checksum.update(chunk)
    digest = checksum.hexdigest()
    zip_path.with_suffix('.zip.sha256').write_text(f'{digest}  {zip_path.name}\n', encoding='ascii')
    return zip_path


def main():
    parser = argparse.ArgumentParser(description='Mermaid Studio Windows 可执行程序打包构建工具')
    parser.add_argument('-m', '--mode', choices=['onedir', 'onefile'], default='onedir',
                        help='打包模式: onedir (便携文件夹，启动秒开，推荐) 或 onefile (单可执行文件)')
    parser.add_argument('--clean', action='store_true', help='仅清理构建缓存与输出产物')
    parser.add_argument('--no-zip', action='store_true', help='跳过 ZIP 压缩包制作')
    args = parser.parse_args()

    print('\n============================================================')
    print('  [*] Mermaid Studio Windows 打包与绿色分发构建工具')
    print('============================================================\n')

    if args.clean:
        clean_artifacts()
        return

    check_prerequisites()
    clean_artifacts()
    run_pyinstaller(args.mode)
    dest_dir = assemble_package(args.mode)

    if not args.no_zip:
        create_zip_archive(dest_dir)

    print('\n============================================================')
    print('  [√] 打包完成！交付产物清单:')
    print(f'  1. 绿色便携目录: {dest_dir}')
    if not args.no_zip:
        print(f'  2. 离线分发压缩包: {DIST_DIR / (PACKAGE_NAME + ".zip")}')
    print('  3. 启动方式:')
    print('     - 双击 MermaidStudio.exe 直接运行')
    print('     - 运行 register_context_menu.bat 关联系统右键菜单')
    print('     - 双击 启动程序.vbs 可实现无黑框静默后台运行')
    print('============================================================\n')


if __name__ == '__main__':
    main()
