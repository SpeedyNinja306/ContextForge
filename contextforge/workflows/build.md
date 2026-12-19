# Build

Use for implementation, repairs, and continuing an existing task.

## Pick the work

For “continue,” run `contextforge resume` and check the handoff against the working tree and outstanding tasks. Use `contextforge status` to confirm the intended spec and current task number. Resolve competing task choices with the user if the context is ambiguous.

For a small, clear fix, go straight to the affected code and tests. For an existing spec, read its requirements, design, and tasks. Check the applicable repository rules and any relevant standards. Use `contextforge context "slug or symptom"` when you need a focused starting point. Inspect omitted dependencies as needed.

## Refresh context

Use a full read in a new chat. When you expect to revisit a task, add `--snapshot` to the first context command. Only use `--since ID` with the latest ID from this same conversation when you still have the complete earlier content. Discard paths missing from the new list. If the earlier content was summarized, truncated, or unavailable, request a fresh full read. Skip repeat requests when the necessary code is already visible and known to be current.

For Python or Luau, `--dependencies` with an explicit `--file` can surface imports and related tests. Check omissions and pin critical files. Use these options only with ContextForge 0.2 or later.

## Make the change

- Establish the expected behavior and a test that would catch the failure. Reproduce the issue when feasible.
- Follow the surrounding implementation patterns. Preserve unrelated edits. Keep the change as small as the behavior allows.
- Run focused checks, then `contextforge verify` for configured project checks. The user must review and approve the initial command set and any changes. Never grant that approval yourself.
- Investigate failures. Keep failing, missing, or unapproved checks visible. Report any manual criteria separately. Passing the configured checks alone cannot establish every requirement.

## Leave evidence

Mark a task complete only after verifying its criteria. For example, `contextforge task done export-orders 2` updates the second checkbox. Keep partially verified tasks open and describe the gap.

When work will continue in another session, record a concise handoff with the verified outcome, unresolved issues, and next action. For example, `contextforge handoff --summary "AC2 passed the empty CSV test" --next "Check quoting for multiline fields" --spec export-orders`. Keep secrets and raw logs out of project records.
