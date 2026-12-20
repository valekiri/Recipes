#!/usr/bin/env python3
"""Update index.html with recipe cards for HTML files in the folder."""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

SKIP_FILES = {"index.html"}


def extract_title(raw_html: str, fallback_stem: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    if m:
        title = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
        title = re.sub(r",?\s*step[- ]by[- ]step\s*$", "", title, flags=re.IGNORECASE)
        if title:
            return title

    m = re.search(r"<h1[^>]*>(.*?)</h1>", raw_html, re.IGNORECASE | re.DOTALL)
    if m:
        heading = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
        if heading:
            return heading

    return fallback_stem.replace("_", " ").strip().capitalize()


def extract_steps_block(raw_html: str) -> str:
    m = re.search(r"\b(?:var|let|const)\s+STEPS\s*=\s*\[", raw_html)
    if not m:
        return ""
    start = m.end() - 1
    depth = 0
    in_str: str | None = None
    escaped = False

    for i in range(start, len(raw_html)):
        ch = raw_html[i]
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if in_str:
            if ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return raw_html[start : i + 1]
    return ""


def count_top_level_objects(array_literal: str) -> int:
    if not array_literal:
        return 0
    depth = 0
    in_str: str | None = None
    escaped = False
    count = 0

    for ch in array_literal:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if in_str:
            if ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
            continue
        if ch == "{":
            if depth == 1:
                count += 1
            depth += 1
        elif ch == "}":
            depth -= 1
    return count


def has_timers(steps_block: str) -> bool:
    if not steps_block:
        return False
    # Matches timer: 20, timer:900 (in tacos), or m: 15 (in borscht)
    for m in re.finditer(r"\b(?:timer|m)\s*:\s*([0-9]+)", steps_block):
        if int(m.group(1)) > 0:
            return True
    return False


def parse_existing_descriptions(index_text: str) -> dict[str, str]:
    descriptions: dict[str, str] = {}
    pattern = re.compile(
        r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>.*?<p[^>]*>(.*?)</p>',
        re.IGNORECASE | re.DOTALL,
    )
    for href, desc in pattern.findall(index_text):
        descriptions[href.strip()] = html.unescape(re.sub(r"\s+", " ", desc)).strip()
    return descriptions


def build_description(path: Path, raw_html: str, existing: dict[str, str]) -> str:
    href = path.name
    if href in existing and existing[href]:
        return existing[href]

    steps_block = extract_steps_block(raw_html)
    step_count = count_top_level_objects(steps_block)
    timers = has_timers(steps_block)

    parts = ["Step-by-step recipe."]
    if step_count > 0:
        step_label = f"{step_count} steps"
        parts.append(f"{step_label}, with timers." if timers else f"{step_label}.")
    elif timers:
        parts.append("Includes timers.")
    return " ".join(parts)


def render_list_items(entries: list[tuple[str, str, str]]) -> str:
    blocks: list[str] = []
    for href, title, desc in entries:
        blocks.append(
            "    <li>\n"
            f'      <a class="recipe" href="{html.escape(href, quote=True)}">\n'
            f"        <h2>{html.escape(title)}</h2>\n"
            f"        <p>{html.escape(desc)}</p>\n"
            "      </a>\n"
            "    </li>"
        )
    return "\n".join(blocks)


def main() -> int:
    parser = argparse.ArgumentParser(description="Update index.html recipe list.")
    parser.add_argument(
        "folder",
        nargs="?",
        default=".",
        help="Folder containing index.html and recipe .html files (default: .)",
    )
    parser.add_argument(
        "--keep-missing",
        action="store_true",
        help="Keep entries in index.html even if their .html file no longer exists.",
    )
    args = parser.parse_args()

    folder = Path(args.folder).resolve()
    index_path = folder / "index.html"
    if not index_path.exists():
        print(f"Error: {index_path} not found.", file=sys.stderr)
        return 1

    index_text = index_path.read_text(encoding="utf-8")
    existing_descs = parse_existing_descriptions(index_text)

    html_files = sorted(
        (
            p
            for p in folder.iterdir()
            if p.is_file()
            and p.suffix.lower() == ".html"
            and p.name.lower() not in SKIP_FILES
            and not p.name.startswith("_")
        ),
        key=lambda p: p.name.lower(),
    )

    discovered: dict[str, tuple[str, str, str]] = {}
    for p in html_files:
        raw = p.read_text(encoding="utf-8", errors="replace")
        title = extract_title(raw, p.stem)
        desc = build_description(p, raw, existing_descs)
        discovered[p.name] = (p.name, title, desc)

    # Preserve existing order first, then append newly discovered recipes
    ordered_hrefs: list[str] = []
    for href in existing_descs:
        if href in discovered and href not in ordered_hrefs:
            ordered_hrefs.append(href)
        elif args.keep_missing and href not in ordered_hrefs:
            ordered_hrefs.append(href)

    for href in sorted(discovered, key=lambda s: discovered[s][1].lower()):
        if href not in ordered_hrefs:
            ordered_hrefs.append(href)

    entries: list[tuple[str, str, str]] = []
    for href in ordered_hrefs:
        if href in discovered:
            entries.append(discovered[href])
        else:
            entries.append((href, Path(href).stem.replace("_", " "), existing_descs[href]))

    list_pattern = re.compile(
        r'(<ul\b[^>]*class=["\'][^"\']*\blist\b[^"\']*["\'][^>]*>)(.*?)(</ul>)',
        re.IGNORECASE | re.DOTALL,
    )
    match = list_pattern.search(index_text)
    if not match:
        print("Error: Could not find <ul class=\"list\"> in index.html.", file=sys.stderr)
        return 1

    new_ul = f"{match.group(1)}\n{render_list_items(entries)}\n  {match.group(3)}"
    updated_text = index_text[: match.start()] + new_ul + index_text[match.end() :]

    if updated_text == index_text:
        print("index.html is already up to date.")
        return 0

    index_path.write_text(updated_text, encoding="utf-8")
    print(f"Updated {index_path} with {len(entries)} recipe(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())