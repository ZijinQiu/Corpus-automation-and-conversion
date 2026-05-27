2#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
两阶段LLM驱动的法规文档层级提取工具（最终版本）

核心策略：
【阶段1】全局标题分析
  - 提取所有可能的标题
  - 一次性喂给LLM，建立完整的层级结构
  - 如果标题太多超出上下文，按语义边界分块（不切断标题）

【阶段2】内容分段处理
  - 按照阶段1建立的层级结构
  - 逐段处理每个标题下的内容
  - 如果内容太多，在block边界停下，不切断block
  - 内容的层级跟随阶段1的结果

优势：
- 全局视角建立标题层级，避免局部判断错误
- 不切断block，保持语义完整性
- 两阶段分工明确，逻辑清晰
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Dict, Any, Tuple
from openai import OpenAI


# ==================== 配置 ====================
ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT_DIR = ROOT / "Mineru_changed"  # 输入目录
DEFAULT_OUTPUT_DIR = ROOT / "regulation"      # 输出目录
DEFAULT_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ENABLE_HEURISTICS = False  # LLM-only by default

CLAUSE_START_RE = re.compile("(?:第[一二三四五六七八九十百千零〇]+[章节条]|\\d+(?:[\\.．]\\d+)+)")
CHINESE_CLAUSE_START_RE = re.compile("^第[一二三四五六七八九十百千零〇]+[章节条]")
BOUNDARY_PUNCTUATION = set("。；;：:")
INLINE_WHITESPACE = {" ", "\t", "　"}

def find_clause_start_positions(text: str) -> List[int]:
    s = (text or "")
    if not s:
        return []
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    positions = []
    for m in CLAUSE_START_RE.finditer(s):
        idx = m.start()
        if idx == 0:
            positions.append(idx)
            continue
        j = idx - 1
        while j >= 0 and s[j] in INLINE_WHITESPACE:
            j -= 1
        between = s[j + 1:idx] if j >= 0 else s[:idx]
        if "\n" in between:
            positions.append(idx)
            continue
        if j >= 0 and s[j] in BOUNDARY_PUNCTUATION:
            positions.append(idx)
            continue
    return sorted(set(positions))

def split_text_block(text: str) -> List[str]:
    s = (text or "").strip()
    if not s:
        return []
    positions = find_clause_start_positions(s)
    if not positions:
        return [s]
    if 0 not in positions:
        positions = [0] + positions
    positions = sorted(set(positions))
    segments = []
    for i, start in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(s)
        seg = s[start:end].strip()
        if seg:
            segments.append(seg)
    return segments or [s]

def split_content_list_blocks(content_list: List[Dict]) -> Tuple[List[Dict], int]:
    """Split merged text blocks into atomic items for LLM classification."""
    new_list = []
    split_count = 0
    for item in content_list:
        if item.get("type") != "text":
            new_list.append(item)
            continue
        text_val = (item.get("text") or "").strip()
        if not text_val:
            continue
        segments = split_text_block(text_val)
        if len(segments) <= 1:
            new_list.append(item)
            continue
        split_count += len(segments) - 1
        for seg in segments:
            new_item = dict(item)
            new_item["text"] = seg
            new_item.pop("text_level", None)
            new_list.append(new_item)
    return new_list, split_count



# ==================== 标题层级规范化 ====================

def normalize_heading_level(title: str, llm_level: int) -> int:
    """
    完全信任LLM返回的层级，不再用硬编码规则覆盖。

    之前的硬编码规则（如"第X条"→level 3）会导致扁平文档（没有章节、只有条）
    的层级错误。LLM在阶段1已经看到了全局结构，能正确判断层级。
    """
    if llm_level > 0:
        return llm_level
    return 1


# ==================== Token估算 ====================

def estimate_tokens(text: str) -> int:
    """估算文本的token数量（中文约1.5字符=1token）"""
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    other_chars = len(text) - chinese_chars
    tokens = chinese_chars / 1.5 + other_chars / 4
    return int(tokens)


# ==================== 记忆池系统 ====================
"""
记忆池设计说明（模仿人类记忆方式）：

┌─────────────────────────────────────────────────────────────────────────────┐
│                           人类记忆模型示意图                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   ┌─────────────────┐                                                       │
│   │   感觉记忆      │  ← 原始输入（当前处理的文本块）                         │
│   │  (瞬时记忆)     │                                                       │
│   └────────┬────────┘                                                       │
│            │ 注意力筛选                                                      │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │   工作记忆      │  ← 最近处理的标题（容量有限，约5-9项）                  │
│   │ (短期记忆)      │    - 最近确认的标题                                    │
│   │ max_working=8   │    - 当前处理路径                                      │
│   └────────┬────────┘                                                       │
│            │ 复述/编码（重要信息转入长期记忆）                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │   长期记忆      │  ← 重要的上层标题（level 1-2）                         │
│   │ max_longterm=15 │    - 章节标题（如"3 基本规定"）                        │
│   │                 │    - 节标题（如"3.1 设计原则"）                        │
│   └────────┬────────┘                                                       │
│            │                                                                │
│            ▼                                                                │
│   ┌─────────────────┐                                                       │
│   │  阶段1摘要      │  ← 第一阶段完成后的压缩摘要                            │
│   │ (语义记忆)      │    - 文档整体结构                                      │
│   │ stage1_summary  │    - 所有一级、二级标题列表                            │
│   └─────────────────┘    - 作为第二阶段的"背景知识"                         │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│                         两阶段记忆更新策略                                    │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  【阶段1：全局标题分析】                                                     │
│   - 工作记忆：存储最近处理的标题（滑动窗口）                                  │
│   - 长期记忆：存储重要的上层标题（level <= 2）                               │
│   - 阶段结束：生成stage1_summary（压缩所有标题为摘要）                        │
│                                                                             │
│  【阶段2：内容细分处理】                                                     │
│   - 继承：stage1_summary 作为"语义记忆"始终保留                             │
│   - 工作记忆：每个section开始时重置，存储当前section内的标题                  │
│   - 路径记忆：当前标题的完整路径（如 3 > 3.1 > 3.1.4）                       │
│   - 约束传递：父标题的层级约束子标题的最小层级                               │
│                                                                             │
│  【遗忘机制】                                                                │
│   - 工作记忆：FIFO队列，超出容量时丢弃最旧的                                 │
│   - 长期记忆：只保留重要标题，定期压缩                                       │
│   - 阶段切换：工作记忆清空，长期记忆压缩为摘要                               │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
"""


