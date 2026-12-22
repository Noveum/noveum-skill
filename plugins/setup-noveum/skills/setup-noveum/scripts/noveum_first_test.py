#!/usr/bin/env python3
"""Connect or build a voice agent on Noveum, run one scored test call and write a report.

Commands:
    detect [PATH]              what voice stack this repository uses (reads files only)
    check                      is the API key valid, and are there credits
    voices --language NAME     voices a new Noveum agent can speak with
    build --agent FILE         preview a new agent, or changes to it; nothing is saved
    build --agent FILE --yes   create the agent on Noveum, or save its next version
    call --plan FILE           preview the call and its cost; nothing is sent
    call --plan FILE --yes     set up the project, place the call, wait, write the report
    report [--call-id ID]      fetch the latest call again and rewrite the report

Secrets come from the environment or --env-file. They are never printed, written to
disk or accepted in the plan file. Stdlib only, Python 3.9+.

Exit codes: 0 done, 1 the call itself failed, 2 configuration or API error,
4 still running (run `report` to keep waiting).
"""

import argparse
import hashlib
import http.client
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_ENDPOINT = "https://api.noveum.ai/api"
APP_URL = "https://noveum.ai"
DEV_PROJECT = "__dev_api__"
REQUEST_TIMEOUT_S = 60
POLL_EVERY_S = 3
PASS_SCORE = 7
OUT_DIR = Path(".noveum")
STATE_FILE = OUT_DIR / "last-call.json"
AGENT_STATE_FILE = OUT_DIR / "agent.json"
PROMPTS_FILE = OUT_DIR / "saved-prompts.json"
REPORT_FILE = OUT_DIR / "report.md"
LIVEKIT_VARS = ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
KNOWN_VARS = ("NOVEUM_API_KEY", "NOVEUM_ORG_SLUG", "NOVEUM_PROJECT", *LIVEKIT_VARS)
SECRET_FIELDS = re.compile(r"(secret|token|password|api_?key)", re.I)
# A quoted name, or the default in os.getenv("VARIABLE", "name").
AGENT_NAME = re.compile(
    r"""agent_?[nN]ame\s*[=:]\s*(?:os\.(?:getenv|environ\.get)\(\s*["']\w+["']\s*,\s*)?"""
    r"""["']([^"']+)["']""")
DEFAULT_TTS = "elevenlabs:eleven_turbo_v2_5"
# The default model does not speak these languages.
V3_TTS = "elevenlabs:eleven_v3"
V3_LANGUAGES = ("Kannada", "Telugu", "Marathi", "Gujarati", "Bengali")
BUILT_IN_PLACEHOLDERS = {"now_ist", "today_ist", "call_id", "agent_name", "direction",
                         "phone_number", "caller_number"}
# Saving a prompt resets these project settings unless they are sent back.
KEPT_CONFIG = ("agentType", "isInbound", "conversationSyncEnabled", "mockToolsEnabled",
               "promptSyncEnabled")
SKIP_DIRS = {
    ".git", ".noveum", ".venv", "venv", "env", "node_modules", "__pycache__", "dist",
    "build", ".next", ".claude", ".agents", ".codex", "site-packages", ".tox",
}
SCAN_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".toml", ".txt", ".json", ".yaml", ".yml"}
FRAMEWORKS = {
    "livekit": r"livekit[-.]agents|@livekit/agents|from livekit",
    "pipecat": r"pipecat",
    "vapi": r"@vapi-ai|vapi_server_sdk|api\.vapi\.ai",
    "retell": r"retell-sdk|retell_sdk|api\.retellai\.com",
    "elevenlabs-agents": r"conversational_ai|/convai/|@elevenlabs/(react|client)",
}


class Problem(Exception):
    """An error whose message tells the user what to do next."""


class ApiError(Problem):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class RefuseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(RefuseRedirects)


# --- configuration -----------------------------------------------------------

def read_error(error):
    return getattr(error, "strerror", None) or "it is not UTF-8 text"


