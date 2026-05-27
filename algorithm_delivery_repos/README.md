# 算法交付仓库集合

本目录下包含 3 个彼此独立的 git 仓库：

- `accident_report_extraction`：事故报告提取，包含 Step1 到 Step5，Step5 使用 V4 版本，并附带 JSON 转 Markdown 工具。
- `regulation_extraction`：法律法规提取，从 MinerU 转换结果生成 `document.md`。
- `hazard_album_extraction`：隐患图集提取，从 MinerU 转换结果生成章节目录、图片和 `section_info.txt`。

每个子目录都可以单独复制、初始化、提交和运行。输入数据、运行输出、虚拟环境和缓存文件默认不进入 git。