class HumanLikeMemoryPool:
    """
    模仿人类记忆方式的记忆池

    设计原理：
    1. 工作记忆（短期）：容量有限，存储最近处理的信息
    2. 长期记忆：存储重要的、经过编码的信息
    3. 语义记忆：阶段1的摘要，作为背景知识
    4. 情景记忆：当前处理的上下文路径

    DeepSeek支持128K上下文，所以可以使用较大的上下文参数
    """

    def __init__(
        self,
        max_working: int = 15,         # 工作记忆容量
        max_longterm: int = 30,        # 长期记忆容量
        max_context_chars: int = 8000, # 上下文最大字符数（DeepSeek支持128K）
        important_level_threshold: int = 2  # 重要标题的层级阈值
    ) -> None:
        # 工作记忆：最近处理的标题（短期，容量有限）
        self.working_memory: List[Dict] = []
        self.max_working = max_working

        # 长期记忆：重要的上层标题（经过筛选）
        self.longterm_memory: List[Dict] = []
        self.max_longterm = max_longterm
        self.important_level_threshold = important_level_threshold

        # 语义记忆：阶段1的摘要（压缩后的背景知识）
        self.stage1_summary: str = ""

        # 情景记忆：当前处理的路径（上下文）
        self.current_path: List[Dict] = []

        # 约束记忆：当前父标题的层级（用于约束子标题）
        self.parent_level_constraint: int = 0

        self.max_context_chars = max_context_chars

    def set_stage1_summary(self, summary: str) -> None:
        """设置阶段1的摘要（语义记忆）"""
        self.stage1_summary = (summary or "").strip()

    def set_parent_constraint(self, parent_level: int) -> None:
        """设置父标题层级约束"""
        self.parent_level_constraint = parent_level

    def set_current_path(self, path_items: List[Dict]) -> None:
        """设置当前处理路径（情景记忆）"""
        self.current_path = [
            {"level": p["level"], "text": p["text"][:50]}
            for p in path_items
        ]

    def add_to_working_memory(self, text: str, level: int) -> None:
        """
        添加到工作记忆

        模仿人类：
        - 新信息进入工作记忆
        - 超出容量时，最旧的信息被遗忘（FIFO）
        - 重要信息同时编码到长期记忆
        """
        entry = {"level": level, "text": text[:80]}

        # 去重：避免重复添加相同内容
        self.working_memory = [
            m for m in self.working_memory
            if not (m["level"] == level and m["text"] == entry["text"])
        ]

        # 添加到工作记忆
        self.working_memory.append(entry)

        # 容量限制：遗忘最旧的
        if len(self.working_memory) > self.max_working:
            self.working_memory = self.working_memory[-self.max_working:]

        # 重要信息编码到长期记忆
        if level <= self.important_level_threshold:
            self._encode_to_longterm(entry)

        # 更新当前路径
        self._update_path(text, level)

    def _encode_to_longterm(self, entry: Dict) -> None:
        """编码到长期记忆（模仿人类的复述/编码过程）"""
        # 去重
        self.longterm_memory = [
            m for m in self.longterm_memory
            if not (m["level"] == entry["level"] and m["text"] == entry["text"])
        ]

        self.longterm_memory.append(entry)

        # 容量限制
        if len(self.longterm_memory) > self.max_longterm:
            # 保留最重要的（level最小的）和最近的
            # 为每个元素添加原始索引，避免排序时的问题
            indexed = [(i, m) for i, m in enumerate(self.longterm_memory)]
            indexed.sort(key=lambda x: (x[1]["level"], -x[0]))
            self.longterm_memory = [m for _, m in indexed[:self.max_longterm]]

    def _update_path(self, text: str, level: int) -> None:
        """更新当前路径"""
        # 弹出同级或更深的标题
        while self.current_path and self.current_path[-1]["level"] >= level:
            self.current_path.pop()
        self.current_path.append({"level": level, "text": text[:50]})

    def reset_for_new_section(self, path_items: List[Dict], parent_level: int) -> None:
        """
        为新的section重置记忆

        模仿人类：
        - 切换任务时，工作记忆清空
        - 长期记忆和语义记忆保留
        - 设置新的上下文路径
        """
        self.working_memory = []
        self.set_current_path(path_items)
        self.set_parent_constraint(parent_level)

    def render_context_for_stage1(self) -> str:
        """渲染阶段1的上下文"""
        parts = []

        # 长期记忆
        if self.longterm_memory:
            lines = [f"  - L{m['level']}: {m['text']}" for m in self.longterm_memory[-10:]]
            parts.append("[已确认的重要标题]\n" + "\n".join(lines))

        # 工作记忆
        if self.working_memory:
            lines = [f"  - L{m['level']}: {m['text']}" for m in self.working_memory[-5:]]
            parts.append("[最近处理的标题]\n" + "\n".join(lines))

        context = "\n\n".join(parts)
        return self._truncate_context(context)

    def render_context_for_stage2(self) -> str:
        """
        渲染阶段2的上下文

        优化策略：
        - 重点保留：当前路径和父级约束（最重要）
        - 简化：阶段1摘要（只保留关键结构信息）
        - 工作记忆：当前section内已确认的标题
        """
        parts = []

        # 1. 最重要：当前路径（情景记忆）
        if self.current_path:
            path_str = " > ".join([f"L{p['level']}:{p['text']}" for p in self.current_path])
            parts.append(f"[当前位置]\n{path_str}")

        # 2. 最重要：层级约束
        if self.parent_level_constraint > 0:
            parts.append(f"[层级约束 - 非常重要]\n当前父标题层级为 {self.parent_level_constraint}，子标题层级必须严格 > {self.parent_level_constraint}（即至少是 level {self.parent_level_constraint + 1}）")

        # 3. 简化的阶段1摘要（只保留结构概要）
        if self.stage1_summary:
            # 只取前1500字符作为简要背景
            summary_brief = self.stage1_summary[:1500]
            if len(self.stage1_summary) > 1500:
                summary_brief += "\n..."
            parts.append("[文档结构概要]\n" + summary_brief)

        # 4. 工作记忆：本section已确认的标题
        if self.working_memory:
            lines = [f"  - L{m['level']}: {m['text']}" for m in self.working_memory[-10:]]
            parts.append("[本节已确认的标题]\n" + "\n".join(lines))

        context = "\n\n".join(parts)
        return self._truncate_context(context)

    def _truncate_context(self, context: str) -> str:
        """截断上下文以控制长度"""
        if len(context) <= self.max_context_chars:
            return context

        # 优先保留当前路径和层级约束（最重要）
        priority_parts = []
        other_parts = []

        for part in context.split("\n\n"):
            if "[当前位置]" in part or "[层级约束" in part:
                priority_parts.append(part)
            else:
                other_parts.append(part)

        # 先保留优先部分
        result = "\n\n".join(priority_parts)
        remaining_chars = self.max_context_chars - len(result) - 10

        # 再添加其他部分（截断）
        if remaining_chars > 100 and other_parts:
            other_text = "\n\n".join(other_parts)
            if len(other_text) > remaining_chars:
                other_text = other_text[:remaining_chars] + "\n..."
            result = result + "\n\n" + other_text

        return result

    def get_min_child_level(self) -> int:
        """获取子标题的最小层级"""
        return self.parent_level_constraint + 1 if self.parent_level_constraint > 0 else 1


# 保留旧的MemoryPool类名作为别名，保持兼容性
MemoryPool = HumanLikeMemoryPool


# ==================== 标题识别辅助函数 ====================
"""
标题 vs 列表项 的区分规则：

【真正的标题】（应该被识别为标题）：
  - "1 总则" → 单数字+空格+文字 → level 1
  - "2.1 术语" → 数字.数字+空格+文字 → level 2
  - "3.1.4 支护结构设计" → 数字.数字.数字+空格+文字 → level 3
  - "2.1.7锚拉式支挡结构" → 编号和文字间可能无空格
   - "第八章 附则" -> level 1
   - "第八节 附则" -> level 2
   - "第八十一条 ..." -> level 3

【列表项】（不应该被识别为标题）：
  - "1）支护结构构件..." → 数字+）
  - "2）支护结构和土体..." → 数字+）
  - "1、第一项内容" → 数字+、
  - "(1) 内容" → (数字)
  - "①②③" → 带圈数字
  - "1承载能力极限状态" → 单数字直接接文字（在非顶层上下文中）

【核心规则】：
  - 标题编号格式：X 或 X.Y 或 X.Y.Z（点号分隔）
  - 列表项格式：X）或 X、或 (X) 或 X. 后接内容
  - 层级 = 编号中的点号数量 + 1
"""

