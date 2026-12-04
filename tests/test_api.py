"""Web API with temp folders, a fake LLM and a fake job runner (no paid APIs)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adforge.api.app import create_app
from adforge.memory.store import latest_decisions, list_rules
from adforge.models.qa import QAItem, QAReport, RunQAReport, dump_report
from tests.planner_helpers import BRIEF_PATH
from tests.test_export import fake_run

RUN = "20261204-120000-running-shoe"


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    fake_run(root)
    return root


@pytest.fixture
def client(runs: Path, tmp_path: Path) -> TestClient:
    return TestClient(create_app(runs, web_dist=tmp_path / "no-web"))


def _needs_attention(runs: Path) -> None:
    report = QAReport(video="hook_2.mp4", status="needs_attention", items=[
        QAItem(check="captions_match", passed=False, detail="caption 'Strive' but heard 'stride'")
    ])  # fmt: skip
    qa = RunQAReport()
    qa.add("hook_2", report)
    dump_report(qa, runs / RUN / "qa_report.json")


def test_meta_lists_examples_and_hides_keys(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret-value-123")
    monkeypatch.setenv("ADFORGE_LLM", "openai")
    body = client.get("/api/meta").json()
    assert body["formats"] == ["vo_broll", "ai_ugc"] and "upbeat" in body["music_moods"]
    assert body["caption_styles"] == ["hormozi", "kinetic_stack"]
    assert body["providers"]["llm"] == "openai" and body["providers"]["llm_ready"] is True
    assert {e["name"] for e in body["examples"]} >= {"running_shoe", "running_shoe_ugc"}
    assert "sk-test-secret" not in json.dumps(body)


def test_runs_list_and_detail(client: TestClient) -> None:
    (summary,) = client.get("/api/runs").json()
    assert summary["name"] == RUN and summary["rendered"] == 1 and summary["approved"] == 0
    assert summary["created"] == "2026-12-04T12:00:00"
    detail = client.get(f"/api/runs/{RUN}").json()
    assert [v["index"] for v in detail["variants"]] == [1, 2, 3, 4, 5]
    v2 = detail["variants"][1]
    assert (
        v2["video_url"] == f"/media/runs/{RUN}/variants/hook_2.mp4" and v2["angle"] == "bold_claim"
    )
    assert detail["variants"][0]["video_url"] is None
    poster = client.get(v2["poster_url"])
    assert poster.status_code == 200 and poster.content[:2] == b"\xff\xd8"  # JPEG
    video = client.get(v2["video_url"], headers={"Range": "bytes=0-99"})
    assert video.status_code == 206 and len(video.content) == 100  # seekable


@pytest.mark.parametrize("name", ["..", "%2E%2E", "nope", "a%2F..%2Fb", "..%2F..%2Fetc"])
def test_unknown_or_escaping_run_names_are_404(client: TestClient, name: str) -> None:
    assert client.get(f"/api/runs/{name}").status_code == 404


def test_approve_exports_and_reject_records(client: TestClient, tmp_path: Path) -> None:
    out = client.post(f"/api/runs/{RUN}/variants/2/approve", json={"note": "great"})
    assert out.status_code == 200, out.text
    assert (tmp_path / "exports" / out.json()["export"]).is_file()
    assert client.get("/api/runs").json()[0]["approved"] == 1
    assert client.post(f"/api/runs/{RUN}/variants/1/approve", json={}).status_code == 404
    client.post(f"/api/runs/{RUN}/variants/2/reject", json={"note": "changed my mind"})
    assert latest_decisions(RUN)["hook_2"].decision == "rejected"


def test_needs_attention_requires_force(client: TestClient, runs: Path) -> None:
    _needs_attention(runs)
    blocked = client.post(f"/api/runs/{RUN}/variants/2/approve", json={})
    assert blocked.status_code == 409 and "needs attention" in blocked.json()["detail"]
    forced = client.post(f"/api/runs/{RUN}/variants/2/approve", json={"force": True})
    assert forced.status_code == 200


def test_propose_then_save_and_switch_off(client: TestClient, monkeypatch) -> None:
    import adforge.llm.factory as llm_factory
    from adforge.llm.fake import FakeLLMClient
    from tests.test_rule_writer import _proposal

    monkeypatch.setattr(llm_factory, "get_llm_client", lambda: FakeLLMClient([_proposal()]))
    note = {"run": RUN, "variant": 2, "note": "captions too small"}
    proposed = client.post("/api/rules/propose", json=note)
    assert proposed.status_code == 200, proposed.text
    body = proposed.json()
    assert body["rule"]["style_changes"] == {"captions.font_size": 104}
    assert body["before"]["captions.font_size"] == 86 and list_rules() == []  # not saved yet

    saved = client.post("/api/rules", json=body["rule"]).json()
    assert saved["id"] == 1 and client.get("/api/rules").json()[0]["rule_text"]
    assert client.post("/api/rules/1/off").status_code == 200
    assert client.get("/api/rules").json()[0]["active"] is False
    assert client.post("/api/rules/9/off").status_code == 404


def test_unsafe_rule_is_refused(client: TestClient) -> None:
    rule = {"scope": "global", "rule_text": "Captions near the bottom", "applies_to": ["style"],
            "style_changes": {"captions.center_y": 1800}}  # fmt: skip
    refused = client.post("/api/rules", json=rule)
    assert refused.status_code == 400 and "250..1520" in refused.json()["detail"]
    assert client.post("/api/rules", json={**rule, "scope": "brand"}).status_code == 400


def test_invalid_brief_gives_field_errors(client: TestClient) -> None:
    brief = json.loads(BRIEF_PATH.read_text())
    brief["target_length_s"] = 90
    del brief["cta"]
    errors = client.post("/api/jobs", json={"brief": brief}).json()["detail"]
    fields = {tuple(e["loc"][-1:]) for e in errors}
    assert ("target_length_s",) in fields and ("cta",) in fields


def test_job_progress_with_fake_runner(runs: Path, tmp_path: Path) -> None:
    seen = []

    def runner(brief, name, runs_dir, progress, variants):
        seen.append((brief.product, name, runs_dir))
        for stage in ("plan", "voice", "render: hook 1 (1/1)"):
            progress(stage)
        return RUN

    client = TestClient(create_app(runs, job_runner=runner, web_dist=tmp_path / "no-web"))
    brief = json.loads(BRIEF_PATH.read_text())
    job = client.post("/api/jobs", json={"brief": brief}).json()
    assert job["status"] in ("queued", "running", "done")
    assert job["name"] == "stride-one-running-shoe"
    client.app.state.jobs.wait_idle()
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done" and done["run"] == RUN
    assert done["stages"] == ["plan", "voice", "render: hook 1 (1/1)"]
    assert seen[0][2] == runs.resolve()
    assert client.get("/api/jobs").json()[0]["id"] == job["id"]


def test_failed_job_reports_the_error(runs: Path, tmp_path: Path) -> None:
    def runner(brief, name, runs_dir, progress, variants):
        progress("plan")
        raise RuntimeError("LLM ran out of credits")

    client = TestClient(create_app(runs, job_runner=runner, web_dist=tmp_path / "no-web"))
    job = client.post("/api/jobs", json={"brief": json.loads(BRIEF_PATH.read_text())}).json()
    client.app.state.jobs.wait_idle()
    failed = client.get(f"/api/jobs/{job['id']}").json()
    assert failed["status"] == "failed" and "ran out of credits" in failed["error"]


def test_serves_the_built_web_app(runs: Path, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    client = TestClient(create_app(runs, web_dist=dist))
    assert client.get("/runs/abc").text == "<div id=root></div>"  # client-side route
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/api/nope").status_code == 404


def test_real_pipeline_job_with_fake_providers(tmp_path: Path, monkeypatch) -> None:
    """POST /api/jobs runs the actual pipeline (fake LLM, voice and Whisper; 1 hook rendered)."""
    import adforge.assets.voice.factory as voice_factory
    import adforge.llm.factory as llm_factory
    from adforge.assets.voice.fake import FakeVoice
    from adforge.llm.fake import FakeLLMClient
    from adforge.pipeline import factory
    from tests.planner_helpers import good_plan
    from tests.test_run import CaptionEcho, body_edit

    monkeypatch.setattr(llm_factory, "get_llm_client",
                        lambda: FakeLLMClient([json.dumps(good_plan()), body_edit()]))  # fmt: skip
    monkeypatch.setattr(voice_factory, "get_voice_provider", FakeVoice)
    monkeypatch.setattr(factory, "qa_transcriber", CaptionEcho)
    client = TestClient(create_app(tmp_path / "runs", web_dist=tmp_path / "no-web"))
    brief = json.loads(BRIEF_PATH.read_text())
    job = client.post("/api/jobs", json={"brief": brief, "variants": [1]}).json()
    client.app.state.jobs.wait_idle(timeout=300)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done", done
    assert done["stages"][0].startswith("plan") and done["stages"][-1] == "done"
    assert "render: hook 1 (1/1)" in done["stages"]
    detail = client.get(f"/api/runs/{done['run']}").json()
    assert detail["qa_status"] == "passed"
    assert detail["variants"][0]["qa"]["status"] == "passed"
    assert detail["variants"][1]["video_url"] is None  # only hook 1 rendered
