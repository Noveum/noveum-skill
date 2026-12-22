# Trace a LiveKit or Pipecat agent

Tracing sends each real conversation to Noveum: transcript, model and tool calls, latency,
token usage and, by default, **call audio**. Tell the user this first. If they do not want
audio stored, use the options shown below.

Make the smallest change that works. Add the package named below to the project's own
dependency file, and install it with the project's own package manager if its environment is
set up. Otherwise tell the user to install it.

Add these two lines to `.env` if the names are not there yet, with the `projectId` from
`noveum-test.json`. If `NOVEUM_PROJECT` is already set, leave it and tell the user.

```bash
# .env
NOVEUM_PROJECT=acme-booking-agent
NOVEUM_ENVIRONMENT=development
```

`noveum_trace.init()` reads `NOVEUM_API_KEY`, `NOVEUM_PROJECT` and `NOVEUM_ENVIRONMENT`.
Call it once at startup, after the app loads its `.env`. If `detect` listed files under
`alreadyTracedIn`, check that setup instead of adding a second one.

## LiveKit

Package: `noveum-trace[livekit]`. Add:

```python
import noveum_trace
from noveum_trace.integrations.livekit import setup_livekit_tracing

noveum_trace.init()

# in the entry point, after AgentSession(...) and before session.start(...)
setup_livekit_tracing(session)            # or setup_livekit_tracing(session, record=False)
```

## Pipecat

Package: `noveum-trace[pipecat]`. Add:

```python
import noveum_trace
from noveum_trace.integrations.pipecat import NoveumPipecatTracer

noveum_trace.init()
tracer = NoveumPipecatTracer()            # no audio: record_audio=False, record_raw_input_audio=False

pipeline = tracer.observe_pipeline(pipeline)               # keep the returned value
task = PipelineTask(pipeline, params=...)                  # the existing task
task = await tracer.register_task_handlers(task, transport=transport)
```

## Check it

Ask the user to have one short conversation with the agent and end it, so the trace is sent,
and then to look for it in the project in Noveum. If they do it later, finish by saying that
tracing is added but not checked. The `noveum-ai` skill in the same repository has
`check_integration.py --voice`, which grades whether a trace has everything evaluations
need. Do not say tracing works until a trace has arrived.
