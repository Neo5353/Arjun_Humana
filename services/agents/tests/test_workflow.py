"""End-to-end test of a demo-mode workflow through the HTTP API."""
import json
import os
import tempfile

os.environ["AH_DATA_DIR"] = tempfile.mkdtemp()
os.environ["AH_DEMO"] = "1"
os.environ["AH_DEMO_PACE"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def events(r):
    return [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]


def test_full_workflow_and_harness_loop():
    with TestClient(app) as c:
        wid = c.post("/workflows").json()["id"]
        with c.stream("POST", f"/workflows/{wid}/chat", json={"text": "Estimate the cost savings of automating invoice processing"}) as r:
            evs = events(r)
        types = [e["type"] for e in evs]
        assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED", types[-3:]
        assert "RUN_ERROR" not in types

        wf = c.get(f"/workflows/{wid}").json()
        plan = wf["plan"]
        agents = [s["agent"] for s in plan["steps"]]
        assert agents[0] == "researcher" and "analyst" in agents and agents[-1] == "reviewer"
        assert all(s["status"] == "done" for s in plan["steps"]), [(s["id"], s["status"], s["error"]) for s in plan["steps"]]
        assert plan["status"] == "done" and plan["review_verdict"] == "pass_with_notes"
        # Harness² refinement ran on every step and found an improvement
        assert all(s["refinement"]["phase"] == "composed" and s["refinement"]["chosen"] for s in plan["steps"])
        kinds = {a["kind"] for a in wf["artifacts"]}
        assert {"document", "table", "chart", "review"} <= kinds
        # every step traced its tool calls
        assert all(any(t["kind"] == "action" for t in s["trace"]) for s in plan["steps"])
        art = wf["artifacts"][0]
        assert c.get(f"/workflows/{wid}/artifacts/{art['key']}").json()["data"]

        # harnessing-level recursion: lessons and proposed versions
        refl = plan["reflection"]
        assert refl["lessons"] and refl["proposals"]
        h = c.get("/harness").json()
        assert len(h["lessons"]) == len(refl["lessons"])
        vid = refl["proposals"][0]["id"]
        agent = refl["proposals"][0]["agent"]
        assert c.post(f"/harness/versions/{vid}/adopt").json()["agent"] == agent
        h = c.get("/harness").json()
        adopted = next(a for a in h["agents"] if a["agent"] == agent)
        assert adopted["harness"]["version"] >= 1 and len(adopted["harness"]["guardrails"]) >= len(adopted["base"]["guardrails"])

        # a second, similar task retrieves the lessons
        wid2 = c.post("/workflows").json()["id"]
        with c.stream("POST", f"/workflows/{wid2}/chat", json={"text": "Estimate the savings of automating expense report processing"}) as r:
            events(r)
        plan2 = c.get(f"/workflows/{wid2}").json()["plan"]
        assert any(s["lessons"] for s in plan2["steps"])

        # a question is answered without a new plan
        with c.stream("POST", f"/workflows/{wid2}/chat", json={"text": "What did the reviewer find?"}) as r:
            evs = events(r)
        assert not any(e["type"] == "STATE_SNAPSHOT" for e in evs)
        assert c.get(f"/workflows/{wid2}").json()["plan"]["id"] == plan2["id"]


def test_harness_edit_and_reset():
    with TestClient(app) as c:
        h = next(a for a in c.get("/harness").json()["agents"] if a["agent"] == "writer")["harness"]
        h["guardrails"].append("Keep documents under two pages.")
        assert c.put("/harness/writer", json={"spec": h}).json()["version"] >= 1
        cur = next(a for a in c.get("/harness").json()["agents"] if a["agent"] == "writer")["harness"]
        assert "Keep documents under two pages." in cur["guardrails"]
        c.post("/harness/writer/reset")
        cur = next(a for a in c.get("/harness").json()["agents"] if a["agent"] == "writer")["harness"]
        assert cur["version"] == 0


def test_safe_eval_and_url_guard():
    from app.agents.tools import fetch_text, safe_eval
    assert safe_eval("(1200 - 950) / 950 * 100") > 26
    assert safe_eval("round(sqrt(16) + max(1, 2), 1)") == 6
    for bad in ("__import__('os')", "open('x')", "2 ** 1000"):
        try:
            safe_eval(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert "not a public host" in fetch_text("http://127.0.0.1:8000/health")
    assert "only http" in fetch_text("file:///etc/passwd")
