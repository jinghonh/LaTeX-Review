"""Browser contract for discovering and confirming knowledge candidates."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


SCRIPT = Path(__file__).parents[1] / "src/latex_review/review_knowledge.js"


def test_candidate_discovery_and_batch_confirmation():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("LATEX_REVIEW_BROWSER"))
        page = browser.new_page()
        try:
            evidence = {
                "entry": "main.tex", "file": "main.tex", "file_sha256": "0" * 64,
                "content_id": "content", "start": 0, "end": 10, "quote": "Reachable Set",
                "include_instance": "main", "start_line": 1, "start_column": 1,
                "end_line": 1, "end_column": 12, "reliability": "exact", "reason": None,
            }
            candidate = {
                "candidate_id": "candidate-one", "kind": "concept", "canonical_name": "Reachable Set",
                "name": "Reachable Set", "source": "heuristic", "origin": "heuristic",
                "status": "candidate", "review_state": "unreviewed", "lifecycle": "current",
                "input_id": "input-current", "content_id": "content", "knowledge_revision": 0,
                "run_id": "run-one", "scope": {"id": "body", "domain": "body"},
                "sources": [evidence], "evidence": [evidence], "operation_history": [],
            }
            registry = {"schema_version": "1.0", "revision": 0, "concepts": [], "symbol_bindings": [],
                        "occurrences": [], "relations": [], "exceptions": [], "decisions": []}
            envelope = {"source": "project", "revision": 0, "content_hash": "hash-v0", "status": "ok",
                        "path": "/paper/.latex-review-knowledge.json", "registry": registry, "alternatives": []}
            page.route("http://localhost/candidate-test", lambda route: route.fulfill(
                body='<section id="knowledge"></section>', content_type="text/html"))
            page.goto("http://localhost/candidate-test")
            page.evaluate("""({envelope, candidate}) => {
              window.calls = [];
              window.envelope = structuredClone(envelope);
              window.candidate = structuredClone(candidate);
              window.reviewWorkspace = {
                panels: {knowledge: document.getElementById('knowledge')},
                capability: {available: true, stale: false, paper_id: 'paper', capabilities: {knowledge: true}},
                report: {input_id: 'input-current', input: {entry: 'main.tex'}},
                element(tag, text, attrs={}) { const node=document.createElement(tag); if(text!==undefined) node.textContent=text; Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v)); return node; },
                button(text, fn) { const node=document.createElement('button'); node.type='button'; node.textContent=text; node.onclick=fn; return node; },
                showEvidence(value) { window.evidence=value; },
                async api(path, body) {
                  window.calls.push({path, body});
                  if (path === 'knowledge') return structuredClone(window.envelope);
                  if (path.includes('/evidence')) return {units: [{node_id: 'node', evidence: [evidence]}], next_cursor: null};
                  if (path === 'knowledge/discover') return {candidates: [structuredClone(candidate)], total: 1, input_id: 'input-current', content_id: 'content'};
                  if (path === 'knowledge/candidates') return {candidates: [structuredClone(candidate)], total: 1, status: 'current'};
                  if (path === 'knowledge/candidates/decisions') {
                    const updated = {...candidate, status: 'confirmed', review_state: 'confirmed'};
                    const next = structuredClone(window.envelope);
                    next.revision = 1; next.content_hash = 'hash-v1';
                    next.registry.revision = 1;
                    next.registry.concepts.push(body.decisions[0].changes);
                    window.envelope = next;
                    return {knowledge: next, candidates: [updated]};
                  }
                  throw new Error('unexpected path ' + path);
                }
              };
            }""", {"envelope": envelope, "candidate": candidate})
            page.add_script_tag(path=str(SCRIPT))
            page.get_by_text("登记概念 / 术语 / 缩写", exact=True).wait_for()
            page.get_by_role("button", name="发现候选", exact=True).click()
            page.get_by_text("发现 1 个候选；候选仍需作者确认。", exact=True).wait_for()
            page.get_by_role("button", name="查看候选原文证据", exact=True).click()
            page.get_by_label("选择候选 candidate-one", exact=True).check()
            page.locator('input[aria-label="候选名称 candidate-one"]').fill("Confirmed Reachable Set")
            page.get_by_role("button", name="批量确认选中候选", exact=True).click()
            page.get_by_text("已确认候选并写入知识；请复检论文。", exact=True).wait_for()
            decision = next(call for call in page.evaluate("calls") if call["path"] == "knowledge/candidates/decisions")
            assert decision["body"]["expected_revision"] == 0
            assert decision["body"]["decisions"][0]["changes"]["canonical_name"] == "Confirmed Reachable Set"
            assert page.evaluate("window.evidence.evidence[0].file") == "main.tex"
        finally:
            browser.close()
