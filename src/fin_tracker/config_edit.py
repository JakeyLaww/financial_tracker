"""Pure helpers for appending review rules to config YAML text."""

from __future__ import annotations

import json
import re

from fin_tracker.config import parse_config

_CATEGORY_HEADER = re.compile(r"^(\s*)-\s+category:\s*(.+?)\s*$")
_PATTERN_ITEM = re.compile(r"^(\s*)-\s+")
_TOP_KEY = re.compile(r"^[A-Za-z0-9_]+:")


def _yaml_scalar(value: str) -> str:
    if (
        value == ""
        or value.strip() != value
        or value.lower() in {"true", "false", "null", "yes", "no"}
        or any(char in value for char in ":#{}[],&*?|>!%@`'\"")
    ):
        return json.dumps(value)
    return value


def _pattern_present(patterns: tuple[str, ...], pattern: str) -> bool:
    needle = pattern.casefold()
    return any(existing.casefold() == needle for existing in patterns)


def add_category_pattern(text: str, category: str, pattern: str) -> str:
    """Return config text with ``pattern`` added under ``category``."""
    category = category.strip()
    pattern = pattern.strip()
    if not category or not pattern:
        raise ValueError("category and pattern must be non-empty")
    config = parse_config(text)
    for rule in config.categories:
        if rule.category.casefold() == category.casefold() and _pattern_present(
            rule.patterns, pattern
        ):
            return text if text.endswith("\n") or text == "" else text + "\n"

    lines = text.splitlines()
    category_index = _find_category_header(lines, category)
    if category_index is not None:
        insert_at = _patterns_insert_index(lines, category_index)
        indent = _pattern_indent(lines, category_index)
        lines.insert(insert_at, f"{indent}- {_yaml_scalar(pattern)}")
        return _join(lines)

    block = [
        f"  - category: {_yaml_scalar(category)}",
        "    patterns:",
        f"      - {_yaml_scalar(pattern)}",
    ]
    categories_index = _find_top_key(lines, "categories")
    if categories_index is None:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("categories:")
        lines.extend(block)
        return _join(lines)

    insert_at = _block_end(lines, categories_index)
    # Keep an empty `categories: []` from remaining after we add a real list.
    if lines[categories_index].strip() in {"categories: []", "categories:[]"}:
        lines[categories_index] = "categories:"
        insert_at = categories_index + 1
    lines[insert_at:insert_at] = block
    return _join(lines)


def add_transfer_pattern(text: str, kind: str, pattern: str) -> str:
    """Return config text with ``pattern`` added under ``transfers.<kind>``."""
    if kind not in {"internal", "investment"}:
        raise ValueError("transfer kind must be internal or investment")
    pattern = pattern.strip()
    if not pattern:
        raise ValueError("pattern must be non-empty")
    config = parse_config(text)
    existing = config.transfers.internal if kind == "internal" else config.transfers.investment
    if _pattern_present(existing, pattern):
        return text if text.endswith("\n") or text == "" else text + "\n"

    lines = text.splitlines()
    transfers_index = _find_top_key(lines, "transfers")
    if transfers_index is None:
        if lines and lines[-1] != "":
            lines.append("")
        lines.extend(["transfers:", f"  {kind}:", f"    - {_yaml_scalar(pattern)}"])
        return _join(lines)

    kind_index = _find_nested_key(lines, transfers_index, kind)
    if kind_index is None:
        insert_at = _block_end(lines, transfers_index)
        lines[insert_at:insert_at] = [f"  {kind}:", f"    - {_yaml_scalar(pattern)}"]
        return _join(lines)

    insert_at = _block_end(lines, kind_index)
    lines.insert(insert_at, f"    - {_yaml_scalar(pattern)}")
    return _join(lines)


def _join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def _find_top_key(lines: list[str], key: str) -> int | None:
    prefix = f"{key}:"
    for index, line in enumerate(lines):
        if line.startswith(prefix) and not line.startswith(" "):
            return index
    return None


def _find_nested_key(lines: list[str], parent_index: int, key: str) -> int | None:
    prefix = f"{key}:"
    for index in range(parent_index + 1, len(lines)):
        line = lines[index]
        if line.strip() == "":
            continue
        if _TOP_KEY.match(line):
            return None
        stripped = line.lstrip()
        if stripped.startswith(prefix) and (len(line) - len(stripped)) > 0:
            return index
    return None


def _find_category_header(lines: list[str], category: str) -> int | None:
    wanted = category.casefold()
    for index, line in enumerate(lines):
        match = _CATEGORY_HEADER.match(line)
        if match is None:
            continue
        raw = match.group(2).strip().strip("'\"")
        if raw.casefold() == wanted:
            return index
    return None


def _patterns_insert_index(lines: list[str], category_index: int) -> int:
    last_pattern = category_index
    for index in range(category_index + 1, len(lines)):
        line = lines[index]
        if line.strip() == "":
            continue
        if _CATEGORY_HEADER.match(line) or _TOP_KEY.match(line):
            break
        if _PATTERN_ITEM.match(line):
            last_pattern = index
    return last_pattern + 1


def _pattern_indent(lines: list[str], category_index: int) -> str:
    for index in range(category_index + 1, len(lines)):
        if _CATEGORY_HEADER.match(lines[index]) or _TOP_KEY.match(lines[index]):
            break
        match = _PATTERN_ITEM.match(lines[index])
        if match is not None:
            return match.group(1)
    header = _CATEGORY_HEADER.match(lines[category_index])
    base = header.group(1) if header is not None else "  "
    return base + "    "


def _block_end(lines: list[str], start_index: int) -> int:
    start_indent = len(lines[start_index]) - len(lines[start_index].lstrip())
    index = start_index + 1
    while index < len(lines):
        line = lines[index]
        if line.strip() == "":
            index += 1
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= start_indent:
            break
        index += 1
    return index
