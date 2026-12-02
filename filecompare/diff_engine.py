from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path
from threading import Event

from .domain import CompareOptions, CompareResult, DiffLine, FileEntry, TextFile


class ComparisonCancelled(Exception):
    pass


def _check(cancel: Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise ComparisonCancelled()


def read_text(file: FileEntry, encoding: str = "auto") -> TextFile:
    raw = file.path.read_bytes()
    if encoding != "auto":
        try:
            text = raw.decode(encoding, errors="strict")
        except (UnicodeError, LookupError) as exc:
            raise ValueError(f"无法使用 {encoding} 解码，请在比较选项中切换编码。") from exc
        codec = encoding.lower().replace("_", "-")
        if codec in ("utf-8", "utf-8-sig"):
            label = "UTF-8 BOM" if raw.startswith(b"\xef\xbb\xbf") else "UTF-8"
        elif codec.startswith("utf-16"):
            label = "UTF-16 LE BOM" if raw.startswith(b"\xff\xfe") else "UTF-16 BE BOM" if raw.startswith(b"\xfe\xff") else codec.upper()
        elif codec.startswith("utf-32"):
            label = "UTF-32 LE BOM" if raw.startswith(b"\xff\xfe\x00\x00") else "UTF-32 BE BOM" if raw.startswith(b"\x00\x00\xfe\xff") else codec.upper()
        else:
            label = encoding.upper()
        text = text.removeprefix("\ufeff")
    else:
        bom_encodings = ((b"\xff\xfe\x00\x00", "utf-32", "UTF-32 LE BOM"), (b"\x00\x00\xfe\xff", "utf-32", "UTF-32 BE BOM"), (b"\xef\xbb\xbf", "utf-8-sig", "UTF-8 BOM"), (b"\xff\xfe", "utf-16", "UTF-16 LE BOM"), (b"\xfe\xff", "utf-16", "UTF-16 BE BOM"))
        selected = next(((codec, label) for bom, codec, label in bom_encodings if raw.startswith(bom)), None)
        if selected:
            codec, label = selected
            text = raw.decode(codec, errors="strict")
        else:
            if b"\x00" in raw:
                raise ValueError("文件可能是二进制，或是没有 BOM 的 UTF-16 文本。请手动指定编码。")
            try:
                text, label = raw.decode("utf-8", errors="strict"), "UTF-8"
            except UnicodeDecodeError:
                try:
                    text, label = raw.decode("gb18030", errors="strict"), "GB18030"
                except UnicodeDecodeError as exc:
                    raise ValueError("无法识别文本编码，请在比较选项中手动指定。") from exc
    if any(ord(c) < 32 and c not in "\t\n\r\f" for c in text):
        raise ValueError("文件包含二进制控制字符，无法按文本比较。")
    endings = set(re.findall(r"\r\n|\r|\n", text))
    newline = "混合换行" if len(endings) > 1 else {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}.get(next(iter(endings), ""), "无换行")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    final = normalized.endswith("\n")
    lines = normalized.split("\n")
    if final:
        lines.pop()
    if not normalized:
        lines = []
    return TextFile(file.path, tuple(lines), label, newline, final, hashlib.sha256(raw).hexdigest())


def normalize(line: str, options: CompareOptions) -> str:
    if options.ignore_whitespace:
        line = "".join(line.split())
    elif options.ignore_trailing_space:
        line = line.rstrip()
    return line.casefold() if options.ignore_case else line


def _normalized_map(line: str, options: CompareOptions) -> tuple[str, list[int]]:
    end = len(line.rstrip()) if options.ignore_trailing_space and not options.ignore_whitespace else len(line)
    parts, mapping = [], []
    for i, char in enumerate(line[:end]):
        if options.ignore_whitespace and char.isspace():
            continue
        transformed = char.casefold() if options.ignore_case else char
        parts.append(transformed)
        mapping.extend([i] * len(transformed))
    return "".join(parts), mapping


def _merge_spans(spans: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return tuple(merged)


def intraline(old: str, new: str, options: CompareOptions) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:
    aa, ma = _normalized_map(old, options)
    bb, mb = _normalized_map(new, options)
    prefix = 0
    while prefix < min(len(aa), len(bb)) and aa[prefix] == bb[prefix]:
        prefix += 1
    suffix = 0
    while suffix < min(len(aa), len(bb)) - prefix and aa[len(aa) - suffix - 1] == bb[len(bb) - suffix - 1]:
        suffix += 1
    enda, endb = len(aa) - suffix, len(bb) - suffix
    a, b = aa[prefix:enda], bb[prefix:endb]
    changed_a, changed_b = [], []
    if max(len(a), len(b)) <= 4000 and len(a) * len(b) <= 1_000_000:
        operations = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    else:
        ta = list(re.finditer(r"\w+|[^\w\s]|\s+", a))
        tb = list(re.finditer(r"\w+|[^\w\s]|\s+", b))
        if len(ta) * len(tb) <= 1_000_000:
            token_ops = SequenceMatcher(None, [m.group() for m in ta], [m.group() for m in tb], autojunk=False).get_opcodes()
            def boundary(tokens, i, text):
                return tokens[i].start() if i < len(tokens) else len(text)
            operations = [(tag, boundary(ta, i, a), boundary(ta, j, a), boundary(tb, k, b), boundary(tb, l, b)) for tag, i, j, k, l in token_ops]
        else:
            operations = [("replace", 0, len(a), 0, len(b))]
    for tag, i, j, k, l in operations:
        if tag == "equal":
            continue
        # Map each included character back, so ignored spaces do not become highlighted.
        changed_a.extend((ma[p], ma[p] + 1) for p in range(prefix + i, prefix + j))
        changed_b.extend((mb[p], mb[p] + 1) for p in range(prefix + k, prefix + l))
    return _merge_spans(changed_a), _merge_spans(changed_b)


def _similar(a: str, b: str) -> float:
    if max(len(a), len(b)) > 2000:
        a, b = a[:800] + a[-800:], b[:800] + b[-800:]
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _align_replace(aa, bb, cancel) -> list[DiffLine]:
    def deleted(a):
        return DiffLine(a[1], None, a[0], None, "deleted")
    def added(b):
        return DiffLine(None, b[1], None, b[0], "added")
    if not aa:
        return [added(b) for b in bb]
    if not bb:
        return [deleted(a) for a in aa]
    if len(aa) * len(bb) > 2500:
        # Large replacements remain accurate additions/deletions rather than forced pairings.
        return [deleted(a) for a in aa] + [added(b) for b in bb]
    costs = [[0.] * (len(bb) + 1) for _ in range(len(aa) + 1)]
    choices = {}
    for i in range(1, len(aa) + 1):
        costs[i][0] = i * .6
    for j in range(1, len(bb) + 1):
        costs[0][j] = j * .6
    for i, a in enumerate(aa, 1):
        _check(cancel)
        for j, b in enumerate(bb, 1):
            ratio = _similar(a[2], b[2])
            match_cost = costs[i - 1][j - 1] + 1 - ratio if ratio >= .4 else float("inf")
            value, action = min((match_cost, "match"), (costs[i - 1][j] + .6, "delete"), (costs[i][j - 1] + .6, "add"))
            costs[i][j], choices[i, j] = value, action
    result = []
    i, j = len(aa), len(bb)
    while i or j:
        action = choices.get((i, j), "delete" if i else "add")
        if action == "match":
            a, b = aa[i - 1], bb[j - 1]
            result.append(DiffLine(a[1], b[1], a[0], b[0], "modified"))
            i, j = i - 1, j - 1
        elif action == "delete":
            result.append(deleted(aa[i - 1])); i -= 1
        else:
            result.append(added(bb[j - 1])); j -= 1
    return list(reversed(result))


def compare_files(old: FileEntry | None, new: FileEntry | None, options: CompareOptions = CompareOptions(), cancel: Event | None = None, detailed: bool = False) -> CompareResult:
    _check(cancel)
    before = read_text(old, options.old_encoding) if old else None
    after = read_text(new, options.new_encoding) if new else None
    _check(cancel)
    def prepared(file):
        return [(i, line, normalize(line, options)) for i, line in enumerate(file.lines, 1) if not options.ignore_blank_lines or line.strip()] if file else []
    aa, bb = prepared(before), prepared(after)
    keys_a, keys_b = [r[2] for r in aa], [r[2] for r in bb]
    # Trim common ends to make long runs of repeated code inexpensive.
    prefix = 0
    while prefix < min(len(aa), len(bb)) and keys_a[prefix] == keys_b[prefix]:
        prefix += 1
    suffix = 0
    while suffix < min(len(aa), len(bb)) - prefix and keys_a[len(aa) - suffix - 1] == keys_b[len(bb) - suffix - 1]:
        suffix += 1
    end_a, end_b = len(aa) - suffix, len(bb) - suffix
    middle = SequenceMatcher(None, keys_a[prefix:end_a], keys_b[prefix:end_b], autojunk=False).get_opcodes()
    ops = ([("equal", 0, prefix, 0, prefix)] if prefix else [])
    ops += [(tag, i + prefix, j + prefix, k + prefix, l + prefix) for tag, i, j, k, l in middle]
    if suffix:
        ops.append(("equal", end_a, len(aa), end_b, len(bb)))
    lines = []
    for tag, i, j, k, l in ops:
        _check(cancel)
        if tag == "equal":
            lines.extend(DiffLine(a[1], b[1], a[0], b[0], "same") for a, b in zip(aa[i:j], bb[k:l]))
        else:
            lines.extend(_align_replace(aa[i:j], bb[k:l], cancel))
    if options.ignore_blank_lines:
        restored, old_pos, new_pos = [], 0, 0
        for row in lines + [DiffLine(None, None, len(before.lines) + 1 if before else 1, len(after.lines) + 1 if after else 1, "sentinel")]:
            ignored_a = list(range(old_pos + 1, row.old_number)) if row.old_number is not None else []
            ignored_b = list(range(new_pos + 1, row.new_number)) if row.new_number is not None else []
            for index in range(max(len(ignored_a), len(ignored_b))):
                na = ignored_a[index] if index < len(ignored_a) else None
                nb = ignored_b[index] if index < len(ignored_b) else None
                restored.append(DiffLine(before.lines[na - 1] if na else None, after.lines[nb - 1] if nb else None, na, nb, "ignored"))
            if row.kind != "sentinel":
                restored.append(row)
            if row.old_number is not None:
                old_pos = row.old_number
            if row.new_number is not None:
                new_pos = row.new_number
        lines = restored
    hunk, previous_changed = -1, False
    for index, row in enumerate(lines):
        changed = row.kind in ("modified", "added", "deleted")
        if changed:
            if not previous_changed:
                hunk += 1
            lines[index] = replace(row, hunk=hunk)
        previous_changed = changed
    changes = []
    if before and after:
        if before.encoding != after.encoding:
            changes.append(f"编码：{before.encoding} → {after.encoding}")
        if before.newline != after.newline:
            changes.append(f"换行格式：{before.newline} → {after.newline}")
        if before.final_newline != after.final_newline:
            changes.append(f"文件末尾换行：{'有' if before.final_newline else '无'} → {'有' if after.final_newline else '无'}")
    result = CompareResult(before, after, tuple(lines), tuple(changes), sum(r.kind == "modified" for r in lines), sum(r.kind == "added" for r in lines), sum(r.kind == "deleted" for r in lines), hunk + 1)
    return add_intraline(result, options, cancel) if detailed else result


def add_intraline(result: CompareResult, options: CompareOptions, cancel: Event | None = None) -> CompareResult:
    if result.detailed:
        return result
    lines = []
    for row in result.lines:
        _check(cancel)
        if row.kind == "modified":
            old_spans, new_spans = intraline(row.old or "", row.new or "", options)
            row = replace(row, old_spans=old_spans, new_spans=new_spans)
        lines.append(row)
    return replace(result, lines=tuple(lines), detailed=True)
