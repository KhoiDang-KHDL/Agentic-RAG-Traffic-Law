from __future__ import annotations

import json
import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR = ROOT / "data" / "processed"
TITLE_JSON = ROOT / "data" / "metadata" / "traffic_law_filtered_by_title.json"
OUTPUT_DIR = ROOT / "data-ingestion" / "chunks"

UNKNOWN = "UNKNOWN"
SPLIT_SIZE = 700
SPLIT_OVERLAP = 150
CHILD_MAX_CHARS = 1000
CLAUSE_PART_SIZE = 800

PREFIX = r"^(?:#{1,6}\s*|[-*]\s+)?(?:\*\*)?\s*"
ROMAN = r"[IVXLCDM]+"

RE_CHAPTER = re.compile(PREFIX + rf"(?:Chương|CHƯƠNG)\s+({ROMAN}|\d+)\b[\s.:\-–]*(.*)$")
RE_SECTION = re.compile(PREFIX + r"(?:Mục|MỤC)\s+(\d+)\b[\s.:\-–]*(.*)$")
RE_ARTICLE = re.compile(PREFIX + r"(?:Điều|ĐIỀU)\s+(\d+[a-zđ]?)\s*[.:]\s*(.*)$")
RE_CLAUSE = re.compile(r"^(\d{1,2})(?:\s*([.,])(?:\s+|$)|\s+(?=\w))")
RE_APPENDIX = re.compile(PREFIX + rf"(?:Phụ lục|PHỤ LỤC)(?:\s+({ROMAN}|\d+))?\s*(?:\*\*)?$")


@dataclass
class Clause:
    no: int
    lines: list[str]


@dataclass
class Article:
    no: str
    title: str
    header: str
    chapter: str
    section: str
    intro: list[str] = field(default_factory=list)
    clauses: list[Clause] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"Điều {self.no}" + (f" - {self.title}" if self.title else "")


@dataclass
class Appendix:
    title: str
    lines: list[str] = field(default_factory=list)


def clean_title(text: str) -> str:
    return text.replace("**", "").strip(" .:-–")


def split_text(text: str, size: int = SPLIT_SIZE, overlap: int = SPLIT_OVERLAP) -> list[str]:
    units: list[str] = []
    for line in text.split("\n"):
        if len(line) <= size:
            units.append(line)
            continue
        words, buf = line.split(" "), ""
        for w in words:
            if buf and len(buf) + 1 + len(w) > size:
                units.append(buf)
                buf = w
            else:
                buf = f"{buf} {w}" if buf else w
        if buf:
            units.append(buf)

    chunks: list[str] = []
    current: list[str] = []
    for unit in units:
        if current and len("\n".join(current + [unit])) > size:
            chunks.append("\n".join(current))
            tail: list[str] = []
            for u in reversed(current):
                if len("\n".join([u] + tail)) > overlap:
                    break
                tail.insert(0, u)
            current = tail
        current.append(unit)
    if current:
        chunks.append("\n".join(current))
    return [c.strip() for c in chunks if c.strip()]


def load_titles(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(d["id"]): d["title"] for d in data.get("documents", [])}


