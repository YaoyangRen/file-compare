from pathlib import Path
import pytest

from filecompare.diff_engine import compare_files
from filecompare.domain import CompareOptions, FileEntry, PairItem
from filecompare.pair_model import PairModel
from filecompare.report import export_report


def file(name):
    return FileEntry(Path(name), name, 10)


def test_drag_moves_one_side_and_undo_restores_original_pairs():
    model = PairModel()
    model.set_rows([PairItem(file(f"old{i}.txt"), file(f"new{i}.txt")) for i in range(4)])
    ids = [p.uid for p in model.rows]
    model.move_file("new", 0, 2)
    assert [p.old.name for p in model.rows] == [f"old{i}.txt" for i in range(4)]
    assert [p.new.name for p in model.rows] == ["new1.txt", "new2.txt", "new0.txt", "new3.txt"]
    assert all(p.manual for p in model.rows[:3])
    model.undo()
    assert [p.uid for p in model.rows] == ids
    assert model.rows[0].new.name == "new0.txt"


def test_unpair_and_repair_does_not_lose_or_duplicate_files():
    model = PairModel()
    model.set_rows([PairItem(file("old.txt"), file("new.txt"))])
    model.unpair("new", 0)
    assert len(model.rows) == 2
    model.pair(0, 1)
    assert len(model.rows) == 1
    assert model.rows[0].old.name == "old.txt" and model.rows[0].new.name == "new.txt"
    assert model.rows[0].manual


def test_busy_model_rejects_mutations():
    model = PairModel()
    model.set_rows([PairItem(file("old.txt"), file("new.txt"))])
    model.busy = True
    model.unpair("new", 0)
    assert len(model.rows) == 1


def test_filtered_move_keeps_hidden_pairs_unchanged():
    model = PairModel()
    model.set_rows([PairItem(file(f"old{i}.txt"), file(f"new{i}.txt")) for i in range(4)])
    hidden = model.rows[1].clone()
    model.move_file("new", 0, 3, positions=[0, 2, 3])
    assert model.rows[1] == hidden
    assert [row.new.name for row in model.rows] == ["new2.txt", "new1.txt", "new3.txt", "new0.txt"]


def test_html_report_escapes_source_content(tmp_path):
    a, b = tmp_path / "old.txt", tmp_path / "new.txt"
    a.write_text('<script>alert("old")</script>\n', encoding="utf-8")
    b.write_text('<script>alert("new")</script>\n', encoding="utf-8")
    pair = PairItem(FileEntry.from_path(a), FileEntry.from_path(b))
    pair.result = compare_files(pair.old, pair.new)
    target = tmp_path / "report.html"
    export_report(target, [pair], CompareOptions())
    html = target.read_text(encoding="utf-8")
    assert '<script>' not in html
    assert '&lt;script&gt;' in html and '<mark>' in html


def test_report_cannot_overwrite_an_input(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("original", encoding="utf-8")
    pair = PairItem(FileEntry.from_path(source), None)
    with pytest.raises(ValueError, match="不能覆盖"):
        export_report(source, [pair], CompareOptions())
    assert source.read_text(encoding="utf-8") == "original"
