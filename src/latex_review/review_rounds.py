"""Stable change identities for incremental review, separate from UI card ordinals."""
from collections import Counter, defaultdict
from dataclasses import asdict

from .comparison import _figure_fingerprints
from .identity import identity_hash


def _signature(node):
    return (node.type, node.source.file, node.section_path, node.raw_latex)


def bookmark_signatures(project, graphics):
    """Only uniquely identified, exact nodes can carry a bookmark to another round."""
    counts = Counter(map(_signature, project.review_nodes))
    signatures = {}
    for item in project.nodes:
        node = item.review
        signature = _signature(node)
        if counts[signature] != 1 or node.source.confidence != 1 or node.source.uncertainty_reason:
            continue
        assets = graphics.get(node.id, {})
        if item.assets and any(name not in assets for name in item.assets):
            continue
        signatures[node.id] = identity_hash([signature, assets])[:32]
    return signatures


def _positions(nodes, pairs):
    """Identify gaps by their nearest paired siblings on the fixed baseline."""
    paired = {right: left for left, right in pairs}
    groups = defaultdict(list)
    for node in nodes:
        groups[node.parent_id].append(node.id)
    positions = {}
    for siblings in groups.values():
        following, previous = {}, None
        for identifier in reversed(siblings):
            following[identifier] = previous
            previous = paired.get(identifier, previous)
        previous = None
        for identifier in siblings:
            positions[identifier] = (previous, following[identifier])
            previous = paired.get(identifier, previous)
    return positions


def round_data(document, pairs, new, dependencies, project, legacy, diff_hash):
    # Same paper and identical starting manuscript are required for carry-over.
    # Line numbers, ordinals and matching scores can move when nearby text changes.
    baseline = identity_hash([project, document.entry, dependencies[0]])
    before = {node.id: node for node in document.nodes_old}
    after = {node.id: node for node in document.nodes_new}
    counts = [Counter(map(_signature, nodes.values())) for nodes in (before, after)]
    parsed = new.by_id()
    positions = _positions(new.review_nodes, pairs)
    labels = Counter((n.review.type, label) for n in new.nodes for label in n.labels)
    graphics = {n.review.id: _figure_fingerprints(new, n, dependencies[1])
                for n in new.nodes if n.review.type == 'figure' and n.assets}
    warnings = {(d.source_old, d.source_new) for d in document.diagnostics
                if d.code in ('low_confidence_match', 'node_diff_fallback')}
    entries = {}
    for change in document.changes:
        left, right = before.get(change.old_node_id), after.get(change.new_node_id)
        sides = (left, right)
        reliable = all(n.source.confidence == 1 and not n.source.uncertainty_reason
                       and counts[i][_signature(n)] == 1 for i, n in enumerate(sides) if n)
        reliable &= (change.source_old, change.source_new) not in warnings
        # A fixed old-side node identifies a modified/deleted item. An addition
        # has no such anchor: require a unique label or identical content.
        item = parsed.get(change.new_node_id)
        gap = None
        position = positions.get(change.new_node_id)
        if left:
            anchor = ('base', left.id)
        elif item and item.labels:
            anchor = ('label', item.review.type, item.labels)
            reliable &= all(labels[item.review.type, key] == 1 for key in item.labels)
        else:
            anchor = ('addition', _signature(right))
            if position and any(position):
                gap = identity_hash([right.type, right.source.file, right.section_path, position])[:32]
        assets = graphics.get(change.new_node_id, {})
        if item and item.assets and any(name not in assets for name in item.assets):
            reliable = False
        details = [{k: v for k, v in asdict(d).items() if k not in ('id', 'source_old', 'source_new')}
                   for d in change.details]
        content = [change.kind, change.categories, [_signature(n) if n else None for n in sides],
                   details, assets, position if change.kind in ('moved', 'added') else None]
        entries[change.id] = dict(anchor=identity_hash(anchor)[:32], content=identity_hash(content)[:32],
                                  reliable=reliable)
        # A unique shared gap can suggest a revision, never a state transfer.
        if gap:
            entries[change.id]['gap'] = gap
    return dict(project=project, baseline=baseline, legacy=legacy, changes=entries,
                diff_hash=diff_hash, graphics=graphics)