class FileChunker:
    def __init__(self, file_id: str, doc_name: str):
        self.file_id = file_id
        self.doc_name = doc_name
        self.stem = file_id.removesuffix(".md")
        self.records: list[dict] = []
        self.warnings: list[str] = []
        self.article_numbers: list[str] = []
        self._parent_seq = 0

    def _meta(self, chapter=UNKNOWN, section=UNKNOWN, article=UNKNOWN, scope="main", **extra) -> dict:
        return {"file_id": self.file_id, "file_name": self.doc_name, "chapter": chapter or UNKNOWN,
                "section": section or UNKNOWN, "article": article, "doc_scope": scope, **extra}

    def _add_parent(self, full_text: str, meta: dict) -> str:
        self._parent_seq += 1
        pid = f"{self.stem}_p{self._parent_seq:03d}"
        self.records.append({"chunk_id": pid, "type": "parent", "full_text": full_text, "metadata": meta})
        return pid

    def _add_child(self, pid: str, idx: int, ctype: str, text: str, meta: dict) -> None:
        self.records.append({"chunk_id": f"{pid}_c{idx:02d}", "parent_id": pid, "type": ctype,
                             "text": text, "metadata": meta})

    def _flush_article(self, art: Article | None) -> None:
        if art is None:
            return
        body_lines = art.intro + [line for c in art.clauses for line in c.lines]
        full_text = "\n".join([art.header] + body_lines)
        base = dict(chapter=art.chapter, section=art.section, article=art.label, article_no=art.no)
        pid = self._add_parent(full_text, self._meta(**base))

        head = f"Điều {art.no}: {art.title}" if art.title else f"Điều {art.no}"
        idx = 0

        def emit(text: str, clause_no: int | None = None) -> None:
            nonlocal idx
            meta = self._meta(**base, clause_no=clause_no) if clause_no else self._meta(**base)
            pieces = [text] if len(text) <= CHILD_MAX_CHARS else split_text(text, size=CLAUSE_PART_SIZE)
            for k, piece in enumerate(pieces, start=1):
                label = head
                if clause_no and len(pieces) > 1:
                    label = f"{head} — Khoản {clause_no}, phần {k}/{len(pieces)}"
                idx += 1
                self._add_child(pid, idx, "child", f"[{label}] {piece}", meta)

        if art.clauses:
            if art.intro:
                emit("\n".join(art.intro))
            for c in art.clauses:
                emit("\n".join(c.lines), clause_no=c.no)
        else:
            for piece in split_text("\n".join(body_lines)) or [art.header]:
                emit(piece)

    def _flush_appendix(self, app: Appendix | None) -> None:
        if app is None or not app.lines:
            return
        text = "\n".join(app.lines)
        meta = self._meta(chapter="PHỤ LỤC", article=app.title, scope="appendix")
        pid = self._add_parent(text, meta)
        for idx, piece in enumerate(split_text(text), start=1):
            self._add_child(pid, idx, "appendix", f"[{app.title}] {piece}", meta)

    def _unstructured(self, text: str) -> None:
        meta = self._meta()
        pid = self._add_parent(text, meta)
        for idx, piece in enumerate(split_text(text), start=1):
            self._add_child(pid, idx, "unstructured", piece, meta)
        self.warnings.append("Không tìm thấy 'Điều' nào → cắt theo độ dài (unstructured)")

    def run(self, content: str) -> list[dict]:
        lines = [ln.strip() for ln in content.split("\n")]
        lines = [ln for ln in lines if ln]

        if not any(RE_ARTICLE.match(ln) for ln in lines):
            self._unstructured("\n".join(lines))
            return self.records

        chapter = section = ""
        article: Article | None = None
        appendix: Appendix | None = None
        waiting: str | None = None

        for line in lines:
            if waiting:
                kind, waiting = waiting, None
                if kind == "chapter":
                    chapter = f"{chapter}: {clean_title(line)}"
                    continue
                if kind == "section":
                    section = f"{section}: {clean_title(line)}"
                    continue
                if kind == "appendix" and appendix is not None:
                    appendix.title = f"{appendix.title}: {clean_title(line)}"[:200]
                    appendix.lines.append(line)
                    continue

            m = RE_APPENDIX.match(line)
            if m:
                self._flush_article(article)
                article = None
                self._flush_appendix(appendix)
                appendix = Appendix(title=f"Phụ lục {m.group(1) or ''}".strip(), lines=[line])
                waiting = "appendix"
                continue
            if appendix is not None:
                appendix.lines.append(line)
                continue

            m = RE_CHAPTER.match(line)
            if m:
                self._flush_article(article)
                article = None
                chapter, section = f"Chương {m.group(1)}", ""
                if clean_title(m.group(2)):
                    chapter += f": {clean_title(m.group(2))}"
                else:
                    waiting = "chapter"
                continue

            m = RE_SECTION.match(line)
            if m:
                self._flush_article(article)
                article = None
                section = f"Mục {m.group(1)}"
                if clean_title(m.group(2)):
                    section += f": {clean_title(m.group(2))}"
                else:
                    waiting = "section"
                continue

            m = RE_ARTICLE.match(line)
            if m:
                self._flush_article(article)
                article = Article(no=m.group(1), title=clean_title(m.group(2)),
                                  header=line.lstrip("#-* ").replace("**", ""),
                                  chapter=chapter, section=section)
                self.article_numbers.append(m.group(1))
                continue

            if article is None:
                continue

            m = RE_CLAUSE.match(line)
            rest = line[m.end():] if m else ""
            if m and (m.group(2) or rest[:1].isupper()):
                n = int(m.group(1))
                last = article.clauses[-1].no if article.clauses else 0
                if n in (last + 1, last + 2):
                    if n == last + 2:
                        self.warnings.append(f"Điều {article.no}: thiếu Khoản {last + 1}?")
                    article.clauses.append(Clause(no=n, lines=[line]))
                    continue

            if article.clauses:
                article.clauses[-1].lines.append(line)
            else:
                article.intro.append(line)

        self._flush_article(article)
        self._flush_appendix(appendix)
        self._check_numbering()
        return self.records

    def _check_numbering(self) -> None:
        nums = [int(re.match(r"\d+", n).group()) for n in self.article_numbers]
        for a, b in zip(nums, nums[1:]):
            if b == 1:
                self.warnings.append(f"Đánh số Điều bắt đầu lại từ 1 sau Điều {a} (văn bản/mẫu kèm theo?)")
            elif b != a + 1:
                self.warnings.append(f"Điều {a} → Điều {b}: nhảy số")