# 列表项标点符号集合
LIST_PUNCTUATION = {")", "）", "、"}

# 标题编号后的合法分隔符（空格或直接接中文）
HEADING_SEPARATORS = {" ", "\t", "　"}  # 包含全角空格


def parse_number_prefix(text: str) -> List[int]:
    """
    解析标题编号前缀，如 "3.1.4" -> [3, 1, 4]

    只识别点号分隔的数字序列，不使用正则表达式
    """
    s = (text or "").strip()
    if not s:
        return []

    parts = []
    current = ""

    for i, ch in enumerate(s):
        if ch.isdigit():
            current += ch
            continue

        if ch in (".", "．"):  # 英文点和中文点
            if not current:
                break
            parts.append(int(current))
            current = ""
            continue

        # 遇到非数字非点号，停止解析
        break

    # 处理最后一个数字
    if current:
        parts.append(int(current))

    return parts


def number_parts_startswith(parts: List[int], prefix: List[int]) -> bool:
    """检查数字序列是否以指定前缀开头"""
    if not prefix:
        return True
    if len(parts) < len(prefix):
        return False
    return parts[:len(prefix)] == prefix


def looks_like_list_item(text: str) -> bool:
    """
    判断文本是否看起来像列表项（而非标题）

    列表项特征：
    - 数字+）：如 "1）内容"
    - 数字+、：如 "1、内容"
    - (数字)：如 "(1) 内容"
    - 带圈数字：如 "①内容"
    """
    s = (text or "").strip()
    if not s:
        return False

    # 检查 (数字) 或 （数字） 格式
    if s[0] in ("(", "（"):
        digits = 0
        for ch in s[1:4]:
            if ch.isdigit():
                digits += 1
                continue
            if ch in (")", "）") and digits > 0:
                return True
            break

    # 检查 数字+列表标点 格式
    i = 0
    while i < len(s) and s[i].isdigit():
        i += 1

    if i > 0 and i < len(s):
        next_char = s[i]
        # 数字后直接跟 ）或 、 是列表项
        if next_char in LIST_PUNCTUATION:
            return True

    # 检查中文数字列表项：一、二、三、等
    if len(s) >= 2 and s[0] in "一二三四五六七八九十" and s[1] in ("、", "．", ".", "）", ")"):
        return True

    # 检查带圈数字
    if s[0] in "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳":
        return True

    return False


def looks_like_inline_list_item(text: str, parent_level: int) -> bool:
    """
    判断是否是内联列表项（在标题下的编号内容）

    关键规则：
    - 如果父标题是 level 3（如 3.1.4），那么 "1承载能力极限状态" 这样的
      单数字+文字 应该被视为列表项，而不是标题
    - 因为真正的子标题应该是 3.1.4.1 这样的格式
    """
    s = (text or "").strip()
    if not s:
        return False

    # 解析编号
    parts = parse_number_prefix(s)

    # 如果没有编号，不是列表项
    if not parts:
        return False

    # 单数字编号（如 "1承载能力"）
    if len(parts) == 1:
        # 检查数字后面是什么
        num_str = str(parts[0])
        rest = s[len(num_str):].strip()

        # 如果数字后直接是中文（无空格），且父标题层级 >= 2
        # 则很可能是列表项而非标题
        if rest and rest[0] not in HEADING_SEPARATORS:
            first_char = rest[0]
            # 如果第一个字符是中文
            if '\u4e00' <= first_char <= '\u9fff':
                # 在深层标题下（level >= 2），单数字+中文 通常是列表项
                if parent_level >= 2:
                    return True

    return False


def is_reset_heading(text: str) -> bool:
    """检查是否是编号重置的特殊标题（如附录）"""
    s = text or ""
    return ("附录" in s) or ("附则" in s) or ("Appendix" in s.lower())


def fallback_header_classification(headers: List[Dict]) -> List[Dict]:
    """
    基于规则的标题分类回退方案

    当LLM调用失败时，使用纯规则方法进行分类
    """
    results = []

    for i, h in enumerate(headers):
        text = h.get("text", "").strip()

        # 默认不是标题
        is_heading = False
        level = 0

        # 检查是否是列表项
        if looks_like_list_item(text):
            results.append({"index": i, "is_heading": False, "level": 0})
            continue

        # 解析编号
        parts = parse_number_prefix(text)

        if parts:
            # 有编号，检查是否是有效的标题格式
            num_str = ".".join(str(p) for p in parts)
            rest_start = len(num_str)

            # 跳过编号后的空格
            while rest_start < len(text) and text[rest_start] in (" ", "\t", "　", "."):
                rest_start += 1

            # 检查编号后是否有内容
            if rest_start < len(text):
                rest = text[rest_start:]
                # 如果编号后直接是中文或字母，认为是标题
                if rest and (rest[0].isalpha() or '\u4e00' <= rest[0] <= '\u9fff'):
                    is_heading = True
                    level = len(parts)

        results.append({
            "index": i,
            "is_heading": is_heading,
            "level": level
        })

    return results


def normalize_subheading_result(
    text: str,
    parent_heading: str,
    parent_level: int,
    is_heading: bool,
    level: int
) -> Tuple[bool, int]:
    """
    规范化子标题识别结果

    核心逻辑：
    1. 列表项不是标题
    2. 内联列表项（如父标题3.1.4下的"1承载能力"）不是标题
    3. 子标题的编号必须是父标题编号的扩展
    4. 子标题层级必须大于父标题层级
    """
    if not is_heading:
        return False, 0

    # 检查是否是列表项
    if looks_like_list_item(text):
        return False, 0

    # 检查是否是内联列表项（关键改进）
    if looks_like_inline_list_item(text, parent_level):
        return False, 0

    # 解析编号
    parts = parse_number_prefix(text)

    if parts:
        # 单数字编号只能是顶层标题
        if len(parts) == 1 and parent_level >= 1:
            # 在非顶层上下文中，单数字不能作为标题
            # 除非是附录等特殊情况
            if not is_reset_heading(text):
                return False, 0

        # 检查编号是否是父标题编号的扩展
        parent_parts = parse_number_prefix(parent_heading)
        if parent_parts and not number_parts_startswith(parts, parent_parts):
            # 编号不匹配，不是子标题（除非是附录）
            if not is_reset_heading(text):
                return False, 0

        # 根据编号确定层级
        level = len(parts)

    # 层级约束：子标题层级必须大于父标题层级
    if level <= parent_level:
        return False, 0

    return True, level


def build_stage1_summary(
    header_map: Dict[int, Dict],
    content_list: List[Dict],
    max_items: int = 30
) -> str:
    """
    构建阶段1的摘要（用于阶段2的语义记忆）

    这个摘要会作为"背景知识"传递给阶段2，确保阶段2"记住"阶段1的结果
    """
    headings = []
    for idx, info in header_map.items():
        if not info.get("is_heading"):
            continue
        level = info.get("level", 0)
        text = (content_list[idx].get("text") or "").strip()
        if not text:
            continue
        headings.append({"index": idx, "level": level, "text": text[:60]})

    headings.sort(key=lambda x: x["index"])

    # 优先保留重要的标题（level 1-2）
    primary = [h for h in headings if h["level"] <= 2]
    if not primary:
        primary = headings

    lines = []
    for h in primary[:max_items]:
        lines.append(f"  L{h['level']}: {h['text']}")

    if not lines:
        return ""

    summary = "已确认的文档结构：\n" + "\n".join(lines)
    return summary


