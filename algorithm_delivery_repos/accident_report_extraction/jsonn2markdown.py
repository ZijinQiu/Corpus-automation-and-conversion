"""
═══════════════════════════════════════════════════════════════════════════════
                   Ontology JSON 转 Markdown 转换器
═══════════════════════════════════════════════════════════════════════════════

功能说明：
将 ontology_output 文件夹下的 *_ontology.json 文件转换为 Markdown 格式
保持层级结构，并存储到新文件夹

作者: Claude Code
版本: v1.0
日期: 2025-11-09
═══════════════════════════════════════════════════════════════════════════════
"""

import json
from pathlib import Path
from typing import Dict, Any, List


class OntologyToMarkdownConverter:
    """
    Ontology JSON 到 Markdown 转换器
    """

    def __init__(self, input_dir: str, output_dir: str):
        """
        初始化转换器

        Args:
            input_dir: 输入目录（ontology_output）
            output_dir: 输出目录（存放转换后的 markdown 文件）
        """
        self.input_dir = Path(input_dir)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True, parents=True)

    def convert_value(self, value: Any, indent_level: int = 0) -> str:
        """
        转换值为 Markdown 格式

        Args:
            value: 要转换的值
            indent_level: 缩进级别

        Returns:
            Markdown 格式的字符串
        """
        indent = "  " * indent_level

        if isinstance(value, dict):
            # 字典类型：逐项列出
            lines = []
            for k, v in value.items():
                if isinstance(v, (dict, list)):
                    lines.append(f"{indent}- **{k}**:")
                    lines.append(self.convert_value(v, indent_level + 1))
                else:
                    # 简单值直接显示
                    if v and str(v).strip():  # 只显示非空值
                        lines.append(f"{indent}- **{k}**: {v}")
            return "\n".join(lines)

        elif isinstance(value, list):
            # 列表类型
            if not value:  # 空列表
                return f"{indent}*（无数据）*"

            lines = []
            for i, item in enumerate(value, 1):
                if isinstance(item, dict):
                    # 字典列表：每个元素作为一个编号项
                    lines.append(f"{indent}{i}. ")
                    for k, v in item.items():
                        if isinstance(v, (dict, list)):
                            lines.append(f"{indent}   - **{k}**:")
                            lines.append(self.convert_value(v, indent_level + 2))
                        else:
                            if v and str(v).strip():  # 只显示非空值
                                lines.append(f"{indent}   - **{k}**: {v}")
                elif isinstance(item, str):
                    # 字符串列表
                    lines.append(f"{indent}- {item}")
                else:
                    lines.append(f"{indent}- {item}")
            return "\n".join(lines)

        else:
            # 简单类型
            return f"{indent}{value}"

    def convert_section(self, title: str, content: Any, level: int) -> str:
        """
        转换一个章节为 Markdown

        Args:
            title: 章节标题
            content: 章节内容
            level: 标题级别（1-6）

        Returns:
            Markdown 格式的章节
        """
        # 生成标题（使用 # 符号，级别越高 # 越多）
        header = "#" * level + " " + title
        lines = [header, ""]

        # 处理内容
        if isinstance(content, dict):
            if not content:  # 空字典
                lines.append("*（无数据）*")
            else:
                for key, value in content.items():
                    if isinstance(value, (dict, list)):
                        # 嵌套结构：作为子章节
                        if isinstance(value, dict) and value:
                            # 非空字典，作为子标题
                            lines.append(f"{'#' * (level + 1)} {key}\n")
                            lines.append(self.convert_value(value, 0))
                        elif isinstance(value, list) and value:
                            # 非空列表，作为子标题
                            lines.append(f"{'#' * (level + 1)} {key}\n")
                            lines.append(self.convert_value(value, 0))
                        elif not value:
                            # 空内容，显示提示
                            lines.append(f"{'#' * (level + 1)} {key}\n")
                            lines.append("*（无数据）*")
                    else:
                        # 简单值
                        if value and str(value).strip():
                            lines.append(f"- **{key}**: {value}")

        elif isinstance(content, list):
            lines.append(self.convert_value(content, 0))

        elif isinstance(content, str):
            # 文本内容，保持段落格式
            lines.append(content)

        else:
            lines.append(str(content))

        lines.append("")  # 添加空行
        return "\n".join(lines)

    def convert_json_to_markdown(self, json_path: Path) -> str:
        """
        将 JSON 文件转换为 Markdown

        Args:
            json_path: JSON 文件路径

        Returns:
            Markdown 内容
        """
        print(f"正在转换: {json_path.name}")

        # 读取 JSON 文件
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        markdown_lines = []

        # 1. 文档标题（使用报告名称）
        if "报告元信息" in data and "报告名称" in data["报告元信息"]:
            title = data["报告元信息"]["报告名称"]
        else:
            title = json_path.stem.replace("_ontology", "")

        markdown_lines.append(f"# {title}\n")

        # 2. 元数据（_metadata）
        if "_metadata" in data:
            markdown_lines.append(self.convert_section("文档元数据", data["_metadata"], 2))

        # 3. 报告元信息
        if "报告元信息" in data:
            markdown_lines.append(self.convert_section("报告元信息", data["报告元信息"], 2))

        # 4. 事故基本情况
        if "事故基本情况" in data:
            markdown_lines.append(self.convert_section("事故基本情况", data["事故基本情况"], 2))

        # 5. 事故经过与性质
        if "事故经过与性质" in data:
            markdown_lines.append(self.convert_section("事故经过与性质", data["事故经过与性质"], 2))

        # 6. 人员伤亡情况
        if "人员伤亡情况" in data:
            markdown_lines.append(self.convert_section("人员伤亡情况", data["人员伤亡情况"], 2))

        # 7. 事故原因分析
        if "事故原因分析" in data:
            markdown_lines.append(self.convert_section("事故原因分析", data["事故原因分析"], 2))

        # 8. 责任认定
        if "责任认定" in data:
            markdown_lines.append(self.convert_section("责任认定", data["责任认定"], 2))

        return "\n".join(markdown_lines)

    def convert_all(self):
        """
        批量转换所有 JSON 文件
        """
        print(f"\n{'='*80}")
        print(f"开始批量转换 JSON 到 Markdown")
        print(f"{'='*80}")
        print(f"输入目录: {self.input_dir}")
        print(f"输出目录: {self.output_dir}")
        print(f"{'='*80}\n")

        # 查找所有 *_ontology.json 文件
        json_files = list(self.input_dir.glob("*_ontology.json"))

        if not json_files:
            print("未找到任何 *_ontology.json 文件")
            return

        print(f"找到 {len(json_files)} 个 JSON 文件\n")

        success_count = 0
        fail_count = 0

        for json_file in json_files:
            try:
                # 转换为 Markdown
                markdown_content = self.convert_json_to_markdown(json_file)

                # 生成输出文件名
                output_filename = json_file.stem.replace("_ontology", "") + ".md"
                output_path = self.output_dir / output_filename

                # 保存 Markdown 文件
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(markdown_content)

                print(f"  [OK] 已保存: {output_filename}")
                success_count += 1

            except Exception as e:
                print(f"  [FAIL] 转换失败: {json_file.name}")
                print(f"     错误: {e}")
                fail_count += 1

        print(f"\n{'='*80}")
        print(f"转换完成")
        print(f"{'='*80}")
        print(f"  成功: {success_count} 个")
        print(f"  失败: {fail_count} 个")
        print(f"  输出目录: {self.output_dir}")
        print(f"{'='*80}\n")


def main():
    """主程序入口"""

    # 配置路径
    repo_root = Path(__file__).resolve().parent
    INPUT_DIR = str(repo_root / "ontology_output_v2")
    OUTPUT_DIR = str(repo_root / "ontology_markdown")

    # 创建转换器并执行转换
    converter = OntologyToMarkdownConverter(INPUT_DIR, OUTPUT_DIR)
    converter.convert_all()


if __name__ == "__main__":
    main()
