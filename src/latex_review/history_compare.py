"""Compare two frozen post-edit manuscripts without reading the working tree."""
from dataclasses import asdict
from difflib import SequenceMatcher
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re

from .bibliography import BibliographyEntry
from .comparison import compare_projects
from .contract import ComparisonSource, ReviewNode, SourceLocation
from .local_protocol import LocalError
from .source_map import SourceMap
from .sources import ExpandedProject, ProjectSource
from .structure import ParsedNode, ParsedProject

SOURCE_FILE = 'review-source.json.gz'


def _embedded(html, name):
    match = re.search(r'<script type="application/json" id="' + name + r'">(.*?)</script>', html, re.S)
    try:
        value = json.loads(match[1]) if match else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def reader_stats(html, reader=None):
    if reader is None:
        reader = _embedded(html, 'reader-data')
    count = html.count('class="change-card"')
    return {'reader_fingerprint': reader.get('fingerprint'), 'changes': count if count or reader else None,
            'comparable': False}


def freeze(html, diff_file):
    """Only trust a diff bound to this HTML. Missing data leaves a readable legacy snapshot."""
    reader = _embedded(html, 'reader-data')
    stats = reader_stats(html, reader)
    config = reader.get('rounds')
    if not isinstance(config, dict) or diff_file.is_symlink() or not diff_file.is_file():
        return stats, None
    raw = diff_file.read_bytes()
    if sha256(raw).hexdigest() != config.get('diff_hash'):
        return stats, None
    try:
        diff = json.loads(raw)
        nodes = {node['id']: node for node in diff['nodes_new']}
        ordered = [dict(item, review=nodes[item['id']]) for item in reader['nodes'] if item['side'] == 'new']
        source = {'project': config['project'], 'entry': diff['entry'], 'nodes': ordered,
                  'graphics': config['graphics'], 'references': _embedded(html, 'reference-data').get('new', {})}
        _validate_tree(ordered)
    except (KeyError, TypeError, ValueError):
        return stats, None
    stats.update(changes=diff['summary']['changes'], baseline=config['baseline'], comparable=True)
    return stats, gzip.compress(json.dumps(source, ensure_ascii=False, separators=(',', ':')).encode(), compresslevel=3)


def _validate_tree(nodes):
    # Never follow a malformed cycle when matching nodes from stored data.
    parents = {item['review']['id']: item['review']['parent_id'] for item in nodes}
    if len(parents) != len(nodes):
        raise ValueError('重复节点')
    checked = set()
    for node in parents:
        chain = set()
        while node is not None and node not in checked:
            if node in chain:
                raise ValueError('循环引用')
            chain.add(node)
            node = parents[node]
        checked.update(chain)


def _project(source, side, identifier):
    _validate_tree(source['nodes'])
    nodes = []
    for item in source['nodes']:
        raw = item['review']
        review = ReviewNode(**{**raw, 'source': SourceLocation(**raw['source']),
                               'child_ids': tuple(raw['child_ids']), 'section_path': tuple(raw['section_path'])})
        start = item['offset']
        nodes.append(ParsedNode(review, start, start + len(review.raw_latex), (),
                                tuple(item.get('labels', ())), tuple(item['citations']),
                                tuple(item.get('references', ())), tuple(item.get('assets', ()))))
    # Links, absolute paths and configuration from the original project are never resolved.
    origin = ProjectSource(side, Path('.'), source['entry'], ComparisonSource('directory', identifier))
    expanded = ExpandedProject(origin, '', SourceMap('', {}, ()), (), ())
    bibliography = {key: BibliographyEntry(key, **fields) for key, fields in source['references'].items()}
    return ParsedProject(expanded, tuple(nodes), (), {}, bibliography, frozen_graphics=source['graphics'])


def _segments(before, after):
    """Bound the cost of rendering unusually long tables or paragraphs."""
    tokens = r'\s+|[a-zA-Z0-9_]+|[^\s]'
    if max(len(before), len(after)) > 12000 or not before or not after:
        return [[True, before]], [[True, after]]
    a, b = re.findall(tokens, before), re.findall(tokens, after)
    left, right = [], []
    for op, i, j, k, end in SequenceMatcher(None, a, b).get_opcodes():
        if i < j:
            left.append([op != 'equal', ''.join(a[i:j])])
        if k < end:
            right.append([op != 'equal', ''.join(b[k:end])])
    return left, right


def compare(old_bytes, new_bytes, old_id, new_id):
    before, after = [json.loads(gzip.decompress(block)) for block in (old_bytes, new_bytes)]
    if before['project'] != after['project'] or before['entry'] != after['entry']:
        raise LocalError('只能比较同一篇论文的快照。')
    old, new = _project(before, 'old', old_id), _project(after, 'new', new_id)
    result = compare_projects(old, new).document
    lookup = [{n.id: n for n in nodes} for nodes in (result.nodes_old, result.nodes_new)]
    changes = []
    for change in result.changes:
        nodes = [lookup[0].get(change.old_node_id), lookup[1].get(change.new_node_id)]
        texts = [node.raw_latex if node else '' for node in nodes]
        if change.node_type == 'bibliography_change':
            texts = [' · '.join(v for v in source['references'][node.plain_text].values() if v)
                     for source, node in zip((before, after), nodes)]
        sides = [dict(node=node.id if node.type != 'bibliography_change' else None,
                      section=' / '.join(node.section_path), location=asdict(node.source), text=parts)
                 if node else None for node, parts in zip(nodes, _segments(*texts))]
        changes.append(dict(kind=change.kind, categories=change.categories, sides=sides,
                            details=list(dict.fromkeys(d.summary for d in change.details))))
    return dict(changes=changes, total=result.summary.changes,
                added_words=result.summary.added_words, removed_words=result.summary.removed_words)
