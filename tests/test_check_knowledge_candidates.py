"""Deterministic knowledge discovery stays separate from author-confirmed knowledge."""
import pytest

from latex_review.checks.service import CheckCoordinator, CheckError
from latex_review.identity import paper_identity


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "paper"
    root.mkdir()
    (root / "main.tex").write_text(r"""\documentclass{article}
\title{Reachable Set Learning}
\begin{document}
\begin{abstract}
The Reachable Set (RS) is defined as a compact set of states.
\end{abstract}
\input{chapter}
\end{document}
""")
    (root / "chapter.tex").write_text(r"""The Neural Operator (NO) maps input data.
Where $x$ denotes state and $u$ is input.
""")
    identity = paper_identity(root, root / "main.tex", require_entry=True)
    service = CheckCoordinator(tmp_path / "state", lambda paper_id: identity if paper_id == identity["paper_id"] else None)
    yield root, identity, service
    service.close()
    for context in service.papers.values():
        context["executor"].shutdown(wait=True)


def _checked(service, paper_id):
    task = service.start(paper_id, {})
    service._paper(paper_id)["executor"].submit(lambda: None).result(timeout=20)
    assert service.run(paper_id, task["run_id"])["state"] in {"completed", "partial"}
    return service.report(paper_id)


def _discover(service, paper_id):
    report = _checked(service, paper_id)
    return report, service.discover_candidates(paper_id, {"input_id": report["input_id"]})


def test_discovery_returns_typed_exact_candidates_without_writing_source_or_knowledge(project):
    root, identity, service = project
    before = {path.name: path.read_bytes() for path in root.glob("*.tex")}
    report, result = _discover(service, identity["paper_id"])

    assert {candidate["kind"] for candidate in result["candidates"]} >= {"concept", "term", "acronym", "symbol"}
    assert result["input_id"] == report["input_id"]
    assert result["content_id"] == report["input"]["content_id"]
    assert result["source"] == "heuristic"
    assert all(candidate["status"] == "candidate" for candidate in result["candidates"])
    assert all(candidate["input_id"] == report["input_id"] for candidate in result["candidates"])
    assert all(candidate["sources"] and all(source["reliability"] == "exact" for source in candidate["sources"])
               for candidate in result["candidates"])
    assert any(source["file"] == "chapter.tex" for candidate in result["candidates"] for source in candidate["sources"])
    assert service.knowledge(identity["paper_id"])["status"] == "missing"
    assert {path.name: path.read_bytes() for path in root.glob("*.tex")} == before


def test_batch_confirmation_rejection_persists_audit_and_confirmed_knowledge(project):
    root, identity, service = project
    report, result = _discover(service, identity["paper_id"])
    concept = next(candidate for candidate in result["candidates"] if candidate["kind"] == "concept")
    rejected = next(candidate for candidate in result["candidates"] if candidate["kind"] == "acronym")
    current = service.knowledge(identity["paper_id"])
    response = service.decide_candidates(identity["paper_id"], {
        "input_id": report["input_id"],
        "expected_source": current["source"],
        "expected_revision": current["revision"],
        "expected_hash": current["content_hash"],
        "decisions": [
            {"candidate_id": concept["candidate_id"], "action": "confirm", "reason": "作者确认正式概念",
             "changes": {"canonical_name": "Confirmed Reachable Set"}, "decision_id": "confirm-1"},
            {"candidate_id": rejected["candidate_id"], "action": "reject", "reason": "作者拒绝缩写候选",
             "changes": {}, "decision_id": "reject-1"},
        ],
    })

    registry = response["knowledge"]["registry"]
    assert response["knowledge"]["revision"] == current["revision"] + 1
    assert [item["canonical_name"] for item in registry["concepts"]] == ["Confirmed Reachable Set"]
    assert len(registry["decisions"]) == 1
    states = {item["candidate_id"]: item["status"] for item in response["candidates"]}
    assert states[concept["candidate_id"]] == "confirmed"
    assert states[rejected["candidate_id"]] == "rejected"
    assert root.joinpath(".latex-review-knowledge.json").is_file()

    refreshed = service.candidates(identity["paper_id"])
    assert {item["candidate_id"]: item["status"] for item in refreshed["candidates"]}[concept["candidate_id"]] == "confirmed"
    assert service.knowledge(identity["paper_id"])["registry"] == registry


def test_candidate_edit_is_a_separate_recorded_operation(project):
    _, identity, service = project
    report, result = _discover(service, identity["paper_id"])
    candidate = next(item for item in result["candidates"] if item["kind"] == "concept")
    current = service.knowledge(identity["paper_id"])
    edited = service.decide_candidates(identity["paper_id"], {
        "input_id": report["input_id"], "expected_source": current["source"],
        "expected_revision": current["revision"], "expected_hash": current["content_hash"],
        "decisions": [{"candidate_id": candidate["candidate_id"], "action": "edit",
                       "reason": "作者修正名称", "changes": {"canonical_name": "Edited Concept"},
                       "decision_id": "edit-1"}],
    })
    edited_candidate = next(item for item in edited["candidates"] if item["candidate_id"] == candidate["candidate_id"])
    assert edited_candidate["status"] == "candidate"
    assert edited_candidate["canonical_name"] == "Edited Concept"
    assert edited_candidate["operation_history"][0]["action"] == "edit"
    assert service.knowledge(identity["paper_id"])["revision"] == current["revision"]


def test_source_change_marks_old_candidates_stale_and_blocks_confirmation(project):
    root, identity, service = project
    report, result = _discover(service, identity["paper_id"])
    candidate = result["candidates"][0]
    (root / "chapter.tex").write_text("The source changed before author confirmation.\n")
    stale = service.candidates(identity["paper_id"])
    assert stale["status"] == "stale"
    assert all(item["lifecycle"] == "stale" for item in stale["candidates"])
    current = service.knowledge(identity["paper_id"])
    with pytest.raises(CheckError, match="过期"):
        service.decide_candidates(identity["paper_id"], {
            "input_id": report["input_id"], "expected_source": current["source"],
            "expected_revision": current["revision"], "expected_hash": current["content_hash"],
            "decisions": [{"candidate_id": candidate["candidate_id"], "action": "confirm",
                           "reason": "过期候选不能确认", "changes": {}, "decision_id": "stale-1"}],
        })
