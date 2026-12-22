import importlib.util
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "setup-noveum"
SKILL = PLUGIN / "skills" / "setup-noveum"
SCRIPT = SKILL / "scripts" / "noveum_first_test.py"
KEY = "nv_test_key_value"
LK_SECRET = "livekit-secret-value"


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location("noveum_first_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.POLL_EVERY_S = 0
    return module


def scorer(name, score, **extra):
    return {"scorerName": name, "scorerType": "telephony", "status": "scored", "score": score,
            "passed": score >= 7, "reasoning": f"{name} | reason", "error": None,
            "metadata": {}, **extra}


def finished_call(**extra):
    return {
        "callId": "call_1", "status": "completed", "durationSeconds": 61.4,
        "transcript": [
            {"role": "assistant", "displayName": "assistant", "content": "Hello, Acme."},
            {"role": "user", "displayName": "user", "content": "Move my booking."},
            {"role": "assistant", "displayName": "assistant", "content": ""},
        ],
        "recordingUrl": "https://storage.example/signed?sig=SIGNED",
        "evaluationRequested": True, "ingestion": {"status": "completed", "error": None},
        "eval": {
            "status": "completed", "score": 6.0, "passed": False, "error": None,
            "scorerResults": {
                "toxicity_scorer": scorer("toxicity", 10),
                "assistant_latency_scorer": scorer("assistant_latency", 0),
                "instruction_adherence_scorer": scorer("instruction_adherence", 2),
                "mos_scorer": scorer("mos", -1, status="errored", error="no audio"),
                "item_summary_scorer": scorer(
                    "item_summary", 6, metadata={"headline": "Booking was not moved"}),
            },
        },
        "error": None, **extra,
    }


class FakeNoveum:
    def __init__(self):
        self.requests, self.projects, self.configs = [], set(), {}
        self.created, self.create_status = {}, []
        self.results, self.agents, self.create_agent_status = [], {}, []

    def voice(self, method, path, body):
        route, _, query = path.partition("?")
        if route == "/v1/voice/voices":
            voices = [{"id": "v1", "name": "Sarah", "gender": "female", "accent": "american",
                       "age": None, "languages": ["English"]}]
            speaks = "language=English" in query or (
                "language=Kannada" in query and "eleven_v3" in query)
            return 200, {"voices": voices if speaks else []}
        if route == "/v1/voice/agents" and method == "POST":
            agent = {"id": f"agent_{len(self.agents) + 1}", "name": body["name"],
                     "projectId": body["projectId"], "latestVersion": 1, "numbers": []}
            self.agents[agent["id"]] = [agent, body["spec"]]
            if self.create_agent_status:
                return self.create_agent_status.pop(0), {"message": "upstream error"}
            return 200, {"agent": agent}
        if route == "/v1/voice/agents":
            return 200, {"agents": [agent for agent, _ in self.agents.values()]}
        agent_id = route.split("/")[4]
        agent, spec = self.agents[agent_id]
        if method == "POST":
            if body["baseVersion"] != agent["latestVersion"]:
                return 409, {"message": "stale"}
            agent["latestVersion"] += 1
            self.agents[agent_id][1] = body["spec"]
            return 200, {"version": {"version": agent["latestVersion"]}}
        return 200, {"agent": agent, "version": {"version": agent["latestVersion"], "spec": spec}}

    def handle(self, method, path, body, headers):
        self.requests.append((method, path, body, headers))
        route = path.split("?")[0]
        if headers.get("Authorization") != f"Bearer {KEY}":
            return 401, {"error": {"message": "Unauthorized"}}
        if route == "/v1/status":
            return 200, {"plan": {"key": "free"}, "usage": {"credits_available": 749}}
        if route == "/v1/billing/estimate":
            return 200, {"highCredits": 80, "holdCredits": 90, "available": 749, "canStart": True, "shortBy": 0}
        if route.startswith("/v1/voice/"):
            return self.voice(method, path, body)
        if route == "/v1/projects" and method == "POST":
            self.projects.add(body["id"])
            return 201, body
        if route.startswith("/v1/projects/"):
            known = route.rsplit("/", 1)[1] in self.projects
            return (200, {}) if known else (404, {"message": "Project not found"})
        if route == "/v1/novasynth/agent-config":
            project = path.split("projectId=")[1]
            if method == "PUT":
                self.configs[project] = body
            config = self.configs.get(project)
            return (200, {"config": config}) if config else (404, {"message": "not found"})
        if route == "/v1/developer/calls":
            key = headers["Idempotency-Key"]
            self.created.setdefault(key, f"call_{len(self.created) + 1}")
            if self.create_status:
                return self.create_status.pop(0), {"message": "upstream error"}
            return 202, {"callId": self.created[key],
                         "projectId": body.get("projectId", "__dev_api__"),
                         "estimatedCost": {"credits": 80}}
        if route.startswith("/v1/developer/calls/"):
            return 200, self.results.pop(0) if len(self.results) > 1 else self.results[0]
        return 404, {"message": f"unexpected {method} {path}"}


@pytest.fixture
def noveum(monkeypatch, tmp_path):
    fake = FakeNoveum()

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size)) if size else None
            status, payload = fake.handle(self.command, self.path, body, dict(self.headers))
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = respond

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("NOVEUM_ORG_SLUG", "NOVEUM_PROJECT", "LIVEKIT_URL", "LIVEKIT_API_KEY",
                 "LIVEKIT_API_SECRET", "http_proxy", "HTTP_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NOVEUM_API_KEY", KEY)
    monkeypatch.setenv("NOVEUM_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.chdir(tmp_path)
    fake.results = [finished_call()]
    yield fake
    server.shutdown()


def write_plan(**changes):
    plan = {
        "endpoint": {"type": "phone", "phoneNumber": "+14155550123", "phoneCountryCode": "+1"},
        "persona": {"name": "Busy customer", "goal": "Move a booking"},
        "scenario": {"name": "Move", "description": "Ask to move a booking."},
        **changes,
    }
    Path("noveum-test.json").write_text(json.dumps(plan))
    return ["call", "--plan", "noveum-test.json"]


def paths(fake, method=None):
    return [p for m, p, _, _ in fake.requests if method in (None, m)]


def test_preview_places_no_call_and_changes_nothing(tool, noveum, capsys):
    Path("prompt.txt").write_text("You book tables.")
    assert tool.main(write_plan(projectId="acme", systemPromptFile="prompt.txt")) == 0
    assert paths(noveum) == [
        "/v1/novasynth/agent-config?projectId=acme", "/v1/billing/estimate"]
    out = capsys.readouterr().out
    assert "+14155550123" in out and "up to 80" in out and "no call has been placed" in out


def test_full_run_sets_the_prompt_and_writes_the_report(tool, noveum, capsys):
    Path("prompt.txt").write_text("You book tables.")
    noveum.results = [
        {"callId": "call_1", "status": "running", "eval": None},
        finished_call(ingestion={"status": "pending"}, eval=None),
        finished_call(eval={"status": "eval_running"}),
        finished_call(),
    ]
    args = write_plan(projectId="acme", systemPromptFile="prompt.txt")
    assert tool.main([*args, "--yes"]) == 0
    assert noveum.configs["acme"] == {"systemPrompt": "You book tables.", "agentType": "voice"}
    report = Path(".noveum/report.md").read_text()
    assert "1 of 3 checks passed, 2 need a look" in report
    assert "Booking was not moved" in report
    assert report.index("assistant latency") < report.index("instruction adherence")
    assert "reason \\| " not in report and "latency \\| reason" in report
    assert "mos: no audio" in report
    assert "**Test caller:** Move my booking." in report
    assert "SIGNED" not in report + capsys.readouterr().out
    assert Path(".noveum/.gitignore").read_text() == "*\n"


def test_default_project_does_not_report_the_generic_instruction_check(tool, noveum):
    assert tool.main([*write_plan(), "--yes"]) == 0
    report = Path(".noveum/report.md").read_text()
    assert "1 of 2 checks passed" in report
    assert "says nothing about this agent" in report


def test_existing_prompt_is_never_overwritten(tool, noveum, capsys):
    noveum.projects.add("acme")
    noveum.configs["acme"] = {"systemPrompt": "Production prompt"}
    Path("prompt.txt").write_text("Something else")
    assert tool.main([*write_plan(projectId="acme", systemPromptFile="prompt.txt"), "--yes"]) == 0
    assert "PUT" not in [m for m, *_ in noveum.requests]
    assert "left unchanged" in capsys.readouterr().out


def test_an_edited_prompt_replaces_the_one_an_earlier_run_saved(tool, noveum, capsys):
    args = write_plan(projectId="acme", systemPromptFile="prompt.txt")
    Path("prompt.txt").write_text("You book tables.")
    assert tool.main(args) == 0
    assert "16 characters, saved to the project" in capsys.readouterr().out
    assert tool.main([*args, "--yes"]) == 0
    noveum.configs["acme"].update(isInbound=True)
    assert tool.main(args) == 0
    assert "already saved to the project" in capsys.readouterr().out
    Path("prompt.txt").write_text("You book tables politely.")
    assert tool.main(args) == 0
    assert "replaces the one an earlier run saved" in capsys.readouterr().out
    assert noveum.configs["acme"]["systemPrompt"] == "You book tables."
    assert tool.main([*args, "--yes"]) == 0
    assert noveum.configs["acme"] == {"systemPrompt": "You book tables politely.",
                                      "agentType": "voice", "isInbound": True}
    noveum.configs["acme"]["systemPrompt"] = "Changed in the app"
    Path("prompt.txt").write_text("Third version")
    capsys.readouterr()
    assert tool.main(args) == 0
    assert "NOT the one in this plan" in capsys.readouterr().out
    assert tool.main([*args, "--yes"]) == 0
    assert noveum.configs["acme"]["systemPrompt"] == "Changed in the app"


def test_preview_stops_when_there_is_no_prompt_to_score_against(tool, noveum, capsys):
    assert tool.main(write_plan(projectId="acme")) == 2
    assert "has no agent prompt yet" in capsys.readouterr().err


def test_preview_says_when_the_cost_is_unknown(tool, noveum, monkeypatch, capsys):
    handle = noveum.handle
    monkeypatch.setattr(noveum, "handle", lambda m, p, b, h: (
        (403, {"message": "billing:read"}) if "billing" in p else handle(m, p, b, h)))
    assert tool.main(write_plan()) == 0
    assert "NO ESTIMATE" in capsys.readouterr().out


def test_retry_after_a_server_error_reuses_the_call(tool, noveum):
    noveum.create_status = [502]
    args = [*write_plan(), "--yes"]
    assert tool.main(args) == 2
    assert tool.main(args) == 0
    assert len(noveum.created) == 1


def test_timeout_then_report_never_starts_a_second_call(tool, noveum):
    noveum.results = [{"callId": "call_1", "status": "running"}]
    args = [*write_plan(), "--yes", "--wait", "0"]
    assert tool.main(args) == 4
    assert tool.main(args) == 2
    noveum.results = [finished_call()]
    assert tool.main(["report"]) == 0
    assert len(noveum.created) == 1
    assert tool.main([*write_plan(), "--yes"]) == 0
    assert len(noveum.created) == 2


def test_failed_call_exits_1_with_the_reason(tool, noveum):
    noveum.results = [{"callId": "call_1", "status": "failed", "error": "sip request timed out"}]
    assert tool.main([*write_plan(), "--yes"]) == 1
    assert "sip request timed out" in Path(".noveum/report.md").read_text()


def test_livekit_secrets_go_to_noveum_and_nowhere_else(tool, noveum, capsys):
    Path(".env").write_text(
        f'LIVEKIT_URL="wss://acme.livekit.cloud"\nexport LIVEKIT_API_KEY=lk_key # dev\n'
        f"LIVEKIT_API_SECRET='{LK_SECRET}'\nOPENAI_API_KEY=other\n")
    args = write_plan(endpoint={"type": "livekit", "livekitAgentName": "noveum-test"})
    assert tool.main(["--env-file", ".env", *args]) == 0
    assert tool.main(["--env-file", ".env", *args, "--yes"]) == 0
    sent = next(b for m, p, b, _ in noveum.requests if p == "/v1/developer/calls")
    assert sent["endpoint"] == {
        "type": "livekit", "livekitAgentName": "noveum-test", "livekitApiKey": "lk_key",
        "livekitUrl": "wss://acme.livekit.cloud", "livekitApiSecret": LK_SECRET}
    output = capsys.readouterr()
    written = "".join(p.read_text() for p in Path(".noveum").iterdir())
    for secret in (LK_SECRET, "lk_key", KEY):
        assert secret not in output.out + output.err + written


@pytest.mark.parametrize("changes, message", [
    ({"endpoint": {"type": "vapi", "assistant": "x"}}, "phone number attached"),
    ({"endpoint": {"type": "phone", "phoneNumber": "4155550123"}}, "must look like"),
    ({"endpoint": {"type": "phone", "phoneNumber": "+14155550123",
                   "phoneCountryCode": "+44"}}, "start of the number"),
    ({"endpoint": {"type": "livekit", "livekitAgentName": "a",
                   "livekitApiSecret": "s"}}, "looks like a secret"),
    ({"persona": {"name": "No goal"}}, "persona.goal"),
    ({"maxCallDurationS": 10}, "60 to 1800"),
])
def test_bad_plans_are_refused_before_any_request(tool, noveum, capsys, changes, message):
    assert tool.main([*write_plan(**changes), "--yes"]) == 2
    assert message in capsys.readouterr().err
    assert noveum.requests == []


def test_local_livekit_is_refused(tool, noveum, monkeypatch, capsys):
    monkeypatch.setenv("LIVEKIT_URL", "ws://localhost:7880")
    args = write_plan(endpoint={"type": "livekit", "livekitAgentName": "a"})
    assert tool.main(args) == 2
    assert "localhost cannot be tested" in capsys.readouterr().err


def test_key_is_not_sent_over_plain_http(tool, noveum, monkeypatch, capsys):
    monkeypatch.setenv("NOVEUM_ENDPOINT", "http://example.com/api")
    assert tool.main(["check"]) == 2
    assert "must use https" in capsys.readouterr().err


def test_detect_lists_names_and_never_values(tool, tmp_path):
    (tmp_path / "agent.py").write_text(
        'from livekit.agents import WorkerOptions\nWorkerOptions(agent_name="front-desk")\n')
    (tmp_path / ".env.local").write_text(f"LIVEKIT_API_SECRET={LK_SECRET}\nDATABASE_URL=x\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.js").write_text("@vapi-ai")
    found = tool.detect(tmp_path)
    assert list(found["frameworks"]) == ["livekit"]
    assert found["livekitAgentNames"] == [{"file": "agent.py", "name": "front-desk"}]
    assert found["envFilesNamesOnly"] == {".env.local": ["LIVEKIT_API_SECRET"]}
    assert LK_SECRET not in json.dumps(found)


def test_detect_survives_broken_links_and_refuses_a_missing_folder(tool, tmp_path, capsys):
    (tmp_path / "gone.py").symlink_to(tmp_path / "nowhere.py")
    (tmp_path / "agent.py").write_text("from livekit import agents\n")
    assert tool.detect(tmp_path)["frameworks"] == {"livekit": ["agent.py"]}
    assert tool.main(["detect", str(tmp_path / "typo")]) == 2
    assert "There is no folder" in capsys.readouterr().err


def test_files_that_are_not_text_get_a_clear_error(tool, noveum, capsys):
    Path("bad").write_bytes(b"\xff\xfe\x00")
    assert tool.main(["--env-file", "bad", "check"]) == 2
    assert tool.main(write_plan(projectId="acme", systemPromptFile="bad")) == 2
    assert capsys.readouterr().err.count("not UTF-8") == 2


def test_an_answer_cut_short_is_reported(tool, noveum, monkeypatch, capsys):
    def cut(*args, **kwargs):
        raise tool.http.client.IncompleteRead(b"{")
    monkeypatch.setattr(tool.OPENER, "open", cut)
    assert tool.main(["check"]) == 2
    assert "Could not reach" in capsys.readouterr().err


def test_preview_warns_when_the_prompt_was_edited_but_not_built(tool, noveum, capsys):
    assert tool.main([*write_agent(), "--yes"]) == 0
    args = write_plan(projectId="acme", systemPromptFile="agent-prompt.txt",
                      endpoint={"type": "voice_agent", "agentId": "agent_1"})
    capsys.readouterr()
    assert tool.main(args) == 0
    assert "Run `build` first" not in capsys.readouterr().out
    Path("agent-prompt.txt").write_text("You book tables politely.")
    assert tool.main(args) == 0
    assert "Run `build` first" in capsys.readouterr().out


def test_packaging():
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    entry = next(p for p in market["plugins"] if p["name"] == "setup-noveum")
    assert (ROOT / entry["source"]).resolve() == PLUGIN
    manifest = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
    assert manifest["name"] == entry["name"]
    text = (SKILL / "SKILL.md").read_text()
    assert f'version: "{manifest["version"]}"' in text
    front = text.split("---")[1]
    description = re.search(r"^description: (.+)$", front, re.M).group(1)
    assert len(description) <= 1024 and ": " not in description
    for page in SKILL.rglob("*.md"):
        for link in re.findall(r"\]\((?!https?:)([^)#]+)\)", page.read_text()):
            assert (page.parent / link).exists(), f"{page.name} links to missing {link}"


def test_env_file_cannot_redirect_the_api_key(tool, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("NOVEUM_ENDPOINT", raising=False)
    env = tmp_path / ".env"
    env.write_text(f"NOVEUM_API_KEY={KEY}\nNOVEUM_ENDPOINT=https://other.example\n")
    assert tool.main(["--env-file", str(env), "check"]) == 2
    output = capsys.readouterr()
    assert "export NOVEUM_ENDPOINT" in output.out + output.err
    assert KEY not in output.out + output.err


def test_missing_env_file_points_to_the_example(tool, tmp_path, capsys):
    (tmp_path / ".env.example").write_text("NOVEUM_API_KEY=\n")
    assert tool.main(["--env-file", str(tmp_path / ".env"), "check"]) == 2
    assert "Copy" in capsys.readouterr().err


def test_preview_warns_when_traces_go_to_another_project(tool, noveum, monkeypatch, capsys):
    noveum.configs["acme"] = {"systemPrompt": "You book tables."}
    monkeypatch.setenv("NOVEUM_PROJECT", "elsewhere")
    plan = {"projectId": "acme", "maxCallDurationS": 60,
            "endpoint": {"type": "existing", "endpointId": "e1"},
            "persona": {"name": "A", "goal": "B"},
            "scenario": {"name": "C", "description": "D"}}
    tool.preview(plan, None)
    assert "traces go to project elsewhere" in capsys.readouterr().out


def test_detect_reads_env_defaults_and_marks_empty_values(tool, tmp_path):
    (tmp_path / "agent.py").write_text(
        'WorkerOptions(agent_name=os.getenv("LIVEKIT_AGENT_NAME_OVERRIDE", "front-desk"))\n')
    (tmp_path / ".env").write_text(
        f"NOVEUM_API_KEY=\nLIVEKIT_API_KEY=''\nLIVEKIT_API_SECRET={LK_SECRET}\n")
    found = tool.detect(tmp_path)
    assert found["livekitAgentNames"] == [{"file": "agent.py", "name": "front-desk"}]
    assert found["envFilesEmptyValues"] == {".env": ["LIVEKIT_API_KEY", "NOVEUM_API_KEY"]}
    assert LK_SECRET not in json.dumps(found)


def test_example_livekit_address_is_rejected(tool, monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "wss://your-project.livekit.cloud")
    with pytest.raises(tool.Problem, match="example address"):
        tool.request_body({"endpoint": {"type": "livekit", "livekitAgentName": "x"}})


def test_report_leads_with_main_problems_and_keeps_reasons_whole(tool):
    call = finished_call()
    results = call["eval"]["scorerResults"]
    results["item_summary_scorer"]["metadata"]["summary_bullets"] = ["Gave advice in [T02]."]
    results["instruction_adherence_scorer"]["reasoning"] = "word " * 300 + "LAST"
    results["call_silence_scorer"] = scorer("call_silence", 6.997)
    text = tool.render_report(call, "acme")
    assert text.index("1. Gave advice in [T02].") < text.index("## Needs a look")
    assert "LAST" in text
    assert "| call silence | 6.9 |" in text
    assert "`T01` **Test caller:** Move my booking." in text


def write_agent(prompt="You book tables.", **changes):
    Path("agent-prompt.txt").write_text(prompt)
    spec = {"projectId": "acme", "name": "front_desk", "language": "English", "voice_id": "v1",
            "greeting": "Hello, Acme.", "systemPromptFile": "agent-prompt.txt", **changes}
    Path("noveum-agent.json").write_text(json.dumps(spec))
    return ["build", "--agent", "noveum-agent.json"]


def test_build_preview_only_reads(tool, noveum, capsys):
    assert tool.main(write_agent()) == 0
    assert {m for m, *_ in noveum.requests} == {"GET"}
    out = capsys.readouterr().out
    assert "nothing has been created" in out and "Sarah" in out and "Hello, Acme." in out
    assert "You book tables." in out


def test_build_then_call_the_new_agent(tool, noveum, capsys):
    assert tool.main([*write_agent(), "--yes"]) == 0
    agent, spec = noveum.agents["agent_1"]
    assert agent["projectId"] == "acme"
    assert spec == {"name": "front_desk", "language": "English", "voice_id": "v1",
                    "greeting": "Hello, Acme.", "tts": tool.DEFAULT_TTS, "opener": "agent_first",
                    "system_prompt": "You book tables."}
    assert noveum.configs["acme"]["systemPrompt"] == "You book tables."
    target = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["endpoint"]
    args = write_plan(projectId="acme", systemPromptFile="agent-prompt.txt", endpoint=target)
    assert tool.main(args) == 0
    estimates = [b for _, p, b, _ in noveum.requests if p == "/v1/billing/estimate"]
    assert [e["product"] for e in estimates] == ["novasynth_voice", "voice_agent"]
    assert estimates[0]["transport"] == "webrtc"
    assert "front_desk, version 1 (agent_1)" in (out := capsys.readouterr().out)
    assert "up to 160 for the test caller and the agent" in out
    assert tool.main([*args, "--yes"]) == 0
    sent = next(b for _, p, b, _ in noveum.requests if p == "/v1/developer/calls")
    assert sent["endpoint"] == {"type": "voice_agent", "agentId": "agent_1"}


def test_a_language_the_default_model_lacks_gets_one_that_speaks_it(tool, noveum, capsys):
    assert tool.main(["voices", "--language", "Kannada"]) == 0
    assert "Sarah" in capsys.readouterr().out
    assert tool.main([*write_agent(language="Kannada"), "--yes"]) == 0
    assert noveum.agents["agent_1"][1]["tts"] == "elevenlabs:eleven_v3"
    assert tool.main(write_agent(language="Kannada", tts="sarvam:bulbul:v3")) == 2


def test_build_again_saves_a_version_and_keeps_settings_made_in_the_app(tool, noveum):
    assert tool.main([*write_agent(), "--yes"]) == 0
    noveum.agents["agent_1"][1]["tools"] = [{"name": "lookup"}]
    noveum.configs["acme"].update(isInbound=True, language="English")
    assert tool.main([*write_agent(prompt="You book tables politely."), "--yes"]) == 0
    agent, spec = noveum.agents["agent_1"]
    assert (len(noveum.agents), agent["latestVersion"]) == (1, 2)
    assert spec["tools"] == [{"name": "lookup"}]
    assert noveum.configs["acme"] == {"systemPrompt": "You book tables politely.",
                                      "agentType": "voice", "isInbound": True}
    assert tool.main(["build", "--agent", "noveum-agent.json", "--yes"]) == 0
    assert agent["latestVersion"] == 2


def test_build_retry_after_a_lost_answer_does_not_create_twice(tool, noveum):
    noveum.create_agent_status = [502]
    args = [*write_agent(), "--yes"]
    assert tool.main(args) == 2
    assert tool.main(args) == 0
    assert len(noveum.agents) == 1


@pytest.mark.parametrize("change, message", [
    ({"numbers": [{"phoneNumber": "+14155550123"}]}, "real callers"),
    ({"projectId": "other"}, "Choose another name"),
])
def test_build_leaves_agents_in_use_alone(tool, noveum, capsys, change, message):
    assert tool.main([*write_agent(), "--yes"]) == 0
    noveum.agents["agent_1"][0].update(change)
    assert tool.main([*write_agent(prompt="Changed."), "--yes"]) == 2
    assert message in capsys.readouterr().err
    assert noveum.agents["agent_1"][0]["latestVersion"] == 1


@pytest.mark.parametrize("changes, message", [
    ({"name": "Front Desk"}, "lowercase"),
    ({"greeting": ""}, "needs greeting"),
    ({"greeting": "Hi {{customer}}"}, "{{customer}}"),
    ({"voice_id": "nope"}, "Pick one"),
    ({"language": "French"}, "No elevenlabs"),
])
def test_bad_agent_files_create_nothing(tool, noveum, capsys, changes, message):
    assert tool.main([*write_agent(**changes), "--yes"]) == 2
    assert message in capsys.readouterr().err
    assert noveum.agents == {} and noveum.projects == set()
