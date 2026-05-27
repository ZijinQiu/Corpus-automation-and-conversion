#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT_DIR = ROOT / "Mineru_changed" / "\u9690\u60a3\u56fe\u96c6"
DEFAULT_OUTPUT_DIR = ROOT / "hazard_album_output"

HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)")

LABELS = [
    "\u9690\u60a3\u95ee\u9898",
    "\u98ce\u9669\u5206\u6790",
    "\u6574\u6539\u63aa\u65bd",
    "\u89c4\u8303\u8981\u6c42",
]

LABEL_RE = re.compile(
    r"^(%s)\s*[:\uFF1A]\s*(.*)$" % "|".join(re.escape(l) for l in LABELS)
)

INVALID_CHARS_RE = re.compile(r"[<>:\"/\\\\|?*]")
IMAGE_TYPES = {"image", "table"}
TARGET_L1_PREFIX = "4 \u5de5\u7a0b\u5b9e\u4f53\u5b89\u5168\u9690\u60a3"


def sanitize_component(name: str) -> str:
    name = name.strip()
    name = INVALID_CHARS_RE.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = name.rstrip(".")
    return name or "_"


def ensure_unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for i in range(2, 10000):
        candidate = path.with_name(f"{stem}_{i}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Unable to allocate unique filename for {path}")


def parse_heading(text: str) -> Optional[Tuple[int, str]]:
    text = text.strip()
    match = HEADING_RE.match(text)
    if not match:
        return None
    num = match.group(1)
    level = num.count(".") + 1
    return level, text


def build_captions(count: int) -> List[str]:
    if count == 3:
        return [
            "\u9690\u60a3\u56fe\u72471",
            "\u9690\u60a3\u56fe\u72472",
            "\u6b63\u786e\u5b9e\u4f8b",
        ]
    return [f"\u9690\u60a3\u56fe\u7247{i}" for i in range(1, count + 1)]


def extract_fields(texts: List[str]) -> Dict[str, str]:
    fields = {label: "" for label in LABELS}
    current = None
    for raw in texts:
        text = raw.strip()
        if not text:
            continue
        match = LABEL_RE.match(text)
        if match:
            label = match.group(1)
            rest = match.group(2).strip()
            fields[label] = rest
            current = label
        elif current:
            if fields[current]:
                fields[current] += "\n" + text
            else:
                fields[current] = text
    return fields


def collect_sections(content: List[Dict]) -> List[Dict]:
    path_by_level: Dict[int, str] = {}
    sections: List[Dict] = []
    current = None

    for item in content:
        if item.get("type") == "text" and item.get("text"):
            parsed = parse_heading(item["text"])
            if parsed:
                level, title = parsed

                if current:
                    sections.append(current)

                for l in list(path_by_level.keys()):
                    if l >= level:
                        path_by_level.pop(l, None)
                path_by_level[level] = title

                current = {
                    "level": level,
                    "title": title,
                    "path": [path_by_level[l] for l in sorted(path_by_level.keys())],
                    "images": [],
                    "texts": [],
                }
                continue

        if current:
            item_type = item.get("type")
            if item_type in IMAGE_TYPES:
                current["images"].append(item)
            elif item_type == "text" and item.get("text"):
                current["texts"].append(item["text"])

    if current:
        sections.append(current)

    return sections


def is_target_section(section: Dict) -> bool:
    return any((p or "").startswith(TARGET_L1_PREFIX) for p in section.get("path", []))


def process_document(doc_dir: Path, output_root: Path) -> Tuple[int, int]:
    auto_dir = doc_dir / "auto"
    content_files = list(auto_dir.glob("*_content_list.json"))
    if not content_files:
        print(f"[skip] No content_list.json in {auto_dir}")
        return 0, 0

    content_path = content_files[0]
    content = json.loads(content_path.read_text(encoding="utf-8"))

    sections = collect_sections(content)
    if not sections:
        print(f"[skip] No sections found in {content_path}")
        return 0, 0

    doc_output = output_root / doc_dir.name

    section_count = 0
    image_count = 0

    for sec in sections:
        if not is_target_section(sec):
            continue
        if not sec["images"]:
            continue

        rel_parts = [sanitize_component(p) for p in sec["path"]]
        section_dir = doc_output.joinpath(*rel_parts)
        section_dir.mkdir(parents=True, exist_ok=True)

        captions = build_captions(len(sec["images"]))
        for idx, img_item in enumerate(sec["images"], start=1):
            img_rel = img_item.get("img_path") or ""
            if not img_rel:
                continue

            img_rel_path = Path(img_rel)
            src = img_rel_path if img_rel_path.is_absolute() else (auto_dir / img_rel_path)
            if not src.exists():
                print(f"[warn] Missing image: {src}")
                continue

            caption = captions[idx - 1] if idx - 1 < len(captions) else f"\u9690\u60a3\u56fe\u7247{idx}"

            ext = src.suffix or ".jpg"
            base_name = sanitize_component(caption)
            if not base_name:
                base_name = f"image_{idx}"
            dest_img = ensure_unique_path(section_dir / f"{base_name}{ext}")
            shutil.copy2(src, dest_img)

            image_count += 1

        fields = extract_fields(sec["texts"])
        info_lines = []
        for label in LABELS:
            value = fields.get(label, "").strip()
            info_lines.append(f"{label}\uFF1A{value}")

        info_path = section_dir / "section_info.txt"
        info_path.write_text("\n".join(info_lines), encoding="utf-8")

        section_count += 1

    return section_count, image_count


def find_doc_dirs(input_dir: Path) -> List[Path]:
    docs = []
    for d in input_dir.iterdir():
        if d.is_dir() and (d / "auto").exists():
            if list((d / "auto").glob("*_content_list.json")):
                docs.append(d)
    return docs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract hazard albums into a folder hierarchy with images and descriptions"
    )
    parser.add_argument(
        "--input-dir",
        default=str(DEFAULT_INPUT_DIR),
        help="Input dir (default: Mineru_changed/\u9690\u60a3\u56fe\u96c6)",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Output dir (default: hazard_album_output)",
    )

    args = parser.parse_args()
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    if not input_dir.exists():
        print(f"[error] Input dir not found: {input_dir}")
        return 1

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    docs = find_doc_dirs(input_dir)
    if not docs:
        print(f"[error] No document folders found under: {input_dir}")
        return 1

    total_sections = 0
    total_images = 0

    for doc in docs:
        print(f"Processing: {doc.name}")
        sec_count, img_count = process_document(doc, output_dir)
        print(f"  sections: {sec_count}, images: {img_count}")
        total_sections += sec_count
        total_images += img_count

    print("Done.")
    print(f"Total sections: {total_sections}")
    print(f"Total images: {total_images}")
    print(f"Output: {output_dir}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