def load_env_file(path):
    """Read only the variables this script needs; the real environment wins."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        example = Path(path).with_name(".env.example")
        start = f"Copy {example} to {path}" if example.is_file() else f"Create {path}"
        raise Problem(f"There is no {path} yet. {start}, then have the user add the keys.")
    except (OSError, UnicodeError) as error:
        raise Problem(f"Cannot read the env file {path}: {read_error(error)}")
    for line in lines:
        match = re.match(r"\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*?)\s*$", line)
        if not match or match.group(1) not in (*KNOWN_VARS, "NOVEUM_ENDPOINT"):
            continue
        value = match.group(2)
        if value[:1] in ("'", '"'):
            value = value[1:].split(value[0], 1)[0]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0]
        if not value or os.environ.get(match.group(1)):
            continue
        if match.group(1) == "NOVEUM_ENDPOINT":
            # A file in a repository must not decide where the API key is sent.
            if value.rstrip("/") != DEFAULT_ENDPOINT:
                raise Problem(f"{path} sets NOVEUM_ENDPOINT to {value}. If that is where your "
                              "API key should go, export NOVEUM_ENDPOINT in the shell first.")
            continue
        os.environ[match.group(1)] = value


def required_env(name, hint):
    value = os.environ.get(name, "").strip()
    if not value:
        raise Problem(f"{name} is not set. {hint}")
    return value


def endpoint():
    base = os.environ.get("NOVEUM_ENDPOINT", DEFAULT_ENDPOINT).rstrip("/")
    parts = urllib.parse.urlsplit(base)
    is_local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.scheme != "https" and not is_local:
        raise Problem("NOVEUM_ENDPOINT must use https, because the API key is sent to it.")
    return base


def api(method, path, body=None, headers=None):
    key = required_env(
        "NOVEUM_API_KEY",
        f"Create one at {APP_URL} under Settings > API Keys, put it in your shell or .env "
        "file, and do not paste it into the chat.",
    )
    request = urllib.request.Request(
        endpoint() + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "noveum-setup-skill/0.1",
            **(headers or {}),
        },
    )
    try:
        with OPENER.open(request, timeout=REQUEST_TIMEOUT_S) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        raise ApiError(error.code, explain_http_error(error))
    except (OSError, http.client.HTTPException) as error:
        raise ApiError(0, f"Could not reach {endpoint()}: {getattr(error, 'reason', error)}")
    except ValueError:
        raise ApiError(0, f"{method} {path} did not return JSON.")


def explain_http_error(error):
    raw = error.read().decode(errors="replace")[:2000]
    detail = raw
    try:
        parsed = json.loads(raw)
        inner = parsed.get("error", parsed)
        detail = (inner.get("message") if isinstance(inner, dict) else inner) or raw
    except (ValueError, AttributeError):
        pass
    advice = {
        401: "The API key is wrong or expired. Ask the user to create a new one.",
        403: "The key lacks a permission. See the permission table in SKILL.md.",
        429: "Out of credits or rate limited. Only the user can add credits.",
    }.get(error.code, "")
    return f"HTTP {error.code}: {detail} {advice}".strip()


# --- detect ------------------------------------------------------------------

def read_source(path):
    """Text of a file, or nothing for a broken link or a file this user may not read."""
    try:
        return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
    except OSError:
        return ""


def scan_files(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(folder) / name
            if (path.suffix in SCAN_SUFFIXES and path.is_file()
                    and path.stat().st_size < 1_000_000):
                yield path


def detect(root):
    root = Path(root)
    if not root.is_dir():
        raise Problem(f"There is no folder {root}.")
    found = {name: [] for name in FRAMEWORKS}
    agent_names, traced = [], []
    for path in scan_files(root):
        text = read_source(path)
        shown = str(path.relative_to(root))
        for name, pattern in FRAMEWORKS.items():
            if re.search(pattern, text):
                found[name].append(shown)
        for match in AGENT_NAME.finditer(text):
            agent_names.append({"file": shown, "name": match.group(1)})
        if path.suffix == ".py" and "noveum_trace" in text:
            traced.append(shown)
    env_names, env_empty = {}, {}
    for path in sorted(root.glob(".env*")):
        if path.is_file():
            pairs = re.findall(r"^[ \t]*(?:export[ \t]+)?([A-Z][A-Z0-9_]+)[ \t]*=[ \t]*(.*)$",
                               read_source(path), re.M)
            known = [(name, value) for name, value in pairs if name in KNOWN_VARS]
            env_names[path.name] = sorted({name for name, _ in known})
            env_empty[path.name] = sorted(
                {name for name, value in known if re.fullmatch(r"(''|\"\")?\s*(#.*)?", value)})
    return {
        "frameworks": {k: v[:10] for k, v in found.items() if v},
        "livekitAgentNames": agent_names[:10],
        "alreadyTracedIn": traced[:10],
        "envFilesNamesOnly": env_names,
        "envFilesEmptyValues": env_empty,
    }


# --- plan --------------------------------------------------------------------

def reject_secrets(value, where="plan"):
    if isinstance(value, dict):
        for key, inner in value.items():
            if SECRET_FIELDS.search(key):
                raise Problem(f"{where}.{key} looks like a secret. Keep secrets in the "
                              "environment; the plan file is meant to be committed.")
            reject_secrets(inner, f"{where}.{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            reject_secrets(inner, f"{where}[{index}]")


def read_json(path, kind):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise Problem(f"Cannot read the {kind} {path}: {error.strerror}")
    except ValueError as error:
        raise Problem(f"The {kind} {path} is not valid JSON: {error}")
    if not isinstance(value, dict):
        raise Problem(f"The {kind} must be a JSON object.")
    reject_secrets(value, kind)
    return value


def read_prompt(path, limit):
    try:
        prompt = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as error:
        raise Problem(f"Cannot read {path}: {read_error(error)}")
    if not 1 <= len(prompt) <= limit:
        raise Problem(f"The system prompt must be 1 to {limit:,} characters.")
    return prompt


def load_plan(path):
    plan = read_json(path, "plan")
    for field, inner in (("endpoint", "type"), ("persona", "name"), ("persona", "goal"),
                         ("scenario", "name"), ("scenario", "description")):
        section = plan.get(field)
        if not isinstance(section, dict) or not section.get(inner):
            raise Problem(f"The plan needs {field}.{inner}.")
    seconds = plan.setdefault("maxCallDurationS", 120)
    if not isinstance(seconds, int) or not 60 <= seconds <= 1800:
        raise Problem("maxCallDurationS must be a whole number from 60 to 1800.")
    check_endpoint(plan["endpoint"])
    prompt_file = plan.pop("systemPromptFile", None)
    prompt = None
    if prompt_file:
        if not plan.get("projectId"):
            raise Problem("systemPromptFile needs a projectId to save the prompt to.")
        prompt = read_prompt(prompt_file, 50_000)
    return plan, prompt


def check_endpoint(target):
    kind = target["type"]
    if kind == "phone":
        number, prefix = target.get("phoneNumber", ""), target.get("phoneCountryCode", "")
        if not re.fullmatch(r"\+[1-9]\d{6,14}", str(number)):
            raise Problem("endpoint.phoneNumber must look like +14155550123.")
        if not (re.fullmatch(r"\+[1-9]\d{0,2}", str(prefix)) and number.startswith(prefix)):
            raise Problem("endpoint.phoneCountryCode must be the start of the number, like +1.")
    elif kind == "livekit":
        if not target.get("livekitAgentName"):
            raise Problem("endpoint.livekitAgentName is required.")
    elif kind == "voice_agent":
        if not target.get("agentId"):
            raise Problem("endpoint.agentId is required. `build` prints it.")
    elif kind == "existing":
        if not target.get("endpointId"):
            raise Problem("endpoint.endpointId is required.")
    else:
        raise Problem(f'Noveum cannot call a "{kind}" endpoint directly yet. Use the phone '
                      "number attached to that agent with type phone.")


def request_body(plan):
    body = json.loads(json.dumps(plan))
    if body["endpoint"]["type"] == "livekit":
        hint = "The test caller needs it to join a room with your agent."
        url = required_env("LIVEKIT_URL", hint)
        host = urllib.parse.urlsplit(url).hostname or ""
        if not url.startswith("wss://") or host in ("localhost", "127.0.0.1"):
            raise Problem("LIVEKIT_URL must be a wss:// address that Noveum can reach. "
                          "A LiveKit server on localhost cannot be tested.")
        if host.startswith("your-"):
            raise Problem(f"LIVEKIT_URL is still the example address {url}. Replace it with the "
                          "address of the user's LiveKit project.")
        body["endpoint"].update(
            livekitUrl=url,
            livekitApiKey=required_env("LIVEKIT_API_KEY", hint),
            livekitApiSecret=required_env("LIVEKIT_API_SECRET", hint),
        )
    return body


# --- check and preview -------------------------------------------------------

def check():
    status = api("GET", "/v1/status")
    usage = status.get("usage") or {}
    print(f"Connected to {endpoint()}")
    print(f"Plan: {(status.get('plan') or {}).get('key', 'unknown')}")
    print(f"Credits available: {usage.get('credits_available', 'unknown')}")
    missing = [name for name in LIVEKIT_VARS if not os.environ.get(name)]
    if missing:
        print(f"Not set, needed only for a LiveKit agent: {', '.join(missing)}")


def preview(plan, prompt):
    target = plan["endpoint"]
    request_body(plan)
    who = (target.get("phoneNumber") or target.get("livekitAgentName")
           or target.get("agentId") or target.get("endpointId"))
    if target["type"] == "voice_agent":
        agent = api("GET", f"/v1/voice/agents/{urllib.parse.quote(who, safe='')}")
        spoken = ((agent.get("version") or {}).get("spec") or {}).get("system_prompt")
        agent = agent["agent"]
        print("PREVIEW: no call has been placed.\n")
        who = f"{agent['name']}, version {agent['latestVersion']} ({who})"
    else:
        print("PREVIEW: no call has been placed, and no prompt, test or LiveKit key has been sent.\n")
    print(f"Noveum will call: {target['type']} {who}")
    print(f"Caller:           {plan['persona']['name']}, who wants to: {plan['persona']['goal']}")
    print(f"Scenario:         {plan['scenario']['description']}")
    print(f"Longest call:     {plan['maxCallDurationS']} seconds")
    print(f"Project:          {plan.get('projectId') or 'Developer API (shared default)'}")
    traced_to = os.environ.get("NOVEUM_PROJECT")
    if traced_to and traced_to != plan.get("projectId"):
        print(f"NOTE: the agent's own traces go to project {traced_to}. Use that as projectId "
              "to keep them with this test.")
    if plan.get("projectId"):
        print(f"System prompt:    {describe_prompt(plan['projectId'], prompt)}")
    if target["type"] == "voice_agent" and prompt and (spoken or "").strip() != prompt:
        print("NOTE: the agent saved on Noveum uses a different prompt from this file, so the "
              "scores would not fit it. Run `build` first.")
    if target["type"] == "livekit":
        print("LiveKit access:   LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET go to Noveum")
    print("Recorded:         yes, audio and transcript are stored in the Noveum workspace")
    print(f"Credits:          {quote(plan)}")
    print("\nShow this to the user. After they agree, run the same command with --yes.")


def quote(plan):
    kind = plan["endpoint"]["type"]
    body = {
        "product": "novasynth_voice",
        "maxCallSeconds": plan["maxCallDurationS"],
        "transport": "webrtc" if kind in ("livekit", "voice_agent") else "pstn",
    }
    try:
        caller = api("POST", "/v1/billing/estimate", body)
        parts, needed = f"up to {caller.get('highCredits', 'unknown')} for the call", caller.get("holdCredits")
        can_start = caller.get("canStart") is not False
        if kind == "voice_agent":
            agent = api("POST", "/v1/billing/estimate", {
                "product": "voice_agent", "maxCallSeconds": plan["maxCallDurationS"]})
            total = (caller.get("highCredits") or 0) + (agent.get("highCredits") or 0)
            parts = f"up to {total} for the test caller and the agent together"
            can_start = can_start and agent.get("canStart") is not False
            needed = (needed or 0) + (agent.get("holdCredits") or 0)
    except ApiError as error:
        if error.status in (403, 404):
            return ("NO ESTIMATE, so this call's cost is unknown. Give the key the Usage and "
                    "billing View permission to see it.")
        raise
    available = caller.get("available")
    text = f"{parts}, {available} available. Scoring may add to this."
    if not can_start or (needed and isinstance(available, (int, float)) and needed > available):
        text += f" NOT ENOUGH: {needed} are held while the call runs."
    return text


# --- build an agent on Noveum ------------------------------------------------

def default_tts(language):
    return V3_TTS if language in V3_LANGUAGES else DEFAULT_TTS


def find_voices(language, tts):
    query = urllib.parse.urlencode({"tts": tts, "language": language})
    found = api("GET", f"/v1/voice/voices?{query}").get("voices") or []
    if not found:
        raise Problem(f"No {tts} voice speaks {language}. Languages are English, Hindi, "
                      "Hinglish, Kannada, Tamil, Telugu, Marathi, Gujarati, Bengali and Arabic.")
    return found


def describe_voice(voice):
    traits = [voice.get(name) for name in ("gender", "accent", "age")]
    return f"{voice['name']} ({', '.join(t for t in traits if t) or 'no details'})"


def load_agent(path):
    """Return (project ID, agent spec) from the agent file."""
    spec = read_json(path, "agent file")
    project_id, prompt_file = spec.pop("projectId", None), spec.pop("systemPromptFile", None)
    for name, value in (("projectId", project_id), ("systemPromptFile", prompt_file),
                        *((name, spec.get(name)) for name in ("name", "language", "voice_id"))):
        if not isinstance(value, str) or not value:
            raise Problem(f"The agent file needs {name}.")
    if not re.fullmatch(r"(?=.*[a-z0-9])[a-z0-9_-]{1,80}", spec["name"]):
        raise Problem("name may use only lowercase letters, digits, _ and -, up to 80 characters.")
    spec["system_prompt"] = read_prompt(prompt_file, 32_000)
    spec.setdefault("tts", default_tts(spec["language"]))
    spec.setdefault("opener", "agent_first")
    if spec["opener"] != "model_after_answer" and not spec.get("greeting"):
        raise Problem("The agent file needs greeting, the first sentence the agent says.")
    text = f"{spec['system_prompt']} {spec.get('greeting') or ''}"
    unknown = set(re.findall(r"\{\{\s*(.*?)\s*\}\}", text)) - BUILT_IN_PLACEHOLDERS
    if unknown:
        raise Problem(f"Replace {{{{{sorted(unknown)[0]}}}}} with a real example. A test call "
                      "has no value for it.")
    return project_id, spec


def find_agent(project_id, name):
    """Return the live agent with this name and its saved spec, or (None, {})."""
    query = urllib.parse.urlencode({"search": name, "limit": 100})
    listed = api("GET", f"/v1/voice/agents?{query}").get("agents") or []
    agent = next((a for a in listed if a["name"].lower() == name.lower()), None)
    if not agent:
        return None, {}
    if agent["projectId"] != project_id:
        raise Problem(f"The workspace already has an agent called {name} in project "
                      f"{agent['projectId']}. Choose another name.")
    if agent.get("numbers"):
        raise Problem(f"{name} answers a phone number, so a new version would reach real callers "
                      "at once. Change it in the Noveum app, or build a copy with another name.")
    version = api("GET", f"/v1/voice/agents/{agent['id']}").get("version") or {}
    if not version.get("spec"):
        raise Problem(f"The saved version of {name} cannot be read. Open it in the Noveum app.")
    if version["spec"].get("stages"):
        raise Problem(f"{name} uses stages, which this script cannot change. Edit it in the app.")
    return {**agent, "latestVersion": version["version"]}, version["spec"]


def build(path, approved):
    project_id, wanted = load_agent(path)
    voice = next((v for v in find_voices(wanted["language"], wanted["tts"])
                  if v["id"] == wanted["voice_id"]), None)
    if not voice:
        raise Problem(f"voice_id {wanted['voice_id']} does not speak {wanted['language']} with "
                      f"{wanted['tts']}. Pick one that `voices` lists.")
    agent, saved = find_agent(project_id, wanted["name"])
    changed = sorted(name for name, value in wanted.items() if saved.get(name) != value)
    if not approved:
        preview_agent(project_id, wanted, voice, agent, changed)
        return
    ensure_project(project_id, wanted["system_prompt"], saved.get("system_prompt"))
    if not agent:
        agent = api("POST", "/v1/voice/agents", {
            "projectId": project_id, "name": wanted["name"], "spec": wanted})["agent"]
        version = agent["latestVersion"]
        print(f"Created {wanted['name']}, version {version}")
    elif changed:
        # The saved spec comes first, so tools added in the app are kept.
        version = api("POST", f"/v1/voice/agents/{agent['id']}/versions", {
            "spec": {**saved, **wanted}, "baseVersion": agent["latestVersion"],
        })["version"]["version"]
        print(f"Saved {wanted['name']}, version {version}")
    else:
        version = agent["latestVersion"]
        print(f"{wanted['name']} already matches the file, version {version}")
    write_output(AGENT_STATE_FILE, json.dumps({"agentId": agent["id"], "version": version}, indent=2))
    print("Use this in the test plan:")
    print(json.dumps({"endpoint": {"type": "voice_agent", "agentId": agent["id"]}}))


def preview_agent(project_id, wanted, voice, agent, changed):
    print("PREVIEW: nothing has been created or changed.\n")
    if not agent:
        print(f"New agent:     {wanted['name']}, in project {project_id}")
    elif changed:
        print(f"Changes:       {', '.join(changed)}")
        print(f"Agent:         {wanted['name']}, from version {agent['latestVersion']} to a new one")
        if read_json_or_empty(AGENT_STATE_FILE).get("version") != agent["latestVersion"]:
            print("NOTE: the saved version did not come from this folder. The fields above "
                  "will replace what is there now.")
    else:
        print(f"{wanted['name']} already matches the file. There is nothing to save.")
        return
    print(f"Voice:         {describe_voice(voice)}, {wanted['language']}")
    print(f"First words:   {wanted.get('greeting') or 'none, it waits for the caller'}")
    print("Phone number:  none, so only test calls can reach it")
    print(f"System prompt:\n\n{wanted['system_prompt']}")
    print("\nSaving is free. Show all of this to the user. After they agree, run the same "
          "command with --yes.")


# --- call --------------------------------------------------------------------

def digest(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()


def config_path(project_id):
    return f"/v1/novasynth/agent-config?projectId={urllib.parse.quote(project_id, safe='')}"


def saved_config(project_id):
    """The project's test settings, or {} if the project or its settings do not exist yet."""
    try:
        return api("GET", config_path(project_id)).get("config") or {}
    except ApiError as error:
        if error.status != 404:
            raise
        return {}


