# Spec

Use for a feature contract that another session can implement. Stay within specification work unless the user also requests implementation.

1. Check `contextforge status` for existing work. Read relevant code, tests, and decisions before specifying changes. Revise the existing spec when it covers the same outcome. Preserve completed work and flag any criteria invalidated by a scope change.
2. For new work, choose a short, lowercase, hyphenated slug. Run a command like `contextforge spec export-orders --title "Export orders" --brief "Export the filtered order list as CSV."` Then fill the records in `.contextforge/specs/<slug>/`.
3. In `requirements.md`, state the goal and boundaries. Give each criterion an ID and an observable result. Include important failure cases. For example, **AC2** could read “When no orders match the filter, the CSV contains only the header row.”
4. In `design.md`, connect the approach to actual code paths and conventions. Map each criterion to a test or manual check. Record risks, assumptions, and open decisions that affect implementation.
5. Add tasks in dependency order with commands like `contextforge task add export-orders "AC2 — Handle an empty result and test the header row"`. Keep each task independently verifiable. List prerequisites in the task text.

Check that every criterion has a task and a verification method. Summarize the proposed behavior and surface unresolved decisions before building affected parts.
