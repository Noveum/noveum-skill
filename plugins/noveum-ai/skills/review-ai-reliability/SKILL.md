---
name: review-ai-reliability
description: Summarize Noveum project reliability using trace statistics, evaluation scores, and NovaPilot report status.
---

# Review AI reliability in Noveum

Use this workflow when a user asks how an AI application is performing or wants to inspect evaluation results in their connected Noveum workspace.

Check the connected Noveum tools for the requested task. The examples below cover common reviews. Keep a review read-only and prefer aggregate results unless the user asks for individual records.

1. Identify the project from the connector's project list. If several projects match, ask the user to choose. If the user asks for an organization-wide inventory, list the requested projects or dataset metadata directly.
2. For a trace question, use the selected project's trace statistics. Label the 24-hour measurements and give latency in milliseconds. Keep the total trace count distinct from the recent count.
3. For an evaluation question, list the project's evaluations and use the selected evaluation ID for aggregate scorer results. Report the evaluation counts with the scores. If several evaluations could match and there is no clear selection, ask which one the user wants.
4. For a NovaPilot question, list report statuses for the same project and distinguish completed, running, and failed reports. Use health scores only for completed reports.

Summarize the requested data. If the connection is missing, ask the user to sign in to Noveum. If results are empty or access is denied, state that and let the user choose whether to retry.

If the user explicitly requests a follow-up action, check the relevant tool's current inputs and permissions. Confirm the target and any external effects or usage charges with the user before acting. Use a preview when available. Only pass `confirm: true` after confirmation. If the connector reports insufficient scope, explain that the user can reconnect to authorize the action. Respect workspace role restrictions.
