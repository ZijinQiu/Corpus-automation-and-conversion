"""
═══════════════════════════════════════════════════════════════════════════════
                   事故报告本体论驱动的智能处理 Agent
═══════════════════════════════════════════════════════════════════════════════

架构说明：
本 Agent 系统基于本体论（Ontology）设计，将事故调查报告转化为层级化的结构信息。

┌─────────────────────────────────────────────────────────────────────────────┐
│                           AGENT 架构全景图                                    │
└─────────────────────────────────────────────────────────────────────────────┘

        ┌───────────────────────────────────────────────────────┐
        │                   输入: Markdown 文件                  │
        │            (已由 Step3_organize_by_headings_llm.py           │
        │                  重写标题层级的文件)                    │
        └────────────────────┬──────────────────────────────────┘
                             │
                             ▼
        ┌─────────────────────────────────────────────────────────┐
        │            1️⃣  HeaderExtractor 标题提取器               │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │  功能: 提取 MD 文件的所有标题层级                  │  │
        │  │  输出: [{level: 1, title: "...", content: "..."}] │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │  存入 Memory Pool
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │               Memory Pool (记忆池)                       │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │ document_path:   文档路径                         │  │
        │  │ document_content: 完整文档内容                    │  │
        │  │ headers:         提取的标题层级列表                │  │
        │  │ split_plan:      LLM生成的拆分方案                │  │
        │  │ chunks:          拆分后的文档块                    │  │
        │  │ extracted_data:  提取的本体论数据                 │  │
        │  │ ontology:        本体论结构                       │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │  读取 ontology.json
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │            2️⃣  SplitPlanner 拆分规划器                  │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │  功能: LLM 根据本体论和标题层级生成拆分方案       │  │
        │  │  输入: headers + ontology                         │  │
        │  │  输出: 拆分方案 {                                 │  │
        │  │          "chunk_1": {                             │  │
        │  │             "ontology_category": "事故基本情况",  │  │
        │  │             "header_ranges": [[0, 5]],            │  │
        │  │             "reason": "..."                       │  │
        │  │          }                                        │  │
        │  │        }                                          │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │  存入 Memory Pool
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │           3️⃣  DocumentSplitter 文档拆分器               │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │  功能: 根据拆分方案执行文档切分                   │  │
        │  │  输入: split_plan + document_content              │  │
        │  │  输出: chunks = [{                                │  │
        │  │           "chunk_id": "chunk_1",                  │  │
        │  │           "ontology_category": "事故基本情况",    │  │
        │  │           "content": "完整的原文内容...",         │  │
        │  │           "headers_included": [...]               │  │
        │  │         }]                                        │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │  存入 Memory Pool
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │        4️⃣  InformationExtractor 信息提取器              │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │  功能: 严格按照本体论提取信息(复制原文,不改写)   │  │
        │  │  策略:                                            │  │
        │  │    - copy_exact: 精确复制字段值                   │  │
        │  │    - copy_section: 复制整段内容                   │  │
        │  │    - list_extract: 逐条复制列表                   │  │
        │  │    - structured_extract: 按schema复制对象         │  │
        │  │    - structured_list_extract: 按schema复制列表    │  │
        │  │                                                   │  │
        │  │  输入: chunk + ontology_category                  │  │
        │  │  输出: 提取的结构化数据                           │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │  存入 Memory Pool
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │         5️⃣  OntologySerializer 序列化器                 │
        │  ┌───────────────────────────────────────────────────┐  │
        │  │  功能: 按本体论结构组织数据并序列化为JSON         │  │
        │  │  输入: extracted_data (各chunk提取的数据)         │  │
        │  │  输出: 符合本体论结构的完整JSON文件               │  │
        │  │  {                                                │  │
        │  │    "报告元信息": {...},                           │  │
        │  │    "事故基本情况": {...},                         │  │
        │  │    "事故经过与性质": {...},                       │  │
        │  │    "人员伤亡情况": {...},                         │  │
        │  │    "事故原因分析": {...},                         │  │
        │  │    "责任认定": {...}                              │  │
        │  │  }                                                │  │
        │  └───────────────────────────────────────────────────┘  │
        └───────────────────────┬─────────────────────────────────┘
                                │
                                ▼
        ┌─────────────────────────────────────────────────────────┐
        │                输出: JSON 文件                           │
        │           (符合本体论结构的事故报告数据)                 │
        └─────────────────────────────────────────────────────────┘


┌─────────────────────────────────────────────────────────────────────────────┐
│                         核心设计原则                                          │
└─────────────────────────────────────────────────────────────────────────────┘

1. 本体论驱动 (Ontology-Driven)
   - 本体论定义了事故报告的标准分析框架
   - 所有提取操作严格遵循本体论定义的字段和策略

2. 严格原文复制 (Exact Copy)
   - 提取策略强调 "copy_exact" 而非 "generate"
   - LLM 的角色是 "定位和复制"，而非 "理解和改写"
   - 保证数据的原始性和准确性

3. 记忆池设计 (Memory Pool)
   - 各模块间通过统一的记忆池传递数据
   - 支持数据追溯和调试
   - 便于扩展新的处理模块

4. 策略可配置 (Strategy Configurable)
   - 提取策略在 ontology.json 中配置
   - 支持自定义 prompt_template
   - 灵活适应不同类型的字段提取需求

═══════════════════════════════════════════════════════════════════════════════
作者: Zijin Qiu
版本: v1.0
日期: 2026-01-20
═══════════════════════════════════════════════════════════════════════════════
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from openai import OpenAI
import copy
import hashlib
import os


# ═══════════════════════════════════════════════════════════════════════════
#                           LLM 配置
# ═══════════════════════════════════════════════════════════════════════════

MODEL = "deepseek-chat"
API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
BASE_URL = "https://api.deepseek.com"

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)


CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "1").lower() not in ("0", "false", "no", "off")
CACHE_PATH = Path(__file__).with_name("llm_cache_v4.json")

class LLMCache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._cache = {}
        self.hits = 0
        self.misses = 0
        self.bypassed = 0
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                self._cache = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                self._cache = {}

    def _save(self):
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(self._cache, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(self.path)

    def get(self, key: str) -> str:
        return self._cache.get(key)

    def set(self, key: str, value: str):
        self._cache[key] = value
        self._save()

    def reset_stats(self):
        self.hits = 0
        self.misses = 0
        self.bypassed = 0

    def stats(self) -> Dict[str, Any]:
        total = self.hits + self.misses
        hit_rate = (self.hits / total) if total else 0.0
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": hit_rate,
            "bypassed": self.bypassed
        }

def _hash_request(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def llm_chat(messages, model: str = None, temperature: float = 0.0, max_tokens: int = 2048, **kwargs) -> str:
    model = model or MODEL
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens
    }
    for key, value in kwargs.items():
        if value is not None:
            payload[key] = value
    if not CACHE_ENABLED:
        _LLM_CACHE.bypassed += 1
        response = client.chat.completions.create(**payload)
        content = response.choices[0].message.content or ""
        return content
    cache_key = _hash_request(payload)
    cached = _LLM_CACHE.get(cache_key)
    if cached is not None:
        _LLM_CACHE.hits += 1
        return cached
    _LLM_CACHE.misses += 1
    response = client.chat.completions.create(**payload)
    content = response.choices[0].message.content or ""
    _LLM_CACHE.set(cache_key, content)
    return content


_LLM_CACHE = LLMCache(CACHE_PATH)



# ═══════════════════════════════════════════════════════════════════════════
#                       Memory Pool (记忆池)
# ═══════════════════════════════════════════════════════════════════════════

class MemoryPool:
    """
    记忆池：用于在 Agent 各模块间传递和存储数据

    设计目的：
    1. 统一的数据存储接口
    2. 支持数据版本追溯
    3. 便于调试和日志记录
    """

    def __init__(self):
        self.memory = {
            "document_path": None,           # 文档路径
            "document_content": None,        # 完整文档内容
            "headers": [],                   # 提取的标题层级
            "ontology": None,                # 本体论结构
            "split_plan": None,              # 拆分方案
            "chunks": [],                    # 拆分后的文档块
            "extracted_data": {},            # 提取的数据
            "processing_log": [],            # 处理日志
        }

    def set(self, key: str, value: Any):
        """存储数据到记忆池"""
        self.memory[key] = value
        self.log(f"Memory updated: {key}")

    def get(self, key: str) -> Any:
        """从记忆池获取数据"""
        return self.memory.get(key)

    def log(self, message: str):
        """记录处理日志"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        self.memory["processing_log"].append(log_entry)
        print(f"  📝 {message}")

    def _convert_to_serializable(self, obj):
        """
        递归转换对象为可序列化格式

        处理:
        - Path 对象 → 字符串
        - 其他不可序列化对象 → 字符串表示
        """
        if isinstance(obj, Path):
            return str(obj)
        elif isinstance(obj, dict):
            return {key: self._convert_to_serializable(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [self._convert_to_serializable(item) for item in obj]
        elif isinstance(obj, (str, int, float, bool, type(None))):
            return obj
        else:
            # 其他类型转换为字符串
            return str(obj)

    def save_memory(self, output_path: str):
        """保存记忆池到文件（用于调试）"""
        # 创建可序列化的副本
        serializable_memory = copy.deepcopy(self.memory)

        # 转换所有不可序列化对象
        serializable_memory = self._convert_to_serializable(serializable_memory)

        # 截断过长的内容
        if serializable_memory.get("document_content"):
            content = serializable_memory["document_content"]
            if isinstance(content, str) and len(content) > 1000:
                serializable_memory["document_content"] = content[:1000] + "...(truncated)"

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(serializable_memory, f, ensure_ascii=False, indent=2)


# ═══════════════════════════════════════════════════════════════════════════
#                   1️⃣ HeaderExtractor (标题提取器)
# ═══════════════════════════════════════════════════════════════════════════

class HeaderExtractor:
    """
    标题提取器：从 Markdown 文件中提取标题层级结构

    输入: Markdown 文件内容
    输出: [{level: 1, title: "...", content: "...", start_line: 0, end_line: 10}, ...]
    """

    @staticmethod
    def extract(md_content: str, memory_pool: MemoryPool) -> List[Dict]:
        """
        提取标题层级

        Args:
            md_content: Markdown 文件内容
            memory_pool: 记忆池

        Returns:
            标题列表
        """
        memory_pool.log("HeaderExtractor: 开始提取标题层级")

        lines = md_content.split('\n')
        headers = []
        current_header = None
        first_header_line = None  # 记录第一个标题的行号

        # 先找到第一个标题的位置
        for i, line in enumerate(lines):
            if line.strip().startswith('#'):
                first_header_line = i
                break

        # 如果第一个标题之前有内容，创建一个虚拟的"文档开头"标题
        if first_header_line is not None and first_header_line > 0:
            preamble_content = '\n'.join(lines[0:first_header_line]).strip()
            if preamble_content:  # 只有非空内容才添加
                headers.append({
                    'index': 0,
                    'level': 0,
                    'title': '文档开头（基本信息）',
                    'start_line': 0,
                    'end_line': first_header_line - 1,
                    'content': preamble_content
                })
                memory_pool.log("HeaderExtractor: 检测到文档开头有基本信息（不在标题层级下）")

        for i, line in enumerate(lines):
            line_stripped = line.strip()

            # 检查是否是标题行
            if line_stripped.startswith('#'):
                # 保存上一个标题
                if current_header:
                    current_header['end_line'] = i - 1
                    current_header['content'] = '\n'.join(lines[current_header['start_line']:i]).strip()
                    headers.append(current_header)

                # 创建新标题
                level = len(line_stripped) - len(line_stripped.lstrip('#'))
                title = line_stripped.lstrip('#').strip()

                current_header = {
                    'index': len(headers),
                    'level': level,
                    'title': title,
                    'start_line': i,
                    'end_line': None,
                    'content': ''
                }

        # 保存最后一个标题
        if current_header:
            current_header['end_line'] = len(lines) - 1
            current_header['content'] = '\n'.join(lines[current_header['start_line']:]).strip()
            headers.append(current_header)

        memory_pool.log(f"HeaderExtractor: 提取到 {len(headers)} 个标题")
        memory_pool.set("headers", headers)

        return headers


# ═══════════════════════════════════════════════════════════════════════════
#                   2️⃣ SplitPlanner (拆分规划器)
# ═══════════════════════════════════════════════════════════════════════════
class HeaderSummarizer:
    """
    为每个标题段落生成 1-2 句摘要，用于后续拆分规划。
    """

    SUMMARY_MAX_CHARS = 3000
    BATCH_CHAR_LIMIT = 12000
    UNIT_LABELS = [
        "建设单位",
        "施工单位",
        "专业分包单位",
        "分包单位",
        "监理单位",
        "总承包单位",
        "承建单位",
        "设计单位",
        "勘察单位"
    ]

    @staticmethod
    def summarize(memory_pool: MemoryPool) -> List[Dict]:
        headers = memory_pool.get("headers") or []
        if not headers:
            memory_pool.log("HeaderSummarizer: 未找到标题，跳过摘要")
            return headers

        if all("summary" in h for h in headers):
            memory_pool.log("HeaderSummarizer: 已存在摘要，跳过")
            return headers

        memory_pool.log("HeaderSummarizer: 开始生成标题摘要")

        summaries = {}
        batches = []
        current = []
        current_len = 0

        for header in headers:
            content = (header.get("content") or "").strip()
            if not content:
                summaries[header["index"]] = header.get("title", "")
                continue

            trimmed = HeaderSummarizer._trim_header_content(content)
            item_len = len(trimmed) + len(header.get("title", ""))

            if current and current_len + item_len > HeaderSummarizer.BATCH_CHAR_LIMIT:
                batches.append(current)
                current = []
                current_len = 0

            current.append({
                "index": header["index"],
                "title": header.get("title", ""),
                "content": trimmed
            })
            current_len += item_len

        if current:
            batches.append(current)

        for batch in batches:
            batch_summaries = HeaderSummarizer._summarize_batch(batch, memory_pool)
            summaries.update(batch_summaries)

        for header in headers:
            summary = summaries.get(header["index"])
            if not summary:
                summary = HeaderSummarizer._fallback_summary(
                    header.get("content", ""),
                    header.get("title", "")
                )
            header["summary"] = HeaderSummarizer._normalize_summary(
                summary,
                header.get("title", ""),
                header.get("content", "")
            )

        memory_pool.set("headers", headers)
        memory_pool.log("HeaderSummarizer: 摘要生成完成")
        return headers

    @staticmethod
    def _trim_header_content(content: str) -> str:
        lines = content.splitlines()
        if lines and lines[0].lstrip().startswith("#"):
            content = "\n".join(lines[1:])
        content = content.strip()
        if len(content) > HeaderSummarizer.SUMMARY_MAX_CHARS:
            content = content[:HeaderSummarizer.SUMMARY_MAX_CHARS]
        return content

    @staticmethod
    def _summarize_batch(batch: List[Dict], memory_pool: MemoryPool) -> Dict[int, str]:
        prompt = f"""
请为每个标题段落生成“覆盖所有要点”的摘要，要求：
1. 必须结合标题和正文，摘要中要包含标题信息，格式建议：“标题：摘要”。
2. 段落中出现的关键要点必须覆盖（如单位/人物/地点/时间/任务/流程/结果等）。
3. 句数不限，按要点逐句说明；每个要点用 1-2 句，不要遗漏。
4. 若出现单位信息（建设/施工/分包/监理等），必须逐项写出单位名称。
5. 不要臆测，只基于正文；如果正文很短或为空，仅返回标题。

输入如下：
{json.dumps(batch, ensure_ascii=False, indent=2)}

请返回 JSON 数组，格式如下：
[
  {{"index": 0, "summary": "..."}},
  {{"index": 1, "summary": "..."}}
]
"""

        try:
            content_str = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "只返回JSON，不要添加额外说明"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=1200
            ).strip()

            try:
                result = json.loads(content_str)
            except json.JSONDecodeError:
                code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", content_str, re.DOTALL)
                if code_block_match:
                    result = json.loads(code_block_match.group(1))
                else:
                    json_match = re.search(r"\[.*\]", content_str, re.DOTALL)
                    if json_match:
                        result = json.loads(json_match.group())
                    else:
                        raise ValueError("未找到可解析的 JSON")

            summary_map = {}
            if isinstance(result, list):
                for item in result:
                    if isinstance(item, dict) and "index" in item:
                        summary_map[item["index"]] = str(item.get("summary", "")).strip()
            return summary_map

        except Exception as e:
            memory_pool.log(f"HeaderSummarizer: 摘要生成失败 - {e}")
            fallback_map = {}
            for item in batch:
                fallback_map[item["index"]] = HeaderSummarizer._fallback_summary(
                    item.get("content", ""),
                    item.get("title", "")
                )
            return fallback_map

    @staticmethod
    def _fallback_summary(content: str, title: str) -> str:
        content = content.strip()
        if not content:
            return title

        lines = content.splitlines()
        if lines and lines[0].lstrip().startswith("#"):
            content = "\n".join(lines[1:]).strip()

        content = re.sub(r"\s+", " ", content)
        if not content:
            return title

        parts = re.split(r"(?<=[。！？.!?])", content)
        summary = "".join(parts[:2]).strip()
        if not summary:
            summary = content[:200]
        return summary

    @staticmethod
    def _normalize_summary(summary: str, title: str, content: str) -> str:
        summary = (summary or "").strip()
        title = (title or "").strip()
        if not summary or (title and summary == title):
            summary = HeaderSummarizer._fallback_summary(content, title)
        if title and title not in summary:
            summary = f"{title}：{summary}"
        unit_sentence, unit_labels = HeaderSummarizer._extract_unit_info(content)
        if unit_sentence:
            missing = [label for label in unit_labels if label not in summary]
            if missing:
                sep = "。" if summary and not re.search(r"[。！？.!?]$", summary) else ""
                summary = f"{summary}{sep}{unit_sentence}"
        summary = re.sub(r"\s+", " ", summary).strip()
        return summary or title

    @staticmethod
    def _extract_unit_info(content: str) -> Tuple[str, List[str]]:
        if not content:
            return "", []

        text = re.sub(r"\s+", "", content)
        labels = HeaderSummarizer.UNIT_LABELS
        label_group = "|".join(map(re.escape, labels))

        found = []
        for label in labels:
            pattern = rf"{label}[:：]?(.+?)(?=({label_group})|[。；;，]|$)"
            match = re.search(pattern, text)
            if match:
                name = match.group(1).strip("，。；;")
                if name:
                    found.append((label, name))

        if not found:
            return "", []

        sentence = "单位信息包括：" + "；".join([f"{label}：{name}" for label, name in found])
        return sentence, [label for label, _ in found]

class SplitPlanner:
    """
    Select relevant headers by keywords and merge into category chunks.
    """

    @staticmethod
    def plan(memory_pool: MemoryPool) -> Dict:
        """
        Plan splits based on keywords.

        Args:
            memory_pool: Memory pool

        Returns:
            Split plan
        """
        memory_pool.log("SplitPlanner: start planning by keywords")

        headers = memory_pool.get("headers") or []
        ontology = memory_pool.get("ontology") or {}

        headers_summary = []
        for h in headers:
            headers_summary.append({
                "index": h["index"],
                "level": h["level"],
                "title": h["title"],
                "summary": h.get("summary", ""),
                "char_count": len(h["content"])
            })

        split_plan = {}
        keyword_plan = {}

        for category_name, category_info in ontology.get("ontology_structure", {}).items():
            keywords = category_info.get("keywords", [])
            keyword_plan[category_name] = {}
            merged_indices = set()
            reasons = []

            keyword_results = {}
            if keywords:
                memory_pool.log(f"SplitPlanner: category={category_name} keywords={len(keywords)}")
                keyword_results = SplitPlanner._select_headers_for_category(
                    headers_summary=headers_summary,
                    category_name=category_name,
                    category_info=category_info,
                    keywords=keywords,
                    memory_pool=memory_pool
                )

            max_index = len(headers_summary) - 1
            for keyword in keywords:
                item = keyword_results.get(keyword, {})
                indices = item.get("header_indices", []) if isinstance(item, dict) else []
                reason = item.get("reason", "") if isinstance(item, dict) else ""

                cleaned = []
                for idx in indices:
                    if isinstance(idx, int) and 0 <= idx <= max_index:
                        cleaned.append(idx)
                cleaned = sorted(set(cleaned))

                keyword_plan[category_name][keyword] = cleaned
                for idx in cleaned:
                    merged_indices.add(idx)
                if reason:
                    reasons.append(f"{keyword}: {reason}")

            chunk_id = f"chunk_{category_name}"
            split_plan[chunk_id] = {
                "ontology_category": category_name,
                "header_indices": sorted(merged_indices),
                "reason": "; ".join(reasons) if reasons else "no reason"
            }

        memory_pool.set("keyword_split_plan", keyword_plan)
        memory_pool.set("split_plan", split_plan)
        memory_pool.log(f"SplitPlanner: generated {len(split_plan)} chunks")
        return split_plan

    @staticmethod
    def _select_headers_for_category(headers_summary: List[Dict], category_name: str,
                                     category_info: Dict, keywords: List[str],
                                     memory_pool: MemoryPool) -> Dict[str, Dict]:
        """
        Select headers for a list of keywords in one call.
        """
        prompt = f"""
Select the most relevant header indices for each keyword.

Ontology
Category: {category_name}
Description: {category_info.get("description", "")}
All keywords: {category_info.get("keywords", [])}

Keywords
{json.dumps(keywords, ensure_ascii=False, indent=2)}

Headers
{json.dumps(headers_summary, ensure_ascii=False, indent=2)}

Requirements
1. Return a list of header indices for each keyword (can be empty)
2. Return JSON array only
3. Keywords must come from the provided list

Return JSON example
[
  {{"keyword": "k1", "header_indices": [0, 2], "reason": "why"}},
  {{"keyword": "k2", "header_indices": [], "reason": ""}}
]
"""
        try:
            content_str = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "Return JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=1200
            ).strip()

            try:
                result = json.loads(content_str)
            except json.JSONDecodeError:
                code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", content_str, re.DOTALL)
                if code_block_match:
                    result = json.loads(code_block_match.group(1))
                else:
                    json_match = re.search(r"\[.*\]", content_str, re.DOTALL)
                    if json_match:
                        result = json.loads(json_match.group())
                    else:
                        raise ValueError("No JSON found")

            output = {}
            if isinstance(result, list):
                for item in result:
                    if not isinstance(item, dict):
                        continue
                    keyword = item.get("keyword")
                    if keyword not in keywords:
                        continue
                    output[keyword] = {
                        "header_indices": item.get("header_indices", []) or [],
                        "reason": item.get("reason", "") or ""
                    }
            return output

        except Exception as e:
            memory_pool.log(f"SplitPlanner: batch selection failed - {category_name} - {e}")
            return {}

    @staticmethod
    def _select_headers_for_keyword(headers_summary: List[Dict], category_name: str,
                                    category_info: Dict, keyword: str,
                                    memory_pool: MemoryPool) -> Tuple[List[int], str]:
        """
        Select headers for a single keyword.
        """
        prompt = f"""
Select the most relevant header indices for the keyword.

Ontology
Category: {category_name}
Description: {category_info.get("description", "")}
All keywords: {category_info.get("keywords", [])}

Keyword
{keyword}

Headers
{json.dumps(headers_summary, ensure_ascii=False, indent=2)}

Requirements
1. Return multiple indices if needed
2. Return empty list if none
3. Return JSON only

Return JSON example
{{"keyword": "{keyword}", "header_indices": [0, 2], "reason": "why"}}
"""
        try:
            content_str = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "Return JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=800
            ).strip()

            try:
                result = json.loads(content_str)
            except json.JSONDecodeError:
                code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", content_str, re.DOTALL)
                if code_block_match:
                    result = json.loads(code_block_match.group(1))
                else:
                    json_match = re.search(r"\{.*\}", content_str, re.DOTALL)
                    if json_match:
                        result = json.loads(json_match.group())
                    else:
                        raise ValueError("No JSON found")

            indices = result.get("header_indices", [])
            reason = result.get("reason", "")
            max_index = len(headers_summary) - 1
            cleaned = []
            for idx in indices:
                if isinstance(idx, int) and 0 <= idx <= max_index:
                    cleaned.append(idx)
            cleaned = sorted(set(cleaned))
            return cleaned, reason

        except Exception as e:
            memory_pool.log(f"SplitPlanner: single selection failed - {category_name}/{keyword} - {e}")
            return [], ""


