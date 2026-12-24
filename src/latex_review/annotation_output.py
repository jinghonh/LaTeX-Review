"""Small reusable projections for high-level annotation CLI output."""


def write_summary(value, thread_id=None, message_id=None):
    result = value.get('result') or {}
    return {'success': True, 'thread_id': result.get('thread_id', thread_id),
            'message_id': result.get('message_id', message_id), 'revision': value.get('revision'),
            'version_id': value.get('version_id'), 'request_id': value.get('request_id')}


def add_read_options(parser):
    parser.add_argument('--summary', action='store_true', help='轻量编号、标题、初始作者、状态和标签列表')
    parser.add_argument('--tag', action='append', help='仅返回包含全部指定标签的线程，可重复')
    parser.add_argument('--full', action='store_true', help='展开完整正文、锚点和历史')
    parser.add_argument('--detail', action='store_true', help='完整消息、目标原文和当前位置，省略历史锚点')
    parser.add_argument('--history', action='store_true', help='按需展开批注历史')
    parser.add_argument('--fields', help='逗号分隔的线程或正文单元字段')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--thread-id')
    parser.add_argument('--unit-id')
    parser.add_argument('--status', choices=['resolved', 'unresolved', 'exact', 'auto_migrated', 'manual', 'needs_relocation'])
    parser.add_argument('--author', help='包含此作者消息的线程')
    parser.add_argument('--kind', choices=['text', 'formula'])


def read_projection(value, args, content=None):
    key = 'units' if 'units' in value else 'threads'
    items = value[key]
    selected = []
    for item in items:
        association = item.get('association') or {}
        anchor = association.get('anchor') or association.get('container') or item.get('original_anchor') or {}
        if getattr(args, 'tag', None) and (key != 'threads' or not set(args.tag).issubset(item.get('tags', []))):
            continue
        if args.thread_id and (key != 'threads' or item['id'] != args.thread_id):
            continue
        if args.unit_id and (item['id'] if key == 'units' else anchor.get('unit_id')) != args.unit_id:
            continue
        if args.kind and (item.get('kind') if key == 'units' else anchor.get('kind')) != args.kind:
            continue
        if args.status:
            status = ('resolved' if item.get('resolved') else 'unresolved') if args.status in ('resolved', 'unresolved') else (item.get('association') or {}).get('status')
            if key == 'units' or status != args.status:
                continue
        if args.author and not any(m['author']['name'].casefold() == args.author.casefold() for m in item.get('messages', []) if not m.get('deleted_at')):
            continue
        selected.append(item)
    fields = [field.strip() for field in args.fields.split(',')] if args.fields else None
    known = set().union(*(item.keys() for item in items)) if items else ({'id', 'kind', 'source', 'section_path', 'raw_latex', 'text', 'atoms', 'order'} if key == 'units' else {'id', 'resolved', 'messages', 'original_anchor', 'association', 'updated_at', 'created_at'})
    if key == 'threads':
        known.update(('title', 'author', 'tags'))
    if fields and any(not field or field not in known for field in fields):
        raise ValueError('字段名称无效')
    if args.summary and fields is None:
        fields = ['id', 'kind', 'source', 'section_path'] if key == 'units' else None
    detail = getattr(args, 'detail', False)
    if detail and key != 'threads':
        raise ValueError('--detail 用于批注详情，--content 用于正文；请移除 --content 或使用 show THREAD_ID')
    if detail and (key != 'threads' or args.full or args.summary or fields or args.history):
        raise ValueError('--detail 只用于批注读取，不能与 --full、--summary、--fields 或 --history 混用')
    compact = not args.full and fields is None
    limit = args.limit if args.limit is not None else (50 if compact or args.summary else None)
    paged = selected[args.offset:] if limit is None else selected[args.offset:args.offset + limit]
    if fields:
        paged = [{field: ({**item, **thread_list_item(item)} if key == 'threads' else item).get(field)
                  for field in fields} for item in paged]
    elif detail:
        units = {unit['id']: unit for unit in content['units']}
        paged = [thread_detail(item, units) for item in paged]
    elif args.summary and key == 'threads':
        paged = [thread_list_item(item) for item in paged]
    elif compact:
        paged = [unit_summary(item) if key == 'units' else thread_summary(item) for item in paged]
    if args.history and key == 'threads':
        paged = [{**item, 'history': original.get('history', [])} for item, original in zip(paged, selected[args.offset:])]
    result = {**value, key: paged}
    result.pop('result', None)
    result.update(total_matched=len(selected), offset=args.offset, limit=limit)
    return result


def unit_summary(unit):
    return {**{key: unit.get(key) for key in ('id', 'kind', 'source', 'section_path', 'subunit')},
            'preview': unit['text'][:160]}


def thread_list_item(thread):
    initial = thread['messages'][0]
    title = thread.get('title') or next((line.strip() for line in initial['body'].splitlines() if line.strip()), '')
    return {'id': thread['id'], 'title': title[:120], 'author': initial['author']['name'],
            'resolved': thread['resolved'], 'updated_at': thread['updated_at'], 'tags': thread.get('tags', [])}


