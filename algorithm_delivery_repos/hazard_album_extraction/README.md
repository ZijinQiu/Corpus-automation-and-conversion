# 隐患图集提取代码使用说明

本文只说明代码部署、输入输出和运行方式。该仓库从 MinerU 转换后的 `*_content_list.json` 开始处理。

## 部署要求

- Python 3.10 及以上。
- 不依赖第三方 Python 包。

可选创建虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 输入输出

默认输入目录：

```text
Mineru_changed/
  隐患图集/
    图集文档名/
      auto/
        *_content_list.json
        images/
```

默认输出目录：

```text
hazard_album_output/
  图集文档名/
    4 工程实体安全隐患/
      ...
        section_info.txt
        隐患图片1.*
        隐患图片2.*
        正确实例.*
```

## 运行方式

使用默认目录：

```powershell
python extract_hazard_album.py
```

指定输入输出目录：

```powershell
python extract_hazard_album.py --input-dir ".\Mineru_changed\隐患图集" --output-dir .\hazard_album_output
```

## 文件说明

- `extract_hazard_album.py`：主程序。读取 MinerU 的 `auto/*_content_list.json`，筛选 `4 工程实体安全隐患` 下有图片的章节，复制图片并生成 `section_info.txt`。
- `requirements.txt`：依赖说明。
- `.gitignore`：忽略输入数据、输出结果、虚拟环境和 Python 缓存。

## 注意事项

- 程序启动时会删除并重建输出目录，请不要把需要保留的文件放在 `--output-dir` 中。
- 只有带有图片的目标章节会输出。
- `section_info.txt` 包含 `隐患问题`、`风险分析`、`整改措施`、`规范要求` 四类文本字段。
