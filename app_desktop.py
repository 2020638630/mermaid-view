"""
Mermaid Studio v2.0 原生桌面客户端引擎 (pywebview + Edge WebView2 + Win32 DWM)

核心特性：
1. 双窗口协同架构：
   - floating_win (360×72 固定尺寸、透明无边框置顶)：承载 48px 贴边灵动悬浮球与纯 CSS 60fps 滑出毛玻璃胶囊；
   - main_win (无边框 24px 大圆角流线型主工作台)：后台预热，唤起时配合前端 0.28s 弹簧减速放大过渡，彻底杜绝单窗口高频 Resize 引起的重绘闪烁。
2. Win32 / WebView2 去白边与圆角裁剪：
   - 不透明宿主与 WebView2 背景保留鼠标命中，GDI 圆形区域裁去悬浮窗外围；
   - 结合 Win32 DWM 属性 (DWMWA_WINDOW_CORNER_PREFERENCE) 消除方形白底与直角黑框。
3. 指针拖拽与 SPI_GETWORKAREA 贴边磁吸：
   - 摒弃会吞噬点击事件的 -webkit-app-region: drag；
   - 基于 Win32 SystemParametersInfoW(SPI_GETWORKAREA) 精确计算屏幕可用工作区，实现丝滑阻尼贴边磁吸（左/右边缘自适应）。
4. 四大生产力功能全闭环桥接：
   - ✨ 新建画板 | 📋 剪贴板一键转图 | ⚡ AI 快速生成 | 🖥 打开工作台
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import re
import sys
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from http.server import ThreadingHTTPServer

# ---------------------------------------------------------------------------
# Win32 底层 API 绑定（仅在 Windows 平台激活）
# ---------------------------------------------------------------------------
IS_WIN = sys.platform == 'win32'

if IS_WIN:
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ ctypes.c_void_p ]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [ wintypes.UINT ]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalLock.argtypes = [ ctypes.c_void_p ]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ ctypes.c_void_p ]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    # HWND/HRGN are pointer-sized on x64. ctypes defaults to a 32-bit int.
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
    user32.SetWindowRgn.restype = ctypes.c_int
    gdi32.CreateEllipticRgn.argtypes = [ctypes.c_int] * 4
    gdi32.CreateEllipticRgn.restype = wintypes.HRGN
    gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
    gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    user32.SetWindowLongW.restype = wintypes.LONG
    dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]

    class RECT(ctypes.Structure):
        _fields_ = [
            ('left', ctypes.c_long),
            ('top', ctypes.c_long),
            ('right', ctypes.c_long),
            ('bottom', ctypes.c_long),
        ]

    class POINT(ctypes.Structure):
        _fields_ = [
            ('x', ctypes.c_long),
            ('y', ctypes.c_long),
        ]

    def get_window_dpi_scale(hwnd: int) -> float:
        """获取指定窗口的 DPI 缩放倍率 (例如 125% -> 1.25, 150% -> 1.5)。"""
        try:
            if hasattr(user32, 'GetDpiForWindow'):
                dpi = user32.GetDpiForWindow(hwnd)
                if dpi > 0:
                    return dpi / 96.0
        except Exception:
            pass
        return 1.0


# ---------------------------------------------------------------------------
# 环境可用性探测与优雅降级
# ---------------------------------------------------------------------------
def can_use_desktop_mode() -> tuple[bool, str]:
    """
    检查当前环境是否支持启动 pywebview 原生桌面模式。
    返回 (是否可用, 原因说明)。
    """
    if not IS_WIN:
        return False, '当前非 Windows 平台，自动回退浏览器模式'
    try:
        import webview  # noqa: F401
        from webview.platforms import winforms
        if not winforms._is_chromium():
            return False, '未检测到 Microsoft Edge WebView2 Runtime，自动回退浏览器模式'
        return True, 'pywebview + Edge WebView2 就绪'
    except Exception as e:
        return False, f'加载桌面组件异常 ({e})，自动回退浏览器模式'


# ---------------------------------------------------------------------------
# Win32 辅助工具函数：工作区边界、剪贴板、DWM 圆角与透明增强
# ---------------------------------------------------------------------------
def get_work_area() -> tuple[int, int, int, int]:
    """
    通过 Windows 屏幕可用工作区获取主屏幕排除任务栏后的可用逻辑工作区 (left, top, right, bottom)。
    注意：适配 DPI 缩放，返回与 pywebview 窗口坐标系一致的逻辑像素。
    """
    if not IS_WIN:
        return (0, 0, 1920, 1040)
    try:
        import clr
        clr.AddReference('System.Windows.Forms')
        from System.Windows.Forms import Screen
        wa = Screen.PrimaryScreen.WorkingArea
        import webview
        s = webview.screens[0] if webview.screens else None
        scale = getattr(s, 'scale', 1.0) or 1.0
        left = int(wa.X / scale)
        top = int(wa.Y / scale)
        right = int((wa.X + wa.Width) / scale)
        bottom = int((wa.Y + wa.Height) / scale)
        if right > left and bottom > top:
            return (left, top, right, bottom)
    except Exception:
        pass

    try:
        import webview
        screens = webview.screens
        if screens:
            s = screens[0]
            return (0, 0, int(s.width), int(s.height - 48))
    except Exception:
        pass

    rect = RECT()
    SPI_GETWORKAREA = 0x0030
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        scale = 1.0
        try:
            import webview
            s = webview.screens[0] if webview.screens else None
            scale = getattr(s, 'scale', 1.0) or 1.0
        except Exception:
            pass
        return (
            int(rect.left / scale),
            int(rect.top / scale),
            int(rect.right / scale),
            int(rect.bottom / scale),
        )
    return (0, 0, 1920, 1040)


def get_clipboard_text() -> str:
    """使用 Win32 原生 API 读取系统剪贴板中的 Unicode 文本（零第三方依赖）。"""
    if not IS_WIN:
        return ''
    CF_UNICODETEXT = 13
    # 重试最多 3 次应对剪贴板短暂占用
    for _ in range(3):
        if user32.OpenClipboard(None):
            try:
                h_mem = user32.GetClipboardData(CF_UNICODETEXT)
                if not h_mem:
                    return ''
                ptr = kernel32.GlobalLock(h_mem)
                if not ptr:
                    return ''
                try:
                    text = ctypes.wstring_at(ptr)
                    return text or ''
                finally:
                    kernel32.GlobalUnlock(h_mem)
            except Exception:
                return ''
            finally:
                user32.CloseClipboard()
        time.sleep(0.02)
    return ''


def normalize_clipboard_to_markdown(raw_text: str) -> tuple[str, str]:
    """
    智能识别剪贴板内容并转换为可立即渲染的 Markdown + Mermaid 文档：
    返回 (转换后的 markdown 文本, 识别模式描述)
    """
    text = (raw_text or '').strip()
    if not text:
        default_md = (
            "# 📋 剪贴板为空 · 已为您创建空白流程图\n\n"
            "```mermaid\n"
            "flowchart LR\n"
            "    A([复制流程图代码]) --> B{\"点击剪贴板转图\"}\n"
            "    B -->|自动识别| C[秒级可视化渲染]\n"
            "```\n"
        )
        return default_md, 'empty'

    # 1. 已经包含 ```mermaid 代码块
    if '```mermaid' in text:
        return text, 'markdown_mermaid'

    # 2. 去掉外层普通 ``` 包裹后检测是否为 Mermaid 源码
    stripped = text
    fence_match = re.match(r'^```[a-zA-Z0-9_-]*\s*\n([\s\S]+?)\n```$', text)
    if fence_match:
        stripped = fence_match.group(1).strip()

    mermaid_keywords = (
        r'^(flowchart|graph|sequenceDiagram|classDiagram|stateDiagram(?:-v2)?|'
        r'erDiagram|gantt|pie|mindmap|timeline|gitGraph|quadrantChart|quadrantchart|'
        r'architecture-beta|journey|requirementDiagram|c4Context|xychart-beta)\b'
    )
    first_non_comment = ''
    for line in stripped.splitlines():
        s = line.strip()
        if s and not s.startswith('%%'):
            first_non_comment = s
            break

    if re.match(mermaid_keywords, first_non_comment):
        wrapped = f"# 📋 剪贴板导入图表\n\n```mermaid\n{stripped}\n```\n"
        return wrapped, 'raw_mermaid'

    # 3. 检测是否包含常见的箭头连线特征 (如 A --> B 或 A -> B)
    if '-->' in stripped or '->>' in stripped or '==>' in stripped:
        wrapped = f"# 📋 剪贴板快速转图\n\n```mermaid\nflowchart TD\n    {stripped}\n```\n"
        return wrapped, 'inferred_flowchart'

    # 4. 普通多行文本/步骤列表：智能转化为节点连接流程图
    lines = [
        re.sub(r'^[\d一二三四五六七八九十]+[\.、\)\s]+|^[-*•]\s+', '', ln.strip())
        for ln in stripped.splitlines()
        if ln.strip()
    ]
    if 2 <= len(lines) <= 15:
        nodes = []
        edges = []
        for idx, step in enumerate(lines):
            safe_label = step.replace('"', "'")[:36]
            node_id = f'step_{idx + 1}'
            if idx == 0:
                nodes.append(f'    {node_id}(["{safe_label}"])')
            elif idx == len(lines) - 1:
                nodes.append(f'    {node_id}(["{safe_label}"])')
            else:
                nodes.append(f'    {node_id}["{safe_label}"]')
            if idx > 0:
                edges.append(f'    step_{idx} --> {node_id}')
        body = '\n'.join(nodes + edges)
        wrapped = (
            f"# 📋 剪贴板文本智能转流程图\n\n"
            f"```mermaid\nflowchart TD\n{body}\n```\n\n"
            f"> 原始剪贴板文本已自动转换为流程节点，您也可以点击顶部 **AI 生成** 进一步深化。\n"
        )
        return wrapped, 'text_steps_to_flowchart'

    # 5. 其他长篇 Markdown 文本：原样载入并附带一个引导图
    return text, 'plain_markdown'


def _on_ui_thread(native_form, callback):
    """Post work to the owning WinForms thread; never synchronously wait for it."""
    if native_form is None or getattr(native_form, 'IsDisposed', False):
        return False
    if native_form.InvokeRequired:
        from System import Action
        native_form.BeginInvoke(Action(callback))
    else:
        callback()
    return True


def _set_window_region(hwnd, region):
    # Windows owns the region only after a successful SetWindowRgn call.
    if region and not user32.SetWindowRgn(hwnd, region, True):
        gdi32.DeleteObject(region)


def apply_win32_transparent_rounded_style(window, is_floating: bool = False, corner_radius: int = 24):
    """
    消除 Windows 下 WebView2 无边框透明窗口的“白底/直角黑框”硬伤。
    - 悬浮球采用不透明 WebView2 + GDI 圆形区域，避免透明色导致鼠标穿透
    - 为主窗口启用 DWM 圆角与物理圆角区域裁剪兜底
    """
    if not IS_WIN:
        return
    try:
        from System.Drawing import Color, Size

        native_form = getattr(window, 'native', None)
        if native_form is None:
            return

        def _apply():
            try:
                hwnd = int(native_form.Handle.ToInt64())
                # BrowserForm._scale is a read-only property in pywebview 6.2.
                # WebView2 paints through DirectComposition, outside the WinForms
                # color-key bitmap. TransparencyKey makes the entire host hit-test
                # transparent, even where the visible WebView2 orb is drawn. Keep
                # the host opaque and use the GDI region alone for its outline.
                if is_floating and hasattr(native_form, 'webview') and native_form.webview is not None:
                    native_form.webview.DefaultBackgroundColor = Color.FromArgb(255, 16, 18, 29)
                if is_floating:
                    native_form.BackColor = Color.FromArgb(255, 16, 18, 29)

                if is_floating:
                    # 悬浮球通过 WS_EX_TOOLWINDOW 实现不占用 Alt+Tab 和任务栏（禁止调用 native_form.ShowInTaskbar=False，否则会触发 RecreateHandle 销毁窗口句柄导致 WebView2 抛出 0x80070578 崩溃！）
                    GWL_EXSTYLE = -20
                    WS_EX_TOOLWINDOW = 0x00000080
                    cur_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur_style | WS_EX_TOOLWINDOW)
                    # 关闭 DWM 直角边框绘制 (DWMWA_NCRENDERING_POLICY = 2, DWMNCRP_DISABLED = 1)
                    val = ctypes.c_int(1)
                    dwmapi.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(val), 4)
                    # Win11 关闭系统额外外框 (DWMWA_BORDER_COLOR = 34, DWMWA_COLOR_NONE = 0xFFFFFFFE)
                    border_none = ctypes.c_uint(0xFFFFFFFE)
                    dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_none), 4)

                    # 核心加固：强行修正 WinForms FormBorderStyle=None 扣除边框导致的尺寸缩水
                    # 确保无论系统 DPI 缩放比为何，悬浮球工作区与整体物理尺寸严格为 260×scale 正方形
                    scale = getattr(native_form, '_scale', 1.0) or 1.0
                    phys_size = int(round(260.0 * scale))
                    native_form.ClientSize = Size(phys_size, phys_size)
                    native_form.Size = Size(phys_size, phys_size)
                    if hasattr(native_form, 'webview') and native_form.webview is not None:
                        native_form.webview.Size = Size(phys_size, phys_size)

                    # 初始收起态：精准挂上以 (cx, cy) 为中心的同心正圆小裁剪区
                    _update_floating_rgn(native_form, expanded=False)
                else:
                    # 主窗口：启用 Win11 原生大圆角 (DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2)
                    corner_pref = ctypes.c_int(2)
                    dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_pref), 4)
                    # 应用物理圆角 Region 兜底（兼顾 Win10 与 24px 大圆角裁切）
                    _update_window_round_rgn(native_form, corner_radius)
            except Exception:
                pass

        _on_ui_thread(native_form, _apply)
    except Exception:
        pass


def _update_floating_rgn(
    native_form,
    expanded: bool = False,
):
    """
    动态更新 260×260 正方形悬浮球窗口的 Win32 GDI 物理裁剪区域 (SetWindowRgn)：
    - 窗口本身 Width/Height 恒定为 260×scale 严格正方形，彻底杜绝 WebView2 重排与闪烁；
    - 收起状态 (expanded=False)：覆盖 52px 小球的 1.08 倍悬停缩放；
    - 展开状态 (expanded=True)：精确贴合 CSS 228px 轮盘的外沿；
    - 右/下边界仅补一个物理像素容纳栅格化边缘，不额外留出实色宿主圆环。
    """
    if not IS_WIN or native_form is None:
        return
    if native_form.InvokeRequired:
        _on_ui_thread(native_form, lambda: _update_floating_rgn(native_form, expanded))
        return
    try:
        from System.Drawing import Size
        hwnd = int(native_form.Handle.ToInt64())

        # 始终同步确保尺寸为严格等宽高的正方形
        scale = getattr(native_form, '_scale', 1.0) or 1.0
        phys_size = int(round(260.0 * scale))
        if native_form.Width != phys_size or native_form.Height != phys_size:
            native_form.ClientSize = Size(phys_size, phys_size)
            native_form.Size = Size(phys_size, phys_size)
            if hasattr(native_form, 'webview') and native_form.webview is not None:
                native_form.webview.Size = Size(phys_size, phys_size)

        w_phys = int(native_form.Width)
        h_phys = int(native_form.Height)
        if w_phys <= 20 or h_phys <= 20:
            return

        cx = w_phys / 2.0
        cy = h_phys / 2.0

        diameter = 228.0 if expanded else 52.0 * 1.08
        d = min(w_phys, h_phys) * diameter / 260.0
        rgn = gdi32.CreateEllipticRgn(
            int(round(cx - d / 2.0)),
            int(round(cy - d / 2.0)),
            int(round(cx + d / 2.0)) + 1,
            int(round(cy + d / 2.0)) + 1,
        )
        if rgn:
            _set_window_region(hwnd, rgn)
    except Exception:
        pass


def safe_execute_js(window, script: str):
    """
    安全、非阻塞地向窗口派发 JS 代码。
    摒弃 pywebview 默认 evaluate_js 的同步 Semaphore.acquire 机制，
    防止因窗口隐藏、消息循环暂停或跨线程交互引发的永久死锁与界面卡死。
    """
    if not window:
        return

    native_form = getattr(window, 'native', None)
    if not native_form:
        return

    def _dispatch():
        if getattr(native_form, 'IsDisposed', False):
            return
        control = getattr(native_form, 'webview', None)
        if control is not None and control.CoreWebView2 is not None:
            control.ExecuteScriptAsync(script)

    try:
        _on_ui_thread(native_form, _dispatch)
    except Exception:
        # Never fall back to evaluate_js: its semaphore can wait forever when hidden.
        pass


def _update_window_round_rgn(native_form, radius_logical: int = 24):
    """根据当前窗口尺寸与 DPI 缩放设置圆角裁剪区域（最大化时清除裁剪以铺满屏幕）。"""
    if not IS_WIN or native_form is None:
        return
    if native_form.InvokeRequired:
        _on_ui_thread(native_form, lambda: _update_window_round_rgn(native_form, radius_logical))
        return
    try:
        hwnd = int(native_form.Handle.ToInt64())
        # WinForms.FormWindowState.Maximized == 2
        if int(native_form.WindowState) == 2 or radius_logical <= 0:
            user32.SetWindowRgn(hwnd, 0, True)
            return
        scale = get_window_dpi_scale(hwnd) or getattr(native_form, '_scale', 1.0) or 1.0
        w_phys = int(native_form.Width)
        h_phys = int(native_form.Height)
        d_phys = int(radius_logical * 2 * scale)
        rgn = gdi32.CreateRoundRectRgn(0, 0, w_phys + 1, h_phys + 1, d_phys, d_phys)
        if rgn:
            _set_window_region(hwnd, rgn)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# JS <-> Python 桌面桥接 API
# ---------------------------------------------------------------------------
class DesktopBridgeAPI:
    """暴露给 pywebview 前端 (`window.pywebview.api.*`) 的原生桥接接口。"""

    def __init__(self, controller: 'DesktopController'):
        self._ctrl = controller

    # ---- 通用环境查询 ----
    def get_desktop_state(self) -> dict:
        return {
            'is_desktop': True,
            'dock_side': self._ctrl.dock_side,
            'is_maximized': self._ctrl.is_main_maximized,
            'floating_pos': [self._ctrl.floating_x, self._ctrl.floating_y],
        }

    # ---- 悬浮球拖拽与贴边磁吸 ----
    def set_floating_expanded(self, expanded: bool, restore_dock: bool = True) -> dict:
        """切换圆形命中区域：228px 轮盘 / 52px 球及 1.08 倍悬停缩放。"""
        self._ctrl.set_floating_expanded(bool(expanded), restore_dock=bool(restore_dock))
        return {'ok': True, 'expanded': bool(expanded), 'dock_side': self._ctrl.dock_side}

    def move_floating_to(self, x: float, y: float) -> dict:
        """将悬浮球窗口移动到指定逻辑坐标 (x, y)。"""
        self._ctrl.move_floating(int(x), int(y))
        return {'ok': True, 'x': self._ctrl.floating_x, 'y': self._ctrl.floating_y}

    def move_floating_by(self, dx: float, dy: float) -> dict:
        """按增量位移移动悬浮球窗口。"""
        nx = self._ctrl.floating_x + int(dx)
        ny = self._ctrl.floating_y + int(dy)
        self._ctrl.move_floating(nx, ny)
        return {'ok': True, 'x': self._ctrl.floating_x, 'y': self._ctrl.floating_y}

    def snap_to_edge(self) -> dict:
        """松开鼠标时执行屏幕左/右边缘磁吸对齐动画，并返回最终贴边方向 ('left' | 'right')。"""
        side = self._ctrl.snap_floating_to_edge()
        return {
            'ok': True,
            'dock_side': side,
            'x': self._ctrl.floating_x,
            'y': self._ctrl.floating_y,
        }

    # ---- 悬浮球 4 大生产力核心动作 ----
    def action_open_workbench(self) -> dict:
        """🖥 打开工作台：隐藏悬浮球并丝滑唤起主工作台窗口。"""
        self._ctrl.show_main_workbench(action='open')
        return {'ok': True}

    def action_new_canvas(self) -> dict:
        """✨ 新建画板：唤起主工作台并重置为空白流程图画板。"""
        self._ctrl.show_main_workbench(action='new')
        return {'ok': True}

    def action_clipboard_to_diagram(self) -> dict:
        """📋 剪贴板一键转图：读取系统剪贴板并秒级在主工作台打开渲染。"""
        raw_clip = get_clipboard_text()
        md_content, mode = normalize_clipboard_to_markdown(raw_clip)
        self._ctrl.show_main_workbench(
            action='clipboard',
            payload={'markdown': md_content, 'mode': mode},
        )
        return {'ok': True, 'mode': mode}

    def action_quick_ai(self, instruction: str = '') -> dict:
        """⚡ AI 快速生成：接收悬浮球气泡输入的自然语言需求，唤起主工作台并直接触发 AI 生成。"""
        clean_prompt = (instruction or '').strip()
        self._ctrl.show_main_workbench(
            action='quick_ai',
            payload={'instruction': clean_prompt},
        )
        return {'ok': True}

    def action_toggle_theme(self) -> dict:
        """🎨 换肤：一键切换主工作台「清新流线浅色 / 极夜黑」主题。"""
        self._ctrl.toggle_main_theme()
        return {'ok': True}

    # ---- 主工作台窗口控制胶囊 (最小化至悬浮球 / 任务栏最小化 / 全屏最大化 / 关闭) ----
    def minimize_to_floating(self) -> dict:
        """将主工作台平滑收起为桌面贴边悬浮球。"""
        self._ctrl.switch_to_floating()
        return {'ok': True}

    def minimize_main_window(self) -> dict:
        """最小化主窗口到任务栏。"""
        if self._ctrl.main_win:
            self._ctrl.main_win.minimize()
        return {'ok': True}

    def toggle_maximize_main(self) -> dict:
        """切换主窗口最大化 / 还原状态，并同步更新 24px 圆角裁剪。"""
        is_max = self._ctrl.toggle_main_maximize()
        return {'ok': True, 'is_maximized': is_max}

    def move_main_by(self, dx: float, dy: float) -> dict:
        """主窗口自定义标题栏平滑拖拽。"""
        self._ctrl.move_main_by(int(dx), int(dy))
        return {'ok': True}

    def close_app(self) -> dict:
        """关闭全部窗口并退出应用。"""
        self._ctrl.shutdown()
        return {'ok': True}


# ---------------------------------------------------------------------------
# 双窗口协同控制器
# ---------------------------------------------------------------------------
class DesktopController:
    """管理 floating_win (260×260 正圆轮盘) 与 main_win 的生命周期、位置磁吸与跨窗口指令派发。"""

    FLOATING_W = 260
    FLOATING_H = 260
    ORB_SIZE = 52
    EDGE_MARGIN = 8

    def __init__(self, server: 'ThreadingHTTPServer', base_url: str, start_in_floating: bool = False):
        self.server = server
        self.base_url = base_url.rstrip('/')
        self.start_in_floating = start_in_floating

        self.main_win = None
        self.floating_win = None
        self.bridge = DesktopBridgeAPI(self)

        self.dock_side = 'right'  # 'right' | 'left'
        self.floating_x = 1000
        self.floating_y = 180
        self.main_x = 120
        self.main_y = 60
        self.is_main_maximized = False
        self._shutting_down = False
        self._docked_x: int | None = None
        self._docked_y: int | None = None
        self._main_ready = threading.Event()
        self._floating_ready = threading.Event()
        self._transition_lock = threading.Lock()

    def _compute_initial_geometry(self) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
        """计算主窗口与悬浮球的初始逻辑坐标。"""
        left, top, right, bottom = get_work_area()
        work_w = max(800, right - left)
        work_h = max(600, bottom - top)

        # 主窗口默认宽高（自适应不同分辨率屏幕）
        main_w = min(1340, int(work_w * 0.88))
        main_h = min(840, int(work_h * 0.88))
        main_x = left + (work_w - main_w) // 2
        main_y = top + (work_h - main_h) // 2

        # 悬浮球默认吸附在屏幕右侧黄金高度 (距顶部 22%)，中心小球贴在屏幕右边缘内侧 8px 处
        float_x = right - 130 - (self.ORB_SIZE // 2) - self.EDGE_MARGIN
        float_y = top + int(work_h * 0.22)

        self.floating_x, self.floating_y = float_x, float_y
        self.main_x, self.main_y = main_x, main_y
        return (main_x, main_y, main_w, main_h), (float_x, float_y)

    def move_floating(self, x: int, y: int):
        """移动悬浮球窗口并确保中心球保留在屏幕可见区域内。"""
        left, top, right, bottom = get_work_area()
        orb_radius = self.ORB_SIZE // 2
        min_x = left + orb_radius - 130
        max_x = right - orb_radius - 130
        min_y = top + orb_radius - 130
        max_y = bottom - orb_radius - 130

        cx = max(min_x, min(max_x, int(x)))
        cy = max(min_y, min(max_y, int(y)))
        self.floating_x = cx
        self.floating_y = cy
        if self.floating_win:
            try:
                self.floating_win.move(cx, cy)
            except Exception:
                pass

    def snap_floating_to_edge(self) -> str:
        """
        根据当前悬浮球位置判断距离左边缘还是右边缘更近，
        执行平滑阻尼磁吸过渡，返回最终吸附侧 ('left' | 'right')。
        """
        left, top, right, bottom = get_work_area()
        mid_screen = (left + right) // 2
        orb_center_x = self.floating_x + 130
        orb_radius = self.ORB_SIZE // 2

        if orb_center_x < mid_screen:
            self.dock_side = 'left'
            target_x = left - 130 + orb_radius + self.EDGE_MARGIN
        else:
            self.dock_side = 'right'
            target_x = right - 130 - orb_radius - self.EDGE_MARGIN

        target_y = max(top + 8, min(bottom - self.FLOATING_H - 8, self.floating_y))

        # 8 步微弹簧阻尼平滑磁吸插值 (~110ms)
        start_x, start_y = self.floating_x, self.floating_y
        steps = 8
        for i in range(1, steps + 1):
            t = i / steps
            # easeOutCubic: 1 - (1 - t)^3
            ease = 1.0 - pow(1.0 - t, 3)
            cur_x = int(start_x + (target_x - start_x) * ease)
            cur_y = int(start_y + (target_y - start_y) * ease)
            if self.floating_win:
                try:
                    self.floating_win.move(cur_x, cur_y)
                except Exception:
                    break
            time.sleep(0.012)

        self.floating_x, self.floating_y = target_x, target_y
        self._docked_x = None
        self._docked_y = None
        self.set_floating_expanded(False)
        return self.dock_side

    def set_floating_expanded(self, expanded: bool, restore_dock: bool = True):
        """
        更新悬浮球窗口的 Win32 GDI 裁剪区域与贴边智能内推避让：
        - expanded=True：若窗口贴近屏幕边缘 (水平或垂直)，则记录停靠坐标并自动内推，确保 228px 轮盘完整展示不被屏幕/任务栏裁切；
        - expanded=False：恢复覆盖球体悬停缩放的中心圆裁剪。若 restore_dock=True 且存在内推记录，5 步平滑插值移回原停靠点；若 restore_dock=False (拖拽开始)，不移动窗口直接清空记录，防止球体跳变脱标。
        """
        if not self.floating_win:
            return
        native_form = getattr(self.floating_win, 'native', None)
        if native_form and not getattr(native_form, 'Visible', True):
            return

        left, top, right, bottom = get_work_area()

        if expanded:
            # 展开前智能边缘内推避让 (水平方向)
            if self.floating_x < left + 8:
                self._docked_x = self.floating_x
                self.floating_x = left + 8
            elif self.floating_x + self.FLOATING_W > right - 8:
                self._docked_x = self.floating_x
                self.floating_x = right - self.FLOATING_W - 8

            # 展开前智能边缘内推避让 (垂直方向，防止轮盘底部探出屏幕/任务栏)
            if self.floating_y + self.FLOATING_H > bottom - 8:
                self._docked_y = self.floating_y
                self.floating_y = bottom - self.FLOATING_H - 8
            elif self.floating_y < top + 8:
                self._docked_y = self.floating_y
                self.floating_y = top + 8

            try:
                self.floating_win.move(self.floating_x, self.floating_y)
            except Exception:
                pass

            if native_form:
                _update_floating_rgn(native_form, expanded=True)
        else:
            # 收起态：先裁回中心小圆
            if native_form:
                _update_floating_rgn(native_form, expanded=False)

            if not restore_dock:
                # 用户按住小球开始拖拽，清空内推基准，绝不把窗口弹回旧停靠坐标
                self._docked_x = None
                self._docked_y = None
            elif self._docked_x is not None or self._docked_y is not None:
                dock_x = self._docked_x if self._docked_x is not None else self.floating_x
                dock_y = self._docked_y if self._docked_y is not None else self.floating_y
                self._docked_x = None
                self._docked_y = None
                start_x, start_y = self.floating_x, self.floating_y
                if start_x != dock_x or start_y != dock_y:
                    steps = 5
                    for i in range(1, steps + 1):
                        t = i / steps
                        ease = 1.0 - pow(1.0 - t, 3)
                        step_x = int(start_x + (dock_x - start_x) * ease)
                        step_y = int(start_y + (dock_y - start_y) * ease)
                        try:
                            self.floating_win.move(step_x, step_y)
                        except Exception:
                            break
                        time.sleep(0.012)
                self.floating_x, self.floating_y = dock_x, dock_y

    def toggle_main_theme(self):
        """通知主工作台切换全局界面主题。"""
        if self.main_win:
            safe_execute_js(self.main_win, "window.toggleAppTheme && window.toggleAppTheme();")

    def move_main_by(self, dx: int, dy: int):
        """移动主工作台窗口（若处于最大化则先自动还原）。"""
        if not self.main_win or self.is_main_maximized:
            return
        try:
            cur_x, cur_y = self.main_win.x, self.main_win.y
            nx, ny = int(cur_x + dx), int(cur_y + dy)
            self.main_x, self.main_y = nx, ny
            self.main_win.move(nx, ny)
        except Exception:
            pass

    def toggle_main_maximize(self) -> bool:
        """切换主窗口最大化/还原，并同步更新圆角裁剪。"""
        if not self.main_win:
            return False
        try:
            native_form = getattr(self.main_win, 'native', None)
            if not self.is_main_maximized:
                self.main_win.maximize()
                self.is_main_maximized = True
                if native_form:
                    _update_window_round_rgn(native_form, 0)
            else:
                self.main_win.restore()
                self.is_main_maximized = False
                if native_form:
                    _update_window_round_rgn(native_form, 24)
        except Exception:
            pass
        return self.is_main_maximized

    def switch_to_floating(self):
        """从主工作台最小化收起至贴边悬浮球。"""
        def _do_switch():
            if not self._transition_lock.acquire(blocking=False):
                return
            try:
                if self._shutting_down or not self._floating_ready.wait(10):
                    return
                if self._shutting_down:
                    return
                # Both windows are pre-created; all handlers are installed before start().
                self.floating_win.show()
                self.set_floating_expanded(False)
                safe_execute_js(
                    self.floating_win,
                    f"window.onFloatingShown && window.onFloatingShown({json.dumps(self.dock_side)});"
                )
                if self.main_win:
                    self.main_win.hide()
            except Exception:
                pass
            finally:
                self._transition_lock.release()

        threading.Thread(target=_do_switch, daemon=True).start()

    def show_main_workbench(self, action: str = 'open', payload: dict | None = None):
        """
        从悬浮球唤起主工作台窗口：
        1. 异步解耦派发，确保当前 JS API 桥接请求能够第一时间正常返回响应；
        2. 唤起并置顶主工作台；
        3. 安全非阻塞注入唤醒动作；
        4. 主工作台进入前台后，再平滑隐藏悬浮球，杜绝因隐藏窗口 evaluate_js 引起的死锁。
        """
        def _do_switch():
            if not self._transition_lock.acquire(blocking=False):
                return
            try:
                if self._shutting_down or not self._main_ready.wait(10):
                    return
                if self._shutting_down:
                    return
                self.main_win.show()
                if self.is_main_maximized:
                    self.main_win.maximize()
                else:
                    self.main_win.restore()

                if IS_WIN and self.main_win:
                    try:
                        main_form = getattr(self.main_win, 'native', None)
                        if main_form:
                            user32.SetForegroundWindow(int(main_form.Handle.ToInt64()))
                    except Exception:
                        pass

                js_payload = json.dumps({
                    'action': action,
                    'payload': payload or {},
                    'dock_side': self.dock_side,
                }, ensure_ascii=False)

                safe_execute_js(
                    self.main_win,
                    f"window.handleDesktopWakeup && window.handleDesktopWakeup({js_payload});"
                )

                # 主窗口已激活就绪，平滑隐藏悬浮球
                if self.floating_win:
                    self.floating_win.hide()
            except Exception:
                pass
            finally:
                self._transition_lock.release()

        threading.Thread(target=_do_switch, daemon=True).start()

    def shutdown(self):
        """安全关闭双窗口与后台 HTTP 服务。"""
        if self._shutting_down:
            return
        self._shutting_down = True

        def _do_exit():
            try:
                if self.floating_win:
                    self.floating_win.destroy()
            except Exception:
                pass
            try:
                if self.main_win:
                    self.main_win.destroy()
            except Exception:
                pass
            try:
                if self.server:
                    self.server.shutdown()
                    self.server.server_close()
            except Exception:
                pass

        threading.Thread(target=_do_exit, daemon=True).start()

    def _on_window_closing(self):
        if self._shutting_down:
            return True
        # Route Alt+F4 / OS close through the same unsaved-document prompt as the toolbar.
        # Never await JavaScript while WinForms is inside FormClosing.
        main = self.main_win
        if main is not None and self._main_ready.is_set():
            def _confirm():
                main.native.Show()
                main.native.Activate()
                safe_execute_js(main, 'window.closeDesktopApp && window.closeDesktopApp();')
            _on_ui_thread(main.native, _confirm)
        return False

    def _create_floating_window(self, float_x: int, float_y: int):
        import webview
        self.floating_x, self.floating_y = float_x, float_y
        self.floating_win = webview.create_window(
            title='Mermaid Studio Floating Wheel',
            url=f'{self.base_url}/floating.html?dock={self.dock_side}',
            js_api=self.bridge,
            width=self.FLOATING_W,
            height=self.FLOATING_H,
            x=float_x,
            y=float_y,
            resizable=False,
            frameless=True,
            easy_drag=False,
            # The GDI region supplies the circular outline. Avoid layered color-key
            # transparency: WebView2 is visible through it but cannot receive clicks.
            # transparent=True also auto-shows hidden windows during navigation.
            transparent=False,
            hidden=True,
            shadow=False,
            on_top=True,
            background_color='#10121d',
        )
        self.floating_win.events.before_show += lambda: apply_win32_transparent_rounded_style(self.floating_win, is_floating=True, corner_radius=0)
        self.floating_win.events.loaded += self._on_floating_loaded
        self.floating_win.events.closing += self._on_window_closing
        self.floating_win.events.closed += self.shutdown
        return self.floating_win

    def _on_floating_loaded(self):
        apply_win32_transparent_rounded_style(self.floating_win, is_floating=True, corner_radius=0)
        self._floating_ready.set()
        if self.start_in_floating and not self._shutting_down:
            self.floating_win.show()

    def _create_main_window(self, main_x: int, main_y: int, main_w: int, main_h: int):
        import webview
        self.main_win = webview.create_window(
            title='Mermaid Studio · 流线型智能图表工作台',
            url=f'{self.base_url}/?desktop=1',
            js_api=self.bridge,
            width=main_w,
            height=main_h,
            x=main_x,
            y=main_y,
            min_size=(940, 600),
            frameless=True,
            easy_drag=False,
            transparent=False,
            shadow=True,
            background_color='#0d0e15',
            hidden=self.start_in_floating,
        )
        self.main_win.events.before_show += lambda: apply_win32_transparent_rounded_style(self.main_win, is_floating=False, corner_radius=24)
        self.main_win.events.loaded += self._main_ready.set
        self.main_win.events.resized += lambda w, h: self._on_main_resized(w, h)
        self.main_win.events.closing += self._on_window_closing
        self.main_win.events.closed += self.shutdown
        return self.main_win

    def _on_main_resized(self, w, h):
        if self.main_win:
            native_form = getattr(self.main_win, 'native', None)
            if native_form and not self.is_main_maximized:
                _update_window_round_rgn(native_form, 24)

    def run(self):
        """启动后台 HTTP 服务线程并拉起 pywebview 双窗口协同引擎。"""
        import webview

        # Keep the running thread discoverable if GUI initialization raises. The
        # browser fallback must join this thread instead of calling serve_forever
        # a second time on the same HTTPServer.
        self._ensure_server_thread()

        (main_x, main_y, main_w, main_h), (float_x, float_y) = self._compute_initial_geometry()

        # Register both windows and their handlers before the GUI starts. Dynamic
        # create_window returns after Show(), so a later shown handler misses it.
        self._create_main_window(main_x, main_y, main_w, main_h)
        self._create_floating_window(float_x, float_y)

        # 启动 GUI 事件循环
        webview.start(debug=False, gui='edgechromium')

    def _ensure_server_thread(self):
        """Return the server's single desktop HTTP loop, also used by fallback."""
        thread = getattr(self.server, '_desktop_server_thread', None)
        if thread is None or not thread.is_alive():
            thread = threading.Thread(
                target=self.server.serve_forever, daemon=True, name='mermaid-http',
            )
            self.server._desktop_server_thread = thread
            thread.start()
        return thread


def launch_desktop_app(
    server: 'ThreadingHTTPServer',
    base_url: str,
    start_in_floating: bool = False,
) -> bool:
    """
    对外主入口：启动原生桌面双窗口模式。
    返回 True 表示正常启动并运行结束；返回 False 表示环境不支持需回退浏览器模式。
    """
    ok, reason = can_use_desktop_mode()
    if not ok:
        print(f'  [桌面模式降级] {reason}')
        return False

    print(f'  [桌面引擎] {reason}，正在启动双窗口协同工作台...')
    controller = DesktopController(
        server=server,
        base_url=base_url,
        start_in_floating=start_in_floating,
    )
    controller.run()
    return True
