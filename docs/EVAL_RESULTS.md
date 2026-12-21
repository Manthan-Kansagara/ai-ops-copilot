# RAG Evaluation Results (Internal 45-Question Benchmark)

All metrics below were produced by running `backend/eval/run_eval.py` against the internal 45-question suite (`backend/eval/dataset.jsonl`: 35 answerable questions + 10 unanswerable questions across `backend/eval/docs/`). Because this internal dataset was authored for iterative tuning on this corpus, numbers represent internal regression checks rather than external out-of-domain accuracy.

> **Scope:** a limited 45-question answer-or-abstain evaluation over 5 internal documents, also used to tune chunking and search. Correct decisions went from 32/45 (71%) to 44/45 (98%); this is not general application accuracy. Hit Rate@5 and MRR are kept for regression tracking and are not evidence of general retrieval quality.

## Configuration Progression

| Run Name | Mode | Chunk Size (Overlap) | Reranker | Hit Rate@5 | MRR | Answer / Abstain Accuracy |
|---|---|---|---|---:|---:|---:|
| Baseline Vector (600) | Vector only | 600 (100) | Off | 0.7143 | 0.7143 | 0.7111 |
| Hybrid RRF (150) | Vector + Full-Text RRF | 150 (25) | Off | 1.0000 | 1.0000 | 0.9778 (`44/45`) |

## Key Observations

1. **Smaller chunks (`600 -> 150` tokens) isolate answers:** Multi-section runbooks previously mixed unrelated topics in one large vector, diluting cosine similarity.
2. **Hybrid RRF catches exact codes:** Queries referencing `ERR-5042` or `ERR-3011` benefit immediately from PostgreSQL `tsvector` rank fusion alongside dense embeddings without brittle manual weighting.
3. **Two-stage abstention prevents unsupported hallucinations:** Combining retrieval score cutoffs with an explicit structured answerability check avoids answering ungrounded questions cleanly while returning verified `[1]`/`[2]` citations on grounded queries.
4. **Optional FlashRank ONNX reranker:** Enabling `RERANKER_ENABLED=true` keeps high recall while scoring distractors low, with an automatic fallback back to RRF ordering if local ONNX weights are unavailable or fail at runtime.

## Re-Running Benchmarks Locally

```powershell
cd backend
uv run python -m eval.run_eval --name "Hybrid RRF (150)"
```

Saved rows are persisted in PostgreSQL (`eval_runs`) and displayed interactively on the admin **Operations & Eval Analytics** page (`/analytics`).