class DocumentSplitter:
    """
    文档拆分器：根据拆分方案执行文档切分

    输入: 拆分方案 + 标题列表
    输出: 拆分后的文档块
    """

    @staticmethod
    def split(memory_pool: MemoryPool) -> List[Dict]:
        """
        执行文档拆分

        Args:
            memory_pool: 记忆池

        Returns:
            文档块列表
        """
        memory_pool.log("DocumentSplitter: 开始拆分文档")

        split_plan = memory_pool.get("split_plan")
        headers = memory_pool.get("headers")

        chunks = []

        for chunk_id, chunk_info in split_plan.items():
            ontology_category = chunk_info["ontology_category"]
            header_indices = chunk_info["header_indices"]

            # 合并指定索引的标题内容
            content_parts = []
            headers_included = []

            for idx in header_indices:
                if 0 <= idx < len(headers):
                    header = headers[idx]
                    content_parts.append(header["content"])
                    headers_included.append({
                        "index": header["index"],
                        "level": header["level"],
                        "title": header["title"]
                    })

            chunk = {
                "chunk_id": chunk_id,
                "ontology_category": ontology_category,
                "content": "\n\n".join(content_parts),
                "headers_included": headers_included,
                "char_count": sum(len(part) for part in content_parts)
            }

            chunks.append(chunk)
            memory_pool.log(f"DocumentSplitter: 创建chunk '{chunk_id}' (类别: {ontology_category}, {chunk['char_count']} 字符)")

        memory_pool.set("chunks", chunks)
        return chunks