def build_heading_paths(
    header_map: Dict[int, Dict],
    content_list: List[Dict]
) -> Dict[int, List[Dict]]:
    """Build heading path stack for each heading index."""
    headings = []
    for idx, info in header_map.items():
        if not info.get("is_heading"):
            continue
        text = (content_list[idx].get("text") or "").strip()
        headings.append({"index": idx, "level": info.get("level", 0), "text": text})

    headings.sort(key=lambda x: x["index"])
    paths = {}
    stack = []
    for h in headings:
        while stack and stack[-1]["level"] >= h["level"]:
            stack.pop()
        stack.append(h)
        paths[h["index"]] = list(stack)
    return paths


def refine_stage1_header_map(
    content_list: List[Dict],
    header_map: Dict[int, Dict]
) -> Dict[int, Dict]:
    """
    Post-filter stage1 headings to avoid list-item false positives.

    注意：不再过滤"编号回退"的情况，因为文档中可能有目录和正文两部分，
    正文的编号会从1重新开始。
    """
    refined = {}

    for idx in sorted(header_map.keys()):
        info = header_map[idx]
        if not info.get("is_heading"):
            refined[idx] = {"is_heading": False, "level": 0}
            continue

        text = (content_list[idx].get("text") or "").strip()
        if not text or looks_like_list_item(text):
            refined[idx] = {"is_heading": False, "level": 0}
            continue

        parts = parse_number_prefix(text)
        level = info.get("level", 0)
        if parts:
            level = len(parts)

        refined[idx] = {"is_heading": True, "level": level}

    return enforce_numeric_parent_consistency(content_list, refined)


def enforce_numeric_parent_consistency(
    content_list: List[Dict],
    header_map: Dict[int, Dict]
) -> Dict[int, Dict]:
    """
    Enforce numeric prefix consistency with nearest parent heading.
    Child numeric headings must extend the parent's numeric prefix.
    """
    refined = dict(header_map)
    heading_indices = sorted([idx for idx, info in refined.items() if info.get("is_heading")])
    stack: List[Dict[str, Any]] = []

    for idx in heading_indices:
        info = refined[idx]
        text = (content_list[idx].get("text") or "").strip()
        if not text:
            info["is_heading"] = False
            info["level"] = 0
            continue

        parts = parse_number_prefix(text)
        level = info.get("level", 0)
        if parts:
            level = len(parts)
            info["level"] = level

        parent = None
        for item in reversed(stack):
            if item["level"] < level:
                parent = item
                break

        if parent and parent["parts"] and parts:
            if not number_parts_startswith(parts, parent["parts"]) and not is_reset_heading(text):
                info["is_heading"] = False
                info["level"] = 0
                continue

        if info.get("is_heading"):
            while stack and stack[-1]["level"] >= level:
                stack.pop()
            stack.append({"level": level, "parts": parts})

    return refined


# ==================== 安全的JSON解析函数 ====================

def _safe_parse_json(content: str) -> dict:
    """
    安全地解析LLM返回的JSON内容

    尝试多种方式提取JSON：
    1. 直接解析
    2. 提取代码块中的JSON
    3. 提取第一个 {...} 块
    4. 提取 results 数组
    5. 使用正则提取 index/is_heading/level 对
    """
    if not content:
        return None

    content = content.strip()

    # 方法1：直接解析
    try:
        return json.loads(content)
    except Exception:
        pass

    # 方法2：提取代码块中的JSON
    import re
    code_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.DOTALL)
    if code_match:
        try:
            return json.loads(code_match.group(1))
        except Exception:
            pass

    # 方法3：提取第一个 {...} 块
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(content[start:end + 1])
        except Exception:
            pass

    # 方法4：提取 results 数组
    arr_match = re.search(r"\"results\"\s*:\s*(\[[\s\S]*\])", content, re.DOTALL)
    if arr_match:
        try:
            return {"results": json.loads(arr_match.group(1))}
        except Exception:
            pass

    # 方法5：使用正则提取 index/is_heading/level 对
    # 匹配格式如: {"index": 0, "is_heading": true, "level": 1}
    pattern = r'\{\s*"index"\s*:\s*(\d+)\s*,\s*"is_heading"\s*:\s*(true|false)\s*,\s*"level"\s*:\s*(\d+)\s*\}'
    matches = re.findall(pattern, content, re.IGNORECASE)
    if matches:
        results = []
        for idx, is_head, lvl in matches:
            results.append({
                "index": int(idx),
                "is_heading": is_head.lower() == "true",
                "level": int(lvl)
            })
        return {"results": results}

    # 方法6：更宽松的正则匹配
    pairs = re.findall(r'"index"\s*:\s*(\d+)[\s\S]*?"is_heading"\s*:\s*(true|false)[\s\S]*?"level"\s*:\s*(\d+)', content, re.IGNORECASE)
    if pairs:
        results = []
        for idx, is_head, lvl in pairs:
            results.append({
                "index": int(idx),
                "is_heading": is_head.lower() == "true",
                "level": int(lvl)
            })
        return {"results": results}

    return None


def _normalize_header_results(raw: list, expected_len: int) -> list:
    """
    规范化LLM返回的标题分类结果

    确保：
    1. 返回的项数与输入一致
    2. 索引正确
    3. 数据类型正确
    """
    if not isinstance(raw, list):
        raise ValueError("LLM返回的不是列表")

    normalized = []
    for item in raw:
        if not isinstance(item, dict):
            continue

        idx = item.get("index")
        is_heading = item.get("is_heading", False)
        level = item.get("level", 0)

        # 类型转换
        if isinstance(idx, str) and idx.isdigit():
            idx = int(idx)
        if isinstance(level, str) and level.isdigit():
            level = int(level)
        if isinstance(is_heading, str):
            is_heading = is_heading.lower() == "true"

        if not isinstance(idx, int):
            continue

        normalized.append({
            "index": idx,
            "is_heading": bool(is_heading),
            "level": int(level) if is_heading else 0
        })

    # 检查数量是否匹配
    if len(normalized) != expected_len:
        # 尝试补全缺失的项
        existing_indices = {item["index"] for item in normalized}
        for i in range(expected_len):
            if i not in existing_indices:
                normalized.append({
                    "index": i,
                    "is_heading": False,
                    "level": 0
                })

    # 按索引排序
    normalized.sort(key=lambda x: x["index"])

    return normalized


# ==================== 阶段1：全局标题分析 ====================

def extract_potential_headers(content_list: List[Dict]) -> List[Dict]:
    """
    提取所有可能的标题

    策略：宽松提取，让LLM来判断
    - 已被MinerU标记为标题的
    - 文本较短的（可能是标题）
    - 包含数字编号的
    """
    potential_headers = []

    for idx, item in enumerate(content_list):
        if item.get("type") != "text":
            continue

        text = (item.get("text") or "").strip()
        if not text:
            continue

        # 条件1：已被MinerU标记
        if item.get("text_level") is not None:
            potential_headers.append({
                "index": idx,
                "text": text,
                "reason": "minerU标记"
            })
            continue

        # Condition 2: Chinese chapter/clause headings (no digits)
        if CHINESE_CLAUSE_START_RE.match(text):
            potential_headers.append({
                "index": idx,
                "text": text,
                "reason": "chinese_clause"
            })
            continue


        # Condition 3: short text (possible heading)
        if len(text) < 100:
            # 检查是否包含数字
            has_digit = any(c.isdigit() for c in text[:20])
            if has_digit and (not ENABLE_HEURISTICS or not looks_like_list_item(text)):
                potential_headers.append({
                    "index": idx,
                    "text": text,
                    "reason": "短文本+数字"
                })

    return potential_headers


