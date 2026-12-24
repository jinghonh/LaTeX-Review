"""基于 plasTeX DOM 的双侧内容预览；不模拟最终 TeX 版式。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from collections import OrderedDict
from sys import getsizeof
from threading import Lock
from html import escape
import re
from typing import Mapping

from plasTeX import Command
from plasTeX.TeX import TeX

from .contract import Diagnostic, ReviewNode, SourceLocation
from .structure import ParsedNode, ParsedProject, _argument, _masked, _quiet_plastex
from .table_model import display_tables
from .macros import expand_call
from .text_diff import CITATION_COMMANDS, _without_comments, split_sentences, _math_end
from .latex_commands import MATH_COMMANDS, REFERENCE_COMMANDS, TEXT_COMMANDS


_MATHJAX_URL = "https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"
_INLINE_SAFE = {
    "textbf", "bfseries", "bf", "textit", "emph", "itshape", "it", "texttt", "tt", "underline",
    "footnote", "newline", "linebreak", *CITATION_COMMANDS, "ref", "eqref", "autoref",
    "pageref", "label", "centering", "hfill", "noindent", "url", "math", "displaymath",
    "alpha", "beta", "gamma", "delta", "epsilon", "theta", "lambda", "mu", "pi", "sigma",
    "omega", "sum", "prod", "int", "frac", "sqrt", "left", "right", "mathrm", "mathbf",
    "mathbb", "mathcal", "text", "cdot", "times", "leq", "geq", "infty", "partial",
    "nabla", "ell", "operatorname", "overline", "hat", "bar", "tilde", *MATH_COMMANDS,
    *REFERENCE_COMMANDS, *TEXT_COMMANDS,
}
_UNSAFE_MATH = re.compile(
    r"\\(?:href|url|html\w*|class|style|cssId|cssClass|require|input|include|write|openout|read)"
    r"(?![A-Za-z@])|(?:javascript|data|vbscript)\s*:", re.I)


@dataclass(frozen=True)
class PreviewResult:
    html: str
    diagnostics: tuple[Diagnostic, ...]
    _style: str = field(default="", repr=False, compare=False)
    _content: str | None = field(default=None, repr=False, compare=False)
    _math_scripts: str = field(default="", repr=False, compare=False)
    _fragment_plan: object = field(default=None, repr=False, compare=False)

    def compose(self, *, title: str = "LaTeX 内容预览", style: str = "",
                head: str = "", body_class: str = "", before_main: str | None = None,
                main_end: str = "", after_main: str = "",
                scripts_before_math: str = "", scripts_after_math: str = "") -> str:
        """Assemble trusted HTML slots; escape the title and body class.

        A custom before_main must retain the math-status element. Script slots
        preserve the caller's order relative to the preview's math startup.
        """
        if self._content is None:
            raise ValueError("页面组装需要 render_preview 生成的预览结果")
        # Slots contain trusted generated HTML; title and body_class are plain text.
        if before_main is None:
            before_main = ('<header><h1>LaTeX 内容预览</h1><p class="notice">用于审阅正文内容，不代表最终编译版式。</p>\n'
                           '<p id="math-status" role="status">正在加载在线公式排版。</p></header>')
        body = '<body class="' + _e(body_class) + '">' if body_class else '<body>'
        from importlib.resources import files
        position_script = files('latex_review').joinpath('reading_position.js').read_text(encoding='utf-8')
        math_scripts = self._math_scripts
        if 'live-view' in body_class.split():
            math_scripts = math_scripts.replace('/* deferred MathJax URL */', repr(_MATHJAX_URL))
        else:
            math_scripts += (f'<script async src="{_MATHJAX_URL}" onload="mathDependencyReady()" '
                             'onerror="mathDependencyFailed()"></script>')
        return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{self._style}{style}</style>{head}</head>{body}
{before_main}
<main>{self._content}{main_end}</main>
{after_main}<script>{position_script}</script>{scripts_before_math}{math_scripts}{scripts_after_math}
</body></html>'''

    def anchors(self) -> set[str]:
        """Return navigation anchors from the rendered review content."""
        if self._content is None:
            raise ValueError("导航锚点需要 render_preview 生成的预览结果")
        return set(re.findall(r'\bid="([^"]+)"', self._content))


def render_sentence_copy(raw: str | None, project: ParsedProject, side: str,
                         node_id: str | None, numbers: tuple[int, ...]) -> str:
    """Render a non-interactive sentence copy without duplicating navigation anchors."""
    if raw is None:
        return "该侧无内容"
    if (re.search(r"<[^>]+>|(?:javascript|data|vbscript)\s*:", raw, re.I) or
            _UNSAFE_MATH.search(raw) or
            any(match.group(1) not in _INLINE_SAFE and match.group(1) not in {"paragraph", "subparagraph"}
                and match.group(1) not in project.macros
                for match in re.finditer(r"\\([A-Za-z@]+)", raw))):
        return "此处暂无法预览"
    parent = project.by_id().get(node_id) if node_id else None
    if parent is None or not numbers:
        return "此处暂无法预览"
    children = [project.by_id()[child] for child in parent.review.child_ids]
    sentences = split_sentences(parent.review.raw_latex)
    rendered_parts = []
    for number in numbers:
        if number > len(sentences):
            return "此处暂无法预览"
        sentence = sentences[number - 1]
        contained = [child for child in children if parent.expanded_start + sentence.start <= child.expanded_start
                     and child.expanded_end <= parent.expanded_start + sentence.end]
        rendered_parts.append(_inline_html(sentence.text, project, side, contained, source=parent.review.source,
                                           base_start=parent.expanded_start + sentence.start))
    rendered = " ".join(rendered_parts)
    # 明细是正文的副本，导航锚点只保留在原文中。
    rendered = re.sub(r'\s+id="[^"]*"', "", rendered)
    # 明细本身是按钮，行内引用在这里保留文字但不嵌套交互链接。
    return re.sub(r"<a\b[^>]*>", "<span>", rendered).replace("</a>", "</span>").strip()


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _normalized_whitespace(value) -> str:
    """Normalize comparison text only; emitted markup remains untouched."""
    if type(value) is str:
        return ' '.join(value.split())
    return re.sub(r'\s+', ' ', value).strip()


def _anchor(side: str, node_id: str) -> str:
    return f"{side}-{node_id}"


def _reference_html(key: str, raw: str, project: ParsedProject, side: str, anchor: str = '') -> str:
    target = project.labels.get(key)
    if not target:
        number = project.numbering.labels.get(key)
        if number is not None and not raw.startswith(r"\pageref"):
            label = "(" + number + ")" if raw.startswith(r"\eqref") else number
            return f'<span class="external-ref" data-ref-key="{_e(key)}"{anchor}>{_e(label)}</span>'
        return f'<span class="unresolved-ref" data-ref-key="{_e(key)}"{anchor}>?? ({_e(key)})</span>'
    node = project.by_id()[target].review
    label = project.numbering.labels.get(key, project.numbering.nodes.get(target))
    if label is None:
        label = node.section_path[-1] if node.type in {'part', 'chapter', 'section', 'subsection', 'subsubsection'} and node.section_path else key
    elif raw.startswith(r'\eqref'):
        label = '(' + label + ')'
    elif raw.startswith(r'\autoref'):
        label = {'figure': 'Figure', 'table': 'Table', 'algorithm': 'Algorithm', 'equation': 'Equation', 'section': 'section',
                 'subsection': 'subsection', 'subsubsection': 'subsubsection', 'chapter': 'chapter', 'part': 'part'}.get(node.type, '') + ' ' + label
    # A source-only preview cannot infer page numbers.
    if raw.startswith(r'\pageref'):
        label = key
    return f'<a class="cross-ref" href="#{_e(_anchor(side, target))}" data-ref-key="{_e(key)}"{anchor}>{_e(label)}</a>'


def _number_prefix(node: ParsedNode, project: ParsedProject, name: str = '') -> str:
    number = project.numbering.nodes.get(node.review.id)
    return f'<span class="structure-number">{_e(name + number)}</span> ' if number else ''


def _citation_html(keys: tuple[str, ...], project: ParsedProject, side: str, anchor: str = "", author_only: bool = False) -> str:
    parts = []
    by_id = project.by_id()
    for key in keys:
        key = key.strip()
        target = project.labels.get(f"bib:{key}")
        label = key
        if target:
            item = by_id[target]
            parent = by_id.get(item.review.parent_id)
            siblings = [by_id[child] for child in parent.review.child_ids] if parent else []
            bibliography = [node for node in siblings if node.review.type == "bibliography_entry"]
            # 仅在手写文献列表的编号规则可确认时推导序号；BibTeX 顺序不是排版编号。
            if (parent and parent.review.raw_latex.startswith(r"\begin{thebibliography}") and
                    len(bibliography) == len(siblings) and
                    not re.search(r"\\(?:setcounter|renewcommand|item)(?![A-Za-z@])", parent.review.raw_latex) and
                    all(re.match(r"\\bibitem\s*\{", node.review.raw_latex) for node in bibliography)):
                label = str(bibliography.index(item) + 1)
            else:
                explicit = re.match(r"\\bibitem\[([0-9]+)\]\s*\{", item.review.raw_latex)
                if explicit:
                    label = explicit.group(1)
        if author_only:
            entry = project.bibliography.get(key)
            if entry and entry.author:
                authors = re.split(r"\s+and\s+", entry.author)
                names = [author.split(",", 1)[0].strip() if "," in author else author.strip().split()[-1]
                         for author in authors if author.strip()]
                label = " and ".join(names)
        if target:
            parts.append(f'<a href="#{_e(_anchor(side, target))}" data-cite-key="{_e(key)}">{_e(label)}</a>')
        elif len(keys) == 1:
            anchor += f' data-cite-key="{_e(key)}"'
            parts.append(_e(label))
        else:
            parts.append(f'<span data-cite-key="{_e(key)}">{_e(label)}</span>')
    content = ", ".join(parts)
    return f'<span class="citation"{anchor}>{content if author_only else "[" + content + "]"}</span>'


def _missing_bibliography(key: str, project: ParsedProject, side: str, source: SourceLocation) -> Diagnostic:
    handmade = f"bib:{key}" in project.labels
    return Diagnostic("bibliography_unsupported" if handmade else "bibliography_key_unresolved", "warning",
                      f"引用键 {key} 的手写文献格式未提供结构化元数据；已保留引用键" if handmade else
                      f"引用键 {key} 无法解析文献元数据；已保留引用键",
                      source_old=source if side == "old" else None,
                      source_new=source if side == "new" else None)


def _math(raw: str, display: bool, fallback_url: str | None = None) -> str:
    if _UNSAFE_MATH.search(raw):
        return '<span class="preview-unavailable">此处暂无法预览</span>'
    if raw.startswith("\\begin"):
        expression = raw
    elif raw.startswith("\\[") and raw.endswith("\\]"):
        expression = raw[2:-2]
    elif raw.startswith("\\(") and raw.endswith("\\)"):
        expression = raw[2:-2]
    elif raw.startswith("$$") and raw.endswith("$$"):
        expression = raw[2:-2]
    elif raw.startswith("$") and raw.endswith("$"):
        expression = raw[1:-1]
    else:
        expression = raw
    # 两侧可能复用相同标签；页面中的交叉引用由结构层处理，避免 MathJax 重复登记。
    expression = re.sub(r"\\label\s*\{[^{}]*\}", "", expression)
    tag = "div" if display else "span"
    fallback = f' data-fallback-src="{_e(fallback_url)}"' if fallback_url else ""
    return f'<{tag} class="math-tex" data-annotation-math-source="{_e(expression)}" data-display="{str(display).lower()}"{fallback}>{_e(expression)}</{tag}>'


def _math_preview(raw: str, project: ParsedProject, side: str, source: SourceLocation,
                  diagnostics: list[Diagnostic], display: bool, fallback_url: str | None = None) -> str:
    expanded = raw
    unavailable = False
    if project.macros:
        pieces = []
        cursor = 0
        for match in re.finditer(r"\\([A-Za-z@]+)", raw):
            if match.start() < cursor or match.group(1) not in project.macros:
                continue
            pieces.append(raw[cursor:match.start()])
            replacement, end, problem = expand_call(raw, match.start(), match.group(1), project.macros)
            if project.macros[match.group(1)].strategy == "raw":
                unavailable = True
            if problem:
                unavailable = True
                diagnostics.append(Diagnostic("preview_macro_fallback", "warning",
                                              f"\\{match.group(1)}：{problem}；已显示占位",
                                              source_old=source if side == "old" else None,
                                              source_new=source if side == "new" else None))
            pieces.append(replacement)
            cursor = end
        if pieces:
            pieces.append(raw[cursor:])
            expanded = "".join(pieces)
    if unavailable:
        return f'<span class="preview-unavailable" data-annotation-latex="{_e(raw)}">此处暂无法预览</span>'
    if _UNSAFE_MATH.search(expanded):
        diagnostics.append(Diagnostic("preview_unsafe_math", "warning", "公式包含被禁止的命令，已显示占位",
                                      source_old=source if side == "old" else None,
                                      source_new=source if side == "new" else None))
    rendered = _math(expanded, display, fallback_url)
    rendered = rendered.replace(' class=', f' data-annotation-latex="{_e(raw)}" class=', 1)
    if expanded != raw:
        return f'<span class="macro-placeholder">{rendered}</span>'
    return rendered


@dataclass(frozen=True, slots=True)
class _InlineNode:
    # Do not retain a TeX context (document, command classes, parent links)
    # for every cached sentence. References are resolved against each project.
    name: str
    children: tuple
    raw: str
    unknown: bool


def _inline_node(node):
    # plasTeX can emit a Text subclass (with document links) for each
    # character. Coalesce only adjacent text, keeping command boundaries.
    name = str.__str__(str(getattr(node, 'nodeName', '')))
    raw = ''
    if name in CITATION_COMMANDS or name in REFERENCE_COMMANDS or name in ('math', 'displaymath'):
        raw = str.__str__(str(getattr(node, 'preview_raw', None) or getattr(node, 'source', '')))
    children, text = [], []
    for child in getattr(node, 'childNodes', ()):
        if getattr(child, 'nodeName', '') == '#text':
            text.append(str(child))
            continue
        if text:
            children.append(_InlineNode('#text', (), ''.join(text), False))
            text.clear()
        children.append(_inline_node(child))
    if text:
        children.append(_InlineNode('#text', (), ''.join(text), False))
    return _InlineNode(name, tuple(children), raw, type(node).__module__ == 'plasTeX.Context')


_DOM_CACHE = OrderedDict()
_DOM_LOCK = Lock()
_DOM_BYTES = 0
_DOM_MAX_BYTES = 12 * 1024 * 1024


def release_dom_cache():
    global _DOM_BYTES
    with _DOM_LOCK:
        _DOM_CACHE.clear()
        _DOM_BYTES = 0


def _node_size(node):
    return (getsizeof(node) + getsizeof(node.name) + getsizeof(node.raw) + getsizeof(node.children)
            + sum(_node_size(child) for child in node.children))


def _parse_dom(raw: str):
    global _DOM_BYTES
    if len(raw) > 4096:
        return _parse_fragment(raw)
    with _DOM_LOCK:
        if raw in _DOM_CACHE:
            _DOM_CACHE.move_to_end(raw)
            return _DOM_CACHE[raw][0]
    value = _parse_fragment(raw)
    size = getsizeof(raw) + _node_size(value)
    with _DOM_LOCK:
        if raw not in _DOM_CACHE and size <= _DOM_MAX_BYTES:
            _DOM_CACHE[raw] = value, size
            _DOM_BYTES += size
            while len(_DOM_CACHE) > 2048 or _DOM_BYTES > _DOM_MAX_BYTES:
                _DOM_BYTES -= _DOM_CACHE.popitem(last=False)[1][1]
    return value


def _parse_fragment(raw: str):
    # 正文解析只接收公式占位；公式原文由数学预览规则处理。
    formulas = []
    pieces = []
    cursor = index = 0
    mask = _masked(raw)
    while index < len(raw):
        opening = next((value for value in (r"\(", r"\[", "$$", "$")
                        if mask.startswith(value, index)), None)
        if opening:
            closing = {r"\(": r"\)", r"\[": r"\]"}.get(opening, opening)
            end = _math_end(mask, index, opening, closing)
            if end:
                pieces.extend((raw[cursor:index], opening + "x" + closing))
                formulas.append(raw[index:end])
                cursor = index = end
                continue
        index += 2 if mask[index] == "\\" else 1
    pieces.append(raw[cursor:])
    raw = "".join(pieces)
    if any(match.group(1) not in _INLINE_SAFE for match in re.finditer(r"\\([A-Za-z@]+)", raw)):
        raise ValueError("片段含未允许的宏，已显示占位")
    tex = TeX()
    # 片段没有论文的导言区；仅注册预览所需的字面参数，不加载论文包或执行宏。
    for name in CITATION_COMMANDS:
        tex.ownerDocument.context.addGlobal(name, type(name, (Command,), {
            "args": "* [ prenote:str ] [ postnote:str ] keys:str",
        }))
    for name in REFERENCE_COMMANDS:
        tex.ownerDocument.context.addGlobal(name, type(name, (Command,), {"args": "* key:str"}))
    tex.ownerDocument.context.addGlobal("sep", type("sep", (Command,), {"args": ""}))
    for name in ("vfill", "footnotesize", "arraybackslash", "newpage", "clearpage", "small",
                 "large", "Large", "LARGE", "sffamily", "bfseries", "hfill", "noindent", "hrule", "smallskip",
                 "medskip", "bigskip"):
        tex.ownerDocument.context.addGlobal(name, type(name, (Command,), {"args": ""}))
    tex.ownerDocument.context.addGlobal("color", type("color", (Command,), {"args": "name:str"}))
    tex.ownerDocument.context.addGlobal("vspace", type("vspace", (Command,), {"args": "length:str"}))
    tex.ownerDocument.context.addGlobal("bibliographystyle", type("bibliographystyle", (Command,), {"args": "style:str"}))
    tex.input("\\begin{document}\n" + raw + "\n\\end{document}")
    with _quiet_plastex() as quiet:
        document = tex.parse()
    if quiet.errors:
        raise ValueError(quiet.errors[0])
    math_nodes = iter(formulas)
    def restore(node):
        if getattr(node, "nodeName", "") in {"math", "displaymath"}:
            node.preview_raw = next(math_nodes, "")
            return
        for child in getattr(node, "childNodes", ()):
            restore(child)
    restore(document)
    root = next((child for child in document.childNodes if getattr(child, "nodeName", "") == "document"), document)
    return _inline_node(root)


def _dom_html(node: _InlineNode, project: ParsedProject, side: str, inline: list[ParsedNode], cursors: dict[str, int],
              diagnostics: list[Diagnostic], source: SourceLocation | None) -> str:
    name = node.name
    if name == "#text":
        return _e(node.raw)
    if name in {"&", "%", "_", "#", "$"}:
        return _e(name)
    if name == "sep":
        return " · "
    if name in {"label", "centering", "noindent", "vfill", "footnotesize", "arraybackslash",
                "bibliographystyle", "newpage", "clearpage", "hrule", "smallskip", "medskip", "bigskip",
                "vspace", "color"}:
        return ""
    if name == "hfill":
        return " "
    if name in {"quad", "qquad"}:
        return "  " if name == "qquad" else " "
    if name in {*CITATION_COMMANDS, *REFERENCE_COMMANDS, "math", "displaymath"}:
        kind = "citation" if name in CITATION_COMMANDS else "reference" if name in REFERENCE_COMMANDS else "inline_math"
        candidates = [item for item in inline if item.review.type == kind]
        index = cursors.get(kind, 0)
        item = candidates[index] if index < len(candidates) else None
        cursors[kind] = index + 1
        raw = item.review.raw_latex if item else node.raw
        anchor = f' id="{_e(_anchor(side, item.review.id))}" data-node-id="{_e(item.review.id)}"' if item else ""
        if kind == "inline_math":
            return f"<span{anchor}>{_math_preview(raw, project, side, item.review.source if item else SourceLocation(None, None, None, confidence=0, uncertainty_reason='公式来源不确定'), diagnostics, False)}</span>"
        if item:
            keys = item.citations if kind == "citation" else item.references
        else:
            command = re.match(r"\\[A-Za-z@]+", raw)
            argument = _argument(_masked(raw), command.end()) if command else None
            keys = tuple(part.strip() for part in argument[1].split(",")) if argument else ()
        if kind == "citation":
            location = item.review.source if item else source or SourceLocation(
                None, None, None, confidence=0, uncertainty_reason="引用来源不确定")
            for key in keys:
                if key not in project.bibliography:
                    diagnostic = _missing_bibliography(key, project, side, location)
                    if diagnostic not in diagnostics:
                        diagnostics.append(diagnostic)
            return _citation_html(tuple(keys), project, side, anchor, name == "citeauthor")
        key = keys[0].strip() if keys else ""
        return _reference_html(key, raw, project, side, anchor)
    if node.unknown:
        return '<span class="preview-unavailable">此处暂无法预览</span>'
    children = "".join(_dom_html(child, project, side, inline, cursors, diagnostics, source)
                       for child in node.children)
    if name in {"#document", "document", "par", "bgroup", "group"}:
        return children
    if name in {"textbf", "bf"}:
        return f"<strong>{children}</strong>"
    if name == "bfseries":
        return children
    if name in {"textit", "emph", "itshape", "it"}:
        return f"<em>{children}</em>"
    if name in {"texttt", "tt"}:
        return f"<code>{children}</code>"
    if name in {"small", "large", "Large", "LARGE", "sffamily"}:
        return children
    if name == "underline":
        return f"<u>{children}</u>"
    if name in {"footnote"}:
        return f'<small class="footnote">{children}</small>'
    if name in {"newline", "linebreak"}:
        return "<br>"
    if name == "url":
        return f"<code>{children}</code>"
    return children


def _literal_inline_html(raw: str) -> str | None:
    """Render only unambiguous literal ASCII, preserving plasTeX's padding.

    TeX syntax, typography shortcuts and non-ASCII/control characters retain the
    existing parser. This avoids constructing a whole TeX context per plain
    prose/sentence fragment without changing formula/macro or anchor handling.
    """
    if ('\\' in raw or re.search(r"[{}$%&#_^~`]|[^\x20-\x7e\t\r\n]", raw)
            or '--' in raw or "''" in raw):
        return None
    text = ' '.join(raw.split())
    return ' ' + _e(text) + ' ' if text else ''


def _tex_or_pdf(raw: str, start: int) -> tuple[str, int] | None:
    """Return the typeset argument and the end of the PDF bookmark."""
    if not raw.startswith(r"\texorpdfstring{", start):
        return None
    mask = _masked(raw)
    first = _argument(mask, start + len(r"\texorpdfstring"))
    bookmark = _argument(mask, first[0]) if first else None
    if first and bookmark:
        return raw[first[2]:first[0] - 1], bookmark[0]
    return None


def _inline_html(raw: str, project: ParsedProject, side: str, inline: list[ParsedNode] | None = None,
                 diagnostics: list[Diagnostic] | None = None, source: SourceLocation | None = None,
                 base_start: int | None = None) -> str:
    inline = inline or []
    if not inline:
        # A protected translation token contains both arguments and no child nodes.
        title = _tex_or_pdf(raw, 0)
        if title and title[1] == len(raw):
            return _inline_html(title[0], project, side, diagnostics=diagnostics, source=source)
        literal = _literal_inline_html(raw)
        if literal is not None:
            return literal
        # Translation units do not carry structure children. Render math atoms
        # before expanding text macros so a source macro inside ``$...$`` stays
        # part of one formula.
        mask = _masked(raw)
        cursor = index = 0
        math_parts = []
        while index < len(raw):
            opening = next((value for value in (r"\(", r"\[", "$$", "$")
                            if mask.startswith(value, index)), None)
            if opening:
                closing = {r"\(": r"\)", r"\[": r"\]"}.get(opening, opening)
                end = _math_end(mask, index, opening, closing)
                if end:
                    math_parts.append(_inline_html(raw[cursor:index], project, side, [], diagnostics, source))
                    location = source or SourceLocation(None, None, None, confidence=0,
                                                        uncertainty_reason="公式来源不确定")
                    math_parts.append(_math_preview(raw[index:end], project, side, location,
                                                    diagnostics if diagnostics is not None else [],
                                                    opening in {r"\[", "$$"}))
                    cursor = index = end
                    continue
            index += 2 if mask[index] == "\\" else 1
        if math_parts:
            math_parts.append(_inline_html(raw[cursor:], project, side, [], diagnostics, source))
            return "".join(math_parts)
    heading = re.match(r"^(\s*)\\(?:paragraph|subparagraph)\*?\s*\{([^{}]*)\}", raw)
    if heading:
        remainder = heading.end()
        suffix = [child for child in inline if base_start is not None and child.expanded_start >= base_start + remainder]
        return (_e(heading.group(1)) + f'<strong>{_e(heading.group(2))}</strong> '
                + _inline_html(raw[remainder:], project, side, suffix, diagnostics, source,
                               None if base_start is None else base_start + remainder))
    if any(item.review.type == "fallback" for item in inline):
        # 对未知宏分段，使 plasTeX 的宽松解析不会吞掉其参数。
        pieces = []
        cursor = 0
        for item in sorted((node for node in inline if node.review.type == "fallback"), key=lambda node: node.expanded_start):
            relative = item.expanded_start - base_start if base_start is not None else raw.find(item.review.raw_latex, cursor)
            if relative < cursor:
                continue
            prefix = [child for child in inline if child.review.type != "fallback" and
                      (base_start is None or base_start + cursor <= child.expanded_start < base_start + relative)]
            pieces.append(_inline_html(raw[cursor:relative], project, side, prefix, diagnostics, source,
                                       None if base_start is None else base_start + cursor))
            anchor = f'id="{_e(_anchor(side, item.review.id))}" data-node-id="{_e(item.review.id)}"'
            cursor = relative + len(item.review.raw_latex)
            # The parser owns only the first group. Consume the PDF bookmark
            # in the preview without changing the source span or node ID.
            title = _tex_or_pdf(raw, relative)
            if title:
                value, cursor = title
                content = _inline_html(value, project, side, diagnostics=diagnostics, source=source)
                pieces.append(f'<span {anchor}>{content}</span>')
                continue
            pieces.append(f'<span class="preview-unavailable" {anchor}>此处暂无法预览</span>')
        suffix = [child for child in inline if child.review.type != "fallback" and
                  (base_start is None or child.expanded_start >= base_start + cursor)]
        pieces.append(_inline_html(raw[cursor:], project, side, suffix, diagnostics, source,
                                   None if base_start is None else base_start + cursor))
        return "".join(pieces)
    sites = sorted((item for item in inline if item.review.type in {"citation", "reference"}),
                   key=lambda item: item.expanded_start)
    if sites:
        pieces = []
        cursor = 0
        for item in sites:
            relative = item.expanded_start - base_start if base_start is not None else raw.find(item.review.raw_latex, cursor)
            if relative < cursor or relative + len(item.review.raw_latex) > len(raw):
                continue
            prefix = [child for child in inline if child.review.type not in {"citation", "reference"} and
                      (base_start is None or base_start + cursor <= child.expanded_start < base_start + relative)]
            pieces.append(_inline_html(raw[cursor:relative], project, side, prefix, diagnostics, source,
                                       None if base_start is None else base_start + cursor))
            anchor = f' id="{_e(_anchor(side, item.review.id))}" data-node-id="{_e(item.review.id)}"'
            if item.review.type == "citation":
                for key in item.citations:
                    if key not in project.bibliography and diagnostics is not None:
                        diagnostic = _missing_bibliography(key, project, side, item.review.source)
                        if diagnostic not in diagnostics:
                            diagnostics.append(diagnostic)
                pieces.append(_citation_html(item.citations, project, side, anchor, bool(re.match(r"\\citeauthor(?![A-Za-z@])", item.review.raw_latex))))
            else:
                key = item.references[0] if item.references else ""
                pieces.append(_reference_html(key, item.review.raw_latex, project, side, anchor))
            cursor = relative + len(item.review.raw_latex)
        suffix = [child for child in inline if child.review.type not in {"citation", "reference"} and
                  (base_start is None or child.expanded_start >= base_start + cursor)]
        pieces.append(_inline_html(raw[cursor:], project, side, suffix, diagnostics, source,
                                   None if base_start is None else base_start + cursor))
        return "".join(pieces)
    macro_math = [item for item in inline if item.review.type == "inline_math" and
                  any(match.group(1) in project.macros for match in re.finditer(r"\\([A-Za-z@]+)", item.review.raw_latex))]
    if macro_math and base_start is not None:
        pieces = []
        cursor = 0
        for item in macro_math:
            start = item.expanded_start - base_start
            prefix = [child for child in inline if child.expanded_start >= base_start + cursor and
                      child.expanded_end <= base_start + start]
            pieces.append(_inline_html(raw[cursor:start], project, side, prefix, diagnostics, source, base_start + cursor))
            anchor = _anchor(side, item.review.id)
            pieces.append(f'<span id="{_e(anchor)}" data-node-id="{_e(item.review.id)}">'
                          + _math_preview(item.review.raw_latex, project, side, item.review.source,
                                          diagnostics if diagnostics is not None else [], False) + "</span>")
            cursor = item.expanded_end - base_start
        suffix = [child for child in inline if child.expanded_start >= base_start + cursor]
        pieces.append(_inline_html(raw[cursor:], project, side, suffix, diagnostics, source, base_start + cursor))
        return "".join(pieces)
    if project.macros:
        mask = _masked(raw)
        if any(match.group(1) in project.macros for match in re.finditer(r"\\([A-Za-z@]+)", mask)):
            pieces = []
            consumed = 0
            search_at = 0
            while (found := re.search(r"\\([A-Za-z@]+)", mask[search_at:])) is not None:
                start = search_at + found.start()
                name = found.group(1)
                if name not in project.macros:
                    search_at = start + len(name) + 1
                    continue
                prefix_nodes = [child for child in inline if base_start is not None and
                                base_start + consumed <= child.expanded_start < base_start + start]
                pieces.append(_inline_html(raw[consumed:start], project, side, prefix_nodes, diagnostics, source,
                                           None if base_start is None else base_start + consumed))
                rendered, end, problem = expand_call(raw, start, name, project.macros)
                if problem and diagnostics is not None:
                    location = source or SourceLocation(None, None, None, confidence=0, uncertainty_reason="宏调用位置不确定")
                    diagnostics.append(Diagnostic("preview_macro_fallback", "warning", f"\\{name}：{problem}；已显示占位",
                                                  source_old=location if side == "old" else None,
                                                  source_new=location if side == "new" else None))
                if problem or project.macros[name].strategy == "raw":
                    content = "此处暂无法预览"
                else:
                    rendered = re.sub(r"\\hrule\s+height\s+[^\s{}]+", "", rendered)
                    content = _inline_html(rendered, project, side, diagnostics=diagnostics, source=source)
                pieces.append(f'<span class="macro-placeholder">{content}</span>')
                consumed = end
                search_at = end
            suffix_nodes = [child for child in inline if base_start is not None and child.expanded_start >= base_start + consumed]
            pieces.append(_inline_html(raw[consumed:], project, side, suffix_nodes, diagnostics, source,
                                       None if base_start is None else base_start + consumed))
            return "".join(pieces)
    try:
        dom = _parse_dom(raw)
        if diagnostics is not None:
            unknown = set()
            def collect(node: _InlineNode) -> None:
                if node.unknown:
                    name = node.name
                    if name not in _INLINE_SAFE and re.search(r"\\" + re.escape(name) + r"(?![A-Za-z@])", raw):
                        unknown.add(name)
                for child in node.children:
                    collect(child)
            collect(dom)
            for name in sorted(unknown):
                location = source or SourceLocation(None, None, None, confidence=0, uncertainty_reason="预览片段无法定位")
                diagnostics.append(Diagnostic("preview_unknown_macro", "warning", f"预览无法解释宏 \\{name}；已显示占位",
                                              source_old=location if side == "old" else None,
                                              source_new=location if side == "new" else None))
        return _dom_html(dom, project, side, inline, {}, diagnostics if diagnostics is not None else [], source)
    except Exception as exc:
        if diagnostics is not None and raw.strip():
            location = source or SourceLocation(None, None, None, confidence=0, uncertainty_reason="预览片段无法定位")
            diagnostics.append(Diagnostic("preview_fallback", "warning", f"plasTeX 预览片段解析失败，已显示占位：{exc}",
                                          source_old=location if side == "old" else None,
                                          source_new=location if side == "new" else None))
        return '<span class="preview-unavailable">此处暂无法预览</span>'


def _caption(raw: str) -> tuple[str, int] | None:
    mask = _masked(raw)
    command = re.search(r"\\caption(?![A-Za-z@])", mask)
    argument = _argument(mask, command.end()) if command else None
    return None if argument is None else (raw[argument[2]:argument[0] - 1], argument[2])


def _embedded_fallbacks(node: ParsedNode, children: list[ParsedNode], project: ParsedProject,
                        side: str, diagnostics: list[Diagnostic]) -> str:
    parts = []
    raw = node.review.raw_latex
    for child in children:
        if child.review.type != "fallback":
            continue
        cmd = child.review.raw_latex
        anchor = f'id="{_e(_anchor(side, child.review.id))}" data-node-id="{_e(child.review.id)}"'
        start = child.expanded_start - node.expanded_start
        if cmd == r"\addlinespace" or (cmd == r"\arraystretch" and
                re.search(r"\\renewcommand\s*\{\s*$", raw[:start])):
            parts.append(f'<span {anchor}></span>')
            continue
        if cmd in {r"\captionof{figure}", r"\captionof{table}"}:
            arg = _argument(_masked(raw), start + len(cmd))
            if arg:
                caption = _inline_html(raw[arg[2]:arg[0] - 1], project, side,
                                       diagnostics=diagnostics, source=node.review.source)
                number = project.numbering.captions.get(child.expanded_start)
                if number:
                    label = "Figure " if cmd == r"\captionof{figure}" else "Table "
                    caption = f'<span class="structure-number">{_e(label + number)}</span>{caption}'
                if cmd == r"\captionof{figure}":
                    parts.append(f'<figcaption {anchor}>{caption}</figcaption>')
                else:
                    parts.append(f'<p class="table-caption" {anchor}>{caption}</p>')
                continue
        parts.append(f'<p class="node-warning" {anchor}>此处暂无法预览</p>')
    return "".join(parts)


def _table_cell_html(cell: str, project: ParsedProject, side: str, diagnostics: list[Diagnostic],
                     source: SourceLocation) -> str:
    box = re.match(r"\s*\\makebox(?![A-Za-z@])", cell)
    if box:
        arg = _argument(_masked(cell), box.end())
        if arg and not cell[arg[0]:].strip():
            return _table_cell_html(arg[1], project, side, diagnostics, source)
    stacked = re.fullmatch(r"\s*\\(?:makecell|shortstack)(?:\[[^\]]*\])?\s*\{(.*)\}\s*", cell, re.S)
    if stacked:
        return "<br>".join(_table_cell_html(part, project, side, diagnostics, source)
                             for part in stacked.group(1).split(r"\\"))
    mask = _masked(cell)
    command = re.compile(r"\\(?:" + "|".join(CITATION_COMMANDS) + r")(?![A-Za-z@])")
    depth = 0
    index = 0
    while index < len(mask):
        if mask[index] == "\\":
            match = command.match(mask, index) if depth == 0 else None
            if match:
                argument = _argument(mask, match.end())
                if argument:
                    keys = tuple(part.strip() for part in argument[1].split(",") if part.strip())
                    diagnostics.extend(_missing_bibliography(key, project, side, source)
                                       for key in keys if key not in project.bibliography)
                    return (_inline_html(cell[:index], project, side, diagnostics=diagnostics, source=source)
                            + _citation_html(keys, project, side)
                            + _table_cell_html(cell[argument[0]:], project, side, diagnostics, source))
            index += 2 if index + 1 < len(mask) else 1
            continue
        if mask[index] == "{":
            depth += 1
        elif mask[index] == "}" and depth:
            depth -= 1
        index += 1
    return _inline_html(cell, project, side, diagnostics=diagnostics, source=source)


def _table_preview(node: ParsedNode, project: ParsedProject, side: str,
                   diagnostics: list[Diagnostic]) -> str | None:
    """宽松显示表体；精确单元格比较另由 parse_table 处理。"""
    tables = display_tables(node.review.raw_latex)
    if not tables:
        diagnostics.append(Diagnostic("preview_table_fallback", "warning",
                                      "表格预览无法提取表体；已显示占位",
                                      source_old=node.review.source if side == "old" else None,
                                      source_new=node.review.source if side == "new" else None))
        return None
    rendered = []
    for table_index, table in enumerate(tables, 1):
        rows = []
        occupied = {}
        for row_index, row in enumerate(table, 1):
            column = 1
            cells = []
            for cell in row:
                columns = range(column, column + cell.colspan)
                covered = [occupied.get(index, 0) >= row_index for index in columns]
                if any(covered):
                    if not all(covered) or cell.text or cell.rowspan > 1:
                        diagnostics.append(Diagnostic(
                            "preview_table_span_conflict", "warning",
                            "表格跨行跨列占用冲突；已保留表格源码",
                            source_old=node.review.source if side == "old" else None,
                            source_new=node.review.source if side == "new" else None))
                        return '<pre class="table-source-fallback">' + _e(node.review.raw_latex) + '</pre>'
                    column += cell.colspan
                    continue
                if cell.rowspan > 1:
                    for index in columns:
                        occupied[index] = row_index + cell.rowspan - 1
                attrs = (f' data-row="{row_index}" data-column="{column}" data-table-index="{table_index}"'
                         f' data-annotation-subunit="{"header" if row_index == 1 else "cell"}"'
                         + (f' colspan="{cell.colspan}"' if cell.colspan > 1 else "")
                         + (f' rowspan="{cell.rowspan}"' if cell.rowspan > 1 else ""))
                cells.append(f'<td{attrs}>{_table_cell_html(cell.text, project, side, diagnostics, node.review.source)}</td>')
                column += cell.colspan
            rows.append(f"<tr>{''.join(cells)}</tr>")
        rendered.append('<table class="table-preview"><tbody>' + "".join(rows) + "</tbody></table>")
    return "".join(rendered)


def _cas_metadata(node: ParsedNode, project: ParsedProject, side: str, diagnostics: list[Diagnostic]) -> str:
    raw = _masked(node.review.raw_latex)
    command = re.match(r"\\([A-Za-z@]+)", raw)
    if not command:
        return ""
    name = command.group(1)

    def inline(value, owner=node):
        return _inline_html(value, project, side, diagnostics=diagnostics, source=owner.review.source).strip()

    if name == "printcredits":
        author = ""
        entries = []
        for item in project.nodes:
            if item.expanded_start >= node.expanded_start:
                break
            if item.review.type != "metadata":
                continue
            text = _masked(item.review.raw_latex)
            field = re.match(r"\\(author|credit)\b", text)
            arg = _argument(text, field.end()) if field else None
            if arg:
                if field.group(1) == "author":
                    author = inline(arg[1], item)
                else:
                    entries.append(f"<p><strong>{author}</strong> — {inline(arg[1], item)}</p>")
        return "<h3>CRediT authorship contribution statement</h3>" + "".join(entries) if entries else ""
    if name == "cormark":
        return "<sup>*</sup>"
    if name not in {"author", "ead", "affiliation", "tnotetext", "cortext"}:
        return ""
    arg = _argument(raw, command.end())
    if not arg:
        return ""
    value = arg[1]
    mark = re.match(r"\s*\[([^\]]*)\]", raw[command.end():])
    index = f"<sup>{_e(mark.group(1))}</sup>" if mark else ""
    if name == "author":
        return f"<strong>{inline(value)}</strong>{index}"
    if name == "ead":
        return f'<small class="author-email">{_e(value)}</small>'
    if name == "affiliation":
        fields = re.split(r",\s*(?=[a-zA-Z]+\s*=)", value)
        address = ", ".join(inline(re.sub(r"^\s*[a-zA-Z]+\s*=\s*", "", part)) for part in fields)
        return f"<small>{index} {address}</small>"
    return "<small>" + ("<sup>*</sup> " if name == "cortext" else "") + inline(value) + "</small>"


_ALGORITHM_STEP = re.compile(
    r"\\(Require|Ensure|Statex|State|Return|While|EndWhile|Loop|EndLoop|For|EndFor|If|ElsIf|Else|EndIf)(?![A-Za-z@])", re.I)


def _algorithm_html(node: ParsedNode, project: ParsedProject, side: str, diagnostics: list[Diagnostic]) -> str:
    raw = _masked(node.review.raw_latex)
    algorithm = re.search(r"\\begin\{algorithmic\}(?:\[[^\]]*\])?(.*?)\\end\{algorithmic\}", raw, re.S)
    body = algorithm.group(1).strip() if algorithm else ""
    if not _ALGORITHM_STEP.match(body):
        diagnostics.append(Diagnostic("preview_fallback", "warning", "无法解析算法步骤，已保留源码",
                                      source_old=node.review.source if side == "old" else None,
                                      source_new=node.review.source if side == "new" else None))
        return f'<pre class="algorithm-source">{_e(node.review.raw_latex)}</pre>'
    caption = _caption(raw)
    title = _inline_html(caption[0], project, side, diagnostics=diagnostics, source=node.review.source) if caption else ""
    heading = _number_prefix(node, project, "Algorithm ") or "Algorithm "
    labels = {"require": "Input", "ensure": "Output", "return": "Return", "while": "while", "for": "for",
              "loop": "loop", "endloop": "end loop",
              "endwhile": "end while", "endfor": "end for", "if": "if", "elsif": "else if", "else": "else", "endif": "end if"}
    steps = []
    depth = number = 0
    matches = list(_ALGORITHM_STEP.finditer(body))
    for index, match in enumerate(matches):
        name = match.group(1).lower()
        text = body[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(body)].strip()
        if name == "state" and not text:  # \State \Return ...
            continue
        if name in {"endloop", "endwhile", "endfor", "endif", "else", "elsif"}:
            depth = max(0, depth - 1)
        if name in {"require", "ensure", "statex"}:
            attrs = 'class="algorithm-note"'
        else:
            number += 1
            attrs = f'value="{number}"'
        label = f"<strong>{labels[name]}</strong> " if name in labels else ""
        content = _inline_html(text, project, side, diagnostics=diagnostics, source=node.review.source)
        steps.append(f'<li {attrs} style="padding-inline-start:{depth * 1.25:g}em">{label}{content}</li>')
        if name in {"loop", "while", "for", "if", "else", "elsif"}:
            depth += 1
    return f'<strong>{heading}{title}</strong><ol>{"".join(steps)}</ol>'


def _body(node: ParsedNode, project: ParsedProject, side: str, by_id: dict[str, ParsedNode], diagnostics: list[Diagnostic],
          figure_assets: Mapping[tuple[str, str], str] | None = None,
          sentence_highlights: Mapping[tuple[str, str], frozenset[int]] | None = None) -> str:
    kind = node.review.type
    children = [by_id[child] for child in node.review.child_ids]
    if kind in {"title", "part", "chapter", "section", "subsection", "subsubsection"}:
        arg = _argument(_masked(node.review.raw_latex), len(re.match(r"\\[A-Za-z@]+", node.review.raw_latex).group()))
        title = node.review.raw_latex[arg[2]:arg[0] - 1] if arg else node.review.plain_text or ""
        title_children = [child for child in children if child.expanded_end <= node.expanded_end]
        depth = {"title": 1, "part": 1, "chapter": 1, "section": 2, "subsection": 3, "subsubsection": 4}[kind]
        title_html = _inline_html(title, project, side, title_children, diagnostics, node.review.source,
                                  node.expanded_start + arg[2] if arg else None)
        heading = f"<h{depth}>{_number_prefix(node, project)}{title_html}</h{depth}>"
        return heading + "".join(
            _render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights)
            for child in children if child.review.type != "fallback" or child.expanded_end > node.expanded_end)
    if kind == "paragraph":
        changed = (sentence_highlights or {}).get((side, node.review.id))
        if changed is not None:
            pieces, original_pieces = [], []
            cursor = 0
            raw = node.review.raw_latex
            for number, sentence in enumerate(split_sentences(raw), 1):
                gap = _e(_without_comments(raw[cursor:sentence.start])[0])
                pieces.append(gap)
                original_pieces.append(gap)
                contained = [child for child in children if node.expanded_start + sentence.start <= child.expanded_start
                             and child.expanded_end <= node.expanded_start + sentence.end]
                # Preserve source gaps; plasTeX adds padding around each fragment.
                body = _inline_html(sentence.text, project, side, contained, diagnostics, node.review.source,
                                    node.expanded_start + sentence.start).strip()
                sentence_id = f"{side}-{node.review.id}-sentence-{number}"
                sentence_class = "review-sentence sentence-changed" if number in changed else "review-sentence"
                pieces.append(f'<span class="{sentence_class}" id="{_e(sentence_id)}">{body}</span>')
                original_pieces.append(body)
                cursor = sentence.end
            suffix = _e(_without_comments(raw[cursor:])[0])
            pieces.append(suffix)
            original_pieces.append(suffix)
            canonical = _inline_html(raw, project, side, children, diagnostics, node.review.source, node.expanded_start)
            # Sentence fragments can change plasTeX context or inline-node matching.
            # Keep the canonical rendering when marking sentences would change it.
            if _normalized_whitespace(''.join(original_pieces)) != _normalized_whitespace(canonical):
                return f'<p>{canonical}</p>'
            return f'<p>{"".join(pieces)}</p>'
        return f'<p>{_inline_html(node.review.raw_latex, project, side, children, diagnostics, node.review.source, node.expanded_start)}</p>'
    if kind == "equation":
        arrays = "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights)
                         for child in children if child.review.type == "math_array")
        fallback_url = (figure_assets or {}).get((side, node.review.id))
        raw = project.numbering.equations.get(node.review.id, node.review.raw_latex)
        rendered = _math_preview(raw, project, side, node.review.source, diagnostics, True, fallback_url)
        # Annotation selectors always use the unmodified source.
        rendered = rendered.replace('data-annotation-latex="' + _e(raw) + '"',
                                    'data-annotation-latex="' + _e(node.review.raw_latex) + '"')
        return rendered + arrays
    if kind == "math_array":
        return ""  # 已由父公式预览，保留独立来源锚点。
    if kind == "frontmatter":
        return "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children)
    if kind in {"abstract", "keywords"}:
        title = "摘要" if kind == "abstract" else "关键词"
        return f"<h3>{title}</h3>" + "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children)
    if kind == "metadata":
        return _cas_metadata(node, project, side, diagnostics) if project.document_class == "cas-sc" else ""
    if kind == "algorithm":
        return _algorithm_html(node, project, side, diagnostics)
    if kind == "list":
        tag = "ol" if node.review.raw_latex.startswith("\\begin{enumerate}") else "ul"
        return f"<{tag}>" + "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children) + f"</{tag}>"
    if kind == "list_item":
        body = re.sub(r"^\\item(?:\[[^\]]*\])?", "", node.review.raw_latex, count=1)
        if children:
            return "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children)
        return _inline_html(body, project, side, diagnostics=diagnostics, source=node.review.source)
    if kind == "theorem":
        name = re.match(r"\\begin\{([^{}]+)\}", node.review.raw_latex)
        title = name.group(1) if name else "定理"
        return f'<p class="theorem-title">{_e(title)} {_number_prefix(node, project)}</p>' + "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children)
    if kind == "figure":
        caption = _caption(node.review.raw_latex)
        assets = (figure_assets or {}).get((side, node.review.id))
        if assets is None:
            assets = "".join(f'<p class="asset">图资源：{_e(asset)}</p>' for asset in node.assets)
        missing = ('<p class="preview-unavailable">此处暂无法预览</p>' if any(
            diag.code in {"missing_dependency", "dependency_outside_root"} for diag in node.diagnostics) else "")
        caption_children = [child for child in children if child.review.type != "fallback"]
        caption_html = ""
        if caption:
            caption_html = _inline_html(caption[0], project, side, caption_children, diagnostics,
                                        node.review.source, node.expanded_start + caption[1])
            if (side, node.review.id) in (sentence_highlights or {}):
                pieces, original_pieces, cursor = [], [], 0
                for number, sentence in enumerate(split_sentences(caption[0]), 1):
                    gap = _e(_without_comments(caption[0][cursor:sentence.start])[0])
                    pieces.append(gap)
                    original_pieces.append(gap)
                    body = _inline_html(sentence.text, project, side, caption_children, diagnostics,
                                        node.review.source, node.expanded_start + caption[1] + sentence.start).strip()
                    pieces.append(f'<span class="review-sentence" id="{_e(side)}-{_e(node.review.id)}-sentence-{number}">{body}</span>')
                    original_pieces.append(body)
                    cursor = sentence.end
                suffix = _e(_without_comments(caption[0][cursor:])[0])
                pieces.append(suffix)
                original_pieces.append(suffix)
                if _normalized_whitespace(''.join(original_pieces)) == _normalized_whitespace(caption_html):
                    caption_html = "".join(pieces)
        embedded = _embedded_fallbacks(node, children, project, side, diagnostics)
        if any(child.review.raw_latex == r"\captionof{table}" for child in children):
            embedded += _table_preview(node, project, side, diagnostics) or ""
        title = ""
        if caption:
            # Keep the first caption as the translation/annotation target. A
            # subcaption and the parent caption have different numbers.
            raw = node.review.raw_latex
            mask = _masked(raw)
            for index, match in enumerate(re.finditer(r"\\caption(?![A-Za-z@])", mask)):
                arg = _argument(mask, match.end())
                if not arg:
                    continue
                number = project.numbering.captions.get(node.expanded_start + match.start())
                prefix = f'<span class="structure-number">Figure {_e(number)}</span> ' if number else ""
                if index == 0:
                    title = f'<figcaption>{prefix}{caption_html.lstrip()}</figcaption>'
                else:
                    start = node.expanded_start + arg[2]
                    end = node.expanded_start + arg[0] - 1
                    local = [child for child in caption_children
                             if start <= child.expanded_start and child.expanded_end <= end]
                    content = _inline_html(raw[arg[2]:arg[0] - 1], project, side, local,
                                           diagnostics, node.review.source, start)
                    title += f'<p class="figure-caption">{prefix}{content.lstrip()}</p>'
        return assets + missing + title + embedded
    if kind == "table":
        caption = _caption(node.review.raw_latex)
        caption_children = [child for child in children if child.review.type != "fallback"]
        compiled = (figure_assets or {}).get((side, node.review.id))
        table_html = None if compiled and not display_tables(node.review.raw_latex) else _table_preview(node, project, side, diagnostics)
        if table_html is None and compiled:
            table_html = f'<img class="compiled-fragment" src="{_e(compiled)}" alt="表格预览" loading="lazy">'
        return ((f'<p class="table-caption">{_number_prefix(node, project, "Table ")}{_inline_html(caption[0], project, side, caption_children, diagnostics, node.review.source, node.expanded_start + caption[1])}</p>' if caption else "")
                + (table_html or '<p class="preview-unavailable">此处暂无法预览</p>')
                + _embedded_fallbacks(node, children, project, side, diagnostics))
    if kind == "bibliography" and not children and project.bibliography:
        # 文末列表保留引用键，浮框单独读取本侧元数据。
        entries = []
        cited = {key for item in project.nodes for key in item.citations}
        for entry in project.bibliography.values():
            if entry.key not in cited and "*" not in cited:
                continue
            entries.append(f'<li data-bib-key="{_e(entry.key)}">{_e(entry.key)}</li>')
        return '<h3>参考文献</h3><ol>' + "".join(entries) + '</ol>'
    if kind == "bibliography":
        return '<h3>参考文献</h3>' + ("<ol>" + "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children) + "</ol>" if children else '<p class="preview-unavailable">此处暂无法预览</p>')
    if kind == "bibliography_entry":
        body = re.sub(r"^\\bibitem(?:\[[^\]]*\])?\s*\{[^{}]+\}", "", node.review.raw_latex, count=1)
        base = node.expanded_start + len(node.review.raw_latex) - len(body)
        return f'<span>{_inline_html(body, project, side, children, diagnostics, node.review.source, base)}</span>'
    if kind == "fallback":
        raw = node.review.raw_latex
        quote = re.fullmatch(r"\\begin\{quote\}(.*?)\\end\{quote\}", raw, re.S)
        if quote:
            return '<blockquote>' + _inline_html(quote.group(1), project, side, diagnostics=diagnostics,
                                                  source=node.review.source) + '</blockquote>'
        return '<p class="preview-unavailable">此处暂无法预览</p>'
    if kind == "environment":
        return "".join(_render_node(child, project, side, by_id, diagnostics, figure_assets, sentence_highlights) for child in children)
    return _inline_html(node.review.raw_latex, project, side, children, diagnostics, node.review.source)


def _render_node(node: ParsedNode, project: ParsedProject, side: str, by_id: dict[str, ParsedNode], diagnostics: list[Diagnostic],
                 figure_assets: Mapping[tuple[str, str], str] | None = None,
                 sentence_highlights: Mapping[tuple[str, str], frozenset[int]] | None = None) -> str:
    kind = node.review.type
    if kind in {"inline_math", "citation", "reference"}:
        return ""  # 行内节点由父段落的 plasTeX DOM 呈现。
    tag = {"figure": "figure", "list_item": "li", "theorem": "aside", "bibliography_entry": "li"}.get(kind, "div")
    return (f'<{tag} class="review-node node-{_e(kind)}" id="{_e(_anchor(side, node.review.id))}" '
            f'data-node-id="{_e(node.review.id)}" data-side="{side}">'
            + _body(node, project, side, by_id, diagnostics, figure_assets, sentence_highlights) + f"</{tag}>")


def _side(project: ParsedProject, side: str, title: str, diagnostics: list[Diagnostic],
          figure_assets: Mapping[tuple[str, str], str] | None = None,
          extra_nodes: tuple[ReviewNode, ...] = (),
          sentence_highlights: Mapping[tuple[str, str], frozenset[int]] | None = None,
          *, _fragments=None) -> str:
    by_id = project.by_id()
    roots = [node for node in project.nodes if node.review.parent_id is None]
    parts = [(node.review.id, _render_node(node, project, side, by_id, diagnostics, figure_assets, sentence_highlights))
             for node in roots]
    content = "".join(html for _, html in parts)
    if _fragments is not None:
        from .preview_fragments import RootFragment
        _fragments.extend(RootFragment(id, html) for id, html in parts)
    if extra_nodes:
        comments = [node for node in extra_nodes if node.type == "comment"]
        bibliography = [node for node in extra_nodes if node.type == "bibliography_change"]
        if comments:
            content += '<h3>独立注释审阅</h3>' + "".join(
                f'<aside class="review-node node-comment" id="{_e(_anchor(side, node.id))}" '
                f'data-node-id="{_e(node.id)}" data-side="{side}">注释变更</aside>'
                for node in comments)
        if bibliography:
            content += '<h3>文献变更</h3>' + "".join(
                f'<aside class="review-node node-bibliography_change" id="{_e(_anchor(side, node.id))}" '
                f'data-node-id="{_e(node.id)}" data-side="{side}">引用键 {_e(node.plain_text or "")}</aside>'
                for node in bibliography)
    return f'<section class="preview-side" aria-label="{_e(title)}" data-side="{side}"><h2>{_e(title)}</h2>{content}</section>'


def render_preview(old: ParsedProject | None, new: ParsedProject, *,
                   figure_assets: Mapping[tuple[str, str], str] | None = None,
                   extra_nodes: Mapping[str, tuple[ReviewNode, ...]] | None = None,
                   sentence_highlights: Mapping[tuple[str, str], frozenset[int]] | None = None) -> PreviewResult:
    """返回双侧连续阅读视图与公共诊断，不写文件。"""
    diagnostics = [*(old.diagnostics if old else ()), *new.diagnostics]
    for project, side in ((old, "old"), (new, "new")):
        if project is None:
            continue
        by_id = project.by_id()
        for node_id in sorted(project.numbering.unknown):
            location = by_id[node_id].review.source
            diagnostics.append(Diagnostic('preview_number_unknown', 'warning', '编号规则无法从源码确认；请提供当前 LaTeX 编译的辅助文件。',
                                          source_old=location if side == 'old' else None,
                                          source_new=location if side == 'new' else None))
        seen_citations: set[str] = set()
        for node in project.nodes:
            if node.review.type == "citation":
                for key in node.citations:
                    if key not in project.bibliography and key not in seen_citations:
                        seen_citations.add(key)
                        diagnostics.append(_missing_bibliography(key, project, side, node.review.source))
            if any(by_id[child].references and by_id[child].expanded_start >= node.expanded_start
                   and by_id[child].expanded_end <= node.expanded_end for child in node.review.child_ids):
                continue
            for key in node.references:
                if key not in project.labels and key not in project.numbering.labels:
                    diagnostics.append(Diagnostic("unresolved_reference", "info", f"交叉引用目标不存在：{key}",
                                                  source_old=node.review.source if side == "old" else None,
                                                  source_new=node.review.source if side == "new" else None))
    extra = extra_nodes or {}
    style = f'''\n*{{box-sizing:border-box}}body{{margin:0;color:#1f2937;background:#f5f4f0;font:16px/1.7 system-ui,sans-serif}}
header{{padding:1rem 1.5rem;background:#fff;border-bottom:1px solid #d8d5ca}}header h1{{margin:0;font-size:1.25rem}}
.notice{{margin:.4rem 0 0;color:#75531e}}#math-status{{margin:.45rem 0 0;color:#8b3d24}}
main{{display:grid;grid-template-columns:repeat({2 if old else 1},minmax(0,1fr));gap:1rem;padding:1rem}}
.preview-side{{background:#fff;border:1px solid #ddd8cb;padding:1.5rem;min-width:0;max-height:calc(100vh - 9rem);overflow:auto}}
.preview-side h2{{margin:0 0 1rem;border-bottom:1px solid #ddd8cb}}
.review-node{{scroll-margin-top:1rem}}.review-node:target{{outline:2px solid #996e26;outline-offset:3px}}
.review-node p{{margin:.6rem 0}}.node-section,.node-subsection,.node-subsubsection{{margin-top:1.25rem}}
.node-theorem{{border-left:3px solid #7b7161;padding:.25rem 1rem;background:#faf9f6}}
.node-metadata:empty{{display:none}}
.node-metadata:has(>strong,>sup,>.author-email){{display:inline}}
.node-metadata>strong::before{{content:"";display:block}}
.node-metadata>.author-email{{margin-inline-start:.65em;overflow-wrap:anywhere}}
.node-algorithm{{border-block:1px solid #b7b7ae;padding:.7em 0;overflow-x:auto}}
.node-algorithm ol{{padding-inline-start:2.25em;margin:.5em 0 0}}
.node-algorithm .algorithm-note{{list-style:none;margin-inline-start:-2.25em}}
.node-algorithm li::marker{{font-variant-numeric:tabular-nums;color:#63716c}}
.theorem-title{{font-weight:700;text-transform:capitalize}}figure{{margin:1rem 0;padding:.8rem;border:1px solid #ddd8cb}}
figcaption,.table-caption{{font-style:italic}}.asset,.fallback-label{{color:#75531e}}
.node-table{{overflow-x:auto}}.table-preview{{border-collapse:collapse;margin:.6rem 0;width:max-content;max-width:none}}
.table-preview td{{border:1px solid #ddd8cb;padding:.25rem .6rem;white-space:nowrap}}
.compiled-fragment{{max-width:100%;height:auto}}
/* overflow-x:auto 会让 overflow-y 变为 auto；MathJax 被 clip 的辅助 MathML（如 \\tag 的 mlabeledtr）原生排版更高，会撑出竖向滚动条。 */
.math-tex{{font-family:serif;white-space:pre-wrap;overflow-wrap:anywhere;visibility:visible}}.math-tex.preview-unavailable{{visibility:visible}}.node-equation{{overflow-x:auto;overflow-y:hidden;text-align:center;margin:1rem 0}}
:is(.math-tex,[data-copy-latex]){{cursor:text}}
@media screen{{:is(.math-tex,[data-copy-latex]) mjx-container:focus{{background:#cfe4ff}}}}
.preview-unavailable{{color:#6b3e27;background:#fff1e8;padding:.35rem .55rem}}
.citation,.cross-ref{{color:#315c86}}.unresolved-ref{{color:#9b3c26}}
.macro-placeholder{{background:#edf4ed;border-bottom:1px dotted #48734b}}
@media(max-width:800px){{main{{grid-template-columns:1fr}}.preview-side{{max-height:none}}}}
'''
    root_fragments = [] if old is None and not extra.get('new') else None
    old_side = _side(old, "old", "修改前", diagnostics, figure_assets, extra.get("old", ()), sentence_highlights) if old else ""
    new_side = _side(new, "new", "修改后" if old else "当前论文", diagnostics, figure_assets,
                     extra.get("new", ()), sentence_highlights, _fragments=root_fragments)
    content = f'{old_side}{new_side}'
    from importlib.resources import files
    math_script = files("latex_review").joinpath("math_render.js").read_text(encoding="utf-8")
    math_scripts = '<script>\n' + math_script + '\n</script>\n'
    result = PreviewResult("", tuple(diagnostics), style, content, math_scripts)
    composed = result.compose()
    from .preview_fragments import bind_fragments
    plan = bind_fragments(composed, root_fragments) if root_fragments is not None else None
    return replace(result, html=composed, _fragment_plan=plan)
