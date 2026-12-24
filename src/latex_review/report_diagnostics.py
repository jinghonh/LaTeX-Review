"""Render diagnostic evidence with conservative, version-specific preview links."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from hashlib import sha256
from html import escape

from .contract import SourceLocation


def _exact(source: SourceLocation) -> bool:
    return source.confidence == 1 and not source.uncertainty_reason


def _contains(span, point):
    if span.start_line == point.start_line and None not in (span.start_column, point.start_column):
        if span.start_column > point.start_column:
            return False
    if span.end_line == point.end_line and None not in (span.end_column, point.end_column):
        if span.end_column < point.end_column:
            return False
    return point.end_line <= span.end_line


def _targets(nodes, sources, side, anchors):
    # Only visit diagnostic lines inside the node, even for large manuscripts.
    by_file = defaultdict(list)
    for source in sources:
        if _exact(source):
            by_file[source.file].append(source)
    for points in by_file.values():
        points.sort(key=lambda p: p.start_line)
    matches = defaultdict(list)
    for node in nodes:
        span = node.source
        if not _exact(span) or span.file not in by_file or f'{side}-{node.id}' not in anchors:
            continue
        points = by_file[span.file]
        first = bisect_left(points, span.start_line, key=lambda p: p.start_line)
        last = bisect_right(points, span.end_line, key=lambda p: p.start_line)
        for point in points[first:last]:
            if _contains(span, point):
                matches[point].append(node)
    # Accept a unique innermost node, never guess between sibling paragraphs.
    result = {}
    for source, candidates in matches.items():
        parents = {node.parent_id for node in candidates}
        leaves = [node for node in candidates if node.id not in parents]
        if len(leaves) == 1:
            result[source] = leaves[0].id
    return result


def _locations(item, side):
    primary = getattr(item, 'source_' + side)
    related = getattr(item, 'related_sources_' + side)
    return dict.fromkeys(((primary,) if primary else ()) + related)


def diagnostic_rows(items, anchors, new, old=None, changes=()):
    by_location = defaultdict(list)
    for change in changes:
        for side in ('old', 'new'):
            location = getattr(change, 'source_' + side)
            if location and location.file and location.start_line:
                by_location[side, location].append(change.id)
    sides = [('new', new, '当前正文')] if old is None else [('new', new, '修改后'), ('old', old, '修改前')]
    targets = {side: _targets(nodes, {s for item in items for s in _locations(item, side)}, side, anchors)
               for side, nodes, _ in sides}
    rows = []
    for item in items:
        severity = {'error': '错误', 'warning': '警告', 'info': '信息'}[item.severity]
        key = sha256(repr(item).encode()).hexdigest()[:20]
        links = []
        change_id = ''
        if item.code in ('low_confidence_match', 'low_confidence_source'):
            candidates = {cid for side, _, _ in sides for loc in _locations(item, side)
                          for cid in by_location[side, loc]}
            if len(candidates) == 1:
                change_id = candidates.pop()
        for side, _, label in sides:
            for source in _locations(item, side):
                position = source.file or '位置未知'
                if source.start_line is not None:
                    position += f':{source.start_line}'
                    if source.start_column is not None:
                        position += f':{source.start_column}'
                text = f'{label} · <code>{escape(position)}</code>'
                target = targets[side].get(source)
                if target:
                    links.append(f'<button type="button" class="diagnostic-jump" data-side="{side}" '
                                 f'data-node="{escape(target)}">{text}</button>')
                else:
                    reason = source.uncertainty_reason or ('位置不确定' if not _exact(source) else '无唯一正文位置')
                    links.append(f'<span>{text} · {escape(reason)}</span>')
        evidence = ''.join(f'<p>{escape(line)}</p>' for line in item.evidence)
        if evidence:
            evidence = f'<details><summary>查看依据</summary>{evidence}</details>'
        rows.append(f'<li class="diagnostic-row" data-severity="{item.severity}" data-code="{escape(item.code)}" '
                    f'data-change="{escape(change_id)}" data-rule-status="{item.rule_status or ""}" data-key="{key}">'
                    f'<strong>{severity}</strong> · <span class="diagnostic-message">{escape(item.message)}</span>'
                    f'<div class="diagnostic-links">{"".join(links) or "位置未知"}</div>{evidence}</li>')
    return ''.join(rows) or '<li>没有额外诊断。</li>'
