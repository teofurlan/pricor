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
- `embeddings <model>`: one per memory lookup or saved note (duration only; the text and vectors are not sent). With Ollama on a small GPU, loading this model can evict the chat model.
- `execute_tool keyword_heuristics` and `execute_tool laya_classifier`: the non-model stages of the confidence cascade, with the headers they saw and the role and score they gave each column.
- `execute_tool lookup_facts`: the assistant's deterministic fact lookup.
- `execute_tool ask_person`: the store owner settling the columns no model could. It carries each column's model proposals, the roles chosen, and `pricor.person.columns_reviewed`, `pricor.person.agreed_with_models`, `pricor.person.overrode_models` and `pricor.person.wait_seconds`. The span runs from when the session first needed the person until their answer arrived, so its duration is their think time and not the model work the answer triggers (kept in memory, so it is missing after a restart).

The import session id is the conversation id, so one import, the person's review and the later questions about it appear as one conversation. Assistant questions that carry a session id join it; others have no conversation.

## Privacy

Prompts contain spreadsheet headers and sample cells, and replies contain the model's answer, so they leave your machine when tracing is on. Pricor turns off everything else Sentry could collect: user info, cookies, HTTP bodies (uploads are spreadsheets) and stack-frame variables. Prompt and reply recording follows Sentry's `data_collection.gen_ai` setting (on). Prompts longer than 20,000 characters are truncated.

## Replay

`tools/tracing/replay.py` generates realistic traces in bulk. It drives the real HTTP app in process (the same wiring as production, so the real cascade runs: Laya, Gemma through Ollama, and so on) over the labeled held-out sheets (Dipel and DistriLap, which Laya never saw in training) and plays the person with the reference labels: it fixes the header row when the detected one differs from the label, then sends the columns the cascade left open or got wrong, the same edits the web UI sends. It reports what happened and invents nothing; a failing sheet is recorded and the run goes on (exit code 1 only if every sheet failed).

```
PRICOR_SENTRY_DSN=<your dsn> uv run python -m tools.tracing.replay --limit 5 --assistant --json replay.json
```

Needs `data/raw` and `tools/laya/labels.json` (flags `--raw`, `--labels`), a trained Laya model and Ollama running, like the app itself. Without a DSN it still runs and says nothing was sent.

| Flag | Meaning |
|---|---|
| `--limit N` | Replay only the first N sheets. |
| `--language es\|en` | Language of the imports (default `es`). |
| `--assistant` | Ask the assistant one fixed Spanish question per session (default off). |
| `--think-seconds N` | Sleep N seconds before the person's roles call, so `pricor.person.wait_seconds` is not near zero. Simulated and labeled as such in the output; default 0. |
| `--database-dir DIR` | Folder for the replay's SQLite file (`PRICOR_DB` is set to it for this run only). Default: a fresh temporary folder, so your local Pricor database is never touched. |
| `--json PATH` | Also write the summary as JSON. |

The table lists, per sheet, the columns, how many each stage settled, how many were escalated to the person, how many settled columns the person had to correct, wall seconds and model notices. At the end it flushes Sentry and prints whether traces were sent; the DSN is never printed.
