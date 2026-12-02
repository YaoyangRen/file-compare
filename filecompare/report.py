from __future__ import annotations

from datetime import datetime
from html import escape
import os
from pathlib import Path
import tempfile

from .diff_engine import add_intraline
from .domain import CompareOptions, PairItem
from .pair_model import result_label


def _marked(text, spans):
    if text is None:
        return ""
    result, position = [], 0
    for start, end in spans:
        result.extend((escape(text[position:start]), "<mark>", escape(text[start:end]), "</mark>"))
        position = end
    result.append(escape(text[position:]))
    return "".join(result)


def export_report(path: Path, pairs: list[PairItem], options: CompareOptions):
    if path.resolve().as_posix().casefold() in {f.path.resolve().as_posix().casefold() for pair in pairs for f in (pair.old, pair.new) if f}:
        raise ValueError("报告不能覆盖参与比较的原文件。")
    names = lambda p: (p.old.relative if p.old else "无对应文件", p.new.relative if p.new else "无对应文件")
    sections, summary = [], []
    for index, pair in enumerate(pairs, 1):
        old, new = names(pair)
        summary.append(f'<tr><td>{index}</td><td>{escape(old)}</td><td>{escape(new)}</td><td><a href="#pair-{index}">{escape(result_label(pair))}</a></td></tr>')
        detail = ""
        if pair.result:
            result = add_intraline(pair.result, options)
            lines = []
            for row in result.lines:
                lines.append(f'<tr class="{row.kind}"><td class="num">{row.old_number or ""}</td><td><pre>{_marked(row.old, row.old_spans)}</pre></td><td class="num">{row.new_number or ""}</td><td><pre>{_marked(row.new, row.new_spans)}</pre></td></tr>')
            formats = "；".join(result.format_changes)
            detail = f'<p>{escape(formats)}</p><div class="scroll"><table class="diff"><tbody>{"".join(lines)}</tbody></table></div>'
        else:
            detail = f'<p>{escape(pair.error or "尚未比较")}</p>'
        sections.append(f'<section id="pair-{index}"><h2>{index}. {escape(old)} ↔ {escape(new)}</h2><p>{escape(result_label(pair))}</p><details><summary>展开文件内容</summary>{detail}</details></section>')
    enabled = [name for name, enabled in (("忽略大小写", options.ignore_case), ("忽略行尾空白", options.ignore_trailing_space), ("忽略全部空白", options.ignore_whitespace), ("忽略空行", options.ignore_blank_lines)) if enabled]
    html = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>文件比较报告</title><style>
body{font:14px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;color:#243146;background:#f5f7fa;margin:0;padding:24px}main{max-width:1400px;margin:auto}h1{font-size:24px}h2{font-size:16px;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;background:white}td,th{padding:8px;border:1px solid #dfe5ed;text-align:left;overflow-wrap:anywhere}section{margin:24px 0;padding:16px;background:white;border:1px solid #dfe5ed;border-radius:8px}.scroll{overflow:auto}.diff{table-layout:fixed}.diff td{padding:0 8px;vertical-align:top}.diff .num{width:40px;color:#657187;text-align:right}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:12px/1.8 Consolas,monospace}.modified{background:#fff6df}.added{background:#ebf7ef}.deleted{background:#fff0f1}.ignored{color:#657187}mark{background:#ffdf8d}summary{cursor:pointer;color:#245edb}a{color:#245edb}
</style><main><h1>文件比较报告</h1>'''
    html += f'<p>生成时间：{datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")} · 共 {len(pairs)} 组</p><p>比较选项：{escape("、".join(enabled) if enabled else "严格比较")}</p>'
    html += '<table><thead><tr><th>序号</th><th>旧版</th><th>新版</th><th>结果</th></tr></thead><tbody>' + "".join(summary) + "</tbody></table>" + "".join(sections) + "</main></html>"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".filecompare-report-", suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(html)
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