def thread_detail(thread, units):
    association = thread['association']
    anchor = association.get('anchor')
    container = association.get('container')
    location = anchor or container or {}
    unit = units.get(location.get('unit_id'), {})
    return {**thread_list_item(thread), 'quote': thread['original_anchor']['quote'],
            'created_version_id': thread['created_version_id'],
            'location': {'status': association['status'], 'reason': association.get('reason'),
                         'unit_id': location.get('unit_id'), 'source': location.get('source'),
                         'section_path': location.get('section_path', []),
                         'selection_deleted': (container or {}).get('selection_deleted', False),
                         'start': (anchor or {}).get('start'), 'end': (anchor or {}).get('end')},
            'text': unit.get('text'), 'current_quote': (anchor or {}).get('quote'),
            'messages': [{k: v for k, v in message.items() if k in
                          ('id', 'body', 'author', 'category', 'reply_to', 'created_at', 'updated_at', 'suggested_replacement')}
                         for message in thread['messages'] if not message.get('deleted_at')]}


def report_context(report, content):
    import json
    from pathlib import Path
    from .report_rebuild import RECIPE
    root = Path(report).expanduser().resolve()
    if not root.is_dir():
        root = root.parent
    kind = 'unknown'
    try:
        recipe = json.loads((root / RECIPE).read_text())
        if recipe.get('mode') == 'live':
            kind = 'live'
        elif recipe.get('mode') in ('git', 'file', 'directory') or recipe.get('new_kind') == 'git':
            kind = 'diff'
    except (OSError, ValueError, AttributeError):
        pass
    return {'report_directory': str(root), 'kind': kind, 'project_id': content['project_id'],
            'project_root': content['project_root'], 'entry': content['entry'],
            'display_version_id': content['version_id']}


def thread_summary(thread):
    association = thread['association']
    anchor = association.get('anchor') or association.get('container') or thread['original_anchor']
    messages = [m for m in thread['messages'] if not m.get('deleted_at')]
    return {**thread_list_item(thread),
            'location_status': association['status'], 'reason': association.get('reason'),
            'unit_id': anchor.get('unit_id'), 'source': anchor.get('source'),
            'selection_deleted': (association.get('container') or {}).get('selection_deleted', False),
            'quote': thread['original_anchor']['quote'][:160], 'message_count': len(messages),
            'messages': [{'id': m['id'], 'author': m['author'], 'category': m['category'],
                          'preview': m['body'][:160]} for m in messages]}


def page_anchor(anchor):
    if anchor is None:
        return None
    fields = ('unit_id', 'kind', 'start', 'end', 'quote', 'unit_text', 'selector', 'order',
              'source', 'section_path', 'scope', 'subunit')
    return {key: anchor[key] for key in fields if key in anchor}


def page_association(association):
    return {**association, 'anchor': page_anchor(association.get('anchor')),
            'candidates': [{**candidate, 'anchor': page_anchor(candidate['anchor'])}
                           for candidate in association['candidates']]}


def original_excerpt(original, association):
    """Only repeat the original paragraph when its wording has changed."""
    result = {k: original[k] for k in ('quote', 'kind')}
    current = association.get('anchor')
    if current and 'unit_text' in original and original['kind'] == 'text' and original['unit_text'] != current['unit_text']:
        result['unit_text'] = original['unit_text']
    return result


def page_projection(value):
    """Keep UI messages/current anchors; omit duplicated historical text."""
    threads = []
    for thread in value['threads']:
        threads.append({**{k: v for k, v in thread.items() if k not in
                           ('original_anchor', 'current_anchor', 'associations', 'history', 'messages')},
                        'association': page_association(thread['association']),
                        'original_anchor': original_excerpt(thread['original_anchor'], thread['association']),
                        'messages': [{k: v for k, v in m.items() if k != 'edits'} for m in thread['messages']],
                        'history': [{'at': h['at'], 'method': h['method']} for h in thread['history']]})
    return {**value, 'threads': threads}


def request_body_projection(value, request):
    """Opt-in HTTP delta references unchanged submitted bodies instead of echoing them."""
    if not value.get('incremental'):
        return value
    if request['operation'] == 'batch':
        items = {item['id']: item for item in request['items']}
        receipts = [(receipt, items[receipt['id']]) for receipt in value['results'] if receipt['ok']]
    else:
        receipts = [(value.get('result') or {}, request)]
    references = {receipt.get('message_id', item.get('message_id')): item.get('id', 'single')
                  for receipt, item in receipts if 'body' in item}
    return {**value, 'threads': [{**thread, 'messages': [
        {**{k: v for k, v in message.items() if k != 'body'}, 'body_ref': references[message['id']]}
        if message['id'] in references else message for message in thread['messages']]}
        for thread in value['threads']]}
