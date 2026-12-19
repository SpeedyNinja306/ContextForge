# Reusing context safely

Use this when a coding assistant has already read a packet and needs a refresh. If the needed source is still visible and known to be current, skipping a redundant request costs the least.

## A complete first read

Run `contextforge context "refund" --file src/refund.py --snapshot`. Save the ID shown alongside the packet. After a change, run `contextforge context "refund" --file src/refund.py --since ID` using the latest ID. Repeat the pins and budget you want for each request.

**The receiver must still have the previous packet.** The CLI cannot inspect chat memory. After context compaction, a session change, a truncated tool response or a missing intermediate update, start again with a complete read. Never share a receipt as a substitute for a project handoff.

Every call performs fresh discovery, ignore checks, ranking and whole-file selection. The budget applies to the full selection even when sending an update. A changed section is resent in full. A path missing from the current list drops out of scope, including after query or budget changes. Removed paths may still exist in earlier chat history. A missing, corrupted or expired receipt triggers a full read. The CLI also sends the full read if a delta would be larger. A malformed ID is an input error.

## Local data and exactness

The local directory `~/.contextforge/snapshots/<checkout-hash>/` stores ordered SHA-256 section digests. It contains no plaintext source, queries or filenames. Digests can reveal equality or permit guessing predictable inputs. Keep the directory private. The CLI keeps up to 32 recent receipts per checkout with best-effort pruning. Delete this snapshots directory to clear them without touching verification trust. An absolute `CONTEXTFORGE_HOME` outside the checkout relocates both types of local data. Ordinary context requests never create receipts.

Compare `estimated_tokens` to `full_estimated_tokens` for the current text. Both are estimates at three UTF-8 bytes per token. The full JSON envelope can be much larger, especially with long lists of omitted files. Send only the text and its ID when possible.

Use `--json` before `context` for an integration. Retain the decoded `text` and `snapshot_id`. A response with `mode` equal to `full` replaces retained text. For `delta`, pass the last complete text and the new update to the reference decoder. It checks the expected previous packet and resulting packet. On failure fetch a fresh full packet. Preserve original newlines.

```python
from contextforge.delta import reconstruct

current = reconstruct(previous_text, update["text"])
```

Exactness applies to the Markdown returned by the original selector, which trims trailing file whitespace. The ID identifies that rendered selection. It does not verify the entire repository or prove the user saw a message. Passing reconstructed text back to a model in full spends the full input again. The reference decoder is for checking recovery or maintaining a local mirror. The savings below assume a receiver that already has the earlier content.

## Optional dependency hints

Use `--dependencies` with explicit `--file` pins. Core documents, pins, matching specs and handoff stay ahead of inferred files. Explicitly named imports and a matching test receive priority, followed by other imports, related tests and ordinary lexical matches. Whole files that cannot fit are skipped. This can displace other useful context. Inspect `omitted` and pin essential files.

Python analysis uses the standard AST for absolute and relative imports with root and src layouts. Lua and Luau use literal relative requires and the `@game/` convention mapped to `src/`. No project code is executed. Dynamic loading, custom aliases, incomplete syntax, shadowing and transitive dependencies can yield gaps or false matches. This option may read complete eligible tests up to the usual per-file cap. It can increase local CPU time.

## Measured results

Run `python benchmarks/compare.py` from the project checkout. The offline fixture covers an initial read, unchanged refresh, source edit, file deletion and query change. CI checks byte-for-byte reconstruction at every step. Byte counts include the initial receipt marker and delta headers, excluding diagnostic output, command arguments and JSON serialization.

| Five reads on the included fixture | Repeated full reads | Incremental |
| --- | ---: | ---: |
| UTF-8 bytes | 5,727 | 3,270 |
| Estimated tokens using the CLI heuristic | 1,911 | 1,091 |

This sequence used 42.9% fewer payload bytes. The first read cost 87 additional bytes. Edits to most of a selection can eliminate the benefit.

A separate one-task pilot compared three independent coding sessions. Each read two successive versions of a ticket-selection task and submitted one implementation. Twenty checks exercised owner normalization, reassignment, closed tickets, latest-record handling, ordering, input preservation and limits. Each session passed all 20. The raw-file presentation used 2,452 bytes, ordinary full packets used 2,494 and the incremental presentation used 1,989. This pilot used one attempt per condition and cannot establish general coding equivalence. The offline benchmark above checks transport only.

Neither test measured model usage, provider cache hits, end-to-end latency or billing. Provider-side caching uses its own rules. See [OpenAI's prompt caching documentation](https://developers.openai.com/api/docs/guides/prompt-caching) and [RepoCoder](https://arxiv.org/abs/2303.12570) for related background on prefix reuse and repository retrieval.
