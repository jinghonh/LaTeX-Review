"""Install shared reading data, controls and scripts for both report modes."""
from dataclasses import dataclass
from importlib.resources import files
import json

from .structure import ParsedProject
from .ui import icon


@dataclass(frozen=True)
class ReadingFeatures:
    section_toggle: str
    section_directory: str
    translation_mode: str
    translation_actions: str
    translation_status: str
    scripts: str


def _data(identifier: str, value: object) -> str:
    content = json.dumps(value, ensure_ascii=False).replace('<', '\\u003c')
    return f'<script type="application/json" id="{identifier}">{content}</script>'


def _script(name: str, revision: int | None = None) -> str:
    if name == 'annotation_delivery.js':
        from .annotations._suggestions import delivery_script
        content = delivery_script()
    else:
        content = files('latex_review').joinpath(name).read_text(encoding='utf-8')
    if revision is not None:
        content = content.replace('LIVE_REVISION', str(revision))
    return '<script>' + content + '</script>'


def _cited_entries(project: ParsedProject) -> dict:
    cited = {key for node in project.nodes for key in node.citations}
    return {key: {'title': entry.title, 'author': entry.author, 'year': entry.year}
            for key, entry in project.bibliography.items()
            if key in cited and f'bib:{key}' not in project.labels}


def build_reading(new: ParsedProject, units: list[dict], *, old: ParsedProject | None = None,
                  pairs: tuple[tuple[str, str], ...] = (), fingerprint: str = '',
                  revision: int = 1, rounds: dict | None = None) -> ReadingFeatures:
    live = old is None
    projects = [('new', new)] if live else [('old', old), ('new', new)]
    nodes = [{'side': side, 'id': node.review.id, 'type': node.review.type,
              'parent': node.review.parent_id, 'section': list(node.review.section_path),
              'citations': list(node.citations)}
             for side, project in projects for node in project.nodes]
    reader_data = {'nodes': nodes, 'live': True} if live else {'nodes': nodes, 'fingerprint': fingerprint}
    if rounds:
        reader_data['rounds'] = rounds
        from .review_rounds import bookmark_signatures
        for side, project in projects:
            signatures = bookmark_signatures(project, rounds.get('graphics', {}) if side == 'new' else {})
            for entry in nodes:
                if entry['side'] == side and entry['id'] in signatures:
                    entry['bookmark'] = signatures[entry['id']]
        # Supplemental structure only. Raw manuscript text stays in diff.json.
        for entry, node in zip(nodes, old.nodes):
            if node.labels:
                entry['labels'] = list(node.labels)
        for entry, node in zip(nodes[len(old.nodes):], new.nodes):
            entry['offset'] = node.expanded_start
            for key in ('labels', 'assets', 'references'):
                if values := getattr(node, key):
                    entry[key] = list(values)
    data = (_data('reader-data', reader_data)
            + _data('translation-units', [{k: v for k, v in unit.items() if k != 'sentences'} for unit in units])
            + _data('translation-results', {}) + _script('report_motion.js'))
    if live:
        scripts = (data + _script('report_annotations.js') + _script('annotation_delivery.js')
                   + _script('report_translation.js') + _script('report_sections.js')
                   + _script('report_search.js') + _script('live_reader.js', revision))
    else:
        pair_data = json.dumps(pairs, ensure_ascii=False).replace('<', '\\u003c')
        scripts = (data + '<script>window.reviewNodePairs=' + pair_data + ';</script>'
                   + _script('report_interaction.js') + _script('report_sections.js')
                   + _script('report_search.js') + _script('report_rounds.js') + _script('report_reader.js')
                   + _script('report_translation.js') + _script('report_annotations.js')
                   + _script('annotation_delivery.js'))
    scripts += _data('reference-data', {side: _cited_entries(project) for side, project in projects})
    scripts += _script('report_references.js') + _script('report_checklist.js') + _script('report_patch.js')
    if not live:
        scripts += (_script('report_revision.js') + _script('report_consistency.js')
                    + _script('report_evidence.js') + _script('report_responses.js')
                    + _script('report_places.js') + _script('report_preferences.js')
                    + _script('report_links.js') + _script('report_archive.js')
                    + _script('report_team_data.js') + _script('report_team.js') + _script('report_assist.js')
                    + _script('report_backup.js') + _script('report_inspect.js')
                    + _script('report_preflight.js')
                    + _script('report_workspace.js'))
    options = [('bilingual', '英中对照'), ('original', '英文原文')]
    if not live:
        options.reverse()
    mode = ('<label class="control-field"><span>译文显示</span><select id="translation-mode">'
            + ''.join(f'<option value="{value}">{label}</option>' for value, label in options)
            + '</select></label>')
    actions = ('<div class="translation-actions"><button type="button" id="translate-all">'
               + icon('languages') + ('翻译全文' if live else '翻译全部变更') + '</button>'
               + '<button type="button" id="translation-cancel" hidden disabled>停止翻译</button>'
               + '<button type="button" id="translation-export">' + icon('download')
               + ('导出英中对照 HTML' if live else '导出译文报告') + '</button></div>')
    status_tag = 'p' if live else 'span'
    status = f'<{status_tag} id="translation-status" role="status">' + (
        '按需翻译标题、摘要、正文和图注；表格和参考文献保留原文。' if live else
        '点击后翻译变更段落、标题和图注；表格暂不翻译。') + f'</{status_tag}>'
    toggle = '<button type="button" id="toggle-sections" title="章节目录" aria-expanded="false" aria-controls="sections-side">' + icon('list-tree') + '章节</button>'
    directory = ('<nav id="sections-side" aria-label="章节目录" hidden><div class="directory-heading">'
                 + icon('list-tree') + '<h2>章节目录</h2><button type="button" id="close-sections">收起</button></div>'
                 + ('' if live else '<p class="section-legend">变更总数 · 未审阅</p>')
                 + '<ol id="section-tree"></ol></nav>'
                 + '<template id="annotation-icon">' + icon('message-square-text') + '</template>')
    return ReadingFeatures(toggle, directory, mode, actions, status, scripts)
