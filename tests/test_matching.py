from pathlib import Path

import pytest

from filecompare.domain import FileEntry, MatchOptions
from filecompare.matching import infer_and_match, match_by_name_rule, selected_name_key


def entries(names, side):
    return [FileEntry(Path(side) / name, name, 100) for name in names]


@pytest.mark.parametrize("old,new", [
    (["xxx04_001.txt", "xxx04_002.txt"], ["xxx11_002.txt", "xxx11_001.txt"]),
    (["001_xxx04.txt", "002_xxx04.txt"], ["002_xxx11.txt", "001_xxx11.txt"]),
    (["04_xxx_001.py", "04_xxx_002.py"], ["11_xxx_002.py", "11_xxx_001.py"]),
    (["2025_11_参数001.txt", "2025_11_参数002.txt"], ["2026_12_参数002.txt", "2026_12_参数001.txt"]),
    (["alpha04_001.txt", "beta04_002.txt"], ["beta11_002.txt", "alpha11_001.txt"]),
])
def test_batch_numeric_rules_preserve_identity(old, new):
    plan = infer_and_match(entries(old, "old"), entries(new, "new"))
    assert len(plan.pairs) == 2
    assert all(p.old and p.new for p in plan.pairs)
    assert plan.pairs[0].new.name == new[1]
    assert plan.rules and plan.rules[0].support == 2


@pytest.mark.parametrize("old,new", [("config_v2.py", "config_v3.py"), ("参数_旧版.txt", "参数_新版.txt"), ("main_old.cpp", "main_new.cpp"), ("参数旧版.txt", "参数新版.txt"), ("config.py", "config_new.py"), ("config.py", "config_v2.py")])
def test_explicit_version_markers(old, new):
    plan = infer_and_match(entries([old], "old"), entries([new], "new"))
    assert len(plan.pairs) == 1
    assert plan.pairs[0].old and plan.pairs[0].new


def test_identifiers_and_extensions_do_not_cross_match():
    old = entries(["xxx04_001.txt", "xxx04_002.txt", "xxx04_004.txt", "main.cpp"], "old")
    new = entries(["xxx11_001.txt", "xxx11_002.txt", "xxx11_005.txt", "main.h"], "new")
    plan = infer_and_match(old, new, threshold=.5)
    orphan = next(p for p in plan.pairs if p.old and p.old.name == "xxx04_004.txt")
    assert orphan.new is None and not orphan.candidates
    assert next(p for p in plan.pairs if p.old and p.old.name == "main.cpp").new is None


def test_duplicate_names_use_relative_paths():
    old = [FileEntry(Path("old") / n, n) for n in ["a/config.py", "b/config.py"]]
    new = [FileEntry(Path("new") / n, n) for n in ["b/config.py", "a/config.py"]]
    plan = infer_and_match(old, new)
    assert all(p.old.relative == p.new.relative for p in plan.pairs)


def test_repeated_filenames_without_directory_evidence_are_ambiguous():
    old = [FileEntry(Path("old") / n / "config.py", "config.py") for n in ("a", "b")]
    new = [FileEntry(Path("new") / n / "config.py", "config.py") for n in ("c", "d")]
    plan = infer_and_match(old, new)
    assert not any(p.old and p.new for p in plan.pairs)
    assert all(len(p.candidates) == 2 for p in plan.pairs if p.old)


def test_single_numeric_change_is_only_a_suggestion():
    plan = infer_and_match(entries(["xxx04_001.txt"], "old"), entries(["xxx11_001.txt"], "new"), .7)
    assert not any(p.old and p.new for p in plan.pairs)
    assert plan.pairs[0].candidates


def test_all_files_appear_exactly_once_in_plan():
    old = entries(["a.py", "b.py", "xxx04_001.txt", "xxx04_002.txt", "gone.txt"], "old")
    new = entries(["b.py", "a.py", "xxx11_002.txt", "xxx11_001.txt", "extra.txt"], "new")
    plan = infer_and_match(old, new)
    assert sorted(p.old.identity for p in plan.pairs if p.old) == sorted(f.identity for f in old)
    assert sorted(p.new.identity for p in plan.pairs if p.new) == sorted(f.identity for f in new)


