# Reach an agent by phone

Noveum can call any agent that answers a phone number, whatever it is built with. It cannot
yet connect directly to a Vapi, Retell, ElevenLabs or Pipecat agent by its ID.

Ask the user for the number that reaches the agent, and confirm that it is the agent and
not a person or a live customer line. Where to find it:

- **Vapi, Retell, ElevenLabs:** the phone numbers page of their dashboard. The number must
  be assigned to this agent for inbound calls.
- **Pipecat:** the Twilio, Telnyx, Daily or other number that points at the bot.
- **Twilio and other carriers:** the number whose voice webhook points at this app.

## Plan

```json
"endpoint": { "type": "phone", "phoneNumber": "+14155550123", "phoneCountryCode": "+1" }
```

## Cases to stop on

- **No phone number:** the user can attach one on their platform. Do not buy one for them.
- **The agent only places calls:** Noveum can answer as the customer instead. Follow
  https://noveum.ai/docs/novasynth/inbound-calls. This skill does not automate it.
- **The agent only runs in a web page:** it needs a phone number or LiveKit first.

## When a call fails

- **`sip request timed out` or status 408:** nothing answered. Call the number by hand, and
  check that it is assigned to the agent and that the agent is running.
- **Busy or rejected:** the carrier may block unknown callers or the country.
- **The session timed out:** the agent picked up but the conversation did not finish. Look at
  the platform's own call log, or raise `maxCallDurationS`.
- **The transcript is a voicemail greeting or a person:** it is the wrong number. Stop, and
  do not call it again.
