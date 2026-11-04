"""
config 单元测试：测试多线程高并发下配置加载、保存的原子性与数据完整性。
"""

import concurrent.futures
import shutil
import tempfile
import unittest
from pathlib import Path

import config as cfg_module


class TestConfigConcurrency(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.config_path = Path(self.test_dir) / 'test_config.json'
        initial = cfg_module.load()
        initial['ai']['model'] = 'test-init'
        cfg_module.save(initial, self.config_path)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_concurrent_read_and_write(self):
        errors = []

        def worker_write(idx: int):
            try:
                cfg = cfg_module.load(self.config_path)
                cfg['ai']['model'] = f'model-{idx}'
                cfg_module.save(cfg, self.config_path)
            except Exception as e:
                errors.append(('write', e))

        def worker_read():
            try:
                cfg = cfg_module.load(self.config_path)
                # 验证绝不会读到空字典或损坏字典
                if 'ai' not in cfg or 'model' not in cfg['ai']:
                    errors.append(('read', 'corrupted cfg'))
            except Exception as e:
                errors.append(('read', e))

        # 启动 20 个并发写线程和 20 个并发读线程
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = []
            for i in range(20):
                futures.append(executor.submit(worker_write, i))
                futures.append(executor.submit(worker_read))
            concurrent.futures.wait(futures)

        self.assertEqual(errors, [], f"并发读写出现异常: {errors}")
        final_cfg = cfg_module.load(self.config_path)
        self.assertTrue(final_cfg['ai']['model'].startswith('model-'))

    def test_concurrent_record_recent(self):
        # 验证并发写入最近文件列表不会发生数据竞争截断或损坏
        errors = []

        def worker_recent(idx: int):
            try:
                cfg_module.record_recent(f'/path/to/file_{idx}.md', limit=8, path=self.config_path)
            except Exception as e:
                errors.append(e)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(worker_recent, i) for i in range(25)]
            concurrent.futures.wait(futures)

        self.assertEqual(errors, [])
        final_cfg = cfg_module.load(self.config_path)
        recent = final_cfg.get('recent', [])
        self.assertLessEqual(len(recent), 8)
        self.assertTrue(all(p.startswith('/path/to/file_') for p in recent))


if __name__ == '__main__':
    unittest.main()