# ═══════════════════════════════════════════════════════════════════════════
#                   4️⃣ InformationExtractor (信息提取器)
# ═══════════════════════════════════════════════════════════════════════════

class InformationExtractor:
    """
    信息提取器：严格按照本体论提取信息，强调原文复制而非改写

    核心策略：
    - copy_exact: 精确复制字段值
    - copy_section: 复制整段内容
    - list_extract: 逐条复制列表
    - structured_extract: 按schema复制对象
    - structured_list_extract: 按schema复制列表
    - cross_chunk_summarize: 跨chunk综合总结
    - cross_chunk_list_extract: 跨chunk列表提取
    - cross_chunk_structured_list_extract: 跨chunk结构化列表提取
    - classify_with_options: 从预定义选项中分类选择
    """

    # 预定义的分类选项
    ACCIDENT_LEVEL_OPTIONS = ["一般", "较大", "重大", "特别重大"]
    ACCIDENT_NATURE_OPTIONS = ["责任事故", "意外(非责任)事故"]

    @staticmethod
    def _extract_responsible_persons(memory_pool: MemoryPool, ontology: Dict) -> List[Dict]:
        """
        提取责任人员信息，综合人员伤亡情况和责任认定两部分
        """
        memory_pool.log("    跨chunk提取责任人员，综合人员伤亡情况和责任认定")

        casualties_contents = InformationExtractor._collect_cross_chunk_contents(
            ["\u4eba\u5458\u4f24\u4ea1\u60c5\u51b5"], memory_pool
        )

        responsibility_contents = InformationExtractor._collect_cross_chunk_contents(
            ["\u8d23\u4efb\u8ba4\u5b9a"], memory_pool
        )

        combined_sections = []
        if casualties_contents:
            combined_sections.append("【人员基本信息部分】")
            combined_sections.extend(casualties_contents)
        if responsibility_contents:
            combined_sections.append("【责任认定部分】")
            combined_sections.extend(responsibility_contents)

        if not combined_sections:
            memory_pool.log("    警告: 未找到责任人员相关内容")
            return []

        combined_content = "\n\n".join(combined_sections)

        schema = {
            "\u59d3\u540d": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u6027\u522b": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u5e74\u9f84": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u804c\u4f4d\u6216\u5de5\u79cd": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u6301\u8bc1\u4e0a\u5c97\u60c5\u51b5": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u6240\u5c5e\u5355\u4f4d": {"type": "string", "extraction_strategy": "copy_exact"},
            "\u8d23\u4efb\u8ba4\u5b9a": {"type": "text", "extraction_strategy": "copy_section"},
            "\u5904\u7f5a\u610f\u89c1": {"type": "text", "extraction_strategy": "copy_section"}
        }

        schema_str = json.dumps(schema, ensure_ascii=False, indent=2)

        prompt_template = f"""根据以下文档内容，提取所有事故责任人员的信息。要求：

1. 人员基本信息(姓名、性别、年龄、职位或工种、所属单位)主要从【人员基本信息部分】中获取
2. 责任认定和处罚意见从【责任认定部分】中获取
3. 需要将两部分信息关联起来（通过姓名匹配）
4. 只提取被认定有责任的人员（在责任认定部分有明确说明的人员）
5. 每个人员信息按照以下schema提取：

{schema_str}

6. 直接复制原文中的字段值，不要改写或总结
7. 以JSON数组格式返回

文档内容：
{{content}}
"""

        max_length = 15000
        segments = InformationExtractor._split_content(combined_content, max_length)
        if len(segments) > 1:
            memory_pool.log(f"    multi-part extraction: {len(segments)} parts")

        results = []
        for segment in segments:
            prompt = prompt_template.format(content=segment)
            try:
                result_str = llm_chat(
                    model=MODEL,
                    messages=[
                        {"role": "system", "content": "你是专业的信息提取助手。综合分析人员基本信息和责任认定两部分内容，提取责任人员的完整信息。严格复制原文，不要改写。"},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.0,
                    max_tokens=3000
                ).strip()

                try:
                    result = json.loads(result_str)
                except json.JSONDecodeError:
                    code_block_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', result_str, re.DOTALL)
                    if code_block_match:
                        result = json.loads(code_block_match.group(1))
                    else:
                        json_match = re.search(r'\[.*\]', result_str, re.DOTALL)
                        if json_match:
                            result = json.loads(json_match.group())
                        else:
                            memory_pool.log("    警告: 无法解析JSON结果")
                            result = []

                results.append(result)

            except Exception as e:
                memory_pool.log(f"    错误: 责任人员提取失败 - {e}")
                results.append([])

        merged = InformationExtractor._merge_results(results, "array", "structured_list_extract")
        memory_pool.log(f"    提取到{len(merged)} 个责任人员")
        return merged

    @staticmethod
    def _classify_with_options(content: str, field_name: str, options: List[str], memory_pool: MemoryPool) -> str:
        """
        从预定义选项中分类选择

        Args:
            content: 文档内容
            field_name: 字段名称
            options: 预定义选项列表
            memory_pool: 记忆池

        Returns:
            选中的选项
        """
        prompt = f"""从以下文本中识别「{field_name}」，并从预定义选项中选择最匹配的一项。

预定义选项：{', '.join(options)}

文本内容：
{content[:8000]}

要求：
1. 仔细阅读文本，找到与「{field_name}」相关的描述
2. 从预定义选项中选择一个最匹配的选项
3. 只返回选项本身，不要添加任何解释或其他文字
4. 如果文本中没有明确说明，请根据描述推断最合理的选项

只返回选中的选项："""

        try:
            result = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": f"你是专业的信息提取助手。从给定的预定义选项中选择一个：{', '.join(options)}。只返回选项本身。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=50
            ).strip()

            # 验证结果是否在选项中
            for option in options:
                if option in result:
                    memory_pool.log(f"    分类结果: {option}")
                    return option

            # 如果没有匹配，返回第一个选项作为默认值
            memory_pool.log(f"    警告: 分类结果 '{result}' 不在预定义选项中，使用默认值: {options[0]}")
            return options[0]

        except Exception as e:
            memory_pool.log(f"    错误: 分类失败 - {e}")
            return options[0]  # 返回默认值

    @staticmethod
    def _split_content(content: str, max_length: int) -> List[str]:
        if not content:
            return []
        content = content.strip()
        if len(content) <= max_length:
            return [content]

        # 按段落拆分，保证不打断段落
        paragraphs = re.split(r"\n\s*\n", content)
        segments = []
        current = ""
        for p in paragraphs:
            p = p.strip()
            if not p:
                continue
            if not current:
                current = p
                continue
            if len(current) + 2 + len(p) <= max_length:
                current = current + "\n\n" + p
            else:
                segments.append(current)
                current = p  # 单段过长也不拆分
        if current:
            segments.append(current)
        return segments
    @staticmethod
    def _merge_results(results: List[Any], field_type: str, extraction_strategy: str) -> Any:
        cleaned = []
        for item in results:
            if item is None:
                continue
            if isinstance(item, str) and not item.strip():
                continue
            if isinstance(item, list) and not item:
                continue
            if isinstance(item, dict) and not item:
                continue
            cleaned.append(item)

        if field_type == "array":
            merged = []
            seen = set()
            for item in cleaned:
                items = item if isinstance(item, list) else [item]
                for entry in items:
                    if isinstance(entry, (dict, list)):
                        key = json.dumps(entry, ensure_ascii=False, sort_keys=True)
                    else:
                        key = str(entry)
                    if key in seen:
                        continue
                    seen.add(key)
                    merged.append(entry)
            return merged

        if field_type == "object":
            merged = {}
            for item in cleaned:
                if isinstance(item, dict):
                    for key, value in item.items():
                        if key not in merged or merged.get(key) in ("", None, [], {}):
                            merged[key] = value
            return merged

        if extraction_strategy == "classify_with_options":
            if not cleaned:
                return ""
            counts = {}
            for item in cleaned:
                counts[item] = counts.get(item, 0) + 1
            return max(counts, key=counts.get)

        if not cleaned:
            return ""
        if len(cleaned) == 1:
            return cleaned[0]

        merged = []
        seen = set()
        for item in cleaned:
            text = str(item)
            if text in seen:
                continue
            seen.add(text)
            merged.append(text)
        return "\n\n".join(merged)

    @staticmethod
    def _collect_cross_chunk_contents(source_categories: List[str], memory_pool: MemoryPool) -> List[str]:
        """
        收集多个类别的chunk内容
        """
        chunks = memory_pool.get("chunks")
        collected_content = []

        for category in source_categories:
            # Find all chunks for this category
            for chunk in chunks:
                if chunk["ontology_category"] == category:
                    collected_content.append(f"[{category}]\n{chunk['content']}")

        if not collected_content:
            memory_pool.log("    警告: 未找到任何源类别的内容")
            return []

        return collected_content

    @staticmethod
    @staticmethod
    def extract(memory_pool: MemoryPool) -> Dict:
        """
        Extract information (batch mode).
        """
        memory_pool.log("InformationExtractor: start extraction")

        chunks = memory_pool.get("chunks")
        ontology = memory_pool.get("ontology")

        extracted_data = {}
        chunks_by_category = {}
        category_order = []

        for chunk in chunks:
            ontology_category = chunk["ontology_category"]
            if ontology_category not in chunks_by_category:
                chunks_by_category[ontology_category] = []
                category_order.append(ontology_category)
            chunks_by_category[ontology_category].append(chunk)

        for ontology_category in category_order:
            category_chunks = chunks_by_category[ontology_category]
            content_parts = [chunk["content"] for chunk in category_chunks]
            chunk_ids = [chunk["chunk_id"] for chunk in category_chunks]

            memory_pool.log(
                f"InformationExtractor: category '{ontology_category}' (chunks: {', '.join(chunk_ids)})"
            )

            category_def = ontology["ontology_structure"].get(ontology_category)
            if not category_def:
                memory_pool.log(f"InformationExtractor: warning - category not found '{ontology_category}'")
                continue

            category_data = {}
            normal_fields = {}
            cross_fields = {}
            special_fields = {}

            for field_name, field_def in category_def["fields"].items():
                if field_name == "\u8d23\u4efb\u4eba\u5458":
                    special_fields[field_name] = field_def
                    continue
                if "source_categories" in field_def:
                    key = tuple(field_def["source_categories"])
                    cross_fields.setdefault(key, {})[field_name] = field_def
                    continue
                normal_fields[field_name] = field_def

            if normal_fields:
                memory_pool.log(f"  batch extract normal fields: {len(normal_fields)}")
                batch_data = InformationExtractor._extract_fields_batch(
                    field_defs=normal_fields,
                    content_parts=content_parts,
                    ontology=ontology,
                    memory_pool=memory_pool,
                    category_name=ontology_category,
                    source_label="category"
                )
                category_data.update(batch_data)

            for source_categories, fields in cross_fields.items():
                memory_pool.log(f"  batch extract cross-chunk: sources={', '.join(source_categories)} fields={len(fields)}")
                cross_content = InformationExtractor._collect_cross_chunk_contents(list(source_categories), memory_pool)
                batch_data = InformationExtractor._extract_fields_batch(
                    field_defs=fields,
                    content_parts=cross_content,
                    ontology=ontology,
                    memory_pool=memory_pool,
                    category_name=ontology_category,
                    source_label=f"cross:{'|'.join(source_categories)}"
                )
                category_data.update(batch_data)

            for field_name in special_fields:
                reference_content = "\n\n".join(content_parts) if content_parts else ""
                result = InformationExtractor._extract_responsible_persons(memory_pool, ontology)
                category_data[field_name] = {"value": result, "reference": reference_content}

            for field_name, field_def in category_def["fields"].items():
                if field_name not in category_data:
                    category_data[field_name] = {
                        "value": InformationExtractor._default_value_for_field(field_def),
                        "reference": ""
                    }

            extracted_data[ontology_category] = category_data

        memory_pool.set("extracted_data", extracted_data)
        return extracted_data

    @staticmethod
    def _default_value_for_field(field_def: Dict) -> Any:
        field_type = field_def.get("type")
        if field_type == "array":
            return []
        if field_type in ["object", "text"]:
            return {}
        return ""

    @staticmethod
    def _build_field_spec(field_name: str, field_def: Dict) -> Dict:
        spec = {
            "type": field_def.get("type", "string"),
            "extraction_strategy": field_def.get("extraction_strategy", "copy_exact")
        }
        if "description" in field_def:
            spec["description"] = field_def["description"]
        if "subfields" in field_def:
            spec["schema"] = field_def["subfields"]
        elif "item_schema" in field_def:
            spec["schema"] = field_def["item_schema"]

        if spec["extraction_strategy"] == "classify_with_options":
            if field_name == "\u4e8b\u6545\u7b49\u7ea7":
                options = InformationExtractor.ACCIDENT_LEVEL_OPTIONS
            elif field_name == "\u4e8b\u6545\u6027\u8d28":
                options = InformationExtractor.ACCIDENT_NATURE_OPTIONS
            else:
                options = field_def.get("options", [])
            spec["options"] = options
        return spec

    @staticmethod
    def _normalize_batch_value(field_def: Dict, value: Any) -> Any:
        field_type = field_def.get("type")
        if field_type == "array":
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except Exception:
                    return []
            if value is None:
                return []
        if field_type == "object":
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except Exception:
                    return {}
            if value is None:
                return {}
        return value

    @staticmethod
    def _extract_fields_batch(field_defs: Dict[str, Dict], content_parts: List[str],
                              ontology: Dict, memory_pool: MemoryPool,
                              category_name: str, source_label: str) -> Dict[str, Dict]:
        if not field_defs:
            return {}

        reference_content = "\n\n".join(content_parts) if content_parts else ""
        if not content_parts:
            defaults = {}
            for field_name, field_def in field_defs.items():
                defaults[field_name] = {
                    "value": InformationExtractor._default_value_for_field(field_def),
                    "reference": reference_content
                }
            return defaults

        field_specs = {name: InformationExtractor._build_field_spec(name, fdef) for name, fdef in field_defs.items()}

        max_length = 15000
        segments = []
        for part in content_parts:
            segments.extend(InformationExtractor._split_content(part, max_length))

        if len(segments) > 1:
            memory_pool.log(f"    batch segmented: {category_name} {source_label} parts={len(segments)}")

        results = []
        for segment in segments:
            result = InformationExtractor._extract_fields_batch_single(
                field_specs=field_specs,
                content=segment,
                memory_pool=memory_pool,
                category_name=category_name,
                source_label=source_label
            )
            results.append(result or {})

        merged = {}
        for field_name, field_def in field_defs.items():
            values = []
            for item in results:
                value = item.get(field_name)
                values.append(InformationExtractor._normalize_batch_value(field_def, value))
            merged_value = InformationExtractor._merge_results(
                values,
                field_def.get("type", ""),
                field_def.get("extraction_strategy", "")
            )
            merged[field_name] = {"value": merged_value, "reference": reference_content}

        return merged

    @staticmethod
    def _extract_fields_batch_single(field_specs: Dict[str, Dict], content: str,
                                     memory_pool: MemoryPool, category_name: str, source_label: str) -> Dict:
        prompt = f"""
You are a professional information extractor. Copy text exactly; do not rewrite or summarize.
Extract values according to the field definitions and return a JSON object (keys are field names).
If a field is missing, return empty values by type (string="", array=[], object={{}}).
If extraction_strategy is classify_with_options, choose only from options.

Field definitions:
{json.dumps(field_specs, ensure_ascii=False, indent=2)}

Content:
{content}
"""
        try:
            result_str = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "Return JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=2500
            ).strip()

            try:
                result = json.loads(result_str)
            except json.JSONDecodeError:
                code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", result_str, re.DOTALL)
                if code_block_match:
                    result = json.loads(code_block_match.group(1))
                else:
                    json_match = re.search(r"\{.*\}", result_str, re.DOTALL)
                    if json_match:
                        result = json.loads(json_match.group())
                    else:
                        raise ValueError("No JSON found")

            if not isinstance(result, dict):
                return {}
            return result

        except Exception as e:
            memory_pool.log(f"    batch extract failed - {category_name}/{source_label} - {e}")
            return {}
    def _extract_field(field_name: str, field_def: Dict, content_parts: List[str],
                      ontology: Dict, memory_pool: MemoryPool) -> Any:
        """
        Extract a single field from the provided content parts.
        """
        extraction_strategy = field_def["extraction_strategy"]
        strategy_def = ontology["extraction_strategies"].get(extraction_strategy)
        content_parts = content_parts or []

        if not strategy_def:
            reference_content = "\n\n".join(content_parts) if content_parts else ""
            memory_pool.log(f"    警告: 未找到提取策略 '{extraction_strategy}'")
            return {"value": None, "reference": reference_content}

        if extraction_strategy == "classify_with_options":
            if field_name == "\u4e8b\u6545\u7b49\u7ea7":
                options = InformationExtractor.ACCIDENT_LEVEL_OPTIONS
            elif field_name == "\u4e8b\u6545\u6027\u8d28":
                options = InformationExtractor.ACCIDENT_NATURE_OPTIONS
            else:
                options = field_def.get("options", [])

            reference_content = "\n\n".join(content_parts) if content_parts else ""
            if not options:
                memory_pool.log(f"    警告: 分类字段 '{field_name}' 没有定义选项列表")
                return {"value": "", "reference": reference_content}

            segments = []
            for part in content_parts:
                segments.extend(InformationExtractor._split_content(part, 8000))
            if not segments:
                return {"value": "", "reference": reference_content}

            results = [
                InformationExtractor._classify_with_options(segment, field_name, options, memory_pool)
                for segment in segments
            ]
            result = InformationExtractor._merge_results(results, "string", extraction_strategy)
            return {"value": result, "reference": reference_content}

        if field_name == "\u8d23\u4efb\u4eba\u5458":
            reference_content = "\n\n".join(content_parts) if content_parts else ""
            result = InformationExtractor._extract_responsible_persons(memory_pool, ontology)
            return {"value": result, "reference": reference_content}

        if "source_categories" in field_def:
            source_categories = field_def["source_categories"]
            memory_pool.log(f"    跨chunk提取，源类别: {', '.join(source_categories)}")
            content_parts = InformationExtractor._collect_cross_chunk_contents(source_categories, memory_pool)

        reference_content = "\n\n".join(content_parts) if content_parts else ""
        if not content_parts:
            if field_def["type"] == "array":
                default_value = []
            elif field_def["type"] in ["object", "text"]:
                default_value = {}
            else:
                default_value = ""
            return {"value": default_value, "reference": reference_content}

        schema_str = ""
        if "subfields" in field_def:
            schema_str = json.dumps(field_def["subfields"], ensure_ascii=False, indent=2)
        elif "item_schema" in field_def:
            schema_str = json.dumps(field_def["item_schema"], ensure_ascii=False, indent=2)

        field_description = ""
        if "description" in field_def:
            field_description = f"\n【字段说明】{field_def['description']}\n"

        max_length = 15000
        segments = []
        for part in content_parts:
            segments.extend(InformationExtractor._split_content(part, max_length))

        if len(segments) > 1:
            memory_pool.log(f"    分段提取: {len(segments)} 段")

        results = []
        for segment in segments:
            result = InformationExtractor._extract_field_single(
                field_name=field_name,
                field_def=field_def,
                content=segment,
                strategy_def=strategy_def,
                schema_str=schema_str,
                field_description=field_description,
                memory_pool=memory_pool
            )
            results.append(result)

        field_type = field_def["type"]
        merged_value = InformationExtractor._merge_results(results, field_type, extraction_strategy)
        return {"value": merged_value, "reference": reference_content}

    @staticmethod
    def _extract_field_single(field_name: str, field_def: Dict, content: str,
                              strategy_def: Dict, schema_str: str, field_description: str,
                              memory_pool: MemoryPool) -> Any:
        prompt_template = strategy_def["prompt_template"]

        prompt = prompt_template.format(
            field_name=field_name,
            content=content,
            schema=schema_str
        )

        if field_description:
            prompt = field_description + prompt

        try:
            result_str = llm_chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "你是专业的信息提取助手。严格复制原文内容，不要改写或总结。只返回提取结果，不要添加解释。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.0,
                max_tokens=2000
            ).strip()

            field_type = field_def["type"]

            if field_type in ["array", "object"]:
                try:
                    result = json.loads(result_str)
                except json.JSONDecodeError:
                    code_block_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', result_str, re.DOTALL)
                    if code_block_match:
                        result = json.loads(code_block_match.group(1))
                    else:
                        json_match = re.search(r'[\[\{].*[\]\}]', result_str, re.DOTALL)
                        if json_match:
                            result = json.loads(json_match.group())
                        else:
                            memory_pool.log("    警告: 无法解析JSON结果")
                            result = [] if field_type == "array" else {}
            else:
                result = result_str

            return result

        except Exception as e:
            memory_pool.log(f"    错误: 提取失败 - {e}")
            if field_def["type"] == "array":
                default_value = []
            elif field_def["type"] == "object":
                default_value = {}
            else:
                default_value = ""
            return default_value

