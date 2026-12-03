"""Distribution checks: keep private state out and verify the shipped archive."""
import contextlib
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build_exe


class TestDistribution(unittest.TestCase):
    def test_package_is_clean_and_checksum_matches_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / 'dist'
            output = dist / 'MermaidStudio'
            output.mkdir(parents=True)
            (output / 'MermaidStudio.exe').write_bytes(b'test executable')
            for asset in build_exe.DESKTOP_ASSETS:
                target = output / '_internal' / asset
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'test DLL')
            (root / 'config.json').write_text('{"api_key": "DO_NOT_SHARE"}')
            (root / 'server_access.log').write_text('private history')
            (root / 'demo.md').write_text('# Demo')
            with patch.multiple(build_exe, ROOT=root, DIST_DIR=dist, ASSETS_DIR=root / 'assets'), \
                    patch.object(build_exe, 'distribution', return_value=SimpleNamespace(files=[])), \
                    contextlib.redirect_stdout(io.StringIO()):
                package = build_exe.assemble_package('onedir')
                archive = build_exe.create_zip_archive(package)
            with zipfile.ZipFile(archive) as bundled:
                self.assertIsNone(bundled.testzip())
                names = bundled.namelist()
                self.assertTrue(any(name.endswith('/MermaidStudio.exe') for name in names))
                self.assertFalse(any(name.endswith(('config.json', '.log')) for name in names))
                self.assertNotIn(b'DO_NOT_SHARE', b''.join(bundled.read(name) for name in names))
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(archive.with_suffix('.zip.sha256').read_text().split()[0], digest)

    def test_cleaning_cannot_target_project_root_or_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch.object(build_exe, 'ROOT', root):
                for forbidden in (root, root.parent):
                    with self.subTest(path=forbidden), self.assertRaises(ValueError):
                        build_exe._validate_output_path(forbidden)
                build_exe._validate_output_path(root / 'dist' / 'MermaidStudio')

    def test_missing_non_native_loader_directory_blocks_distribution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for asset in build_exe.DESKTOP_ASSETS:
                if 'win-arm64' in asset:
                    continue
                target = root / '_internal' / asset
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'test DLL')
            with self.assertRaisesRegex(RuntimeError, 'win-arm64'):
                build_exe.validate_desktop_bundle(root)


if __name__ == '__main__':
    unittest.main()