def test_selected_suffix_matches_a_single_pair_with_different_prefixes():
    old = entries(["xxx04_001.txt"], "old")
    new = entries(["completely_different11_001.txt"], "new")
    plan = match_by_name_rule(old, new, MatchOptions(mode="suffix", character_count=3))
    assert len(plan.pairs) == 1
    assert plan.pairs[0].old is old[0] and plan.pairs[0].new is new[0]
    assert plan.pairs[0].match_key == "001"


def test_selected_suffix_does_not_discard_identifier_zeroes():
    old = entries(["old_001.txt", "old_011.txt"], "old")
    new = entries(["new_011.txt", "new_001.txt"], "new")
    plan = match_by_name_rule(old, new, MatchOptions(mode="suffix", character_count=3))
    assert [p.new.name for p in plan.pairs] == ["new_001.txt", "new_011.txt"]


def test_duplicate_suffixes_remain_candidates_even_with_an_exact_filename():
    old = entries(["alpha_001.txt", "beta_001.txt"], "old")
    new = entries(["alpha_001.txt", "other_001.txt"], "new")
    plan = match_by_name_rule(old, new, MatchOptions(mode="suffix"))
    assert not any(p.old and p.new for p in plan.pairs)
    assert all(p.source == "规则冲突" for p in plan.pairs)
    assert all(len(p.candidates) == 2 for p in plan.pairs if p.old)
    assert sorted(p.old.identity for p in plan.pairs if p.old) == sorted(f.identity for f in old)
    assert sorted(p.new.identity for p in plan.pairs if p.new) == sorted(f.identity for f in new)


def test_selected_prefix_preserves_order_independent_of_import_order():
    old = entries(["001_旧.txt", "002_旧.txt"], "old")
    new = entries(["002_新.txt", "001_新.txt"], "new")
    plan = match_by_name_rule(old, new, MatchOptions(mode="prefix"))
    assert [p.new.name for p in plan.pairs] == ["001_新.txt", "002_新.txt"]


def test_suffix_character_count_is_unicode_not_bytes():
    old = entries(["旧_设备甲.txt"], "old")
    new = entries(["新_设备甲.txt"], "new")
    options = MatchOptions(mode="suffix", character_count=3)
    assert selected_name_key(old[0], options) == "设备甲"
    assert match_by_name_rule(old, new, options).pairs[0].new is new[0]


def test_count_can_explicitly_include_the_extension():
    options = MatchOptions(mode="suffix", character_count=3, exclude_extension=False)
    assert selected_name_key(entries(["file_001.txt"], "old")[0], options) == "txt"
    plan = match_by_name_rule(entries(["x_001.txt", "x_002.txt"], "old"), entries(["y_001.txt"], "new"), options)
    assert not any(p.old and p.new for p in plan.pairs)


@pytest.mark.parametrize("same_extension,matched", [(True, False), (False, True)])
def test_cross_extension_matching_requires_the_selected_option(same_extension, matched):
    old, new = entries(["old001.py"], "old"), entries(["new001.txt"], "new")
    plan = match_by_name_rule(old, new, MatchOptions(mode="suffix", same_extension=same_extension))
    assert any(p.old and p.new for p in plan.pairs) is matched


def test_too_short_names_stay_unmatched():
    plan = match_by_name_rule(entries(["ab.txt"], "old"), entries(["ab.txt"], "new"), MatchOptions(mode="suffix", character_count=3))
    assert not any(p.old and p.new for p in plan.pairs)
    assert all(p.source == "名称过短" for p in plan.pairs)


def test_complete_filename_rule_does_not_strip_version_markers():
    options = MatchOptions(mode="exact")
    assert not any(p.old and p.new for p in match_by_name_rule(entries(["config_old.py"], "old"), entries(["config_new.py"], "new"), options).pairs)
    plan = match_by_name_rule(entries(["CONFIG.PY"], "old"), entries(["config.py"], "new"), options)
    assert plan.pairs[0].old and plan.pairs[0].new