def chunk_headers_by_tokens(
    headers: List[Dict],
    max_tokens: int = 6000
) -> List[List[Dict]]:
    """
    将标题按token数量分块

    规则：不切断标题，在标题边界停下
    """
    chunks = []
    current_chunk = []
    current_tokens = 0

    for header in headers:
        header_tokens = estimate_tokens(header["text"])

        # 如果加上这个标题会超限
        if current_tokens + header_tokens > max_tokens and current_chunk:
            # 保存当前chunk，开始新chunk
            chunks.append(current_chunk)
            current_chunk = [header]
            current_tokens = header_tokens
        else:
            current_chunk.append(header)
            current_tokens += header_tokens

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


def call_llm_for_header_hierarchy(
    headers: List[Dict],
    api_key: str,
    chunk_context: str = "",
    max_retries: int = 3
) -> List[Dict]:
    """
    调用LLM分析标题的层级结构

    Args:
        headers: 标题列表
        api_key: API密钥
        chunk_context: 上下文信息
        max_retries: 最大重试次数

    Returns:
        每个标题的分类结果：
        - index: 在headers中的索引
        - is_heading: 是否真的是标题
        - level: 如果是标题，层级是多少
    """
    # 准备数据 — 对长文本做智能截断，保留标题前缀
    headers_for_llm = []
    for i, h in enumerate(headers):
        text = h["text"]
        if len(text) > 80:
            # 对"第X条 ..."类长文本，提取条号+前30字作为摘要
            m = re.match(r'^(第[一二三四五六七八九十百千零〇]+[章节条编])\s*', text)
            if m:
                prefix = m.group(1)
                rest = text[m.end():].strip()
                text = prefix + " " + rest[:40] + "..."
            else:
                # 对数字编号类，保留编号+前40字
                m2 = re.match(r'^(\d+(?:[\.．]\d+)*)\s*', text)
                if m2:
                    prefix = m2.group(1)
                    rest = text[m2.end():].strip()
                    text = prefix + " " + rest[:40] + "..."
                else:
                    text = text[:80] + "..."
        headers_for_llm.append({
            "index": i,
            "text": text
        })

    headers_json = json.dumps(headers_for_llm, ensure_ascii=False, indent=2)

    # 构建提示词
    prompt = f"""你是一个专业的法规/工程规范文档结构分析助手。

请分析以下可能的标题列表，判断每个是否真的是标题，如果是标题则分配层级。

【任务】：
对于每个文本项，判断：
1. is_heading: 是否真的是标题（true/false）
2. level: 如果是标题，层级是多少（1-5）

【最重要的原则 — 层级由文档实际结构决定】：

你必须先观察整个列表，判断文档属于哪种结构类型，再分配层级：

**类型A：有"章-节-条"三层结构的文档**
  如果列表中同时出现"第X章"、"第X节"、"第X条"，则：
  - "第X章" / "第X编" → level 1
  - "第X节" → level 2
  - "第X条" → level 3

**类型B：有"章-条"两层结构的文档（无"节"）**
  如果列表中有"第X章"和"第X条"，但没有"第X节"，则：
  - "第X章" → level 1
  - "第X条" → level 2

**类型C：只有"条"的扁平文档（无"章"无"节"）**
  如果列表中只有文档标题和"第X条"，没有"第X章"也没有"第X节"，则：
  - 文档标题 → level 1
  - "第X条" → level 2（它们是文档标题下的直接子标题）

**类型D：数字编号文档**
  - 层级 = 编号中的点号数量 + 1
  - "2" → level 1, "2.1" → level 2, "2.1.1" → level 3
  - 编号和标题间可能无空格，如"2.1.7锚拉式支挡结构" → level 3

【标题识别规则】：
1. 以下模式是标题：
   - "第X章/编 ..." → 标题
   - "第X节 ..." → 标题
   - "第X条 ..." → 标题（即使后面跟了很长的正文内容，"第X条"本身就是标题）
   - "1 总则"、"2.1 术语"、"2.1.1 基坑" → 数字编号标题
   - 编号后可能无空格："2.1.7锚拉式支挡结构" → 标题

2. 以下模式不是标题（是列表项/正文）：
   - "1）..." / "2）..." → 数字+）
   - "1、..." / "2、..." → 数字+、
   - "(1) ..." / "（一）..." → 括号编号
   - 没有编号的普通描述性文字

【重要】：
1. 输出项数必须与输入完全一致（共{len(headers_for_llm)}项）
2. 保持顺序和index不变（从0到{len(headers_for_llm)-1}）
3. 非标题设置 is_heading: false, level: 0
4. 这是全局分析，先判断文档结构类型，再统一分配层级

{chunk_context}

【标题列表】：
{headers_json}

请只返回有效的JSON格式：
{{"results": [{{"index": 0, "is_heading": true, "level": 1}}, {{"index": 1, "is_heading": false, "level": 0}}, ...]}}
"""

    # 重试机制
    last_error = None
    for attempt in range(max_retries):
        try:
            client = OpenAI(
                api_key=api_key,
                base_url="https://api.deepseek.com"
            )

            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个精确的JSON响应引擎，擅长分析文档结构。你只返回有效的JSON，不包含任何其他文字。"
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=0,
                response_format={"type": "json_object"},
                max_tokens=8192
            )

            content = response.choices[0].message.content

            # 使用安全的JSON解析
            result = _safe_parse_json(content)
            if not result:
                raise ValueError("无法解析LLM返回的JSON")

            results = result.get("results", [])

            # 规范化结果
            normalized = _normalize_header_results(results, len(headers))

            return normalized

        except Exception as e:
            last_error = e
            print(f"    LLM调用错误 (尝试 {attempt + 1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                import time
                time.sleep(1)  # 等待1秒后重试
                continue

    # 所有重试都失败，抛出异常
    raise RuntimeError(f"LLM调用失败，已重试{max_retries}次: {last_error}")


def stage1_analyze_all_headers(
    content_list: List[Dict],
    api_key: str
) -> Dict[int, Dict]:
    """
    阶段1：全局标题分析

    记忆池更新策略：
    1. 处理每个chunk时，将确认的标题加入工作记忆
    2. 重要标题（level <= 2）同时加入长期记忆
    3. 阶段结束后，生成摘要供阶段2使用

    Returns:
        标题映射：{content_list_index: {"is_heading": bool, "level": int}}
    """
    print("\n【阶段1】全局标题分析")
    print("="*60)

    # 1. 提取所有可能的标题
    potential_headers = extract_potential_headers(content_list)
    print(f"  提取到 {len(potential_headers)} 个可能的标题")

    if not potential_headers:
        print("  未找到标题，跳过")
        return {}

    # 2. 按token数量分块
    header_chunks = chunk_headers_by_tokens(potential_headers, max_tokens=6000)
    print(f"  分为 {len(header_chunks)} 块处理")

    # 3. 初始化记忆池
    memory_pool = HumanLikeMemoryPool(
        max_working=8,
        max_longterm=15,
        max_context_chars=1200,
        important_level_threshold=2
    )

    # 4. 逐块调用LLM分析
    all_results = []

    for chunk_idx, chunk in enumerate(header_chunks):
        chunk_num = chunk_idx + 1
        total_chunks = len(header_chunks)

        print(f"  处理第 {chunk_num}/{total_chunks} 块 ({len(chunk)} 个标题)...")

        # 渲染记忆池上下文
        memory_context = memory_pool.render_context_for_stage1()
        context = ""
        if memory_context:
            context = "【记忆池上下文】\n" + memory_context

        # 调用LLM
        chunk_results = call_llm_for_header_hierarchy(chunk, api_key, context)

        # 调整索引为content_list中的索引，并更新记忆池
        for result in chunk_results:
            local_idx = result["index"]
            if 0 <= local_idx < len(chunk):
                content_idx = chunk[local_idx]["index"]
                result["content_index"] = content_idx

                # 获取文本
                heading_text = chunk[local_idx]["text"]

                # Post-process (optional heuristics)
                if result["is_heading"]:
                    if ENABLE_HEURISTICS:
                        if looks_like_list_item(heading_text):
                            result["is_heading"] = False
                            result["level"] = 0
                        else:
                            parts = parse_number_prefix(heading_text)
                            if parts:
                                result["level"] = len(parts)
                
                    memory_pool.add_to_working_memory(heading_text, result["level"])

        all_results.extend(chunk_results)

    # 5. 构建映射
    header_map = {}
    for result in all_results:
        if "content_index" in result:
            content_idx = result["content_index"]
            header_map[content_idx] = {
                "is_heading": result["is_heading"],
                "level": result["level"]
            }

    # 6. 后处理：应用一致性检查
    if ENABLE_HEURISTICS:
        header_map = refine_stage1_header_map(content_list, header_map)

    # 统计
    confirmed_headers = [h for h in header_map.values() if h["is_heading"]]
    level_counts = {}
    for h in confirmed_headers:
        level = h["level"]
        level_counts[level] = level_counts.get(level, 0) + 1

    print(f"\n  阶段1完成:")
    print(f"    - 确认 {len(confirmed_headers)} 个标题")
    print(f"    - 层级分布: {level_counts}")

    return header_map


# ==================== 阶段2：内容分段处理 ====================

def build_header_sections(
    content_list: List[Dict],
    header_map: Dict[int, Dict]
) -> List[Dict]:
    """
    根据标题将content_list分段

    Returns:
        段落列表，每段包含：
        - header_index: 标题在content_list中的索引
        - header_text: 标题文本
        - header_level: 标题层级
        - content_indices: 这个标题下的所有内容索引
    """
    sections = []

    # 找到所有标题的位置
    header_indices = sorted([idx for idx, info in header_map.items()
                            if info["is_heading"]])

    for i, header_idx in enumerate(header_indices):
        # 确定这个标题的内容范围
        start_idx = header_idx + 1
        if i + 1 < len(header_indices):
            end_idx = header_indices[i + 1]
        else:
            end_idx = len(content_list)

        # 收集这个范围内的所有内容索引
        content_indices = list(range(start_idx, end_idx))

        sections.append({
            "header_index": header_idx,
            "header_text": content_list[header_idx].get("text", ""),
            "header_level": header_map[header_idx]["level"],
            "content_indices": content_indices
        })

    return sections


def chunk_section_by_blocks(
    section: Dict,
    content_list: List[Dict],
    max_tokens: int = 4000
) -> List[List[int]]:
    """
    将一个section的内容按block分块

    规则：不切断block，在block边界停下

    Returns:
        分块后的索引列表
    """
    chunks = []
    current_chunk = []
    current_tokens = 0

    for idx in section["content_indices"]:
        item = content_list[idx]
        text = item.get("text", "")
        item_tokens = estimate_tokens(text)

        # 如果加上这个block会超限
        if current_tokens + item_tokens > max_tokens and current_chunk:
            # 保存当前chunk，开始新chunk
            chunks.append(current_chunk)
            current_chunk = [idx]
            current_tokens = item_tokens
        else:
            current_chunk.append(idx)
            current_tokens += item_tokens

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


def call_llm_for_content_subdivision(
    content_items: List[Dict],
    parent_heading: str,
    parent_level: int,
    api_key: str,
    memory_context: str = "",
    max_retries: int = 3
) -> List[Dict]:
    """
    调用LLM分析某个标题下的内容，识别是否有子标题

    核心任务：让LLM识别哪些内容是子标题
    - 完全依赖LLM的智能分析，不使用规则覆盖

    Args:
        content_items: 内容项列表，每项包含 {"index": int, "text": str}
        parent_heading: 父标题文本
        parent_level: 父标题层级
        api_key: API密钥
        memory_context: 记忆池上下文
        max_retries: 最大重试次数

    Returns:
        每个内容项的分类结果
    """
    # 准备数据
    items_for_llm = []
    for i, item in enumerate(content_items):
        text = item["text"]
        if len(text) > 300:
            text = text[:300] + "..."
        items_for_llm.append({
            "index": i,
            "text": text
        })

    items_json = json.dumps(items_for_llm, ensure_ascii=False, indent=2)

    # 解析父标题编号
    parent_parts = parse_number_prefix(parent_heading)
    parent_prefix = ".".join(str(p) for p in parent_parts) if parent_parts else ""

    # 构建提示词 - 重点让LLM理解工程规范文档的结构特点
    prompt = f"""你是一个专业的工程规范文档结构分析专家。

【当前任务】
分析父标题"{parent_heading}"（层级 {parent_level}）下的内容，识别哪些是子标题，哪些是正文内容。

{memory_context}

【工程规范文档的结构特点】

在工程规范文档中，有两种常见的编号内容：

1. **子标题**（章节标题）：
   - 编号格式是父标题编号的扩展，如父标题是 "{parent_prefix}"，子标题应该是 "{parent_prefix}.1"、"{parent_prefix}.2" 等
   - Numbering may be immediately followed by text (no space), e.g., "8.6.1夹钳式起升机构"
   - Multi-level clause numbers like "1.0.1", "2.0.1", "8.6.1" are subheadings even if the sentence is long
   - Law-style headings like "第X章/节/条" are headings
   - 子标题通常较短，是对后续内容的概括
   - 子标题下面会有具体的条款内容

2. **列表项/条款内容**（正文）：
   - 编号格式是简单的 "1"、"2"、"3" 或 "1）"、"2）" 等
   - Lines starting with "第X条" are clause titles, not list items
   - 这些是条款下的具体要求或说明
   - 它们是正文内容，不是标题

【关键区别示例】

假设父标题是 "4.9.5内支撑结构分析应符合下列原则："（level 3）

- "4.9.5.1 水平对撑计算" → 是子标题（level 4），因为编号是 4.9.5.1
- "1水平对撑与水平斜撑，应按偏心受压构件进行计算" → 是正文（列表项），因为编号只是 "1"，不是 "4.9.5.1"
- "2矩形基坑的正交平面杆系支撑" → 是正文（列表项），因为编号只是 "2"

【判断规则】

1. If content starts with "{parent_prefix}.X" or "{parent_prefix}．X" (X is a digit), or numbering is directly followed by text (no space), treat it as a subheading, level = {parent_level + 1}
1b. If content starts with a multi-level number like "1.0.1" or "8.6.1", treat it as a subheading regardless of length
2b. If the parent heading is a Chinese chapter (e.g., "第X章/节/编"), then lines starting with "第X条" are subheadings (clauses)
2. 如果内容以简单数字开头（如 "1"、"2"、"1）"、"2）"），且后面直接跟中文内容，则是正文（列表项），不是标题
3. 长段落的描述性文字是正文
4. 没有编号的普通文本是正文

【输出要求】
1. 输出项数必须与输入完全一致（共{len(items_for_llm)}项）
2. index从0到{len(items_for_llm)-1}
3. 是子标题: is_heading=true, level={parent_level + 1}
4. 不是标题（正文/列表项）: is_heading=false, level=0

【内容列表】
{items_json}

请返回JSON格式：
{{"results": [{{"index": 0, "is_heading": false, "level": 0}}, {{"index": 1, "is_heading": false, "level": 0}}, ...]}}
"""

    # 重试机制
    last_error = None
    for attempt in range(max_retries):
        try:
            client = OpenAI(
                api_key=api_key,
                base_url="https://api.deepseek.com"
            )

            response = client.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个专业的工程规范文档结构分析专家。你的任务是区分文档中的子标题和列表项/正文内容。在工程规范中，条款下的编号内容（如1、2、3）通常是列表项而非子标题。只返回有效的JSON。"
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=0,
                response_format={"type": "json_object"},
                max_tokens=8192
            )

            content = response.choices[0].message.content

            # 使用安全的JSON解析
            result = _safe_parse_json(content)
            if not result:
                raise ValueError("无法解析LLM返回的JSON")

            results = result.get("results", [])

            # 规范化结果 - 只做格式规范化，不覆盖LLM的判断
            normalized = _normalize_header_results(results, len(content_items))

            return normalized

        except Exception as e:
            last_error = e
            print(f"      LLM调用错误 (尝试 {attempt + 1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                import time
                time.sleep(1)
                continue

    # 所有重试都失败，返回全部标记为非标题
    print(f"      警告: LLM调用失败，将所有内容标记为非标题")
    return [{"index": i, "is_heading": False, "level": 0}
            for i in range(len(content_items))]


def stage2_process_content(
    content_list: List[Dict],
    header_map: Dict[int, Dict],
    api_key: str
) -> Dict[int, Dict]:
    """
    阶段2：内容分段处理

    按照阶段1建立的层级结构，逐段处理内容，识别子标题

    记忆池更新策略：
    1. 阶段开始时：加载阶段1的摘要作为语义记忆
    2. 每个section开始时：重置工作记忆，设置当前路径和父标题约束
    3. 处理过程中：将确认的子标题加入工作记忆

    Returns:
        内容映射：{content_list_index: {"is_heading": bool, "level": int}}
    """
    print("\n【阶段2】内容分段处理")
    print("="*60)

    # 构建阶段1的摘要，作为阶段2的语义记忆
    stage1_summary = build_stage1_summary(header_map, content_list, max_items=30)

    # 构建标题路径映射
    heading_paths = build_heading_paths(header_map, content_list)

    # 初始化记忆池
    memory_pool = HumanLikeMemoryPool(
        max_working=15,
        max_longterm=30,
        max_context_chars=8000,
        important_level_threshold=2
    )

    # 设置阶段1摘要（语义记忆）
    memory_pool.set_stage1_summary(stage1_summary)

    print(f"  已加载阶段1摘要作为语义记忆")

    # 1. 构建段落
    sections = build_header_sections(content_list, header_map)
    print(f"  根据 {len(sections)} 个标题构建段落")

    # 2. 逐段处理
    content_map = {}

    for section_idx, section in enumerate(sections):
        section_num = section_idx + 1
        total_sections = len(sections)

        header_idx = section["header_index"]
        header_text = section["header_text"]
        header_level = section["header_level"]
        content_count = len(section["content_indices"])

        print(f"\n  处理段落 {section_num}/{total_sections}: {header_text[:50]} (level {header_level})")
        print(f"    - 包含 {content_count} 个内容块")

        if not section["content_indices"]:
            continue

        # 获取当前标题的路径
        current_path = heading_paths.get(header_idx, [])

        # 重置记忆池（模仿人类切换任务时清空工作记忆）
        memory_pool.reset_for_new_section(current_path, header_level)

        # 按block分块
        chunks = chunk_section_by_blocks(section, content_list, max_tokens=4000)
        print(f"    - 分为 {len(chunks)} 块处理")

        # 处理每个chunk
        for chunk_idx, chunk_indices in enumerate(chunks):
            chunk_num = chunk_idx + 1
            print(f"      处理第 {chunk_num}/{len(chunks)} 块 ({len(chunk_indices)} 个block)...")

            # 准备内容项
            content_items = []
            for idx in chunk_indices:
                item = content_list[idx]
                if item.get("type") == "text":
                    text = (item.get("text") or "").strip()
                    if text:
                        content_items.append({
                            "index": idx,
                            "text": text
                        })

            if not content_items:
                continue

            # 渲染记忆池上下文
            memory_context = memory_pool.render_context_for_stage2()

            # 调用LLM分析内容
            chunk_results = call_llm_for_content_subdivision(
                content_items,
                header_text,
                header_level,
                api_key,
                memory_context
            )

            # 映射结果并更新记忆池
            for result in chunk_results:
                local_idx = result["index"]
                if 0 <= local_idx < len(content_items):
                    content_idx = content_items[local_idx]["index"]
                    content_map[content_idx] = {
                        "is_heading": result["is_heading"],
                        "level": result["level"]
                    }

                    # 如果是子标题，加入工作记忆
                    if result["is_heading"]:
                        sub_text = content_items[local_idx]["text"]
                        memory_pool.add_to_working_memory(sub_text, result["level"])

    # 统计
    confirmed_headers = [h for h in content_map.values() if h["is_heading"]]
    print(f"\n  阶段2完成:")
    print(f"    - 识别出 {len(confirmed_headers)} 个子标题")
    print(f"    - 处理了 {len(content_map)} 个内容块")

    return content_map


# ==================== 主流程 ====================

def update_content_list(
    content_list: List[Dict],
    header_map: Dict[int, Dict],
    content_map: Dict[int, Dict]
) -> List[Dict]:
    """
    根据两阶段的结果更新content_list

    优先级：
    1. Stage 1 (header_map) 识别的标题
    2. Stage 2 (content_map) 识别的子标题
    3. 其他都是正文
    """
    updated_content = []

    for idx, item in enumerate(content_list):
        new_item = item.copy()

        # 优先检查阶段1的结果
        if idx in header_map and header_map[idx]["is_heading"]:
            new_item["text_level"] = header_map[idx]["level"]
        # 其次检查阶段2的结果
        elif idx in content_map and content_map[idx]["is_heading"]:
            new_item["text_level"] = content_map[idx]["level"]
        else:
            # 移除text_level字段，标记为正文
            new_item.pop("text_level", None)

        updated_content.append(new_item)

    return updated_content


def detect_heading_from_text(text: str) -> int:
    """
    根据文本内容检测是否应该是标题，返回层级（0表示不是标题）

    这个函数用于捕获 LLM 漏掉的标题，基于格式强制识别
    """
    import re
    text = (text or "").strip()
    if not text:
        return 0

    # 规则1: 第X章、第X编 -> level 1
    if re.match(r'^第[一二三四五六七八九十百千零〇]+[章编]', text):
        return 1

    # 规则2: 第X节 -> level 2
    if re.match(r'^第[一二三四五六七八九十百千零〇]+节', text):
        return 2

    # 规则3: 第X条 -> level 3 (关键：捕获"第八十一条"等)
    if re.match(r'^第[一二三四五六七八九十百千零〇]+条', text):
        return 3

    # 规则4: X.X.X 格式 -> level 3 (关键：捕获"1.0.1"、"8.6.1"等)
    # 必须是行首，后面跟空格或中文
    if re.match(r'^\d+\.\d+\.\d+\s', text):
        return 3

    # 规则5: X.X 格式且后面跟中文标题 -> level 2
    # 如 "3.1 一般规定"、"8.6夹钳式起升机构"
    if re.match(r'^\d+\.\d+\s*[\u4e00-\u9fff]', text) and not re.match(r'^\d+\.\d+\.\d+', text):
        # 检查是否是短标题（不是长段落）
        if len(text) < 100:
            return 2

    # 规则6: 单个数字章节 -> level 1
    # 如 "1 总则"、"2 术语"
    if re.match(r'^\d+\s+[\u4e00-\u9fff]{1,10}\s*$', text):
        return 1

    return 0


def generate_markdown(content_list: List[Dict]) -> str:
    """生成markdown文件，并规范化标题层级"""
    import re
    lines = []

    for item in content_list:
        item_type = item.get("type")

        if item_type == "text":
            text = (item.get("text") or "").strip()
            if not text:
                continue

            level = item.get("text_level")

            # 如果 LLM 已经标记为标题
            if level is not None and level > 0:
                # 规范化层级
                normalized_level = normalize_heading_level(text, level)
                lines.append(f"{'#' * normalized_level} {text}")
                lines.append("")
            else:
                if ENABLE_HEURISTICS:
                    detected_level = detect_heading_from_text(text)
                    if detected_level > 0:
                        lines.append(f"{'#' * detected_level} {text}")
                        lines.append("")
                    else:
                        lines.append(text)
                        lines.append("")
                else:
                    lines.append(text)
                    lines.append("")

        elif item_type == "image":
            img_path = item.get("img_path", "")
            if img_path:
                lines.append(f"![图片]({img_path})")
                lines.append("")

        elif item_type == "table":
            img_path = item.get("img_path", "")
            if img_path:
                lines.append(f"![表格]({img_path})")
                lines.append("")

    return "\n".join(lines)


def process_single_document(
    input_dir: Path,
    output_dir: Path,
    api_key: str
) -> bool:
    """
    处理单个文档

    输入目录结构：
        Mineru_changed/{doc_name}/auto/
            - {doc_name}_content_list.json
            - images/

    输出目录结构：
        regulation/{doc_name}/
            - content_list.json
            - document.md
            - images/

    Args:
        input_dir: 输入目录（Mineru_changed下的文件夹）
        output_dir: 输出目录（regulation下的同名文件夹）
        api_key: API密钥

    Returns:
        是否处理成功
    """
    import shutil

    try:
        doc_id = input_dir.name
        print(f"\n{'='*60}")
        print(f"正在处理: {doc_id}")
        print(f"{'='*60}")

        # 查找auto子目录
        auto_dir = input_dir / "auto"
        if not auto_dir.exists():
            print(f"  [跳过] 未找到 auto 子目录")
            return False

        # 查找content_list.json文件（格式：{doc_name}_content_list.json）
        content_list_path = None
        for f in auto_dir.glob("*_content_list.json"):
            content_list_path = f
            break

        if not content_list_path or not content_list_path.exists():
            print(f"  [跳过] 未找到 *_content_list.json 文件")
            return False

        print(f"  输入目录: {input_dir}")
        print(f"  输出目录: {output_dir}")
        print(f"  内容文件: {content_list_path.name}")

        content_list = json.loads(content_list_path.read_text(encoding="utf-8"))
        content_list, split_count = split_content_list_blocks(content_list)
        if split_count:
            print(f"  Split {split_count} merged blocks; total items: {len(content_list)}")
        print(f"  读取到 {len(content_list)} 个内容项")

        # 创建输出目录
        output_dir.mkdir(parents=True, exist_ok=True)

        # 复制images文件夹
        input_images_dir = auto_dir / "images"
        output_images_dir = output_dir / "images"
        if input_images_dir.exists():
            if output_images_dir.exists():
                shutil.rmtree(output_images_dir)
            shutil.copytree(input_images_dir, output_images_dir)
            image_count = len(list(output_images_dir.glob("*")))
            print(f"  已复制 {image_count} 个图片文件到输出目录")
        else:
            print(f"  [提示] 输入目录中没有images文件夹")

        # 阶段1：全局标题分析
        header_map = stage1_analyze_all_headers(content_list, api_key)

        if not header_map:
            print("  未找到标题，跳过")
            return False

        # 阶段2：内容分段处理
        content_map = stage2_process_content(content_list, header_map, api_key)

        # 更新content_list
        print("\n  更新 content_list...")
        updated_content = update_content_list(content_list, header_map, content_map)

        # 生成markdown
        print("  生成 markdown...")
        markdown_text = generate_markdown(updated_content)

        # 保存到输出目录
        output_content_list_path = output_dir / "content_list.json"
        output_content_list_path.write_text(
            json.dumps(updated_content, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        print(f"  [完成] 保存 {output_content_list_path}")

        output_md_path = output_dir / "document.md"
        output_md_path.write_text(markdown_text, encoding="utf-8")
        print(f"  [完成] 保存 {output_md_path}")

        print(f"\n  [完成] 处理完成: {doc_id}")
        return True

    except Exception as e:
        print(f"  [错误] 处理失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="两阶段LLM驱动的法规文档层级提取工具（最终版本）"
    )
    parser.add_argument("--input-dir", default=str(DEFAULT_INPUT_DIR),
                        help="输入目录（默认: Mineru_changed）")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR),
                        help="输出目录（默认: regulation）")
    parser.add_argument("--doc", default=None, help="只处理指定的文档")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--enable-heuristics", action="store_true", help="Enable heuristic post-processing (default off)")

    args = parser.parse_args()

    global ENABLE_HEURISTICS
    ENABLE_HEURISTICS = bool(args.enable_heuristics)

    api_key = args.api_key or os.environ.get("DEEPSEEK_API_KEY") or DEFAULT_API_KEY
    if not api_key:
        print("错误: 缺少 DEEPSEEK_API_KEY")
        return 1

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    if not input_dir.exists():
        print(f"错误: 输入目录不存在: {input_dir}")
        return 1

    # 创建输出目录
    output_dir.mkdir(parents=True, exist_ok=True)

    # 查找所有包含auto子目录且有content_list.json的文件夹
    doc_dirs = []
    for d in input_dir.iterdir():
        if d.is_dir():
            auto_dir = d / "auto"
            if auto_dir.exists():
                # 检查是否有 *_content_list.json 文件
                content_files = list(auto_dir.glob("*_content_list.json"))
                if content_files:
                    doc_dirs.append(d)

    if not doc_dirs:
        print(f"未找到文档目录（需要包含 auto/*_content_list.json）")
        return 1

    print(f"\n找到 {len(doc_dirs)} 个文档")
    print(f"输入目录: {input_dir}")
    print(f"输出目录: {output_dir}")
    print(f"{'='*60}\n")

    processed = 0
    successful = 0

    for doc_input_dir in doc_dirs:
        if args.doc and args.doc != doc_input_dir.name:
            continue

        # 输出目录：regulation下的同名文件夹
        doc_output_dir = output_dir / doc_input_dir.name

        if process_single_document(doc_input_dir, doc_output_dir, api_key):
            successful += 1

        processed += 1

    print(f"\n{'='*60}")
    print(f"[完成] 全部处理完成")
    print(f"  已处理: {processed} 个文档")
    print(f"  成功: {successful} 个文档")
    print(f"{'='*60}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
