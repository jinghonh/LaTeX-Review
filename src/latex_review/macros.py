"""受限的声明式宏占位定义；只产生文本预览，不执行 TeX。"""

from __future__ import annotations

from dataclasses import dataclass
import re

from .latex_commands import MATH_COMMANDS, REFERENCE_COMMANDS


_NAME = re.compile(r"[A-Za-z@]+\Z")
_COMMAND = re.compile(r"\\([A-Za-z@]+)")
_RESERVED = {"input", "include", "begin", "end", "documentclass", "usepackage", "bibliography",
             "addbibresource", "includegraphics", "newcommand", "renewcommand", "providecommand",
             "def", "gdef", "edef", "xdef", "write", "write18", "openout", "read", "catcode"}
_SOURCE_DECLARATIONS = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?(?![A-Za-z@])")
_SOURCE_UNSAFE = re.compile(
    r"\\(?:input|include|includegraphics|write|write18|openout|read|catcode|usepackage|documentclass|immediate)"
    r"(?![A-Za-z@])|(?:javascript|data|vbscript)\s*:", re.I)
_SOURCE_IGNORED = {"arraystretch"}
_SAFE_TEMPLATE_COMMANDS = {
    "label", "par", "newpage", "clearpage", "hrule", "hfill", "noindent", "sffamily", "bfseries",
    "small", "large", "Large", "LARGE", "footnotesize", "smallskip", "medskip", "bigskip", "vspace", "color",
    "textbf", "textit", "emph", "texttt", "underline", "footnote", "url", "textcolor",
    "vfill", "arraybackslash", "centering", "raggedright", "raggedleft", "sep",
    *MATH_COMMANDS, *REFERENCE_COMMANDS,
}
MAX_DEPTH = 8
MAX_CALLS = 128
MAX_OUTPUT = 4096
MAX_MACROS = 64


@dataclass(frozen=True)
class MacroPlaceholder:
    arguments: int
    strategy: str
    template: str = ""


def validate_macros(data: object, *, allow_builtins: bool = False) -> dict[str, MacroPlaceholder]:
    if not isinstance(data, dict) or len(data) > MAX_MACROS:
        raise ValueError(f"[macros] 必须是表，且至多定义 {MAX_MACROS} 个宏")
    names = set(data)
    allowed_commands = names | (_SAFE_TEMPLATE_COMMANDS if allow_builtins else set())
    result = {}
    for name, value in data.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in _RESERVED:
            raise ValueError(f"宏名无效：{name}")
        if not isinstance(value, dict) or set(value) - {"arguments", "strategy", "template"}:
            raise ValueError(f"[macros.{name}] 只能设置 arguments、strategy、template")
        count = value.get("arguments")
        strategy = value.get("strategy")
        template = value.get("template", "")
        if type(count) is not int or not 0 <= count <= 4 or not isinstance(strategy, str) or strategy not in {"replace", "raw"}:
            raise ValueError(f"[macros.{name}] 参数数量须为 0–4，策略须为 replace 或 raw")
        if not isinstance(template, str) or len(template) > MAX_OUTPUT or (strategy == "raw" and template):
            raise ValueError(f"[macros.{name}] 替换文本无效")
        if strategy == "replace":
            if re.search(r"#(?![1-4])", template) or any(int(n) > count for n in re.findall(r"#([1-4])", template)):
                raise ValueError(f"[macros.{name}] 参数占位符超出声明数量")
            if any(command not in allowed_commands for command in _COMMAND.findall(template)):
                raise ValueError(f"[macros.{name}] 替换文本只能调用已配置的占位宏")
        result[name] = MacroPlaceholder(count, strategy, template)
    return result


def _mask_comments(text: str) -> str:
    """Replace LaTeX comments while preserving every source index."""
    chars = list(text)
    cursor = 0
    while cursor < len(text):
        marker = text.find("%", cursor)
        if marker < 0:
            break
        backslashes = 0
        index = marker - 1
        while index >= 0 and text[index] == "\\":
            backslashes += 1
            index -= 1
        if backslashes % 2:
            cursor = marker + 1
            continue
        end = marker
        while end < len(text) and text[end] not in "\r\n":
            chars[end] = " "
            end += 1
        cursor = end
    return "".join(chars)


def _group_argument(text: str, position: int, opening: str = "{", closing: str = "}") -> tuple[str, int] | None:
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text) or text[position] != opening:
        return None
    depth = 1
    cursor = position + 1
    while cursor < len(text):
        if text[cursor] == "\\" and cursor + 1 < len(text) and text[cursor + 1] in (opening, closing):
            cursor += 2
            continue
        if text[cursor] == opening:
            depth += 1
        elif text[cursor] == closing:
            depth -= 1
            if depth == 0:
                return text[position + 1:cursor], cursor + 1
        cursor += 1
    return None


def _source_macro_target(text: str, position: int) -> tuple[str, int] | None:
    argument = _group_argument(text, position)
    if argument is not None:
        name = argument[0].strip()
        if not re.fullmatch(r"\\[A-Za-z@]+", name):
            return None
        return name[1:], argument[1]
    match = re.match(r"\s*\\([A-Za-z@]+)", text[position:])
    return None if match is None else (match.group(1), position + match.end())


