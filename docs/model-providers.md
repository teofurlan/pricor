# How hosted model providers treat list content

Read on 2026-12-28 from the providers' public pages. Terms change: read them again before changing a model or provider, and before publishing or updating a privacy statement.

## What the hosted app sends

Every request goes to OpenRouter and asks for zero-data-retention endpoints and denies data collection.

| Content | Model and upstream |
|---|---|
| Column headers and sample values, page images of scanned PDFs, import questions, assistant messages and their context, descriptions of a product and of similar rows of other suppliers | GPT-6 Luna on Azure |
| Text of saved notes and of note searches | `gemini-embedding-001` on Google Vertex AI |

## Summary

| Who | Keeps the content | Trains on it | Human review |
|---|---|---|---|
| OpenRouter | No, unless the account opts in to logging or content is flagged as child abuse material. Request metadata is kept | No | Flagged child abuse material |
| Azure (GPT-6 Luna) | No, according to OpenRouter's endpoint data. See the open points | No | See the open points |
| Google Vertex AI (embeddings) | Prompts flagged by safety classifiers, up to 90 days | No | Authorised Google staff, on flagged prompts |

## Sources

**OpenRouter.** "OpenRouter does not store your prompts or responses, unless you opt in to one or both of the following, or content is flagged as potential CSAM" ([data collection](https://openrouter.ai/docs/guides/privacy/data-collection)). "OpenRouter does not use your Inputs or Outputs for model training" ([privacy policy](https://openrouter.ai/privacy), 2026-12-02). Providers may cache in memory, which OpenRouter does not count as retention ([zero data retention](https://openrouter.ai/docs/guides/features/zdr)).

**Azure.** OpenRouter lists the GPT-6 Luna endpoint on Azure with no training, no retention and no safety retention ([providers](https://openrouter.ai/providers), [ZDR endpoints](https://openrouter.ai/api/v1/endpoints/zdr)). Microsoft states that "prompts and completions are not used to train, retrain, or improve the base models" and that the content is not available to OpenAI. By default it also runs abuse monitoring: a sample may be reviewed by automated means, "with additional reviews by human reviewers as necessary" ([data privacy](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy), [abuse monitoring](https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/abuse-monitoring), 2026-12-15). Customers approved for modified abuse monitoring have no storage or human review.

**Google Vertex AI.** OpenRouter states that Google may keep prompts flagged by its safety classifiers for up to 90 days and does not train on them ([zero data retention](https://openrouter.ai/docs/guides/features/zdr)). Google says that authorised employees may assess flagged prompts and that the data is not used to train models ([abuse monitoring](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/abuse-monitoring), 2026-12-23).

## The Gemini API

The `gemini` provider calls the Gemini API directly. The hosted app does not use it, and its production service has no Gemini API key. From Google's [terms](https://aistudio.google.com/docs/terms) (effective 2026-03-23) and [usage policies](https://aistudio.google.com/docs/usage-policies):

| Service | Keeps the content | Trains on it | Human review |
|---|---|---|---|
| Unpaid | No period stated | Yes, used to improve Google products | Yes |
| Paid | Abuse logs for 55 days | No | Authorised staff, on flagged content |

The paid service is access through a Cloud project with an active billing account. A hosted deployment on Gemini needs it, and needs a model with a paid tier on the [pricing page](https://aistudio.google.com/docs/pricing): `gemini-3.1-flash-lite` has one, Gemma 4 does not.

## Open points

- **Azure review and retention.** That OpenRouter's Azure account has modified abuse monitoring is an inference from its "no retention" label; neither company states it. Microsoft's pages give no retention period. A privacy statement should not promise that nobody can ever review the content.
- **Embeddings.** Google's and OpenRouter's pages do not address embedding requests separately. Applying the 90-day rule to them is an inference.
- **Later models.** Microsoft says modified abuse monitoring will not be available for models first released on or after 2027-01-15. Check this before switching the hosted chat model.
