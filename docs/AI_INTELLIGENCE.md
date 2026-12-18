# OpsPilot AI Intelligence — Stage 13

## Design

Stage 13 establishes an explainable retrieval layer that can run without a hosted model. Knowledge documents are stored with an owner ID and optional source incident. Retrieval is performed only over the authenticated owner's documents.

### Data flow

1. Engineers add a runbook or capture a resolved incident.
2. The API normalizes tags and stores the source content.
3. Search tokenizes the query and documents, computes a BM25-like lexical score, and returns score plus matched terms.
4. Similar incident search compares the active incident with resolved/closed incidents using Jaccard token overlap.
5. Hypothesis ranking groups historical root-cause strings and returns supporting incident IDs and matched terms. Confidence is fixed at `low` by design.
6. Operators label a relevant document to record a retrieval evaluation. Summary metrics report the hit rate for the recorded labelled queries.

## Trust boundaries

- Incident content, logs, runbooks, and postmortems are untrusted operational data.
- A high retrieval score is not proof that a historical cause applies to a new incident.
- No retrieved document is executed as a command or treated as an instruction to the platform.
- The Stage 13 retrieval service does not currently call the LLM provider or alter the existing Copilot output.
- Every query is filtered by owner ID; a caller cannot request another user's document by ID.

## Extension points

The `lexical_rank` function is the retrieval interface boundary. A future embedding adapter can implement vector retrieval, but must retain tenant filtering, source identifiers, explicit retrieval scores, and evaluation coverage. Before integrating retrieved content into generated answers, add chunk-level source citations, context size limits, prompt-injection tests, retrieval ablation tests, and an offline evaluation corpus with relevance judgements.
