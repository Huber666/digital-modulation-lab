"""GUI 单元测试使用离屏 Qt，实际窗口由 audit_project 单独验收。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
