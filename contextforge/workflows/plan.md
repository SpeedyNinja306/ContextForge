# Plan

Use when the user wants an approach or an estimate. Keep planning read-only unless they ask to save the plan or implement it.

1. State the observable outcome and any scope boundary that affects the approach.
2. Trace the current behavior from entry point to the affected data or output. Check the nearest tests and local conventions. For a large repository, start with `contextforge context "feature or symptom" --file path/to/entrypoint` and inspect missing dependencies directly.
3. Order the changes by dependency. For each step, identify the affected files or symbols and how to verify the result. Include compatibility, migration, and recovery steps when persisted data or external contracts change.
4. Surface decisions that could change the plan. Label assumptions and explain any work that can proceed independently.

A small fix may need only a sentence and a regression test. Use Spec when the user wants a durable contract or the work spans several sessions and needs one.
