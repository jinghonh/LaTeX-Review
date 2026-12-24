"""Explicit, version checked replacement of reliable original source intervals."""
from copy import deepcopy
import difflib
import hashlib
from functools import cache
from importlib.resources import files
import json
import os
from pathlib import Path
import tempfile

SCHEMA = json.loads(files('latex_review').joinpath('schemas/annotation-suggestion.schema.json').read_text(encoding='utf-8'))


@cache
def _validator():
    from jsonschema import Draft7Validator
    return Draft7Validator(SCHEMA)


def delivery_script():
    """Inline the storage codec and shared suggestion contract for portable reports."""
    script = files('latex_review').joinpath('annotation_delivery.js').read_text(encoding='utf-8')
    codec = files('latex_review').joinpath('annotation_codec.js').read_text(encoding='utf-8')
    return script.replace('__ANNOTATION_CODEC__', codec).replace('__SUGGESTION_SCHEMA__', json.dumps(SCHEMA).replace('<', '\\u003c'))


def error(message):
    from ._validation import AnnotationError
    raise AnnotationError(message)


def validate(value):
    from ._validation import _integer
    if not _validator().is_valid(value):
        error('建议字段、应用状态或源码区间无效')
    span = value.get('source_span')
    if span is not None:
        _integer(span['start'], 'source start')
        _integer(span['end'], 'source end', span['start'] + 1)
        if span['end'] <= span['start'] or span['original_chunk'] != value['original_chunk'] or len(span['original_chunk']) != span['end'] - span['start']:
            error('建议源码区间与原文不一致')
    return value


def prepare(content, anchor, value):
    validate(value)
    suggestion = {'original_chunk': value['original_chunk'], 'replacement_chunk': value['replacement_chunk'],
                  'status': 'pending', 'version_id': content['version_id'], 'unit_id': anchor['unit_id']}
    unit = next((u for u in content['units'] if u['id'] == anchor['unit_id']), None)
    span = unit.get('source_span', {}) if unit else {}
    if not span.get('reliable') or not span.get('writable'):
        suggestion.update(source_span=None, reason=span.get('reason') or '源码位置不可靠，建议仅供参考')
        return suggestion
    chunk = span['original_chunk']
    original = value['original_chunk']
    if chunk.count(original) != 1:
        error('建议原文必须在所属源码单元中唯一出现')
    offset = chunk.index(original)
    suggestion.update(source_span={**deepcopy(span), 'start': span['start'] + offset,
                                  'end': span['start'] + offset + len(original), 'original_chunk': original}, reason=None)
    return suggestion


def _inspect_interval(root, suggestion, files):
    validate(suggestion)
    if suggestion.get('status') == 'applied':
        error('建议已应用，禁止重复应用')
    span = suggestion.get('source_span')
    if not span or not span.get('reliable') or not span.get('writable'):
        error(suggestion.get('reason') or '源码位置不可靠，无法应用建议')
    root = Path(root).resolve()
    path = root / span['file']
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        error('源码路径不可越过项目目录或使用符号链接')
    path = path.resolve()
    if path not in files:
        raw = path.read_bytes()
        files[path] = (raw, raw.decode('utf-8'), hashlib.sha256(raw).hexdigest())
    raw, text, fingerprint = files[path]
    if fingerprint != span['sha256']:
        error('源码版本已变化，建议已过期')
    start, end = span['start'], span['end']
    if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start < end <= len(text) or text[start:end] != suggestion['original_chunk']:
        error('源码原文已变化，拒绝应用建议')
    replacement = suggestion['replacement_chunk']
    # Match the existing file's line endings without universal-newline translation.
    if b'\r\n' in raw and b'\n' not in raw.replace(b'\r\n', b''):
        replacement = replacement.replace('\r\n', '\n').replace('\n', '\r\n')
    return path, start, end, replacement


