# Onboard a repository

Use when asked to set up project knowledge. Keep changes inside `.contextforge/` unless the user explicitly asks for more.

1. Read existing instructions, project records, the README, manifests and CI configuration. Trace one representative behavior from its entry point through the implementation to a test. Cite real file paths. Distinguish observations from assumptions. If the repo is empty, record the stated goal and open decisions and stop there.
2. Replace prompts in `project.md` with a short description of the users, boundaries, stack, entry points, source layout and test locations. Preserve confirmed decisions. Prefer links to authoritative files over copying them.
3. Put recurring constraints in `rules.md` and specialized guidance in `standards/`. Keep always-read files short. Avoid duplicating existing tool instructions. Report material conflicts instead of guessing which rule to discard.
4. Inspect existing tests and scripts. Suggest exact argument arrays for repeatable checks in `config.toml`. Preserve custom checks. Leave new suggestions commented unless asked to configure them. Never approve or execute unreviewed commands.
5. Run `contextforge doctor`. Report which facts you confirmed, open questions, proposed checks and what the user can try in a fresh chat. Explain how to review commands before the first verification.

After a real change, update these records only when a convention, interface, check or decision has actually changed.
