import os
import re
import json
import shutil
import sys
from pathlib import Path
from openai import OpenAI


def _safe_parse_hierarchy_json(content: str):
    # Try direct JSON
    try:
        return json.loads(content)
    except Exception:
        pass

    # Try code block
    code_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.DOTALL)
    if code_match:
        try:
            return json.loads(code_match.group(1))
        except Exception:
            pass

    # Try first {...} block
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(content[start:end + 1])
        except Exception:
            pass

    # Try extracting hierarchy array
    arr_match = re.search(r"\"hierarchy\"\s*:\s*(\[[\s\S]*\])", content, re.DOTALL)
    if arr_match:
        try:
            return {"hierarchy": json.loads(arr_match.group(1))}
        except Exception:
            pass

    # Fallback: extract index/level pairs
    pairs = re.findall(r"\"index\"\s*:\s*(\d+)[\s\S]*?\"level\"\s*:\s*(\d+)", content)
    if pairs:
        hierarchy = [{"index": int(i), "level": int(l)} for i, l in pairs]
        return {"hierarchy": hierarchy}

    return None


def _normalize_hierarchy(raw, expected_len: int):
    if not isinstance(raw, list):
        raise ValueError("LLM response is not a list")
    normalized = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        idx = item.get("index")
        lvl = item.get("level")
        if isinstance(idx, str) and idx.isdigit():
            idx = int(idx)
        if isinstance(lvl, str) and lvl.isdigit():
            lvl = int(lvl)
        if not isinstance(idx, int):
            continue
        if not isinstance(lvl, int):
            lvl = 1
        normalized.append({
            "index": idx,
            "level": lvl,
            "content": item.get("content", ""),
            "reasoning": item.get("reasoning", "")
        })
    if len(normalized) != expected_len:
        raise ValueError(f"LLM returned {len(normalized)} items, expected {expected_len}")
    idx_set = {item["index"] for item in normalized}
    if idx_set != set(range(expected_len)):
        raise ValueError("LLM returned mismatched indexes")
    normalized.sort(key=lambda x: x["index"])
    return normalized


def sanitize_filename(filename):
    """Sanitize filename to remove invalid characters and handle edge cases"""
    if not filename or not isinstance(filename, str):
        return "unnamed"

    # Remove or replace invalid characters for Windows filenames
    # Windows doesn't allow: < > : " / \ | ? *
    sanitized = re.sub(r'[<>:"/\\|?*]+', '_', filename)

    # Limit length to prevent issues with very long filenames (keeping it reasonable for Windows)    # Windows path limit is 260 chars, so keep filename reasonable
    sanitized = sanitized[:200]

    # Remove multiple consecutive underscores and spaces
    sanitized = re.sub(r'_+', '_', sanitized)
    sanitized = re.sub(r'\s+', ' ', sanitized)

    # Remove leading/trailing underscores, dots, and whitespace
    sanitized = sanitized.strip('_ .\t\n\r')

    # Handle case where filename becomes empty
    if not sanitized:
        sanitized = "unnamed"

    # Handle reserved Windows filenames
    reserved_names = {'CON', 'PRN', 'AUX', 'NUL'} | {f'COM{i}' for i in range(1, 10)} | {f'LPT{i}' for i in range(1, 10)}
    base_name = sanitized.split('.')[0] if '.' in sanitized else sanitized
    if base_name.upper() in reserved_names:
        sanitized = f"{sanitized}_file"

    return sanitized


