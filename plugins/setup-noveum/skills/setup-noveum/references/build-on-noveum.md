# Build an agent on Noveum

For a user who has no voice agent yet. Noveum runs the agent, so the user needs only a
Noveum API key: no LiveKit project, phone number or model keys.

Offer this, do not assume it. If the user has an agent somewhere else, connect that one.
Skip it too if they want the agent's code in their own repository, since this one lives in Noveum.

First connect to Noveum, step 2 of SKILL.md. Listing the voices below needs the API key.

## 1. Agree what the agent does

Look in the repository for what is already known: the business, its opening hours, prices and
policies. Ask only for what is missing, in one message: what callers want, what the agent
must never do, and the language.

Do not make up business facts. If the user only wants to try it, use an invented company and
say so.

## 2. Write the agent

Save the prompt as `noveum-agent-prompt.txt`. Write for speech: short sentences, one question
at a time, no lists or symbols. Cover who the agent is, what it does on the call, what it
must never do, and what to say when it cannot help. Have it say that it is an AI assistant.
A new agent has no tools, so it cannot look up or save anything. The prompt must not let it
claim otherwise: it can take a request, but cannot confirm a booking. Tell the user that
nothing is sent to their team either. Someone has to read the transcripts in Noveum until a
tool that delivers messages is added in the app.

Have it end the call only after the caller says goodbye or clearly has nothing left to ask.
A "no" followed by another request is not the end of the call.

`{{now_ist}}` and `{{today_ist}}` give the time and date in India. Other placeholders are refused,
because a test call has no values for them.

Pick a voice:

```bash
python3 "$SKILL_DIR/scripts/noveum_first_test.py" --env-file .env voices --language English
```

Then write `noveum-agent.json`. It holds no secrets, so the user can commit both files.

```json
{
  "projectId": "acme-booking-agent",
  "name": "acme_front_desk",
  "language": "English",
  "voice_id": "ID from the voices command",
  "greeting": "Hi, you've reached Acme. I'm an AI assistant. How can I help?",
  "systemPromptFile": "noveum-agent-prompt.txt",
  "max_duration_seconds": 300
}
```

`name` takes lowercase letters, digits, `_` and `-`. Use a new `projectId`, so the agent does
not mix with other work. Languages: English, Hindi, Hinglish, Kannada, Tamil, Telugu,
Marathi, Gujarati, Bengali and Arabic.

## 3. Create it

```bash
python3 "$SKILL_DIR/scripts/noveum_first_test.py" --env-file .env build --agent noveum-agent.json
```

This only previews. Show the user the preview, which includes the prompt, and ask for a yes. Then run it
again with `--yes`. It prints the `endpoint` for the test plan. Creating the agent is free, and
it has no phone number, so only test calls reach it.

Go on with step 3 of SKILL.md. In the plan, use that `endpoint`, the same `projectId`, and
`noveum-agent-prompt.txt` as `systemPromptFile`. The yes for creating the agent does not cover
the call, which needs its own.

## 4. Improve it

After the report, fix the top problem in the prompt file, run `build` again to preview, and
again with `--yes` once the user agrees. This saves the next version and updates the prompt that
the scores are based on. Then run the same test again, with a new yes, to see if it helped.

The script does not change an agent that answers a phone number, because a new version reaches
real callers at once. Tools, a phone number and call stages are added in the Noveum app, under
the project's voice agents. Later builds keep tools added there.

## When a call fails

The same list covers errors from `build`.

- **403:** the key needs NovaSynth **View** and **Create and edit**.
- **"Choose another name":** another project has an agent with that name.
- **409 about a newer version:** someone saved the agent in the meantime. Preview again.
- **503 "Voice agent calls are unavailable":** a problem at Noveum. Tell the user, and do not retry
  in a loop.
