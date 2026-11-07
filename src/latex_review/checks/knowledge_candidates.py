"""Deterministic knowledge candidates backed by exact source evidence.

The discovery pass is deliberately conservative. It recognizes explicit textual
definition patterns, common acronym introductions, title/abstract phrases and
simple symbols inside math delimiters. Every result remains a candidate until an
author edits or confirms it in the knowledge panel.
"""
from __future__ import annotations

from collections import OrderedDict
import re

from ..identity import identity_hash


MAX_CANDIDATES = 500
MAX_OCCURRENCES = 12
MAX_SYMBOLS = 128

_WORD = r"[A-Za-z][A-Za-z0-9'/_-]*|[\u3400-\u4dbf\u4e00-\u9fff]+"
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "is", "it", "of", "on", "or", "that", "the", "this", "to", "we", "with",
    "our", "their", "these", "those", "was", "were", "which", "where", "when",
    "using", "used", "use", "method", "paper", "figure", "table", "section",
    "et", "al", "doi", "http", "https", "latex", "tex",
}
_COMMON_ACRONYMS = {
    "AI", "API", "CPU", "GPU", "HTML", "HTTP", "JSON", "PDF", "RAM", "URL",
    "XML", "LaTeX", "TeX",
}
_GREEK_COMMANDS = {
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta",
    "vartheta", "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "varpi", "rho",
    "sigma", "tau", "upsilon", "phi", "varphi", "chi", "psi", "omega", "Gamma", "Delta",
    "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega",
}


def _spaces(match: re.Match[str]) -> str:
    return " " * len(match.group(0))


def _visible(text: str) -> str:
    """Mask comments and control words while keeping every character offset."""
    value = re.sub(r"%[^\r\n]*", _spaces, text)
    value = re.sub(r"\\(?:begin|end)\{[^{}]*\}", _spaces, value)
    value = re.sub(r"\\[A-Za-z@]+\*?", _spaces, value)
    value = value.translate(str.maketrans({"{": " ", "}": " ", "$": " ", "~": " "}))
    return value


def _display(text: str) -> str:
    value = re.sub(r"\\[A-Za-z@]+\*?", "", text)
    value = re.sub(r"[{}$]", "", value)
    return re.sub(r"\s+", " ", value).strip(" \t\r\n,;:")


def _clean_name(value: str) -> str:
    value = _display(value)
    words = value.split()
    while words and words[0].casefold() in {"a", "an", "the", "our", "this", "we", "where", "let", "such", "that"}:
        words.pop(0)
    while words and words[-1].casefold() in {"a", "an", "the"}:
        words.pop()
    return " ".join(words).strip(" .,:;()[]")


def _sentence_bounds(text: str, position: int) -> tuple[int, int]:
    left = max(text.rfind("\n", 0, position), text.rfind("\r", 0, position)) + 1
    for mark in ".!?。！？;；":
        left = max(left, text.rfind(mark, 0, position) + 1)
    right_candidates = [text.find(mark, position) for mark in ".!?。！？;；"]
    right_candidates += [x for x in (text.find("\n", position), text.find("\r", position)) if x >= 0]
    right = min((x + 1 for x in right_candidates if x >= 0), default=len(text))
    while left < right and text[left].isspace():
        left += 1
    while right > left and text[right - 1].isspace():
        right -= 1
    if right - left > 600:
        right = min(len(text), left + 600)
    return left, right


def _math_spans(text: str):
    patterns = (
        r"\$\$.*?\$\$",
        r"\$(?:\\.|[^$\r\n])+\$",
        r"\\\[.*?\\\]",
        r"\\\(.*?\\\)",
        r"\\begin\{(?:equation|equation\*|align|align\*)\}.*?\\end\{(?:equation|equation\*|align|align\*)\}",
    )
    combined = re.compile("|".join(f"(?:{pattern})" for pattern in patterns), re.DOTALL)
    return combined.finditer(text)


def _symbol_names(math_text: str):
    names = []
    for match in re.finditer(r"\\([A-Za-z]+)|((?<![A-Za-z])[A-Za-z](?:_[A-Za-z0-9]+)?|[α-ωΑ-Ω])", math_text):
        command, letter = match.groups()
        if command:
            if command not in _GREEK_COMMANDS:
                continue
            name = "\\" + command
        else:
            name = letter
        if name not in names:
            names.append(name)
    return names


def _unit_for(document, position: int):
    units = [unit for unit in document.units
             if unit["expanded_start"] <= position < unit["expanded_end"]]
    return min(units, key=lambda unit: unit["expanded_end"] - unit["expanded_start"], default=None)


