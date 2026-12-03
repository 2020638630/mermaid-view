# -*- mode: python ; coding: utf-8 -*-
"""
Mermaid Studio Windows 可执行程序 Spec 规范 (v2.0 原生双窗口桌面版)
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None
ROOT_DIR = Path(SPECPATH)

datas = [
    (str(ROOT_DIR / 'static'), 'static'),
    (str(ROOT_DIR / 'demo.md'), '.'),
    (str(ROOT_DIR / 'assets'), 'assets'),
]
datas += collect_data_files('webview')
datas += collect_data_files('pythonnet')
datas += collect_data_files('clr_loader')

binaries = []
binaries += collect_dynamic_libs('pythonnet')
binaries += collect_dynamic_libs('clr_loader')

# pywebview 6.2 resolves all three loader directories at import time, even on x64.
def is_webview_loader_asset(*paths):
    return any('webview/lib/runtimes/' in str(p).replace('\\', '/').lower() for p in paths)


# 保留 WebView2 必需的架构资源，过滤其余非 x64 资源和调试文件。
def is_target_x64_asset(item):
    src, dst = item
    src_l = str(src).lower()
    dst_l = str(dst).lower()
    if is_webview_loader_asset(src, dst):
        return True
    if any(arch in src_l or arch in dst_l for arch in ('win-x86', 'win-arm64', r'\x86', '/x86', 'x86.')):
        return False
    if any(src_l.endswith(ext) for ext in ('.pdb', '.xml', '.jar')):
        return False
    return True

datas = [d for d in datas if is_target_x64_asset(d)]
binaries = [b for b in binaries if is_target_x64_asset(b)]

hiddenimports = [
    'app_desktop',
    'config',
    'ai_provider',
    'file_service',
    'md_parser',
    'mermaid_lint',
    'http.server',
    'urllib.parse',
    'webbrowser',
    'threading',
    'mimetypes',
    'tempfile',
    'json',
    're',
    'ctypes',
    'ctypes.wintypes',
    'clr',
    'pythonnet',
    'clr_loader',
    'webview',
    'webview.platforms.winforms',
]
hiddenimports += [
    m for m in collect_submodules('webview')
    if not any(x in m for x in ('qt', 'gtk', 'cocoa', 'android'))
]

excludes = [
    'cryptography',
    'unittest',
    'pytest',
    'tkinter',
    'scipy',
    'pandas',
    'numpy',
    'matplotlib',
    'PIL',
    'webview.platforms.qt',
    'webview.platforms.gtk',
    'webview.platforms.cocoa',
    'webview.platforms.android',
]

a = Analysis(
    ['md_server.py'],
    pathex=[str(ROOT_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# 深度过滤 a.binaries 与 a.datas (排除非 x64 架构、冗余 XML 文档、Android jar 与 pdb 符号文件)
def filter_clean_x64(entry):
    dst = str(entry[0]).lower()
    src = str(entry[1]).lower()
    if is_webview_loader_asset(src, dst):
        return True
    if any(arch in dst or arch in src for arch in ('win-x86', 'win-arm64', r'\x86', '/x86', 'x86.')):
        return False
    if any(src.endswith(ext) or dst.endswith(ext) for ext in ('.pdb', '.xml', '.jar')):
        return False
    if 'cryptography' in dst or 'cryptography' in src:
        return False
    return True

a.datas = [d for d in a.datas if filter_clean_x64(d)]
a.binaries = [b for b in a.binaries if filter_clean_x64(b)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MermaidStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT_DIR / 'assets' / 'icon.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MermaidStudio',
)
