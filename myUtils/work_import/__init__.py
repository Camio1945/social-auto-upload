# -*- coding: utf-8 -*-
"""作品库回填：用已保存的 cookie 抓取各平台作品列表，导入 published_work。

命令行用法见 myUtils/work_import/__main__.py：
    python -m myUtils.work_import --account 代码胡 --apply
"""

from myUtils.work_import.runner import build_records, run_import

__all__ = ["build_records", "run_import"]
