"""
文件服务：支持读写、stat、目录浏览与路径白名单安全校验。

安全与健壮性：
1. 路径必须落在 allowed_roots 之一，且通过 resolve() 校验，防止 .. 穿透。
2. 仅支持白名单扩展名：.md, .markdown, .mmd, .txt。
3. 读写均采用 UTF-8 编码，读取时自动剥离 BOM。
4. 写入支持 base_mtime 乐观并发控制，带类型异常保护，防止覆盖外部编辑。
5. 采用 Python 3.12 现代语法与 raise ... from e 异常链路追踪。
"""

from pathlib import Path
from typing import Any

ALLOWED_EXTENSIONS = {'.md', '.markdown', '.mmd', '.txt'}


class FileServiceError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


class FileService:
    def __init__(self, allowed_roots: list[str] | None = None):
        self.allowed_roots: list[Path] = []
        self.set_allowed_roots(allowed_roots or [])

    def set_allowed_roots(self, roots: list[str]):
        resolved = []
        for r in roots:
            try:
                p = Path(r).resolve()
                if p.exists() and p.is_dir():
                    resolved.append(p)
            except Exception:
                continue
        # 原子性替换列表
        self.allowed_roots = list(resolved)

    def _resolve_and_validate(self, raw_path: str, must_exist: bool = True) -> Path:
        if not raw_path or not raw_path.strip():
            raise FileServiceError('路径不能为空', 400)

        p = Path(raw_path.strip())
        try:
            resolved = p.resolve()
        except Exception as e:
            raise FileServiceError(f'非法路径: {e}', 400) from e

        if not self.allowed_roots:
            raise FileServiceError('服务端未配置允许访问的目录白名单', 403)

        allowed = any(
            resolved == root or resolved.is_relative_to(root)
            for root in self.allowed_roots
        )
        if not allowed:
            raise FileServiceError('访问路径不在允许的目录白名单内', 403)

        if must_exist and not resolved.exists():
            raise FileServiceError('文件不存在', 404)

        return resolved

    def _check_extension(self, path: Path):
        ext = path.suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            allowed_list = ', '.join(sorted(ALLOWED_EXTENSIONS))
            raise FileServiceError(f'不支持的文件类型 "{ext}"，仅支持: {allowed_list}', 400)

    def read_file(self, raw_path: str) -> dict[str, Any]:
        path = self._resolve_and_validate(raw_path, must_exist=True)
        if not path.is_file():
            raise FileServiceError('指定路径不是普通文件', 400)
        self._check_extension(path)

        stat = path.stat()
        try:
            with open(path, 'r', encoding='utf-8-sig') as f:
                content = f.read()
        except UnicodeDecodeError as e:
            raise FileServiceError('文件编码必须为 UTF-8', 400) from e
        except OSError as e:
            raise FileServiceError(f'读取文件失败: {e}', 500) from e

        return {
            'path': str(path),
            'filename': path.name,
            'content': content,
            'mtime': stat.st_mtime,
            'size': stat.st_size,
            'is_mmd': path.suffix.lower() == '.mmd',
        }

    def write_file(self, raw_path: str, content: str, base_mtime: float | int | str | None = None, force: bool = False) -> dict[str, Any]:
        path = self._resolve_and_validate(raw_path, must_exist=False)
        self._check_extension(path)

        if path.exists():
            if not path.is_file():
                raise FileServiceError('目标路径已存在但不是普通文件', 400)
            cur_stat = path.stat()
            # 乐观锁：若非强制模式 (force=False) 且提供了有效 base_mtime，差距超过 0.5 秒返回 409 冲突
            if not force and base_mtime is not None:
                try:
                    parsed_mtime = float(base_mtime)
                    if abs(cur_stat.st_mtime - parsed_mtime) > 0.5:
                        return {
                            'ok': False,
                            'conflict': True,
                            'message': '文件已被外部修改，请先确认是否覆盖',
                            'current_mtime': cur_stat.st_mtime,
                        }
                except (ValueError, TypeError):
                    pass  # 忽略非法格式的 base_mtime 参数
        else:
            path.parent.mkdir(parents=True, exist_ok=True)

        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
        except OSError as e:
            raise FileServiceError(f'写入文件失败: {e}', 500) from e

        stat = path.stat()
        return {
            'ok': True,
            'path': str(path),
            'mtime': stat.st_mtime,
            'size': stat.st_size,
        }

    def stat_file(self, raw_path: str) -> dict[str, Any]:
        path = self._resolve_and_validate(raw_path, must_exist=True)
        stat = path.stat()
        return {
            'path': str(path),
            'mtime': stat.st_mtime,
            'size': stat.st_size,
            'exists': True,
        }

    def browse_dir(self, raw_path: str | None = None) -> dict[str, Any]:
        if not raw_path or not raw_path.strip():
            if not self.allowed_roots:
                return {'current': '', 'parent': None, 'entries': []}
            target = self.allowed_roots[0]
        else:
            target = self._resolve_and_validate(raw_path, must_exist=True)

        if not target.is_dir():
            raise FileServiceError('目标不是目录', 400)

        entries = []
        try:
            for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                if item.name.startswith('.'):
                    continue
                if item.is_dir():
                    entries.append({
                        'name': item.name,
                        'path': str(item),
                        'is_dir': True,
                    })
                elif item.suffix.lower() in ALLOWED_EXTENSIONS:
                    stat = item.stat()
                    entries.append({
                        'name': item.name,
                        'path': str(item),
                        'is_dir': False,
                        'size': stat.st_size,
                        'mtime': stat.st_mtime,
                    })
        except OSError as e:
            raise FileServiceError(f'遍历目录失败: {e}', 500) from e

        parent = None
        target_parent = target.parent
        if any(target_parent == r or target_parent.is_relative_to(r) for r in self.allowed_roots):
            parent = str(target_parent)

        return {
            'current': str(target),
            'parent': parent,
            'entries': entries,
        }
