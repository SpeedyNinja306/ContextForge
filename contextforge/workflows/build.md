# Build

Use for implementation, repairs, and continuing an existing task.

## Pick the work

For “continue,” a new session or a summarized chat, run `contextforge focus` once. Compare the current checklist, requirements and code with the user's latest instructions. Treat the handoff as a historical note. Resolve conflicts before editing. Confirm ambiguous work with `contextforge status` and select the right `--spec`. If required files do not fit, increase `--budget` or inspect them directly. On older installations use `contextforge resume` and read the relevant records and code.

For a small fix, inspect the affected code, tests and applicable standards. Pin important paths with `--file`. Review omitted candidates and follow references as needed. Skip repeat requests while current contents are available.

## Keep decisions recoverable

During longer builds, put new confirmed constraints in the active requirements and update design decisions when they change. At a natural stopping point, record progress and the essential source, test or decision paths. Keep open questions separate from confirmed requirements. Leave read-only work untouched.

Only use `context --since ID` while the corresponding full packet is still visible. If any part was summarized or truncated, recover with `focus`. Never infer that an earlier packet is available from a saved ID.

## Make the change

- Establish the expected behavior and a test that would catch the failure. Reproduce the issue when feasible.
- Follow the surrounding implementation patterns. Preserve unrelated edits. Keep the change as small as the behavior allows.
- Run focused checks, then `contextforge verify` for configured project checks. The user must review and approve the initial command set and any changes. Never grant that approval yourself.
- Investigate failures. Keep failing, missing, or unapproved checks visible. Report any manual criteria separately. Passing the configured checks alone cannot establish every requirement.

## Leave evidence

Mark a task complete only after verifying its criteria. For example, `contextforge task done export-orders 2` updates the second checkbox. Keep partially verified tasks open and describe the gap.

When work will continue in another session, record a concise handoff with the verified outcome, unresolved issues, and next action. For example, `contextforge handoff --summary "AC2 passed the empty CSV test" --next "Check quoting for multiline fields" --spec export-orders --file src/export.py --file tests/test_export.py`. Repeat the paths you still need each time you replace the handoff. Keep secrets and raw logs out of project records.