def extract_source_macros(text: str) -> dict[str, MacroPlaceholder]:
    """Extract safe, declarative ``newcommand`` definitions from expanded source."""
    masked = _mask_comments(text)
    raw: dict[str, MacroPlaceholder] = {}
    for declaration in _SOURCE_DECLARATIONS.finditer(masked):
        target = _source_macro_target(masked, declaration.end())
        if target is None:
            continue
        name, cursor = target
        if not _NAME.fullmatch(name) or name in _RESERVED or name in _SOURCE_IGNORED:
            continue
        while cursor < len(masked) and masked[cursor].isspace():
            cursor += 1
        arguments = 0
        if cursor < len(masked) and masked[cursor] == "[":
            option = _group_argument(masked, cursor, "[", "]")
            if option is None or not option[0].strip().isdigit():
                continue
            arguments = int(option[0].strip())
            cursor = option[1]
            while cursor < len(masked) and masked[cursor].isspace():
                cursor += 1
            # Optional default arguments need TeX's argument semantics.
            if cursor < len(masked) and masked[cursor] == "[":
                continue
        body = _group_argument(masked, cursor)
        if body is None:
            continue
        template = body[0]
        if (arguments > 4 or len(template) > MAX_OUTPUT or _SOURCE_UNSAFE.search(template)
                or re.search(r"#(?![1-4])", template)
                or any(int(value) > arguments for value in re.findall(r"#([1-4])", template))):
            continue
        raw[name] = MacroPlaceholder(arguments, "replace", template)
    if not raw:
        return {}
    allowed = set(_SAFE_TEMPLATE_COMMANDS) | set(raw)
    valid = {name: definition for name, definition in raw.items()
             if all(command in allowed for command in _COMMAND.findall(definition.template))}
    if len(valid) > MAX_MACROS:
        valid = dict(list(valid.items())[:MAX_MACROS])
    changed = True
    while changed:
        changed = False
        allowed = set(_SAFE_TEMPLATE_COMMANDS) | set(valid)
        for name, definition in tuple(valid.items()):
            if any(command not in allowed for command in _COMMAND.findall(definition.template)):
                del valid[name]
                changed = True
    if not valid:
        return {}
    values = {name: {"arguments": definition.arguments, "strategy": definition.strategy,
                     "template": definition.template} for name, definition in valid.items()}
    return validate_macros(values, allow_builtins=True)


def _argument(text: str, position: int) -> tuple[str, int] | None:
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text) or text[position] != "{":
        return None
    depth = 1
    cursor = position + 1
    while cursor < len(text):
        if text[cursor] == "\\" and cursor + 1 < len(text) and text[cursor + 1] in "{}":
            cursor += 2
            continue
        if text[cursor] == "{":
            depth += 1
        elif text[cursor] == "}":
            depth -= 1
            if depth == 0:
                return text[position + 1:cursor], cursor + 1
        cursor += 1
    return None


def expand_call(text: str, start: int, name: str, definitions: dict[str, MacroPlaceholder]) -> tuple[str, int, str | None]:
    """返回安全的纯文本占位结果、调用末尾和降级原因。"""
    calls = 0

    def expand(value: str, stack: tuple[str, ...]) -> tuple[str, str | None]:
        nonlocal calls
        output = []
        cursor = 0
        while (match := _COMMAND.search(value, cursor)) is not None:
            if match.group(1) not in definitions:
                output.append(value[cursor:match.end()])
                cursor = match.end()
                continue
            output.append(value[cursor:match.start()])
            rendered, end, problem = call(value, match.start(), match.group(1), stack)
            if problem:
                return value, problem
            output.append(rendered)
            cursor = end
        output.append(value[cursor:])
        joined = "".join(output)
        return (joined, "展开超过 4096 字符") if len(joined) > MAX_OUTPUT else (joined, None)

    def call(value: str, position: int, macro: str, stack: tuple[str, ...]) -> tuple[str, int, str | None]:
        nonlocal calls
        calls += 1
        if macro in stack or len(stack) >= MAX_DEPTH:
            return value[position:], len(value), "递归宏定义或展开层数超限"
        if calls > MAX_CALLS:
            return value[position:], len(value), "宏调用次数超限"
        definition = definitions[macro]
        cursor = position + len(macro) + 1
        arguments = []
        for _ in range(definition.arguments):
            parsed = _argument(value, cursor)
            if parsed is None:
                end = position + len(macro) + 1
                return value[position:end], end, "宏调用参数数量不匹配或参数未闭合"
            argument, cursor = parsed
            arguments.append(argument)
        original = value[position:cursor]
        if len(original) > MAX_OUTPUT:
            return original, cursor, "宏调用超过 4096 字符"
        if definition.strategy == "raw":
            return original, cursor, None
        rendered = re.sub(r"#([1-4])", lambda match: arguments[int(match.group(1)) - 1], definition.template)
        rendered, problem = expand(rendered, (*stack, macro))
        return (original if problem else rendered), cursor, problem

    return call(text, start, name, ())
