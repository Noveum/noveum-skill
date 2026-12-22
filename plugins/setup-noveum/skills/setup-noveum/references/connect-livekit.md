# Reach a LiveKit agent

The test caller joins a new room in the user's LiveKit project and asks LiveKit to send
the agent in by name. The agent can run on the user's laptop, as long as it uses LiveKit
Cloud or another server that Noveum can reach at a `wss://` address.

## Run a separate test worker

Two workers with the same name share jobs. A local worker that uses the production name can
be handed real customer calls, so always give the test worker its own name.

**Check the installed version before you start anything**, in the agent's own environment:

```bash
python -c "from importlib.metadata import version; print(version('livekit-agents'))"
```

**1.6 or later:** no code change is needed, even if `detect` found no agent name.

```bash
LIVEKIT_AGENT_NAME_OVERRIDE=noveum-test python agent.py dev
```

**Older than 1.6:** the override is silently ignored, and the worker would start under its
production name. Do not start it. First show the user this edit and get a yes:

- Look for `agent_name=` in `WorkerOptions(...)` or `@server.rtc_session(...)`.
- Read the name from the same variable, and keep the current value as the default:
  `agent_name=os.getenv("LIVEKIT_AGENT_NAME_OVERRIDE", "current-name")`.
- If the agent has no name today, use an empty string as the default. A named agent stops
  joining rooms automatically, which would break production.

Then start it with the same command.

Use the repository's own start command and environment in place of `python agent.py dev`:
look in the README, Makefile, `pyproject.toml` or Dockerfile. If the agent's dependencies are
not installed, ask the user how they run it instead of setting up a new environment.

Start the worker once the user has approved the call, and keep it running in the background
until the report is written. Then stop only the worker you started.

Check the worker's log before going on. It must show that it registered with the agent name
`noveum-test`. If it shows any other name, stop the worker at once and do not place the call.

## Plan

```json
"endpoint": { "type": "livekit", "livekitAgentName": "noveum-test" }
```

The script adds `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` from the
environment. Never put them in the plan. Use a development LiveKit project if there is one.
After the test the user can delete the key in LiveKit if they made one just for this.

## When a call fails

- **Nobody joined or the session timed out:** the worker is not running, the name does not
  match, or the worker uses a different LiveKit project from `LIVEKIT_URL`.
- **The agent joined but stayed silent:** read the worker's log. A missing speech or model
  provider key is the usual reason.
- **The agent expects room or job metadata:** it may crash on a room it did not create. Give
  it a safe default for the test.