def _unified_diff(name, text, updated):
    rows = difflib.unified_diff(text.splitlines(keepends=True), updated.splitlines(keepends=True),
                                fromfile=name, tofile=name)
    diff = ''.join(row if row.endswith('\n') else row + '\n\\ No newline at end of file\n' for row in rows)
    return diff


def inspect(root, suggestion):
    files = {}
    path, start, end, replacement = _inspect_interval(root, suggestion, files)
    raw, text, _ = files[path]
    updated = text[:start] + replacement + text[end:]
    return path, raw, updated.encode('utf-8'), _unified_diff(suggestion['source_span']['file'], text, updated)


def resolve(content, data, items):
    """Only stored suggestions bound to this version's writable source units are eligible."""
    from ._validation import exact_keys
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        error('每次请选择 1 至 100 条源码建议')
    units = {u['id']: u for u in content['units']}
    selected = []
    seen = set()
    for ref in items:
        fields = ('thread_id', 'message_id')
        exact_keys(ref, fields, fields)
        if not all(isinstance(ref[key], str) for key in fields):
            error('批注或消息编号无效')
        key = (ref['thread_id'], ref['message_id'])
        if key in seen:
            error('请勿重复选择同一条建议')
        seen.add(key)
        thread = data['threads'].get(key[0])
        message = next((m for m in thread['messages'] if m['id'] == key[1] and not m['deleted_at']),
                       None) if thread and not thread['deleted_at'] else None
        if not message or not message.get('suggested_replacement'):
            error('替换建议不存在')
        suggestion = message['suggested_replacement']
        owner = units.get(suggestion.get('unit_id'), {}).get('source_span') or {}
        span = suggestion.get('source_span') or {}
        if (suggestion.get('version_id') != content['version_id'] or not owner.get('reliable')
                or not owner.get('writable') or span.get('file') != owner.get('file')
                or span.get('sha256') != owner.get('sha256')
                or not owner['start'] <= span.get('start', -1) < span.get('end', -1) <= owner['end']):
            error(suggestion.get('reason') or '建议源码区间与当前正文不一致，拒绝应用')
        selected.append((thread, message, suggestion))
    return selected


def combined(root, selected):
    """Plan edits on the same original bytes. Never apply offsets to a prior replacement."""
    files, groups = {}, {}
    for _, _, suggestion in selected:
        path, start, end, replacement = _inspect_interval(root, suggestion, files)
        groups.setdefault(path, []).append((start, end, replacement))
    changes = []
    for path, edits in groups.items():
        name = path.relative_to(root).as_posix()
        raw, text, _ = files[path]
        chunks, offset = [], 0
        for start, end, replacement in sorted(edits):
            if start < offset:
                error(f'{name} 存在重叠的源码建议，请取消冲突项后重新预览')
            if text[start:end] == replacement:
                error(f'{name} 中存在与原文完全相同的建议')
            chunks.extend((text[offset:start], replacement))
            offset = end
        chunks.append(text[offset:])
        updated = ''.join(chunks)
        changes.append((path, raw, updated.encode('utf-8'), _unified_diff(name, text, updated)))
    return changes


def commit(root, data, changes, selected, now):
    fingerprints = {}
    for path, original, updated, _ in changes:
        replace(path, updated, expected=original)

        def restore_source(path=path, original=original, updated=updated):
            # Do not overwrite an editor's concurrent changes, even during compensation.
            if path.read_bytes() == updated:
                replace(path, original, expected=updated)
        data.on_rollback(restore_source)
        fingerprints[path] = hashlib.sha256(updated).hexdigest()
    for thread, message, suggestion in selected:
        path = (root / suggestion['source_span']['file']).resolve()
        suggestion.update(status='applied', applied_at=now, applied_sha256=fingerprints[path])
        message['updated_at'] = thread['updated_at'] = now


def replace(path, raw, *, expected=None):
    mode = path.stat().st_mode & 0o7777
    fd, temporary = tempfile.mkstemp(prefix='.latex-review-source-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        if expected is not None and path.read_bytes() != expected:
            error('写入前源码已变化，拒绝覆盖新内容')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