class OntologySerializer:
    """
    序列化器：按本体论结构组织数据并序列化为 JSON

    输入: 提取的数据
    输出: 符合本体论结构的 JSON 文件
    """

    @staticmethod
    def serialize(memory_pool: MemoryPool, output_path: str):
        """
        序列化为 JSON

        Args:
            memory_pool: 记忆池
            output_path: 输出路径
        """
        memory_pool.log("OntologySerializer: 开始序列化数据")

        extracted_data = memory_pool.get("extracted_data")
        ontology = memory_pool.get("ontology")
        document_path = memory_pool.get("document_path")

        # 构建最终的 JSON 结构
        final_json = {
            "_metadata": {
                "本体论版本": ontology["ontology_metadata"]["version"],
                "本体论名称": ontology["ontology_metadata"]["name"],
                "源文档": str(document_path),
                "处理时间": datetime.now().isoformat(),
                "处理器": "OntologyAgent v1.0"
            }
        }

        # 按本体论的优先级顺序组织数据
        ontology_structure = ontology["ontology_structure"]
        sorted_categories = sorted(
            ontology_structure.items(),
            key=lambda x: x[1]["priority"]
        )

        for category_name, category_def in sorted_categories:
            if category_name in extracted_data:
                category_value = extracted_data[category_name]
                # Ensure all subfields are present in object-type fields
                if isinstance(category_value, dict):
                    fields_def = category_def.get("fields", {})
                    for field_key, field_def in fields_def.items():
                        if field_key in category_value and isinstance(category_value[field_key], dict):
                            subfields = field_def.get("subfields", {})
                            for sub_key in subfields:
                                if sub_key not in category_value[field_key]:
                                    category_value[field_key][sub_key] = ""
                final_json[category_name] = category_value
            else:
                # 如果没有提取到，创建空结构
                final_json[category_name] = {}

        # 保存为 JSON 文件
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(final_json, f, ensure_ascii=False, indent=2)

        memory_pool.log(f"OntologySerializer: 已保存到 {output_path}")