def extract_all_headings_from_md(md_file_path):
    """
    Extract all headings from markdown file, treating them all as level 1 initially
    """
    headings = []
    with open(md_file_path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()

    for line_num, line in enumerate(lines):
        line = line.strip()

        # Skip empty lines
        if not line:
            continue

        # Pattern 1: Standard markdown headings (# ## ### etc.)
        if re.match(r'^#{1,6}\s+', line):
            # Extract the title (remove # symbols)
            title = re.sub(r'^#{1,6}\s+', '', line).strip()
            if title:
                headings.append({
                    'content': title,
                    'line_number': line_num,
                    'original_line': line
                })

    return headings


def call_deepseek_for_hierarchy(headings, api_key, strict: bool = False):
    heading_list = [{"index": i, "content": h["content"]} for i, h in enumerate(headings)]
    headings_json = json.dumps(heading_list, ensure_ascii=False)

    prompt = f"""You are a document hierarchy analyst.
Given a list of headings, assign a level to each heading.
Return ONLY valid JSON and nothing else.

Rules:
1) Output exactly the same number of items as input.
2) Preserve the input order and index values.
3) Level starts at 1 for top-level; larger means deeper.
4) Do not skip levels (e.g., 1 -> 3 without 2).
5) If unsure, use level 1.

Output format:
{{"hierarchy": [{{"index": 0, "level": 1}}, ...]}}

Headings: {headings_json}
"""

    try:
        client = OpenAI(
            api_key=api_key,
            base_url="https://api.deepseek.com"
        )
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "You are a precise JSON-only response engine."},
                {"role": "user", "content": prompt}
            ],
            temperature=0,
            response_format={"type": "json_object"},
            max_tokens=2048
        )

        result = _safe_parse_hierarchy_json(response.choices[0].message.content)
        if not result:
            raise ValueError("LLM response is not valid JSON")
        hierarchy_result = result.get("hierarchy", [])
        return _normalize_hierarchy(hierarchy_result, len(headings))
    except Exception as e:
        if strict:
            raise
        print(f"DeepSeek API error: {str(e)}")
        print("Fallback to level 1 for all headings.")
        return [{"index": i, "content": h["content"], "level": 1, "reasoning": "api_error"}
                for i, h in enumerate(headings)]


def extract_content_between_headings(lines, start_line, end_line):
    """Extract content between two headings"""
    content_lines = []
    for i in range(start_line + 1, end_line):
        if i < len(lines):
            content_lines.append(lines[i].rstrip())
    return '\n'.join(content_lines).strip()


def build_heading_hierarchy_with_llm(headings, llm_hierarchy, lines):
    """Build a hierarchical structure of headings with their content using LLM results"""
    hierarchy = []

    # Create a mapping from index to LLM hierarchy info
    llm_map = {item['index']: item for item in llm_hierarchy}

    for i, heading in enumerate(headings):
        # Find the next heading to determine content boundaries
        next_heading_line = len(lines)
        if i + 1 < len(headings):
            next_heading_line = headings[i + 1]['line_number']

        # Extract content for this heading
        content = extract_content_between_headings(lines, heading['line_number'], next_heading_line)

        # Get level from LLM result
        llm_info = llm_map.get(i, {"level": 1, "reasoning": "未找到LLM结果"})
        level = llm_info['level']

        # Find parent heading path by looking backwards for higher level headings
        parent_path = []
        current_level = level

        for j in range(i - 1, -1, -1):
            prev_llm_info = llm_map.get(j, {"level": 1})
            if prev_llm_info['level'] < current_level:
                parent_path.insert(0, headings[j]['content'])
                current_level = prev_llm_info['level']
                if current_level == 1:
                    break

        hierarchy.append({
            'level': level,
            'title': heading['content'],
            'content': content,
            'parent_path': parent_path,
            'reasoning': llm_info.get('reasoning', ''),
            'index': i
        })

    return hierarchy


def copy_images_recursively(source_images_dir, dest_doc_folder):
    """Copy all images from source to destination, maintaining structure"""
    if not source_images_dir.exists():
        print("    - No images folder found")
        return

    dest_images_dir = dest_doc_folder / "images"

    # Remove existing images directory if it exists
    if dest_images_dir.exists():
        import stat
        def handle_remove_readonly(func, path, exc):
            if os.path.exists(path):
                os.chmod(path, stat.S_IWRITE)
                func(path)

        shutil.rmtree(dest_images_dir, onerror=handle_remove_readonly)

    # Copy the entire images directory
    shutil.copytree(source_images_dir, dest_images_dir)

    # Count copied images
    image_count = 0
    for root, dirs, files in os.walk(dest_images_dir):
        for file in files:
            if file.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.svg', '.webp')):
                image_count += 1

    print(f"    - Copied {image_count} images to images folder")


