# Noveum AI

![Noveum logo](./.claude-plugin/icon.png)

Use Claude to find out why an AI agent failed, turn production traces into test cases, and check whether a fix improved evaluation scores. The plugin connects to your Noveum workspace and includes a skill for read-only reliability reviews.

## Get started

1. Sign in to Noveum when Claude prompts you and choose a workspace.
2. Ask “Which projects can I see in Noveum?” Pick a project from the response.
3. Try the examples below with your own project or dataset name. The screenshots show demo data from Noveum.

## Follow a slow trace

> In Support Assistant, find a slow conversation. Break down the time spent on retrieval, model calls, and tools. Which step took the longest?

![Noveum trace showing retrieval, model calls and a tool lookup with their durations](https://noveum.ai/images/docs/product/demo-traces.jpg)

## Compare evaluation scores

> For the most recently run evaluation job in Support Assistant, compare the average score and pass count for each scorer. Which scorer had the lowest average?

![Noveum evaluation results by scorer with a breakdown of individual answer relevancy scores](https://noveum.ai/images/docs/product/eval-results-scorer-drilldown.png)

## Review a NovaPilot report

> Summarize the latest completed NovaPilot report for my support conversations. What failed most often, and which fix should I test first?

![NovaPilot report showing health, conversations analyzed and issues in a support dataset](https://noveum.ai/images/docs/product/novapilot-report.jpg)

## Try a follow-up

- Find yesterday's failed traces in Support Assistant. Show me the selection before creating a regression dataset.
- Suggest three NovaSynth scenarios for a frustrated customer asking for a refund. Wait for my approval before starting a batch.
- Compare the last two voice agent tests and tell me which scenarios still fail.

## Access and data

The connector can read workspace data, make changes and start jobs. Your workspace role and OAuth permissions limit what it can do. Review individual tools in Claude. If an older connection only allows reads, reconnect to review the requested permissions.

Tool results can include prompts, responses, transcripts and evaluation records. Ask for summaries when you don't need individual records. Check the target, recipients and expected credit usage before approving jobs or report delivery. Voice tests can use synthetic speech. Outbound calls reach real numbers, are recorded and use workspace credits. Review the preview before approving a call.

## Help and privacy

- [Noveum MCP documentation](https://noveum.ai/en/docs/platform/mcp-server-reference)
- [Contact Noveum support](https://noveum.ai/en/contact)
- [Privacy policy](https://noveum.ai/en/legal/privacy-policy)
- [Terms of service](https://noveum.ai/en/legal/terms)
