# 法律法规提取代码使用说明

本文只说明代码部署、输入输出和运行方式。该仓库从 MinerU 转换后的 `*_content_list.json` 开始处理，最终输出 Markdown。

## 部署要求

- Python 3.10 及以上。
- 需要 `openai` Python SDK。
- 需要 DeepSeek/OpenAI 兼容接口密钥：可通过 `--api-key` 传入，或设置 `DEEPSEEK_API_KEY`。

安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

## 输入输出

默认输入目录：

```text
Mineru_changed/
  文档名/
    auto/
      *_content_list.json
      images/
```

默认输出目录：

```text
regulation/
  文档名/
    content_list.json
    document.md
    images/
```

## 运行方式

处理默认输入目录下所有文档：

```powershell
python final_extractor.py
```

指定输入输出目录：

```powershell
python final_extractor.py --input-dir .\Mineru_changed --output-dir .\regulation
```

只处理某一个文档目录名：

```powershell
python final_extractor.py --input-dir .\Mineru_changed --output-dir .\regulation --doc "建筑法"
```

通过命令行传入密钥：

```powershell
python final_extractor.py --input-dir .\Mineru_changed --output-dir .\regulation --api-key "你的 DeepSeek API Key"
```

## 文件说明

- `final_extractor.py`：主程序。读取 MinerU 的 `auto/*_content_list.json`，复制图片目录，生成整理后的 `content_list.json` 和最终 `document.md`。
- `requirements.txt`：Python 三方依赖。
- `.gitignore`：忽略输入数据、输出结果、虚拟环境和 Python 缓存。

## 注意事项

- 输入目录下只有包含 `auto/*_content_list.json` 的文档会被处理。
- 输出目录存在时会复用，单个文档的 `images/` 目录会被重新复制。
- `--enable-heuristics` 默认关闭，需要额外启发式后处理时再启用。
