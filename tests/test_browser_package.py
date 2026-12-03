"""Protect portable source distribution and the forced loopback browser entry."""
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import browser_launcher
import build_browser_package as builder


class TestBrowserPackage(unittest.TestCase):
    def test_portable_bundle_preserves_runtime_files_and_path_isolation(self):
        files = {'python.exe': b'official-exe', 'python313.dll': b'official-dll',
                 'python313.zip': b'official-stdlib', 'LICENSE.txt': b'Python license',
                 'python313._pth': b'python313.zip\n.\n#import site\n'}
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / 'python.zip'
            with zipfile.ZipFile(runtime, 'w') as bundle:
                for name, data in files.items():
                    bundle.writestr(name, data)
            digest = hashlib.sha256(runtime.read_bytes()).hexdigest()
            with patch.object(builder, 'RUNTIME_SHA256', digest):
                package, archive = builder.build_package(Path(directory) / 'output', runtime)
            self.assertEqual(package.name, builder.PORTABLE_PACKAGE_NAME)
            with zipfile.ZipFile(archive) as bundle:
                for name, data in files.items():
                    self.assertEqual(bundle.read(package.name + '/runtime/' + name), data)
                readme = bundle.read(package.name + '/先看这里.txt').decode('utf-8-sig')
                self.assertIn('本包已包含 Python 官方', readme)
                self.assertIn('runtime/LICENSE.txt', readme)

    def test_invalid_runtime_digest_fails_before_touching_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            package = output / builder.PORTABLE_PACKAGE_NAME
            package.mkdir()
            sentinel = package / 'config.json'
            sentinel.write_text('keep')
            invalid = output / 'invalid.zip'
            invalid.write_bytes(b'invalid runtime')
            with self.assertRaisesRegex(ValueError, '校验失败'):
                builder.build_package(output, invalid)
            self.assertEqual(sentinel.read_text(), 'keep')

    def test_runtime_archive_paths_are_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / 'invalid.zip'
            with zipfile.ZipFile(runtime, 'w') as bundle:
                bundle.writestr('../outside.exe', b'not a runtime')
            digest = hashlib.sha256(runtime.read_bytes()).hexdigest()
            with patch.object(builder, 'RUNTIME_SHA256', digest):
                with self.assertRaisesRegex(ValueError, '非法路径'):
                    builder.runtime_files(runtime)

    @unittest.skipUnless(os.name == 'nt', 'Windows batch launcher')
    def test_missing_python_shows_install_help_without_installing(self):
        env = os.environ.copy()
        env['PATH'] = str(Path(os.environ['SystemRoot']) / 'System32')
        with tempfile.TemporaryDirectory() as directory:
            package, _ = builder.build_package(directory)
            result = subprocess.run(
                [env['COMSPEC'], '/d', '/c', str(package / 'Start.bat')],
                input=b'', capture_output=True, timeout=15, env=env,
            )
        self.assertEqual(result.returncode, 1)
        output = result.stdout.decode('utf-8', errors='replace')
        self.assertIn('没有找到可用的 Python', output)
        self.assertIn('https://www.python.org/downloads/windows/', output)

    def test_archive_contains_only_allowlisted_clean_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            package, archive = builder.build_package(directory)
            with zipfile.ZipFile(archive) as bundle:
                self.assertIsNone(bundle.testzip())
                names = {name.removeprefix(builder.PACKAGE_NAME + '/') for name in bundle.namelist()}
                self.assertEqual(names, set(builder.SOURCE_FILES) | set(builder.GENERATED_FILES))
                self.assertFalse(any(name.endswith(('.exe', '.dll', '.pyd', '.log')) for name in names))
                self.assertNotIn('config.json', names)
                example = json.loads(bundle.read(builder.PACKAGE_NAME + '/config.example.json'))
                self.assertEqual(example['ai']['api_key'], '')
                self.assertEqual(example['file']['allowed_roots'], [])
                self.assertEqual(example['recent'], [])
                launcher = bundle.read(builder.PACKAGE_NAME + '/双击启动.bat')
                self.assertIn(b'\r\n', launcher)
                self.assertNotIn(b'\n', launcher.replace(b'\r\n', b''))
                for line in bundle.read(builder.PACKAGE_NAME + '/文件清单.sha256').decode().splitlines():
                    digest, name = line.split('  ', 1)
                    self.assertEqual(hashlib.sha256(bundle.read(builder.PACKAGE_NAME + '/' + name)).hexdigest(), digest)
            self.assertEqual(archive.with_suffix('.zip.sha256').read_text().split()[0], hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertTrue((package / 'Start.bat').is_file())

    def test_rebuild_preserves_receiver_config_and_documents(self):
        for name in ('config.json', 'my-notes.md', '我的文档/private.md', '我的文档/示例.md'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                package, _ = builder.build_package(directory)
                private = package / name
                private.parent.mkdir(parents=True, exist_ok=True)
                private.write_text('keep', encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, '输出目录已被使用'):
                    builder.build_package(directory)
                self.assertEqual(private.read_text(encoding='utf-8'), 'keep')

    def test_rebuild_can_replace_an_untouched_package(self):
        with tempfile.TemporaryDirectory() as directory:
            package, archive = builder.build_package(directory)
            self.assertEqual(builder.build_package(directory), (package, archive))

    def test_launcher_always_uses_loopback_and_browser_mode(self):
        args = browser_launcher.server_arguments(['--port', '8890', '--no-browser'])
        self.assertEqual(args, ['--browser', '--host', '127.0.0.1', '--port', '8890', '--no-browser'])

    def test_dragged_file_is_resolved_before_changing_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / '中文 示例.mmd'
            target.write_text('flowchart TD\nA-->B', encoding='utf-8')
            args = browser_launcher.server_arguments([str(target)])
            self.assertEqual(args[-1], str(target.resolve()))

    def test_old_python_gets_clear_error_before_server_import(self):
        with patch.object(browser_launcher.sys, 'version_info', (3, 9)), patch('builtins.print') as output:
            self.assertEqual(browser_launcher.main([]), 1)
            self.assertIn('3.10', output.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
