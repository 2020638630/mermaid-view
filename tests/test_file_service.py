"""
file_service 单元测试：测试安全白名单控制、目录穿越拦截与读写并发冲突控制。
"""

import os
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from file_service import FileService, FileServiceError


class TestFileService(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.service = FileService([self.test_dir])

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_read_and_write_file(self):
        file_path = os.path.join(self.test_dir, "test.md")
        res = self.service.write_file(file_path, "# Hello World\n")
        self.assertTrue(res['ok'])

        read_res = self.service.read_file(file_path)
        self.assertEqual(read_res['content'], "# Hello World\n")
        self.assertEqual(read_res['filename'], "test.md")

    def test_directory_traversal_blocked(self):
        # 尝试使用 .. 越界读取
        bad_path = os.path.join(self.test_dir, "..", "outside.md")
        with self.assertRaises(FileServiceError) as ctx:
            self.service.write_file(bad_path, "hack")
        self.assertIn("不在允许的目录白名单内", str(ctx.exception))

    def test_disallowed_extension_blocked(self):
        bad_file = os.path.join(self.test_dir, "script.py")
        with self.assertRaises(FileServiceError) as ctx:
            self.service.write_file(bad_file, "print('bad')")
        self.assertIn("不支持的文件类型", str(ctx.exception))

    def test_optimistic_lock_conflict(self):
        file_path = os.path.join(self.test_dir, "conflict.md")
        res1 = self.service.write_file(file_path, "v1")
        mtime1 = res1['mtime']

        # 模拟外部写入改动了文件
        import time
        time.sleep(0.05)
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write("v2 external")
        os.utime(file_path, (time.time() + 5, time.time() + 5))

        # 带上旧的 base_mtime 写入，预期冲突
        res2 = self.service.write_file(file_path, "v3 local", base_mtime=mtime1)
        self.assertFalse(res2.get('ok', False))
        self.assertTrue(res2.get('conflict', False))

        # 开启 force=True 强制覆盖，预期成功
        res3 = self.service.write_file(file_path, "v3 local forced", base_mtime=mtime1, force=True)
        self.assertTrue(res3.get('ok', False))
        self.assertFalse(res3.get('conflict', False))
        self.assertEqual(self.service.read_file(file_path)['content'], "v3 local forced")

    def test_fast_external_change_is_not_ignored(self):
        path = Path(self.test_dir) / 'fast.md'
        saved = self.service.write_file(str(path), 'original')
        path.write_text('external', encoding='utf-8')
        os.utime(path, ns=(path.stat().st_atime_ns, int(saved['mtime'] * 1e9) + 100_000_000))
        result = self.service.write_file(str(path), 'local', saved['mtime'])
        self.assertTrue(result['conflict'])
        self.assertEqual(path.read_text(encoding='utf-8'), 'external')

    def test_existing_file_needs_explicit_overwrite(self):
        path = str(Path(self.test_dir) / 'existing.md')
        self.service.write_file(path, 'original')
        self.assertTrue(self.service.write_file(path, 'new')['conflict'])
        self.assertTrue(self.service.write_file(path, 'new', force=True)['ok'])

    def test_failed_replace_preserves_original_and_cleans_temp(self):
        path = Path(self.test_dir) / 'original.md'
        saved = self.service.write_file(str(path), 'original')
        with patch('file_service.os.replace', side_effect=OSError('simulated failure')):
            with self.assertRaises(FileServiceError):
                self.service.write_file(str(path), 'new', saved['mtime'])
        self.assertEqual(path.read_text(encoding='utf-8'), 'original')
        self.assertEqual(list(Path(self.test_dir).iterdir()), [path])

    def test_invalid_content_and_timestamp_preserve_original(self):
        path = Path(self.test_dir) / 'original.md'
        saved = self.service.write_file(str(path), 'original')
        for content, mtime in ((None, saved['mtime']), ('new', 'NaN'), ('new', 'invalid')):
            with self.subTest(content=content, mtime=mtime), self.assertRaises(FileServiceError):
                self.service.write_file(str(path), content, mtime)
            self.assertEqual(path.read_text(encoding='utf-8'), 'original')

    def test_two_concurrent_saves_cannot_both_use_same_version(self):
        path = str(Path(self.test_dir) / 'parallel.md')
        saved = self.service.write_file(path, 'original')
        os.utime(path, (saved['mtime'] - 5, saved['mtime'] - 5))
        base = Path(path).stat().st_mtime
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda content: self.service.write_file(path, content, base), ('one', 'two')))
        self.assertEqual(sum(r.get('ok', False) for r in results), 1)
        self.assertEqual(sum(r.get('conflict', False) for r in results), 1)


if __name__ == '__main__':
    unittest.main()
