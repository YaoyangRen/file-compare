from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class FileEntry:
    path: Path
    relative: str
    size: int = 0

    @classmethod
    def from_path(cls, path: str | Path, root: Path | None = None) -> FileEntry:
        path = Path(path).resolve()
        return cls(path, path.relative_to(root.resolve()).as_posix() if root else path.name, path.stat().st_size)

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def extension(self) -> str:
        return self.path.suffix.casefold()

    @property
    def identity(self) -> str:
        return str(self.path).casefold()


@dataclass(frozen=True)
class CompareOptions:
    ignore_case: bool = False
    ignore_trailing_space: bool = False
    ignore_whitespace: bool = False
    ignore_blank_lines: bool = False
    old_encoding: str = "auto"
    new_encoding: str = "auto"


@dataclass(frozen=True)
class MatchOptions:
    mode: str = "smart"
    character_count: int = 3
    exclude_extension: bool = True
    same_extension: bool = True

    def __post_init__(self):
        if self.mode not in ("smart", "suffix", "prefix", "exact"):
            raise ValueError("未知的匹配方式")
        if type(self.character_count) is not int or not 1 <= self.character_count <= 255:
            raise ValueError("字符数必须在 1 至 255 之间")
        if type(self.exclude_extension) is not bool or type(self.same_extension) is not bool:
            raise ValueError("扩展名设置必须为布尔值")


@dataclass(frozen=True)
class TextFile:
    path: Path
    lines: tuple[str, ...]
    encoding: str
    newline: str
    final_newline: bool
    digest: str


@dataclass(frozen=True)
class DiffLine:
    old: str | None
    new: str | None
    old_number: int | None
    new_number: int | None
    kind: str
    old_spans: tuple[tuple[int, int], ...] = ()
    new_spans: tuple[tuple[int, int], ...] = ()
    hunk: int | None = None


@dataclass(frozen=True)
class CompareResult:
    old: TextFile | None
    new: TextFile | None
    lines: tuple[DiffLine, ...]
    format_changes: tuple[str, ...]
    modified: int
    added: int
    deleted: int
    hunks: int
    detailed: bool = False

    @property
    def different(self) -> bool:
        return bool(self.hunks or self.format_changes or self.old is None or self.new is None)


@dataclass(frozen=True)
class Candidate:
    file: FileEntry
    score: float
    reason: str


@dataclass
class PairItem:
    old: FileEntry | None = None
    new: FileEntry | None = None
    source: str = "未配对"
    manual: bool = False
    candidates: tuple[Candidate, ...] = ()
    result: CompareResult | None = None
    error: str = ""
    uid: str = field(default_factory=lambda: uuid4().hex)
    match_key: str = ""
    match_note: str = ""

    def clone(self) -> PairItem:
        return replace(self)

    def invalidate(self) -> None:
        self.result = None
        self.error = ""
        self.candidates = ()
        self.match_key = ""
        self.match_note = ""


@dataclass(frozen=True)
class NamingRule:
    extension: str
    shape: tuple[str, ...]
    ignored: tuple[int, ...]
    support: int
    explanation: str
    examples: tuple[tuple[str, str], ...]


@dataclass
class MatchPlan:
    pairs: list[PairItem]
    rules: list[NamingRule]
