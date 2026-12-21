# Sentry Agent Tracing

Pricor can report its model work to [Sentry Agent Tracing](https://docs.sentry.io/ai/monitoring/agents/)
(Dashboards, AI Agents, AI Spans and Conversations). It is off unless you set a DSN.

| Variable | Meaning | Default |
|---|---|---|
| `PRICOR_SENTRY_DSN` | Sentry project DSN. Unset or blank: no tracing, no extra code on the request path. | off |
| `PRICOR_SENTRY_ENVIRONMENT` | Environment name shown in Sentry. | `local` |

## What is recorded

Both model clients post raw HTTP, so the spans are written by hand (`gen_ai.*` conventions):

- `invoke_agent pricor-import`, `pricor-question-helper`, `pricor-assistant`: one per request that runs the cascade or a model.
- `chat <model>`: one per model call, with provider (`ollama` or `gcp.gemini`), model, token usage, the prompt and the JSON reply. PNG page images are never sent; a placeholder such as `[2 PNG page images omitted]` stands in for them.
- `execute_tool keyword_heuristics` and `execute_tool laya_classifier`: the non-model stages of the confidence cascade, with the headers they saw and the role and score they gave each column.
- `execute_tool lookup_facts`: the assistant's deterministic fact lookup.
- `execute_tool ask_person`: the store owner settling the columns no model could. It carries each column's model proposals, the roles chosen, and `pricor.person.columns_reviewed`, `pricor.person.agreed_with_models`, `pricor.person.overrode_models` and `pricor.person.wait_seconds`. The span starts when the session first needed the person, so its duration is their think time (kept in memory, so it is missing after a restart).

The import session id is the conversation id, so one import, the person's review and the later questions about it appear as one conversation. Assistant questions that carry a session id join it; others have no conversation.

## Privacy

Prompts contain spreadsheet headers and sample cells, and replies contain the model's answer, so they leave your machine when tracing is on. Pricor turns off everything else Sentry could collect: user info, cookies, HTTP bodies (uploads are spreadsheets) and stack-frame variables. Prompt and reply recording follows Sentry's `data_collection.gen_ai` setting (on). Prompts longer than 20,000 characters are truncated.
