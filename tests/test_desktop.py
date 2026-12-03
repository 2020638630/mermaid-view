"""Desktop regressions without loading WinForms or creating native windows."""
import sys
import shutil
import subprocess
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app_desktop as desktop


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class DesktopTests(unittest.TestCase):
    def controller(self):
        return desktop.DesktopController(Mock(), 'http://127.0.0.1:8765')

    def test_style_accepts_readonly_scale_and_clips_before_show(self):
        class Form:
            InvokeRequired = False
            IsDisposed = False
            Handle = Mock()
            webview = Mock()
            Width = Height = 260

            @property
            def _scale(self):
                return 1.5

            @property
            def TransparencyKey(self):
                return None

            @TransparencyKey.setter
            def TransparencyKey(self, value):
                raise AssertionError('Color-key transparency breaks WebView2 hit-testing')

        form = Form()
        form.Handle.ToInt64.return_value = 0x123456789
        color = Mock()
        drawing = types.SimpleNamespace(Color=color, Size=lambda w, h: (w, h))
        with patch.dict(sys.modules, {'System.Drawing': drawing}), \
                patch.object(desktop, 'IS_WIN', True), \
                patch.object(desktop, '_update_floating_rgn') as clip, \
                patch.object(desktop, 'user32', create=True), \
                patch.object(desktop, 'dwmapi', create=True):
            desktop.apply_win32_transparent_rounded_style(types.SimpleNamespace(native=form), True)
        color.FromArgb.assert_called_with(255, 16, 18, 29)
        self.assertEqual(form.webview.DefaultBackgroundColor, color.FromArgb.return_value)
        self.assertEqual(form.Size, (390, 390))
        clip.assert_called_once_with(form, expanded=False)

    def test_scripts_are_posted_without_sync_invoke_or_evaluate(self):
        form = Mock(InvokeRequired=True, IsDisposed=False)
        window = Mock(native=form)
        with patch.dict(sys.modules, {'System': types.SimpleNamespace(Action=lambda f: f)}):
            desktop.safe_execute_js(window, 'wake()')
        form.BeginInvoke.assert_called_once()
        form.Invoke.assert_not_called()
        window.evaluate_js.assert_not_called()
        form.webview.ExecuteScriptAsync.assert_not_called()
        form.BeginInvoke.call_args.args[0]()
        form.webview.ExecuteScriptAsync.assert_called_once_with('wake()')

    def test_failed_region_transfer_releases_handle(self):
        user32 = Mock()
        user32.SetWindowRgn.return_value = 0
        with patch.object(desktop, 'user32', user32, create=True), \
                patch.object(desktop, 'gdi32', create=True) as gdi:
            desktop._set_window_region(0x123456789, 0x987654321)
            gdi.DeleteObject.assert_called_once_with(0x987654321)
            user32.SetWindowRgn.return_value = 1
            gdi.reset_mock()
            desktop._set_window_region(1, 2)
            gdi.DeleteObject.assert_not_called()

    def test_wheel_region_matches_css_outline_at_common_dpi_scales(self):
        cases = (
            (1.0, 260, (16, 16, 245, 245), (102, 102, 159, 159)),
            (1.25, 325, (20, 20, 306, 306), (127, 127, 199, 199)),
            (1.5, 390, (24, 24, 367, 367), (153, 153, 238, 238)),
            (2.0, 520, (32, 32, 489, 489), (204, 204, 317, 317)),
        )
        drawing = types.SimpleNamespace(Size=lambda w, h: (w, h))
        for scale, size, wheel_bounds, orb_bounds in cases:
            for expanded, bounds in ((True, wheel_bounds), (False, orb_bounds)):
                with self.subTest(scale=scale, expanded=expanded):
                    form = types.SimpleNamespace(
                        InvokeRequired=False, _scale=scale, Width=size, Height=size,
                        Handle=Mock(),
                    )
                    form.Handle.ToInt64.return_value = 0x123456789
                    with patch.dict(sys.modules, {'System.Drawing': drawing}), \
                            patch.object(desktop, 'IS_WIN', True), \
                            patch.object(desktop, 'gdi32', create=True) as gdi, \
                            patch.object(desktop, '_set_window_region') as transfer:
                        desktop._update_floating_rgn(form, expanded)
                        gdi.CreateEllipticRgn.assert_called_once_with(*bounds)
                        transfer.assert_called_once_with(
                            form.Handle.ToInt64.return_value, gdi.CreateEllipticRgn.return_value,
                        )

    def test_both_windows_and_handlers_exist_before_gui_start(self):
        ctrl = self.controller()
        created = []

        def create_window(**kwargs):
            events = types.SimpleNamespace(**{name: Event() for name in
                ('before_show', 'loaded', 'resized', 'closing', 'closed')})
            window = types.SimpleNamespace(events=events)
            created.append((kwargs, window))
            return window

        def start(**kwargs):
            self.assertEqual(len(created), 2)
            for _, window in created:
                self.assertTrue(window.events.before_show.handlers)
                self.assertTrue(window.events.loaded.handlers)
                self.assertTrue(window.events.closing.handlers)
            self.assertTrue(created[1][0]['hidden'])
            self.assertFalse(created[1][0]['transparent'])
            self.assertFalse(created[1][0]['shadow'])

        webview = types.SimpleNamespace(create_window=create_window, start=start)
        with patch.dict(sys.modules, {'webview': webview}), \
                patch.object(desktop, 'get_work_area', return_value=(0, 0, 1920, 1040)), \
                patch.object(desktop.threading, 'Thread'):
            ctrl.run()

    def test_not_ready_target_keeps_workbench_visible(self):
        ctrl = self.controller()
        ctrl.main_win = Mock()
        ctrl.floating_win = Mock()
        ctrl._floating_ready = Mock()
        ctrl._floating_ready.wait.return_value = False

        class InlineThread:
            def __init__(self, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        with patch.object(desktop.threading, 'Thread', InlineThread):
            ctrl.switch_to_floating()
        ctrl.main_win.hide.assert_not_called()
        ctrl.floating_win.show.assert_not_called()
        self.assertTrue(ctrl._transition_lock.acquire(False))
        ctrl._transition_lock.release()

    def test_os_close_routes_to_unsaved_confirmation(self):
        ctrl = self.controller()
        ctrl.main_win = Mock()
        ctrl.main_win.native.InvokeRequired = False
        ctrl.main_win.native.IsDisposed = False
        ctrl._main_ready.set()
        with patch.object(desktop, 'safe_execute_js') as execute:
            self.assertFalse(ctrl._on_window_closing())
            self.assertIn('closeDesktopApp', execute.call_args.args[1])
        ctrl._shutting_down = True
        self.assertTrue(ctrl._on_window_closing())

    def test_gui_failure_keeps_http_thread_available_for_fallback(self):
        ctrl = self.controller()
        # Use an ordinary object: Mock would fabricate the thread attribute.
        ctrl.server = types.SimpleNamespace(serve_forever=Mock())
        thread = Mock()
        thread.is_alive.return_value = True
        webview = types.SimpleNamespace(start=Mock(side_effect=RuntimeError('GUI failure')))
        with patch.dict(sys.modules, {'webview': webview}), \
                patch.object(desktop.threading, 'Thread', return_value=thread) as factory, \
                patch.object(ctrl, '_compute_initial_geometry', return_value=((0, 0, 900, 600), (0, 0))), \
                patch.object(ctrl, '_create_main_window'), \
                patch.object(ctrl, '_create_floating_window'):
            with self.assertRaisesRegex(RuntimeError, 'GUI failure'):
                ctrl.run()
            self.assertIs(ctrl.server._desktop_server_thread, thread)
            self.assertIs(ctrl._ensure_server_thread(), thread)
            factory.assert_called_once()
            thread.start.assert_called_once()

    @unittest.skipUnless(shutil.which('node'), 'Node is optional for the floating bridge queue check')
    def test_drag_queue_coalesces_deltas_without_crossing_snap(self):
        html = (Path(__file__).resolve().parents[1] / 'static' / 'floating.html').read_text(encoding='utf-8')
        queue = html.split('let nativeQueue =', 1)[1].split('function expandWheel()', 1)[0]
        script = '''
const assert = require('assert');
const calls = [];
const window = {pywebview: {api: {
  move_floating_by: async (...args) => {calls.push(['move', ...args]);},
  snap_to_edge: async () => {calls.push(['snap']);}
}}};
''' + 'let nativeQueue =' + queue + '''
for (let i = 0; i < 100; i++) callNative('move_floating_by', 1, 2);
callNative('snap_to_edge');
callNative('move_floating_by', 3, 4);
callNative('move_floating_by', 5, 6);
nativeQueue.then(() => {
  assert.deepStrictEqual(calls, [['move', 100, 200], ['snap'], ['move', 8, 10]]);
}).catch(error => {console.error(error); process.exitCode = 1;});
'''
        result = subprocess.run([shutil.which('node')], input=script, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