def _scope_for(document, visible: str, position: int):
    unit = _unit_for(document, position)
    section_path = list(unit.get("section_path", [])) if unit else []
    prefix = document.snapshot.parsed.expanded.text[:position]
    abstract_start = prefix.rfind(r"\begin{abstract}")
    abstract_end = prefix.rfind(r"\end{abstract}")
    title_start = prefix.rfind(r"\title")
    document_start = prefix.rfind(r"\begin{document}")
    if title_start > document_start and abstract_start < 0:
        domain, scope_id = "project", "project"
    elif abstract_start > abstract_end:
        domain, scope_id = "abstract", "abstract"
    elif section_path:
        domain, scope_id = "body", section_path[-1]
    else:
        domain, scope_id = "body", "body"
    scope = {"id": scope_id, "domain": domain, "entry": document.snapshot.entry}
    if unit and unit.get("node_id"):
        scope["node_id"] = unit["node_id"]
    return scope, unit, section_path


def _full_evidence(document, start: int, end: int):
    evidence = document.evidence(start, end)
    if not evidence or any(item.get("reliability") != "exact" for item in evidence):
        return []
    return evidence


def _definition_meaning(sentence: str, name: str) -> str | None:
    clean = _display(sentence)
    escaped = re.escape(name)
    match = re.search(
        rf"{escaped}\s+(?:is|are|means|denotes|represents|refers to)\s+(.+)",
        clean,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(r"(?:where|let|such that)\s+(.+?)\s+(?:is|are|denotes|represents)\s+(.+)", clean, re.IGNORECASE)
        if match:
            return match.group(2).strip(" .,:;")[:240]
    return match.group(1).strip(" .,:;")[:240] if match else None


def discover(document, *, input_id: str, knowledge_revision: int, run_id: str) -> dict:
    """Discover bounded candidates from one immutable check document."""
    text = document.snapshot.parsed.expanded.text
    visible = _visible(text)
    found: OrderedDict[tuple[str, str], dict] = OrderedDict()

    def add(kind: str, name: str, start: int, end: int, *, reason: str,
            details: dict | None = None, role: str = "evidence"):
        name = _clean_name(name)
        if not name or len(name) > 160 or name.casefold() in _STOPWORDS:
            return
        sources = _full_evidence(document, start, end)
        if not sources:
            return
        scope, unit, section_path = _scope_for(document, visible, start)
        key = (kind, name.casefold())
        if kind == "term" and ("concept", name.casefold()) in found:
            return
        if kind == "concept":
            found.pop(("term", name.casefold()), None)
        current = found.get(key)
        if current is not None:
            if sources != current["sources"] and len(current["occurrences"]) < MAX_OCCURRENCES:
                current["occurrences"].append({"role": role, "evidence": sources})
            if details:
                for field, value in details.items():
                    if value not in (None, "") and current.get(field) in (None, ""):
                        current[field] = value
            return
        base = {
            "kind": kind,
            "candidate_id": "candidate-" + identity_hash({
                "input_id": input_id, "kind": kind, "name": name.casefold(), "sources": sources,
            })[:32],
            "canonical_name": name,
            "name": name,
            "source": "heuristic",
            "origin": "heuristic",
            "status": "candidate",
            "review_state": "unreviewed",
            "lifecycle": "current",
            "input_id": input_id,
            "content_id": document.snapshot.content_id,
            "knowledge_revision": knowledge_revision,
            "run_id": run_id,
            "scope": scope,
            "node_id": unit.get("node_id") if unit else None,
            "section_path": section_path,
            "sources": sources,
            "evidence": sources,
            "occurrences": [{"role": role, "evidence": sources}],
            "rationale": reason,
            "missing_context": ["作者确认正式名称、作用域和语义"],
            "operation_history": [],
        }
        if details:
            base.update(details)
        found[key] = base

    # Title text is a high-value source even when it contains no definition verb.
    for match in re.finditer(r"\\title\s*\{([^{}]{2,240})\}", text, re.DOTALL):
        title = _clean_name(match.group(1))
        if title:
            add("term", title, match.start(), match.end(), reason="标题中的术语候选", role="title")

    # Explicit definitions are the safest deterministic source of concepts and terms.
    definition_patterns = (
        re.compile(rf"(?P<name>(?:{_WORD})(?:[ \t]+(?:{_WORD})){{0,5}})(?:[ \t]*\([A-Z][A-Z0-9-]{{1,8}}\))?[ \t]+(?:is defined as|are defined as|is known as|are known as|is called|are called|refers to|denotes|means)\b", re.IGNORECASE),
        re.compile(rf"\b(?:we|we[ \t]+here)[ \t]+(?:define|call|refer to)[ \t]+(?P<name>(?:{_WORD})(?:[ \t]+(?:{_WORD})){{0,5}})[ \t]+(?:as|the)\b", re.IGNORECASE),
        re.compile(rf"(?P<name>[A-Za-z][A-Za-z0-9 -]{{1,80}}?)(?:称为|定义为|表示为|表示|记为)", re.IGNORECASE),
    )
    for pattern in definition_patterns:
        for match in pattern.finditer(visible):
            name = _clean_name(match.group("name"))
            start, end = _sentence_bounds(text, match.start())
            if not name or len(name.split()) > 8:
                continue
            kind = "concept" if len(name.split()) > 1 or name[:1].isupper() else "term"
            sentence = text[start:end]
            add(kind, name, start, end, reason="明确的定义模式", details={
                "definition_evidence": _full_evidence(document, start, end),
                "meaning": _definition_meaning(sentence, name),
            }, role="definition")

    # Repeated title-case phrases provide useful term candidates without claiming
    # that a phrase is defined. Restrict body extraction to repeated phrases.
    phrase_locations: dict[str, list[tuple[int, int, str]]] = {}
    phrase_pattern = re.compile(r"\b(?:[A-Z][A-Za-z0-9'/-]*\s+){1,3}[A-Z][A-Za-z0-9'/-]*\b")
    for match in phrase_pattern.finditer(visible):
        name = _clean_name(match.group(0))
        if not name or any(word.casefold() in _STOPWORDS for word in name.split()):
            continue
        phrase_locations.setdefault(name.casefold(), []).append((match.start(), match.end(), name))
    abstract_end = text.find(r"\end{abstract}")
    for locations in phrase_locations.values():
        locations = locations[:MAX_OCCURRENCES]
        first_start, first_end, name = locations[0]
        in_abstract = abstract_end < 0 or first_start <= abstract_end
        if len(locations) < 2 and not in_abstract:
            continue
        start, end = _sentence_bounds(text, first_start)
        add("term", name, start, end, reason="标题或摘要中的术语短语" if in_abstract else "正文重复术语短语", role="mention")

    # Explicit acronym introductions retain both the short form and its possible
    # expansion. Standalone uppercase tokens remain incomplete candidates.
    acronym_patterns = (
        re.compile(rf"(?P<full>(?:{_WORD})(?:[ \t]+(?:{_WORD})){{1,7}})[ \t]*\((?P<short>[A-Z][A-Z0-9-]{{1,8}})\)"),
        re.compile(rf"(?P<short>[A-Z][A-Z0-9-]{{1,8}})[ \t]*\((?P<full>(?:{_WORD})(?:[ \t]+(?:{_WORD})){{1,7}})\)"),
    )
    explicit_acronyms = set()
    for pattern in acronym_patterns:
        for match in pattern.finditer(visible):
            short = match.group("short")
            full = _clean_name(match.group("full"))
            sentence_start, sentence_end = _sentence_bounds(text, match.start())
            if (not full or len(full.split()) > 5 or short.casefold() in _STOPWORDS
                    or any(word.casefold() in {"document", "abstract", "begin", "end", "section"}
                           for word in full.split()) or match.end() > sentence_end):
                continue
            start, end = sentence_start, sentence_end
            explicit_acronyms.add(short.casefold())
            add("acronym", full, start, end, reason="括号中的缩写与可能全称", details={
                "acronym": {"short": short, "expansion": full},
                "definition_evidence": _full_evidence(document, start, end),
            }, role="definition")

    for match in re.finditer(r"\b[A-Z][A-Z0-9-]{1,8}\b", visible):
        short = match.group(0)
        if short in _COMMON_ACRONYMS or short.casefold() in _STOPWORDS or short.casefold() in explicit_acronyms:
            continue
        start, end = _sentence_bounds(text, match.start())
        add("acronym", short, start, end, reason="正文中发现大写缩写；全称需要作者确认", details={
            "acronym": {"short": short, "expansion": None},
        }, role="first_use")

    # Symbols are surface candidates only. A definition sentence may provide a
    # possible meaning, but the scanner never infers a relation or mathematical type.
    symbols_seen = 0
    for match in _math_spans(text):
        if symbols_seen >= MAX_SYMBOLS:
            break
        start, end = _sentence_bounds(text, match.start())
        sentence = text[start:end]
        meaning = _definition_meaning(sentence, _display(match.group(0)))
        for symbol in _symbol_names(match.group(0)):
            if symbols_seen >= MAX_SYMBOLS:
                break
            symbols_seen += 1
            add("symbol", symbol, start, end, reason="数学表达式中的符号；含义和绑定需要作者确认", details={
                "symbol": symbol,
                "meaning": meaning,
                "definition_evidence": _full_evidence(document, start, end) if meaning else [],
                "definition_status": "possible" if meaning else "unresolved",
            }, role="definition" if meaning else "first_use")

    candidates = list(found.values())[:MAX_CANDIDATES]
    candidates.sort(key=lambda item: (
        item["sources"][0].get("start", 0) if item.get("sources") else 0,
        item["kind"], item["canonical_name"].casefold(),
    ))
    return {
        "input_id": input_id,
        "content_id": document.snapshot.content_id,
        "run_id": run_id,
        "knowledge_revision": knowledge_revision,
        "source": "heuristic",
        "status": "completed",
        "truncated": len(found) > MAX_CANDIDATES,
        "candidates": candidates,
    }
