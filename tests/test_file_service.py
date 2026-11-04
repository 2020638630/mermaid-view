"""
file_service 单元测试：测试安全白名单控制、目录穿越拦截与读写并发冲突控制。
"""

import os
import shutil
import tempfile
import unittest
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


if __name__ == '__main__':
    unittest.main()
