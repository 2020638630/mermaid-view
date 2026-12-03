"""
配置读写（config.json）。

- API Key 等敏感信息只存本地 config.json（已加入 .gitignore），前端经 /api/config
  只能拿到 has_key 布尔值，永远拿不到 Key 本身。
- 引入线程锁与临时文件原子替换（os.replace），防止多线程并发截断与配置丢失。
- 采用 Python 3.12 现代 Pathlib 与类型注解。
"""

import copy
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

# 只读静态资产目录（PyInstaller 冻结时解包至 sys._MEIPASS，源码态为当前项目根）
ASSETS_DIR = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))

# 用户数据可写持久化目录（PyInstaller 冻结时基于可执行程序所在目录，源码态为当前项目根）
IS_FROZEN = getattr(sys, 'frozen', False)
USER_DATA_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent

# 保留 ROOT 别名以兼容既有代码与测试夹具
ROOT = ASSETS_DIR
CONFIG_PATH = USER_DATA_DIR / 'config.json'

_CONFIG_LOCK = threading.Lock()

DEFAULTS: dict[str, Any] = {
    'ai': {
        'base_url': 'https://open.bigmodel.cn/api/paas/v4',
        'api_key': '',
        'model': 'glm-4.6',
        'temperature': 0.3,
        'timeout_s': 60,
        'proxy': '',
    },
    'file': {
        'allowed_roots': [],
    },
    'server': {
        'host': '127.0.0.1',
        'port': 8765,
    },
    'recent': [],
}


def _load_locked(target: Path) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULTS)
    if target.exists():
        try:
            content = target.read_text(encoding='utf-8')
            data = json.loads(content) if content.strip() else {}
        except (OSError, ValueError):
            data = {}

        if not isinstance(data, dict):
            return cfg

        for section in ('ai', 'file', 'server'):
            if isinstance(data.get(section), dict):
                cfg[section].update({k: v for k, v in data[section].items() if v is not None})
        if isinstance(data.get('recent'), list):
            cfg['recent'] = data['recent']
    return cfg


def load(path: Path | str = CONFIG_PATH) -> dict[str, Any]:
    """加载配置（线程安全），缺失项用默认值补齐。"""
    target = Path(path)
    with _CONFIG_LOCK:
        return _load_locked(target)


def _atomic_save_locked(cfg: dict[str, Any], target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(cfg, ensure_ascii=False, indent=2) + '\n'
    temp_file = tempfile.NamedTemporaryFile(
        mode='w',
        dir=target.parent,
        delete=False,
        encoding='utf-8'
    )
    try:
        temp_file.write(content)
        temp_file.flush()
        os.fsync(temp_file.fileno())
        temp_file.close()
        os.replace(temp_file.name, target)
    except Exception:
        if os.path.exists(temp_file.name):
            try:
                os.remove(temp_file.name)
            except OSError:
                pass
        raise


def save(cfg: dict[str, Any], path: Path | str = CONFIG_PATH):
    """保存配置（线程安全 + 临时文件原子替换写入，防范并发截断损坏）。"""
    target = Path(path)
    with _CONFIG_LOCK:
        _atomic_save_locked(cfg, target)


def update_recent(cfg: dict[str, Any], file_path: str, limit: int = 8):
    """把 file_path 提到最近文件最前，去重并截断。"""
    normalized = os.path.normcase(file_path)
    rec = [p for p in cfg.get('recent', []) if os.path.normcase(p) != normalized]
    rec.insert(0, file_path)
    cfg['recent'] = rec[:limit]


def update_config(modifier_fn: Any, path: Path | str = CONFIG_PATH) -> dict[str, Any]:
    """在全局配置锁保护下原子执行读取、修改和持久化落盘，杜绝多线程读-改-写竞态。"""
    target = Path(path)
    with _CONFIG_LOCK:
        cfg = _load_locked(target)
        modifier_fn(cfg)
        _atomic_save_locked(cfg, target)
        return cfg


def record_recent(file_path: str, limit: int = 8, path: Path | str = CONFIG_PATH) -> list[str]:
    """线程安全地在锁内完成 load -> update_recent -> atomic save，杜绝并发竞争丢失。"""
    def _mutate(cfg: dict[str, Any]):
        update_recent(cfg, file_path, limit)
    res_cfg = update_config(_mutate, path=path)
    return res_cfg.get('recent', [])
