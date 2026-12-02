from dataclasses import replace
from threading import Event

import pytest

from filecompare.diff_engine import ComparisonCancelled, compare_files, intraline, read_text
from filecompare.domain import CompareOptions, FileEntry


def write(tmp_path, name, text, encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return FileEntry.from_path(path)


def test_insertion_keeps_following_code_aligned(tmp_path):
    a = write(tmp_path, "a.py", "start\nalpha = 1\nbeta = 2\nend\n")
    b = write(tmp_path, "b.py", "start\ninserted = True\nalpha = 1\nbeta = 2\nend\n")
    result = compare_files(a, b, detailed=True)
    assert (result.modified, result.added, result.deleted) == (0, 1, 0)
    assert [(r.old_number, r.new_number) for r in result.lines if r.old == "beta = 2"] == [(3, 4)]


def test_changed_block_aligns_similar_lines_and_preserves_both_texts(tmp_path):
    a = write(tmp_path, "a.txt", "start\ntimeout = 10\nretry = 3\nend\n")
    b = write(tmp_path, "b.txt", "start\nadded_setting = true\ntimeout = 30\nretry = 5\nend\n")
    result = compare_files(a, b, detailed=True)
    assert (result.modified, result.added, result.deleted) == (2, 1, 0)
    timeout = next(r for r in result.lines if r.old == "timeout = 10")
    assert timeout.new == "timeout = 30"
    assert timeout.old_spans and timeout.new_spans
    assert [r.old for r in result.lines if r.old is not None] == list(read_text(a).lines)
    assert [r.new for r in result.lines if r.new is not None] == list(read_text(b).lines)


def test_repeated_brackets_and_blank_lines(tmp_path):
    text = "{\n\n}\n" * 1000
    a = write(tmp_path, "a.txt", text)
    b = write(tmp_path, "b.txt", text[:1000] + "inserted\n" + text[1000:])
    result = compare_files(a, b)
    assert [r.old for r in result.lines if r.old is not None] == list(read_text(a).lines)
    assert [r.new for r in result.lines if r.new is not None] == list(read_text(b).lines)


@pytest.mark.parametrize("encoding,text", [("utf-8", "中文参数 = 你好\n"), ("gb18030", "中文参数 = 你好\n"), ("utf-16", "中文参数 = 你好\n"), ("utf-32", "中文参数 = 你好\n"), ("utf-8-sig", "中文参数 = 你好\n")])
def test_encodings_decode_without_replacement_characters(tmp_path, encoding, text):
    file = write(tmp_path, "a.txt", text, encoding)
    assert read_text(file).lines == ("中文参数 = 你好",)


def test_newlines_bom_and_final_newline_are_reported_separately(tmp_path):
    a = write(tmp_path, "a.txt", "中文\r\nsecond\r\n", "utf-8-sig")
    b = write(tmp_path, "b.txt", "中文\nsecond")
    result = compare_files(a, b)
    assert not result.hunks and result.different
    assert len(result.format_changes) == 3


def test_manual_utf8_choice_reports_the_actual_bom(tmp_path):
    a = write(tmp_path, "a.txt", "hello\n")
    result = compare_files(a, a, CompareOptions(old_encoding="utf-8-sig"))
    assert not result.different


@pytest.mark.parametrize("option,a,b", [
    (CompareOptions(ignore_case=True), "Hello\n", "hello\n"),
    (CompareOptions(ignore_trailing_space=True), "value = 10  \n", "value = 10\n"),
    (CompareOptions(ignore_whitespace=True), "  value = 10\n", "value=10\n"),
    (CompareOptions(ignore_blank_lines=True), "a\n\nb\n", "\na\nb\n\n"),
])
def test_ignore_options_keep_original_display(tmp_path, option, a, b):
    old, new = write(tmp_path, "a.txt", a), write(tmp_path, "b.txt", b)
    result = compare_files(old, new, option, detailed=True)
    assert not result.hunks
    assert [r.old for r in result.lines if r.old is not None] == list(read_text(old).lines)
    assert [r.new for r in result.lines if r.new is not None] == list(read_text(new).lines)


def test_ignored_characters_are_not_highlighted_inside_modified_lines():
    old, new = "VALUE = 10  ", "value=30"
    aa, bb = intraline(old, new, CompareOptions(ignore_case=True, ignore_whitespace=True))
    assert "".join(old[a:b] for a,b in aa) == "1"
    assert "".join(new[a:b] for a,b in bb) == "3"


def test_empty_and_one_sided_files(tmp_path):
    empty = write(tmp_path, "empty.txt", "")
    text = write(tmp_path, "text.txt", "one\ntwo\n")
    assert not compare_files(empty, empty).different
    assert compare_files(empty, text).added == 2
    assert compare_files(None, empty).different
    assert compare_files(text, None).deleted == 2


def test_binary_file_and_missing_file_have_clear_errors(tmp_path):
    path = tmp_path / "binary.dat"
    path.write_bytes(b"\x00\x01\x02")
    with pytest.raises(ValueError, match="二进制"):
        read_text(FileEntry.from_path(path))
    with pytest.raises(FileNotFoundError):
        compare_files(FileEntry(tmp_path / "missing.txt", "missing.txt"), None)


def test_cancellation_is_observed(tmp_path):
    event = Event()
    event.set()
    with pytest.raises(ComparisonCancelled):
        compare_files(None, None, cancel=event)


def test_100kb_single_line_and_emoji_highlighting(tmp_path):
    common = "let value=1;" * 8500
    a = write(tmp_path, "a.js", common + "name='旧😀';")
    b = write(tmp_path, "b.js", common + "name='新😀';")
    result = compare_files(a, b, detailed=True)
    assert result.modified == 1
    row = result.lines[0]
    assert "".join(row.old[s:e] for s,e in row.old_spans) == "旧"
    assert "".join(row.new[s:e] for s,e in row.new_spans) == "新"
