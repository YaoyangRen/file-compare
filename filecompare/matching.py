from __future__ import annotations

import re
from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from .domain import Candidate, FileEntry, MatchOptions, MatchPlan, NamingRule, PairItem

MATCH_MODES = (("智能识别", "smart"), ("文件名末尾 N 个字符", "suffix"), ("文件名开头 N 个字符", "prefix"), ("完整文件名一致", "exact"))


def selected_name_key(file: FileEntry, options: MatchOptions) -> str | None:
    """Slice before case-folding: N counts filename characters, never bytes."""
    text = file.path.stem if options.exclude_extension else file.name
    if options.mode in ("suffix", "prefix"):
        if len(text) < options.character_count:
            return None
        text = text[-options.character_count:] if options.mode == "suffix" else text[:options.character_count]
    return text.casefold()


def describe_matching(options: MatchOptions) -> str:
    if options.mode == "smart":
        return "智能识别整批文件名"
    scope = "不含扩展名" if options.exclude_extension else "包含扩展名"
    mode = f"末尾 {options.character_count} 个字符" if options.mode == "suffix" else f"开头 {options.character_count} 个字符" if options.mode == "prefix" else "完整文件名一致"
    extension = "扩展名须相同" if options.same_extension else "允许不同扩展名"
    return f"{mode} · {scope} · {extension}"


def match_by_name_rule(old_files: list[FileEntry], new_files: list[FileEntry], options: MatchOptions) -> MatchPlan:
    """An explicitly selected key is authoritative; only unique keys auto-pair."""
    if options.mode == "smart":
        raise ValueError("智能识别请使用 infer_and_match")
    old_groups, new_groups = defaultdict(list), defaultdict(list)
    keys = {}
    for files, groups in ((old_files, old_groups), (new_files, new_groups)):
        for file in files:
            key = selected_name_key(file, options)
            keys[file.identity] = key
            if key is not None:
                groups[(file.extension if options.same_extension else "", key)].append(file)
    paired_new = set()
    source = f"末尾 {options.character_count} 字符" if options.mode == "suffix" else f"开头 {options.character_count} 字符" if options.mode == "prefix" else "完整名称"
    pairs = []
    for file in old_files:
        key = keys[file.identity]
        if key is None:
            pairs.append(PairItem(old=file, source="名称过短", match_note=f"名称不足 {options.character_count} 个字符"))
            continue
        group_key = (file.extension if options.same_extension else "", key)
        aa, bb = old_groups[group_key], new_groups.get(group_key, [])
        if len(aa) == len(bb) == 1:
            target = bb[0]
            pairs.append(PairItem(file, target, source, match_key=key, match_note=describe_matching(options)))
            paired_new.add(target.identity)
        else:
            conflict = bool(bb) and (len(aa) > 1 or len(bb) > 1)
            note = f"字段「{key}」重复：旧版 {len(aa)} 份、新版 {len(bb)} 份" if conflict else f"字段「{key}」在新版中无对应文件"
            candidates = tuple(Candidate(target, 1., note) for target in bb) if conflict else ()
            pairs.append(PairItem(old=file, source="规则冲突" if conflict else "未匹配", candidates=candidates, match_key=key, match_note=note))
    for file in new_files:
        if file.identity in paired_new:
            continue
        key = keys[file.identity]
        group_key = (file.extension if options.same_extension else "", key)
        aa, bb = old_groups.get(group_key, []), new_groups.get(group_key, [])
        conflict = key is not None and bool(aa) and (len(aa) > 1 or len(bb) > 1)
        note = f"名称不足 {options.character_count} 个字符" if key is None else f"字段「{key}」重复：旧版 {len(aa)} 份、新版 {len(bb)} 份" if conflict else f"字段「{key}」在旧版中无对应文件"
        pairs.append(PairItem(new=file, source="规则冲突" if conflict else "名称过短" if key is None else "未匹配", match_key=key or "", match_note=note))
    return MatchPlan(pairs, [])


def _tokens(file: FileEntry) -> tuple[str, ...]:
    return tuple(token.casefold() if token.isalnum() else "_" for token in re.findall(r"\d+|[^\W\d_]+|[\W_]+", file.path.stem))


def _shape(tokens: tuple[str, ...]) -> tuple[str, ...]:
    return tuple("N" if t.isdigit() else "_" if t == "_" else "T" for t in tokens)


def _explicit_key(file: FileEntry) -> tuple[str, str] | None:
    stem = file.path.stem.casefold()
    cleaned = re.sub(r"(?:^|(?<=[_\- .()]))(?:old|new|before|after|original|updated|旧版|新版|修改前|修改后|原版|修订版)(?=$|[_\- .()])", "", stem)
    cleaned = re.sub(r"(?:旧版|新版|修改前|修改后|原版|修订版)$", "", cleaned)
    cleaned = re.sub(r"(?:(?:^|[_\- .])(?:version|ver|v)[_\- .]?|版本)\d+(?:\.\d+)*$", "", cleaned)
    cleaned = re.sub(r"[_\- .()]+", "_", cleaned).strip("_")
    return (file.extension, cleaned) if cleaned else None