def rewrite_markdown_headings(md_file_path, hierarchy, output_path=None):
    """
    根据LLM分析的层级结果重写markdown文件的标题等级

    Args:
        md_file_path: 原始md文件路径
        hierarchy: LLM分析的层级信息列表
        output_path: 输出文件路径（如果为None，则覆盖原文件）
    """
    if output_path is None:
        output_path = md_file_path

    # 读取原始文件
    with open(md_file_path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()

    # 创建标题到层级的映射
    # key: 标题的内容（去除#和空格）, value: 新的level
    heading_level_map = {}
    for h in hierarchy:
        title_clean = h['title'].strip()
        heading_level_map[title_clean] = h['level']

    # 重写文件
    new_lines = []
    for i, line in enumerate(lines):
        line_stripped = line.strip()

        # 检查是否是标题行
        if line_stripped.startswith('#'):
            # 提取标题内容（去除所有#和空格）
            title_text = line_stripped.lstrip('#').strip()

            # 查找这个标题的新层级
            if title_text in heading_level_map:
                new_level = heading_level_map[title_text]
                # 生成新的标题行
                new_heading = '#' * new_level + ' ' + title_text
                # 保留原行的换行符
                new_lines.append(new_heading + '\n')
                print(f"    重写标题: [{new_level}] {title_text[:50]}...")
            else:
                # 标题未找到对应层级，保持原样
                new_lines.append(line)
        else:
            # 非标题行，保持原样
            new_lines.append(line)

    # 写入文件
    with open(output_path, 'w', encoding='utf-8', errors='ignore') as f:
        f.writelines(new_lines)

    print(f"  ✓ Markdown标题层级已更新: {Path(output_path).name}")
    return output_path


def create_folder_structure_for_document(doc_folder, hierarchy, md_file, auto_dir):
    """Create folder structure for a single document based on heading hierarchy"""

    # Skip document title (usually the first level 1 heading) from folder creation
    filtered_hierarchy = []
    first_level1_found = False

    for heading_info in hierarchy:
        # Skip the first level 1 heading as it's typically the document title
        if heading_info['level'] == 1 and not first_level1_found:
            first_level1_found = True
            # Save the document title as README.md in root folder
            readme_file = doc_folder / "README.md"
            with open(readme_file, 'w', encoding='utf-8', errors='ignore') as f:
                f.write(f"# {heading_info['title']}\n\n{heading_info['content']}")
            print(f"    - Created: README.md (document title)")
            continue
        filtered_hierarchy.append(heading_info)

    # Create folders and save content for each heading
    for heading_info in filtered_hierarchy:
        # Build the folder path based on parent hierarchy
        folder_path = doc_folder

        # Add parent folders (excluding document title)
        for parent in heading_info['parent_path']:
            # Skip the first level 1 heading (document title) in path
            if hierarchy and parent == hierarchy[0]['title'] and hierarchy[0]['level'] == 1:
                continue
            parent_clean = sanitize_filename(parent)
            if parent_clean:  # Only add non-empty folder names
                folder_path = folder_path / parent_clean

        # Add current heading folder
        current_clean = sanitize_filename(heading_info['title'])
        if current_clean:  # Only create folder if name is valid
            folder_path = folder_path / current_clean

            # Create the folder
            folder_path.mkdir(parents=True, exist_ok=True)

            # Save the heading content as a markdown file
            content_file = folder_path / f"{current_clean}.md"
            with open(content_file, 'w', encoding='utf-8', errors='ignore') as f:
                # Include the heading title and content
                f.write(f"# {heading_info['title']}\n\n{heading_info['content']}")

            try:
                rel_path = content_file.relative_to(doc_folder)
                print(f"    - Created: {rel_path}")
            except:
                print(f"    - Created: {content_file}")

    # Copy required files to the document root folder
    # 1. Copy original markdown file
    if md_file.exists():
        dest_md = doc_folder / md_file.name
        shutil.copy2(md_file, dest_md)
        print(f"    - Copied markdown: {dest_md.name}")

    # 2. Copy PDF files (look for .origin.pdf in auto directory and parent directory)
    pdf_files = list(auto_dir.glob("*.origin.pdf"))
    # Also check parent directory for PDF files
    parent_dir = auto_dir.parent
    pdf_files.extend(list(parent_dir.glob("*.pdf")))

    for pdf_file in pdf_files:
        dest_pdf = doc_folder / pdf_file.name
        if not dest_pdf.exists():  # Avoid duplicates
            shutil.copy2(pdf_file, dest_pdf)
            print(f"    - Copied PDF: {dest_pdf.name}")

    # 3. Copy images folder with all images
    images_dir = auto_dir / "images"
    copy_images_recursively(images_dir, doc_folder)

    # 4. Rewrite markdown file headings based on LLM hierarchy
    if hierarchy and md_file.exists():
        dest_md = doc_folder / md_file.name
        if dest_md.exists():
            print(f"    - Rewriting markdown headings based on LLM analysis...")
            try:
                rewrite_markdown_headings(dest_md, hierarchy)
            except Exception as e:
                print(f"      Warning: Failed to rewrite headings: {e}")



def organize_document_by_headings(source_dir, output_base_dir, api_key):
    """
    Organize documents by headings in hierarchical folder structure using LLM for hierarchy detection
    Each source document gets its own folder in the output directory
    """
    source_path = Path(source_dir)
    output_path = Path(output_base_dir)

    # Create output directory if it doesn't exist
    output_path.mkdir(exist_ok=True)

    # Iterate through all subdirectories in the source directory
    for subdir in source_path.iterdir():
        if not subdir.is_dir():
            continue

        # Find the auto directory
        auto_dir = subdir / "auto"
        if not auto_dir.exists():
            print(f"Skipping {subdir.name}, no auto directory found")
            continue

        # Find markdown file
        md_files = list(auto_dir.glob("*.md"))
        if not md_files:
            print(f"Skipping {subdir.name}, no markdown file found")
            continue

        md_file = md_files[0]  # Take the first markdown file found
        doc_name = subdir.name  # Use the original directory name
        doc_name_clean = sanitize_filename(doc_name)  # Clean the name for file system

        print(f"\n{'='*60}")
        print(f"Processing document: {doc_name}")
        if doc_name != doc_name_clean:
            print(f"  (Sanitized to: {doc_name_clean})")
        print(f"{'='*60}")

        # Create document folder in output directory (using sanitized name)
        doc_folder = output_path / doc_name_clean
        doc_folder.mkdir(parents=True, exist_ok=True)

        # Extract headings from markdown file (all as level 1 initially)
        headings = extract_all_headings_from_md(md_file)

        if not headings:
            print(f"  No headings found in {doc_name}, copying files only")
            # Still copy the required files even if no headings
            create_folder_structure_for_document(doc_folder, [], md_file, auto_dir)
            continue

        print(f"  Found {len(headings)} headings, calling LLM for hierarchy analysis...")

        # Call LLM to determine hierarchy
        llm_hierarchy = call_deepseek_for_hierarchy(headings, api_key)

        # Read the full markdown content
        with open(md_file, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()

        # Build heading hierarchy with content using LLM results
        hierarchy = build_heading_hierarchy_with_llm(headings, llm_hierarchy, lines)

        # Ensure the document folder exists before saving files
        doc_folder.mkdir(parents=True, exist_ok=True)

        # Save hierarchy analysis to JSON file for reference
        hierarchy_json_file = doc_folder / "hierarchy_analysis.json"
        print(f"  Saving hierarchy analysis to: {hierarchy_json_file}")

        try:
            with open(hierarchy_json_file, 'w', encoding='utf-8') as f:
                json.dump({
                    "document": doc_name,
                    "total_headings": len(headings),
                    "hierarchy": [
                        {
                            "index": h['index'],
                            "level": h['level'],
                            "title": h['title'],
                            "reasoning": h['reasoning'],
                            "parent_path": h['parent_path']
                        }
                        for h in hierarchy
                    ]
                }, f, ensure_ascii=False, indent=2)
            print(f"  ✓ Saved hierarchy analysis to hierarchy_analysis.json")
        except Exception as e:
            print(f"  ⚠ Warning: Could not save hierarchy analysis: {e}")
            print(f"     Folder: {doc_folder}")
            print(f"     Exists: {doc_folder.exists()}")

        # Create folder structure and save content
        create_folder_structure_for_document(doc_folder, hierarchy, md_file, auto_dir)

        print(f"  ✓ Completed processing {doc_name}")


def main():
    # Get DeepSeek API key from environment variable or user input
    api_key = os.environ.get('DEEPSEEK_API_KEY')

    if not api_key:
        # print("请设置 DEEPSEEK_API_KEY 环境变量，或直接输入:")
        # api_key = input("DeepSeek API Key: ").strip()

        api_key = ''
        if not api_key:
            print("错误: 必须提供 DeepSeek API Key")
            sys.exit(1)

    # Define source and output directories
    repo_root = Path(__file__).resolve().parent
    source_dir = str(repo_root / "Mineru_changed")
    output_dir = str(repo_root / "Dataset")

    print("\n" + "="*60)
    print("使用 LLM 智能层级划分开始组织文档")
    print("="*60)
    print(f"源目录: {source_dir}")
    print(f"输出目录: {output_dir}")
    print(f"LLM: DeepSeek (使用 Chain of Thought 提示)")
    print("="*60 + "\n")

    organize_document_by_headings(source_dir, output_dir, api_key)

    print("\n" + "="*60)
    print("✓ 所有文档处理完成!")
    print("="*60)


if __name__ == "__main__":
    main()