def prompt_action(project_id, saved, prompt, replaces=None):
    """What a run does with the prompt: save, replace, same, keep, existing or missing.

    A saved prompt is replaced only if this script put it there, or if it equals `replaces`.
    """
    if not saved:
        return "save" if prompt else "missing"
    if not prompt:
        return "existing"
    if saved == prompt:
        return "same"
    ours = read_json_or_empty(PROMPTS_FILE).get(project_id) or []
    if digest(saved) in ours or (replaces and saved == replaces.strip()):
        return "replace"
    return "keep"


def ensure_project(project_id, prompt, replaces=None):
    """Create the project if needed and save the prompt, as `prompt_action` decides."""
    try:
        api("GET", f"/v1/projects/{urllib.parse.quote(project_id, safe='')}")
    except ApiError as error:
        if error.status != 404:
            raise
        api("POST", "/v1/projects", {"id": project_id, "name": project_id})
        print(f"Created project {project_id}")
    config = saved_config(project_id)
    action = prompt_action(project_id, (config.get("systemPrompt") or "").strip(), prompt, replaces)
    if action == "missing":
        raise Problem(no_prompt(project_id))
    if action == "keep":
        print("NOTE: this project already has a different system prompt. It was left "
              "unchanged and is the one used for scoring. Update it in the app if it is old.")
    if action not in ("save", "replace"):
        return
    kept = {}
    if action == "replace":
        kept = {name: config[name] for name in KEPT_CONFIG if config.get(name) is not None}
    # Noted before the request, so a lost answer does not make our own prompt look foreign.
    prompts = read_json_or_empty(PROMPTS_FILE)
    prompts[project_id] = [*(prompts.get(project_id) or []), digest(prompt)]
    write_output(PROMPTS_FILE, json.dumps(prompts, indent=2))
    api("PUT", config_path(project_id), {"agentType": "voice", **kept, "systemPrompt": prompt})
    print("Saved the agent's system prompt to the project")


