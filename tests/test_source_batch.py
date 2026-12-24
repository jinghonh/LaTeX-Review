"""Grouped source edits never write until a matching preview is explicitly accepted."""
import hashlib

import pytest

from latex_review.annotations import AnnotationError, AnnotationStore
from test_annotations import create, mutate
from test_annotation_suggestions import setup
from test_report_annotations_browser import annotated_page
from test_review_checklist import create_thread


def suggestion(session, old, new):
    result = create(session, 'Alpha', suggested_replacement=dict(original_chunk=old, replacement_chunk=new))['result']
    return {key: result[key] for key in ('thread_id', 'message_id')}


def test_same_file_order_revision_and_preview_identity(tmp_path):
    _, session, path, first = setup(tmp_path)
    original = path.read_bytes()
    items = [first, suggestion(session, 'Alpha', 'A much longer title')]
    revision = session.metadata()['revision']
    preview = mutate(session, 'suggestions_preview', items=items)['result']
    assert preview['files'] == ['main.tex']
    assert 'A much longer title better gamma.' in preview['diff']
    assert original == path.read_bytes() and revision == session.metadata()['revision']
    with pytest.raises(AnnotationError, match='预览'):
        mutate(session, 'suggestions_apply', items=[first], preview_id=preview['preview_id'])
    assert original == path.read_bytes()
    result = mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert 'A much longer title better gamma.' in path.read_text()
    assert result['revision'] == revision + 1 and result['result']['source_changed']
    for thread in result['threads']:
        assert not thread['resolved']
        s = thread['messages'][0]['suggested_replacement']
        assert s['status'] == 'applied' and s['applied_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_batch_respects_readonly_and_current_revision(tmp_path, monkeypatch):
    from latex_review import project_profile
    _, session, path, first = setup(tmp_path)
    original = path.read_bytes()
    items = [first]
    preview = mutate(session, 'suggestions_preview', items=items)['result']
    with monkeypatch.context() as patch:
        patch.setattr(project_profile, 'load', lambda root: {'project': {'read_only': True}})
        with pytest.raises(AnnotationError, match='只读'):
            mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    create(session, 'Alpha')
    with pytest.raises(AnnotationError, match='预览'):
        mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert path.read_bytes() == original


def test_overlap_duplicate_stale_and_rollback(tmp_path, monkeypatch):
    from latex_review.annotations._storage import Database
    _, session, path, first = setup(tmp_path)
    original = path.read_bytes()
    with pytest.raises(AnnotationError, match='重叠'):
        mutate(session, 'suggestions_preview', items=[first, suggestion(session, 'beta gamma', 'new')])
    with pytest.raises(AnnotationError, match='重复'):
        mutate(session, 'suggestions_preview', items=[first, first])
    items = [first, suggestion(session, 'gamma', 'third')]
    preview = mutate(session, 'suggestions_preview', items=items)['result']
    path.write_bytes(original + b'\n')
    with pytest.raises(AnnotationError, match='过期'):
        mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert path.read_bytes() == original + b'\n'
    path.write_bytes(original)

    def fail(_):
        raise OSError('storage full')

    with monkeypatch.context() as patch:
        patch.setattr(Database, 'persist', staticmethod(fail))
        with pytest.raises(OSError, match='storage full'):
            mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert path.read_bytes() == original
    assert all(t['messages'][0]['suggested_replacement']['status']=='pending' for t in session.read()['threads'])


def test_second_file_write_failure_compensates_first(tmp_path, monkeypatch):
    from latex_review.annotations import _suggestions, build_content
    from latex_review.contract import ComparisonSource
    from latex_review.preview import render_preview
    from latex_review.sources import ProjectSource
    from latex_review.structure import parse_project
    main, part = tmp_path/'main.tex', tmp_path/'part.tex'
    main.write_text('\\documentclass{article}\n\\begin{document}\nAlpha beta.\n\n\\input{part}\n\\end{document}')
    part.write_text('Gamma delta.\n')
    project = parse_project(ProjectSource('new',tmp_path,'main.tex',ComparisonSource('directory',str(tmp_path))).expand())
    session = AnnotationStore.open(build_content(project,render_preview(None,project).html))
    items = [suggestion(session, 'Alpha', 'First')]
    result = create(session, 'Gamma', suggested_replacement=dict(original_chunk='delta', replacement_chunk='four'))['result']
    items.append({key:result[key] for key in items[0]})
    original = [p.read_bytes() for p in (main,part)]
    preview = mutate(session, 'suggestions_preview', items=items)['result']
    assert preview['files'] == ['main.tex','part.tex']
    replace = _suggestions.replace

    def fail_second(path, *args, **kwargs):
        if path == part:
            raise OSError('second file')
        replace(path, *args, **kwargs)

    monkeypatch.setattr(_suggestions, 'replace', fail_second)
    with pytest.raises(OSError, match='second file'):
        mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert [p.read_bytes() for p in (main, part)] == original
    monkeypatch.setattr(_suggestions, 'replace', replace)
    result = mutate(session, 'suggestions_apply', items=items, preview_id=preview['preview_id'])
    assert result['result']['files'] == ['main.tex', 'part.tex']
    assert 'First beta.' in main.read_text()
    assert part.read_text() == 'Gamma four.\n'


@pytest.mark.parametrize('width', [390,1280])
def test_preview_download_cancel_and_apply_in_local_report(annotated_page, tmp_path, width):
    page = annotated_page
    page.set_default_timeout(7000)
    page.set_viewport_size({'width': width,'height': 850})
    errors = []
    page.on('pageerror',lambda e:errors.append(str(e)))
    path = tmp_path/'new'/'main.tex'
    original = path.read_bytes()
    for old,new in [('Stable','Reliable'),('words','terms'),('Stable','Conflicting')]:
        create_thread(page, old, 'Test '+new, new)
    if width < 700:
        page.locator('#report-more>summary').click()
        page.locator('#report-more .open-checklist').click()
        page.locator('.checklist-body>select').select_option('suggestions')
    else:
        page.locator('#open-checklist').click()
        page.locator('button[data-group=suggestions]').click()
    page.locator('.open-source-batch').click()
    page.locator('#patch-all').check()
    assert page.locator('#patch-preview').is_disabled()
    assert '重叠' in page.locator('#source-batch [role=status]').inner_text()
    page.locator('.patch-list label').filter(has_text='Conflicting').locator('input').uncheck()
    page.locator('#patch-preview').click()
    page.locator('#patch-save').wait_for()
    with page.expect_download() as file:
        page.locator('#patch-save').click()
    assert 'Reliable 😀 terms' in file.value.path().read_text()
    assert path.read_bytes() == original
    page.once('dialog',lambda d:d.dismiss())
    page.locator('#patch-apply').click()
    assert path.read_bytes() == original
    page.once('dialog',lambda d:d.accept())
    page.locator('#patch-apply').click()
    page.wait_for_function("reviewAnnotations.getSnapshot().threads.filter(t=>reviewAnnotations.reviewInfo(t).applied).length===2")
    assert 'Reliable 😀 terms' in path.read_text()
    assert not page.evaluate('reviewAnnotations.getSnapshot().threads.some(t=>t.resolved)')
    assert not errors