# ═══════════════════════════════════════════════════════════════════════════
#                       OntologyAgent (主控制器)
# ═══════════════════════════════════════════════════════════════════════════

class OntologyAgent:
    """
    本体论驱动的事故报告处理 Agent

    主流程：
    1. 加载本体论
    2. 提取标题层级
    3. LLM 规划拆分方案
    4. 执行文档拆分
    5. 提取信息
    6. 序列化为 JSON
    """

    def __init__(self, ontology_path: str):
        """
        初始化 Agent

        Args:
            ontology_path: 本体论文件路径
        """
        self.ontology_path = Path(ontology_path)
        self.ontology = self._load_ontology()

    def _load_ontology(self) -> Dict:
        """加载本体论"""
        print(f"\n📖 加载本体论: {self.ontology_path}")
        with open(self.ontology_path, 'r', encoding='utf-8') as f:
            ontology = json.load(f)
        print(f"   版本: {ontology['ontology_metadata']['version']}")
        print(f"   名称: {ontology['ontology_metadata']['name']}")
        print(f"   类别数: {len(ontology['ontology_structure'])}")
        return ontology

    def process_document(self, md_file_path: str, output_dir: str) -> Dict:
        """
        处理单个文档

        Args:
            md_file_path: Markdown 文件路径
            output_dir: 输出目录

        Returns:
            处理结果
        """
        md_path = Path(md_file_path)
        output_path = Path(output_dir)
        output_path.mkdir(exist_ok=True, parents=True)

        print(f"\n{'='*80}")
        print(f"处理文档: {md_path.name}")
        print(f"{'='*80}")

        # 初始化记忆池
        memory_pool = MemoryPool()
        memory_pool.set("document_path", md_path)
        memory_pool.set("ontology", self.ontology)
        if hasattr(_LLM_CACHE, "reset_stats"):
            _LLM_CACHE.reset_stats()

        try:
            # 读取文档
            memory_pool.log("读取文档内容")
            with open(md_path, 'r', encoding='utf-8', errors='ignore') as f:
                md_content = f.read()
            memory_pool.set("document_content", md_content)
            print(f"   文档大小: {len(md_content):,} 字符")

            # 1️⃣ 提取标题层级
            print(f"\n1️⃣  提取标题层级")
            headers = HeaderExtractor.extract(md_content, memory_pool)
            print("\n1.5 生成标题摘要")
            HeaderSummarizer.summarize(memory_pool)
            print(f"   ✓ 提取到 {len(headers)} 个标题")

            # 2️⃣ LLM 规划拆分方案
            print(f"\n2️⃣  LLM 规划拆分方案")
            split_plan = SplitPlanner.plan(memory_pool)
            print(f"   ✓ 生成 {len(split_plan)} 个拆分chunk")

            # 3️⃣ 执行文档拆分
            print(f"\n3️⃣  执行文档拆分")
            chunks = DocumentSplitter.split(memory_pool)
            print(f"   ✓ 拆分完成，共 {len(chunks)} 个chunk")
            for chunk in chunks:
                print(f"      - {chunk['chunk_id']}: {chunk['char_count']:,} 字符")

            # 4️⃣ 提取信息
            print(f"\n4️⃣  提取信息 (严格复制原文)")
            extracted_data = InformationExtractor.extract(memory_pool)
            print(f"   ✓ 提取完成，共 {len(extracted_data)} 个类别")

            # 5️⃣ 序列化为 JSON
            print(f"\n5️⃣  序列化为 JSON")
            json_output_path = output_path / f"{md_path.stem}_ontology.json"
            OntologySerializer.serialize(memory_pool, str(json_output_path))
            print(f"   ✓ 保存到: {json_output_path.name}")

            # stats: count source chars and output value chars (skip reference)
            def _sum_value_len(obj):
                if isinstance(obj, dict):
                    total = 0
                    if "value" in obj:
                        total += _sum_value_len(obj["value"])
                    for k, v in obj.items():
                        if k in ("value", "reference"):
                            continue
                        total += _sum_value_len(v)
                    return total
                if isinstance(obj, list):
                    return sum(_sum_value_len(x) for x in obj)
                if isinstance(obj, str):
                    return len(obj)
                return 0

            try:
                src_len = len(md_path.read_text(encoding="utf-8"))
                output_data = json.load(open(json_output_path, encoding="utf-8"))
                payload = {k: v for k, v in output_data.items() if k != "_metadata"}
                value_len = _sum_value_len(payload)
                print(f"   stats: src_chars={src_len}, output_value_chars={value_len}")
            except Exception as e:
                print(f"   stats calculation failed: {e}")

            if hasattr(_LLM_CACHE, "stats"):
                stats = _LLM_CACHE.stats()
                hit_rate = stats.get("hit_rate", 0.0) * 100
                memory_pool.log(
                    f"LLM cache: enabled={CACHE_ENABLED} hits={stats.get('hits', 0)} "
                    f"misses={stats.get('misses', 0)} hit_rate={hit_rate:.2f}% "
                    f"bypassed={stats.get('bypassed', 0)}"
                )

            # 保存记忆池（用于调试）
            memory_output_path = output_path / f"{md_path.stem}_memory.json"
            memory_pool.save_memory(str(memory_output_path))
            print(f"   ✓ 记忆池已保存: {memory_output_path.name}")

            print(f"\n{'='*80}")
            print(f"✓ 处理完成")
            print(f"{'='*80}")

            return {
                "success": True,
                "document": str(md_path),
                "output": str(json_output_path)
            }

        except Exception as e:
            memory_pool.log(f"处理失败: {e}")
            print(f"\n✗ 处理失败: {e}")
            import traceback
            traceback.print_exc()

            return {
                "success": False,
                "document": str(md_path),
                "error": str(e)
            }

    def process_all_documents(self, dataset_dir: str, output_dir: str):
        """
        批量处理 Dataset 目录下的所有文档

        Args:
            dataset_dir: Dataset 目录路径
            output_dir: 输出目录
        """
        dataset_path = Path(dataset_dir)
        output_path = Path(output_dir)
        output_path.mkdir(exist_ok=True, parents=True)

        print(f"\n{'='*80}")
        print(f"批量处理文档")
        print(f"{'='*80}")
        print(f"Dataset目录: {dataset_path}")
        print(f"输出目录: {output_path}")

        # 获取所有文档文件夹
        doc_folders = [f for f in dataset_path.iterdir() if f.is_dir()]
        print(f"找到 {len(doc_folders)} 个文档文件夹")
        print(f"{'='*80}")

        results = []
        success_count = 0
        fail_count = 0

        for i, doc_folder in enumerate(doc_folders, 1):
            print(f"\n[{i}/{len(doc_folders)}]")

            # 查找 md 文件
            md_files = [f for f in doc_folder.glob("*.md") if f.name.lower() != "readme.md"]

            if not md_files:
                print(f"  ✗ 未找到 markdown 文件")
                fail_count += 1
                continue

            md_file = md_files[0]

            # 处理文档
            result = self.process_document(str(md_file), str(output_path))
            results.append(result)

            if result["success"]:
                success_count += 1
            else:
                fail_count += 1

        # 保存汇总结果
        summary_path = output_path / "_processing_summary.json"
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        print(f"\n{'='*80}")
        print(f"批量处理完成")
        print(f"{'='*80}")
        print(f"  成功: {success_count} 个")
        print(f"  失败: {fail_count} 个")
        print(f"  汇总文件: {summary_path.name}")
        print(f"{'='*80}")


# ═══════════════════════════════════════════════════════════════════════════
#                               主程序
# ═══════════════════════════════════════════════════════════════════════════

def main():
    """主程序入口"""

    # 配置路径
    if not API_KEY:
        raise SystemExit("缺少 DEEPSEEK_API_KEY 环境变量")

    repo_root = Path(__file__).resolve().parent
    ONTOLOGY_PATH = str(repo_root / "ontology_v2.json")
    DATASET_DIR = str(repo_root / "Dataset")
    OUTPUT_DIR = str(repo_root / "ontology_output_v2")

    # 创建 Agent
    agent = OntologyAgent(ontology_path=ONTOLOGY_PATH)

    # 批量处理所有文档
    agent.process_all_documents(dataset_dir=DATASET_DIR, output_dir=OUTPUT_DIR)


if __name__ == "__main__":
    main()