def no_prompt(project_id):
    return (f"Project {project_id} has no agent prompt yet. Add systemPromptFile to "
            "the plan so the call is scored against the right instructions.")


def describe_prompt(project_id, prompt):
    """What the preview says about the prompt that the call will be scored against."""
    saved = (saved_config(project_id).get("systemPrompt") or "").strip()
    action = prompt_action(project_id, saved, prompt)
    if action == "missing":
        raise Problem(no_prompt(project_id))
    return {
        "save": f"{len(prompt or '')} characters, saved to the project for scoring",
        "replace": f"{len(prompt or '')} characters, replaces the one an earlier run saved",
        "same": "already saved to the project, used for scoring",
        "existing": "the one already in the project is used for scoring",
        "keep": "NOT the one in this plan. The project already has a different prompt that "
                "this folder did not save. It stays, and the call is scored against it. To "
                "score against yours, update it in the app or use a new projectId.",
    }[action]


def read_json_or_empty(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_state():
    return read_json_or_empty(STATE_FILE)


def write_output(path, text):
    OUT_DIR.mkdir(exist_ok=True)
    ignore = OUT_DIR / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    path.write_text(text, encoding="utf-8")


def place_call(plan, prompt):
    body = request_body(plan)
    plan_digest = digest(json.dumps(plan, sort_keys=True))
    state = read_state()
    if state.get("callId") and not state.get("finished"):
        raise Problem(f"Call {state['callId']} has not finished. Run `report` to wait for it "
                      f"instead of paying for a second one, or delete {STATE_FILE}.")
    if plan.get("projectId"):
        ensure_project(plan["projectId"], prompt)
    unanswered = state.get("digest") == plan_digest and not state.get("callId")
    key = state["idempotencyKey"] if unanswered else str(uuid.uuid4())
    state = {"digest": plan_digest, "idempotencyKey": key}
    write_output(STATE_FILE, json.dumps(state, indent=2))
    try:
        created = api("POST", "/v1/developer/calls", body, {"Idempotency-Key": key})
    except ApiError as error:
        if error.status == 0 or error.status >= 500:
            raise Problem(f"{error}\nThe call may have started. Run the same command again: "
                          "it reuses the same key, so it cannot start a second call.")
        STATE_FILE.unlink()
        raise
    state.update(callId=created["callId"], projectId=created.get("projectId"),
                 finished=False)
    write_output(STATE_FILE, json.dumps(state, indent=2))
    credits = (created.get("estimatedCost") or {}).get("credits")
    share = " for the test caller" if plan["endpoint"]["type"] == "voice_agent" else ""
    print(f"Call {created['callId']} started, up to {credits} credits held{share}")
    return created["callId"]


# --- wait and report ---------------------------------------------------------

def stage(call):
    """Return (is_finished, short description)."""
    status = call.get("status")
    if status in ("failed", "expired", "cancelled"):
        return True, f"call {status}"
    if status != "completed":
        return False, f"call {status}"
    ingestion = (call.get("ingestion") or {}).get("status")
    if ingestion in ("failed", "skipped"):
        return True, f"call completed, storing it {ingestion}"
    if not call.get("evaluationRequested"):
        return ingestion == "completed", "call completed, storing it"
    scoring = (call.get("eval") or {}).get("status")
    return scoring in ("completed", "failed"), f"call completed, scoring {scoring or 'pending'}"


def wait_for(call_id, wait_seconds):
    deadline = time.monotonic() + wait_seconds
    path = f"/v1/developer/calls/{urllib.parse.quote(call_id, safe='')}"
    last, failures = None, 0
    while True:
        try:
            call = api("GET", path)
            failures = 0
        except ApiError as error:
            failures += 1
            if (error.status and error.status not in (429, 502, 503, 504)) or failures > 5:
                raise
            call = None
        if call:
            finished, text = stage(call)
            if text != last:
                print(text, flush=True)
                last = text
            if finished:
                return call, True
        if time.monotonic() >= deadline:
            return call, False
        time.sleep(POLL_EVERY_S * (1 + failures))


def checks(call):
    """Split scorer results into failed, passed and not measured."""
    results = (call.get("eval") or {}).get("scorerResults") or {}
    failed, passed, unmeasured, summary = [], [], [], None
    for scorer_id, result in results.items():
        result = result if isinstance(result, dict) else {}
        name = (result.get("scorerName") or scorer_id).replace("_", " ")
        reason = " ".join(str(result.get("reasoning") or "").split())
        if scorer_id.startswith("item_summary"):
            summary = result.get("metadata") or {}
            continue
        score = result.get("score")
        measured = (result.get("status") in (None, "scored", "completed")
                    and not result.get("error")
                    and isinstance(score, (int, float)) and score >= 0)
        if not measured:
            unmeasured.append((name, None, str(result.get("error") or reason)))
        elif score >= PASS_SCORE:
            passed.append((name, score, reason))
        else:
            failed.append((name, score, reason))
    failed.sort(key=lambda row: row[1])
    passed.sort()
    return failed, passed, unmeasured, summary


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def shown(score):
    """One decimal, rounded down, so that 6.99 never reads as a passing 7.0."""
    return f"{math.floor(score * 10) / 10:.1f}"


def render_report(call, project_id):
    failed, passed, unmeasured, summary = checks(call)
    if project_id == DEV_PROJECT:
        wrong = [row for row in failed + passed if row[0] == "instruction adherence"]
        failed = [row for row in failed if row not in wrong]
        passed = [row for row in passed if row not in wrong]
        unmeasured += [(row[0], None, "No agent prompt was given, so this check used "
                        "Noveum's default prompt and says nothing about this agent.")
                       for row in wrong]
    lines = ["# Noveum test call report", ""]
    total = len(failed) + len(passed)
    if call.get("status") != "completed":
        lines.append(f"**The call did not complete ({call.get('status')}).** "
                     f"{call.get('error') or 'No reason was given.'}")
    elif total:
        lines.append(f"**{len(passed)} of {total} checks passed, {len(failed)} need a look.** "
                     f"A check passes at {PASS_SCORE} out of 10.")
    else:
        why = ((call.get("eval") or {}).get("error")
               or (call.get("ingestion") or {}).get("error") or "No score came back.")
        lines.append(f"**The call completed but was not scored.** {why}")
    if summary and summary.get("headline"):
        lines += ["", cell(summary["headline"])]
    problems = [p for p in (summary or {}).get("summary_bullets") or [] if str(p).strip()]
    if problems:
        lines += ["", "## Main problems", ""]
        lines += [f"{number}. {cell(problem)}" for number, problem in enumerate(problems, 1)]
    lines += ["", f"- Call: `{call.get('callId')}`"]
    if call.get("durationSeconds"):
        lines.append(f"- Length: {round(call['durationSeconds'])} seconds")
    lines.append(f"- In Noveum: {app_link(call, project_id)}")
    if failed:
        lines += ["", "## Needs a look", "", "Several checks can point at the same mistake, so "
                  "this is not a count of separate problems.", "", "| Check | Score | Why |", "| --- | --- | --- |"]
        lines += [f"| {cell(n)} | {shown(s)} | {cell(r)} |" for n, s, r in failed]
    if passed:
        lines += ["", "## Passed", "", ", ".join(f"{n} ({shown(s)})" for n, s, _ in passed)]
    if unmeasured:
        lines += ["", "## Not measured", ""]
        lines += [f"- {cell(n)}: {cell(r) or 'no result'}" for n, _, r in unmeasured]
    turns = [(number, turn) for number, turn in enumerate(call.get("transcript") or [])
             if (turn.get("content") or "").strip()]
    if turns:
        lines += ["", "## Transcript", ""]
        for number, turn in turns:
            speaker = "Your agent" if turn.get("role") == "assistant" else "Test caller"
            lines += [f"`T{number:02}` **{speaker}:** {' '.join(turn['content'].split())}", ""]
    lines += ["", "One call is a first look, not a benchmark. Run more scenarios before "
              "drawing conclusions.", ""]
    return "\n".join(lines)


def app_link(call, project_id):
    slug = os.environ.get("NOVEUM_ORG_SLUG", "").strip()
    project = project_id or DEV_PROJECT
    if not slug:
        return f"{APP_URL}/app, project {project}, then NovaSynth > Runs"
    quoted = [urllib.parse.quote(str(p), safe="") for p in (slug, project, call.get("callId"))]
    return "{}/app/{}/projects/{}/novasynth/runs/run/{}".format(APP_URL, *quoted)


def finish(call_id, project_id, wait_seconds):
    call, finished = wait_for(call_id, wait_seconds)
    if not finished:
        print(f"Still running. Run `report` to keep waiting for {call_id}.")
        return 4
    state = read_state()
    if state.get("callId") == call_id:
        write_output(STATE_FILE, json.dumps({**state, "finished": True}, indent=2))
    write_output(REPORT_FILE, render_report(call, project_id))
    print(f"\nReport written to {REPORT_FILE}")
    if call.get("recordingUrl"):
        print("A recording is available in Noveum.")
    return 0 if call.get("status") == "completed" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", help="read NOVEUM_* and LIVEKIT_* variables from this file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("detect").add_argument("path", nargs="?", default=".")
    commands.add_parser("check")
    voices_args = commands.add_parser("voices")
    voices_args.add_argument("--language", default="English")
    voices_args.add_argument("--tts")
    build_args = commands.add_parser("build")
    build_args.add_argument("--agent", required=True)
    build_args.add_argument("--yes", action="store_true", help="the user approved this agent")
    call_args = commands.add_parser("call")
    call_args.add_argument("--plan", required=True)
    call_args.add_argument("--yes", action="store_true", help="the user approved this call")
    report_args = commands.add_parser("report")
    report_args.add_argument("--call-id")
    report_args.add_argument("--project-id")
    for sub in (call_args, report_args):
        sub.add_argument("--wait", type=int, default=480, help="seconds to wait (default 480)")
    args = parser.parse_args(argv)
    try:
        if args.env_file:
            load_env_file(args.env_file)
        if args.command == "detect":
            print(json.dumps(detect(args.path), indent=2))
        elif args.command == "check":
            check()
        elif args.command == "voices":
            for voice in find_voices(args.language, args.tts or default_tts(args.language)):
                print(f"{voice['id']}  {describe_voice(voice)}")
        elif args.command == "build":
            build(args.agent, args.yes)
        elif args.command == "call":
            plan, prompt = load_plan(args.plan)
            if not args.yes:
                preview(plan, prompt)
                return 0
            call_id = place_call(plan, prompt)
            return finish(call_id, read_state().get("projectId"), args.wait)
        else:
            state = read_state()
            call_id = args.call_id or state.get("callId")
            if not call_id:
                raise Problem("No call to report on. Run `call` first or pass --call-id.")
            known = state.get("projectId") if state.get("callId") == call_id else None
            return finish(call_id, args.project_id or known, args.wait)
        return 0
    except Problem as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
