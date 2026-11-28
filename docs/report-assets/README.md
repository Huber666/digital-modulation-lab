# 报告生成资料

`data.json` 保存正文使用的配置、指标、BER 计数与区间、效率和独立种子验证数据。PNG 是这些案例的印刷图及实际界面截图。

在项目 Python 环境运行 `tools/check_report_data.py`，重新计算各链路案例并复核理论值。运行 `tools/report_figures.py` 重新生成实验图，保留已记录的 BER 抽样数据、独立种子记录和界面截图。界面截图来自 2026 年 11 月 20 日实际运行的标准链路。

`equations.md` 保存公式源文本，使用 Pandoc 转为 `equations.docx`，命令为 `pandoc docs/report-assets/equations.md -o docs/report-assets/equations.docx`。公式采用可编辑的 Word OMML 格式。

运行 `tools/build_report.py` 生成中文 Word 报告，需要 python-docx、lxml 和 fonttools。生成过程调用 `tools/report_fonts.py`，明确中文、英文与数学符号字体，并将 Windows 本机的 SimSun、SimHei、Times New Roman（含粗体、斜体、粗斜体）、Cambria Math 字体完整嵌入 DOCX。仅嵌入字体自身 fsType 标记允许可编辑嵌入的字体，保留字体许可信息；不单独分发字体文件。作者环境需要这些字体，阅读端可由支持字体嵌入的 Word 加载文档内字体。Word 报告可通过 Microsoft Word 导出 PDF。报告制作时使用 Codex 提供的文档 Python 环境，仿真计算使用项目 Python 环境。

`tools/build_report.py` 保留早期排版生成逻辑，仅输出到 `_scratch/report_generated/`。它不包含随后由用户完成的格式调整、GitHub 地址和个人 AI 心得，不用于替换 `docs/` 下的最终报告。

报告与原始数据对应关系和两轮检查证据记在 `docs/report-review.md`。课程要求原件独立保留，不作为代码或报告资源自动上传。
