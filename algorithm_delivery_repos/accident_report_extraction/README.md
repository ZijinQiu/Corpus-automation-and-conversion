# 事故报告提取代码使用说明

本文只说明代码部署、输入输出和运行方式。仓库内 Step5 使用 `Step5_ontology_agent_v4.py`。

## 部署要求

- Python 3.10 到 3.13。
- Step1 转 Word 时，Windows 推荐安装 Microsoft Word；没有 Word 时 `.docx` 会尝试基础 PDF 生成，格式保真度会降低。`.doc` 在 Windows 上依赖 `pywin32` 和 Microsoft Word。
- Step2 需要本机已安装 MinerU，并且 Python 环境能 import `mineru`。
- Step3 和 Step5 需要 DeepSeek/OpenAI 兼容接口密钥：`DEEPSEEK_API_KEY`。
- 如使用 GPU 解析 PDF，可按 MinerU 环境配置 CUDA。

安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e "C:\path\to\MinerU-master"
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

## 目录约定

默认路径已改为当前仓库内的相对目录：

- `input_file_mix/`：原始 `.doc`、`.docx`、`.pdf`。
- `input_file_pdf/`：Step1 输出 PDF。
- `Mineru_changed/`：Step2 输出的 MinerU 转换结果，要求每个文档下有 `auto/`。
- `Dataset/`：Step3/Step4 输出的分章节 Markdown 数据。
- `ontology_output_v2/`：Step5 输出的抽取 JSON 和 memory JSON。
- `ontology_markdown/`：`jsonn2markdown.py` 输出的最终 Markdown。

## 运行流程

1. Word/PDF 转 PDF：

```powershell
python Step1_batch_word2pdf.py -i .\input_file_mix -o .\input_file_pdf
```

2. PDF/图片经 MinerU 转换：

```powershell
python Step2_batch_pdf_converter.py -p .\input_file_pdf -o .\Mineru_changed -b pipeline -m auto -l ch
```

3. 对 MinerU 输出的 Markdown 建立文档目录：

```powershell
python Step3_organize_by_headings_llm.py
```

4. 按 `hierarchy_analysis.json` 重写 Markdown 标题层级：

```powershell
python Step4_rewrite_markdown_headings.py --dataset-dir .\Dataset
```

先预览不修改文件：

```powershell
python Step4_rewrite_markdown_headings.py --dataset-dir .\Dataset --dry-run
```

5. 用 V4 抽取事故报告结构化结果：

```powershell
python Step5_ontology_agent_v4.py
```

输出文件位于 `ontology_output_v2/`，主要包括：

- `*_ontology.json`
- `*_memory.json`
- `_processing_summary.json`

6. 将 Step5 JSON 转成最终 Markdown：

```powershell
python jsonn2markdown.py
```

输出文件位于 `ontology_markdown/`。

## 文件说明

- `Step1_batch_word2pdf.py`：批量把 Word 或 PDF 输入统一为 PDF。
- `Step2_batch_pdf_converter.py`：调用 MinerU，把 PDF/图片转换为 Markdown、content list 和图片资源。
- `Step3_organize_by_headings_llm.py`：读取 `Mineru_changed/*/auto/*.md`，生成 `Dataset/<文档名>/` 目录、章节 Markdown、`hierarchy_analysis.json` 和图片副本。
- `Step4_rewrite_markdown_headings.py`：根据 `hierarchy_analysis.json` 直接更新 `Dataset` 中主 Markdown 的标题层级。
- `Step5_ontology_agent_v4.py`：读取 `Dataset` 中 Markdown 和 `ontology_v2.json`，输出事故报告抽取 JSON。
- `jsonn2markdown.py`：把 `ontology_output_v2/*_ontology.json` 转换为最终 Markdown。
- `ontology_v2.json`：Step5 使用的字段结构配置。