def build_report(records: list[dict], per_file: dict) -> dict:
    types: dict[str, int] = {}
    for r in records:
        types[r["type"]] = types.get(r["type"], 0) + 1
    child_len = [len(r["text"]) for r in records if r["type"] != "parent"]
    parent_len = [len(r["full_text"]) for r in records if r["type"] == "parent"]
    longest = sorted((r for r in records if r["type"] != "parent"), key=lambda r: -len(r["text"]))[:5]
    return {
        "total_chunks": len(records),
        "doc_types": types,
        "child_length": {"max": max(child_len), "median": statistics.median(child_len),
                         "over_1000_chars": sum(n > 1000 for n in child_len)},
        "parent_length": {"max": max(parent_len), "median": statistics.median(parent_len),
                          "over_4000_chars": sum(n > 4000 for n in parent_len)},
        "longest_children": [{"chunk_id": r["chunk_id"], "chars": len(r["text"])} for r in longest],
        "files": per_file,
    }


def main() -> None:
    titles = load_titles(TITLE_JSON)
    files = sorted(INPUT_DIR.glob("*.md"))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_records: list[dict] = []
    per_file: dict[str, dict] = {}
    for path in files:
        content = unicodedata.normalize("NFC", path.read_text(encoding="utf-8"))
        fc = FileChunker(path.name, titles.get(path.stem, path.stem))
        records = fc.run(content)
        all_records.extend(records)
        per_file[path.name] = {
            "articles": len(fc.article_numbers),
            "chunks": len(records),
            "warnings": fc.warnings,
        }

    out = OUTPUT_DIR / "hierarchical_chunks.jsonl"
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    report = build_report(all_records, per_file)
    (OUTPUT_DIR / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    n_warn = sum(len(v["warnings"]) for v in per_file.values())
    print(f"Files: {len(files)} | Chunks: {report['total_chunks']} | Loại: {report['doc_types']}")
    print(f"Child dài nhất: {report['child_length']['max']} ký tự | "
          f"Parent dài nhất: {report['parent_length']['max']} ký tự | Cảnh báo: {n_warn}")
    print(f"→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