def infer_and_match(old_files: list[FileEntry], new_files: list[FileEntry], threshold: float = .85, known_rules: list[NamingRule] | None = None) -> MatchPlan:
    """Infer numeric fields from batch evidence. Ambiguous candidates stay unpaired."""
    old = {f.identity: f for f in old_files}
    new = {f.identity: f for f in new_files}
    matched: dict[str, PairItem] = {}

    def unique_pass(key_func, source: str) -> None:
        aa, bb = defaultdict(list), defaultdict(list)
        for file in old.values():
            if (key := key_func(file)) is not None:
                aa[key].append(file)
        for file in new.values():
            if (key := key_func(file)) is not None:
                bb[key].append(file)
        for key in sorted(aa.keys() & bb.keys(), key=str):
            if len(aa[key]) == len(bb[key]) == 1:
                a, b = aa[key][0], bb[key][0]
                matched[a.identity] = PairItem(a, b, source)
                del old[a.identity]
                del new[b.identity]

    unique_pass(lambda f: f.relative.replace("\\", "/").casefold(), "路径同名")
    unique_pass(lambda f: f.name.casefold(), "同名")
    unique_pass(_explicit_key, "名称规则")

    families: dict[tuple[str, tuple[str, ...]], tuple[list[FileEntry], list[FileEntry]]] = {}
    for side, files in enumerate((old.values(), new.values())):
        for file in files:
            group = (file.extension, _shape(_tokens(file)))
            families.setdefault(group, ([], []))[side].append(file)

    rules: list[NamingRule] = []
    proposals: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for (extension, shape), (aa, bb) in families.items():
        numeric = [i for i, kind in enumerate(shape) if kind == "N"]
        for count in (1, 2):
            for ignored in combinations(numeric, count):
                def rule_key(file):
                    return tuple(t for i, t in enumerate(_tokens(file)) if i not in ignored)

                ga, gb = defaultdict(list), defaultdict(list)
                for file in aa:
                    ga[rule_key(file)].append(file)
                for file in bb:
                    gb[rule_key(file)].append(file)
                evidence = [(ga[k][0], gb[k][0]) for k in ga.keys() & gb.keys() if len(ga[k]) == len(gb[k]) == 1]
                evidence = [(a, b) for a, b in evidence if any(_tokens(a)[p] != _tokens(b)[p] for p in ignored)]
                if len(evidence) < 2 or not all(any(_tokens(a)[p] != _tokens(b)[p] for a, b in evidence) for p in ignored):
                    continue
                # Prefer the smallest sufficient rule. Extra wildcard fields can hide identity.
                if any(r.extension == extension and r.shape == shape and set(r.ignored) < set(ignored) for r in rules):
                    continue
                transitions = []
                for p in ignored:
                    changes = sorted({(_tokens(a)[p], _tokens(b)[p]) for a, b in evidence})
                    transitions.append(" / ".join(f"{a} → {b}" for a, b in changes[:3]))
                explanation = f"忽略第 {'、'.join(str(p + 1) for p in ignored)} 段数字（{'；'.join(transitions)}），其余部分一致"
                rule = NamingRule(extension, shape, ignored, len(evidence), explanation, tuple((a.name, b.name) for a, b in evidence[:3]))
                index = len(rules)
                rules.append(rule)
                for a, b in evidence:
                    proposals[a.identity][b.identity].append(index)

    # Manual locks remove files from the candidate pool, but their batch evidence
    # still supports a rule for the remaining files.
    for rule in known_rules or []:
        if any((r.extension, r.shape, r.ignored) == (rule.extension, rule.shape, rule.ignored) for r in rules):
            continue
        ga, gb = defaultdict(list), defaultdict(list)
        for files, groups in ((old.values(), ga), (new.values(), gb)):
            for file in files:
                tokens = _tokens(file)
                if file.extension == rule.extension and _shape(tokens) == rule.shape:
                    groups[tuple(t for i,t in enumerate(tokens) if i not in rule.ignored)].append(file)
        index = len(rules)
        rules.append(rule)
        for key in ga.keys() & gb.keys():
            if len(ga[key]) == len(gb[key]) == 1:
                proposals[ga[key][0].identity][gb[key][0].identity].append(index)

    reverse = defaultdict(set)
    for oid, choices in proposals.items():
        for nid in choices:
            reverse[nid].add(oid)
    for oid, choices in proposals.items():
        if len(choices) == 1:
            nid = next(iter(choices))
            if len(reverse[nid]) == 1 and oid in old and nid in new:
                matched[oid] = PairItem(old.pop(oid), new.pop(nid), "推断规则")

    remaining = list(new.values())
    for oid, file in old.items():
        candidates: list[Candidate] = []
        for target in remaining:
            if file.extension != target.extension:
                continue
            token_a, token_b = _tokens(file), _tokens(target)
            family_rules = [r for r in rules if r.extension == file.extension and r.shape == _shape(token_a) == _shape(token_b)]
            if family_rules and any(any(token_a[i] != token_b[i] for i, kind in enumerate(r.shape) if kind == "N" and i not in r.ignored) for r in family_rules):
                continue
            score = SequenceMatcher(None, file.path.stem.casefold(), target.path.stem.casefold(), autojunk=False).ratio()
            if target.identity in proposals.get(oid, {}):
                candidates.append(Candidate(target, max(score, .95), "多条规则存在冲突，请选择对应文件"))
            elif score >= threshold:
                candidates.append(Candidate(target, score, f"文件名相似度 {score:.0%}"))
        candidates.sort(key=lambda c: (-c.score, c.file.relative.casefold()))
        matched[oid] = PairItem(file, None, "待确认" if candidates else "未匹配", candidates=tuple(candidates[:8]))

    pairs = [matched[f.identity] for f in old_files if f.identity in matched]
    pairs.extend(PairItem(None, f, "未匹配") for f in new_files if f.identity in new)
    return MatchPlan(pairs, rules)
