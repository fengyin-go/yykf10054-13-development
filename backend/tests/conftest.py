"""pytest 全局隔离：每个测试会话使用独立的临时 sqlite，避免污染运行期数据。"""
import os
import tempfile
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="fault-diagnosis-pytest-")
os.environ.setdefault("WORKBENCH_DB", str(Path(_TMP_DIR) / "workbench.sqlite3"))
