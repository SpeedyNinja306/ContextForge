# ContextForge

[![Test ContextForge](https://github.com/SpeedyNinja306/ContextForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/SpeedyNinja306/ContextForge/actions/workflows/tests.yml)

**Carry a feature from one coding session to the next in Codex, Claude Code or Cursor.** ContextForge keeps project rules, feature specs, task lists and handoffs in your Git repository. A new session can see what changed, what passed and which task comes next.

[Quick start](#quick-start) · [Two-session walkthrough](docs/example.md) · [Command reference](docs/reference.md) · [Test results](https://github.com/SpeedyNinja306/ContextForge/actions/workflows/tests.yml)

## Quick start

Install the CLI once per Python environment. You need Git and Python 3.11 or later. ContextForge uses the standard library at runtime and makes no model calls. Your existing coding assistant handles the conversation and code edits.

```sh
python -m pip install "git+https://github.com/SpeedyNinja306/ContextForge.git"
```

If you already have a local copy of ContextForge, run `python -m pip install .` from the folder containing `pyproject.toml` to install it directly.

From the root of each project you want to use with ContextForge, preview the changes, install the instructions and check the setup.

```sh
contextforge init --dry-run
contextforge init
contextforge doctor
```

On Windows, use `py -m pip` if your Python launcher is `py`. You can substitute `python -m contextforge` for the console command. For one tool only, use `contextforge init --agents codex`. Other choices are `claude` and `cursor`, separated by commas.

Open a fresh coding chat **in that project** and send this once.

> Onboard this repository with ContextForge. Trace one real feature from entry point to test. Fill in the project overview and rules from the code. Configure the existing test commands and show me what they run. Leave application code alone.

Review the proposed changes and the code behind each test command. On a trusted checkout, run `contextforge verify --approve` yourself. This saves local approval and runs the checks immediately. Subsequent runs use `contextforge verify`. Commit the reviewed instructions and shared records with your project.

## Work in ordinary language

| Say this in a coding chat | Expected workflow |
| --- | --- |
| “Why does the search miss uppercase names?” | Discuss traces the behavior without edits. |
| “Plan case-insensitive search. Keep the current API.” | Plan names affected files, tradeoffs and tests. |
| “Spec this change and cover Unicode and empty input.” | Spec writes requirements, design and a task list. |
| “Build the first task and leave a handoff.” | Build implements the change, checks it and records what remains. |
| “Continue where we left off.” | Build runs `contextforge focus` and checks the active task against the current files. |
| “Review the diff against the spec.” | Review reports concrete regressions and missing evidence. |

These are ordinary prompts. There is no global chat interception, background service or slash-command registration. Each tool decides when to load repository instructions. To check a fresh session, ask it to **name the active spec and next task from the handoff, and cite the file**. If needed, point it directly at `.contextforge/workflows/build.md`.

## Recover after a summary

During a build, save confirmed requirements in the spec. Ask your assistant to leave a handoff with the key source and test paths. In the next session, say **“Continue where we left off.”** The installed instructions tell the assistant to run the second command.

```sh
contextforge handoff --spec case-fold --file search.py --file check.py --summary "Basic matching passes" --next "Test Unicode"
contextforge focus
```

`focus` reads the current files from disk every time. It brings back the project rules, active requirements, design, task list, handoff and pinned files. Local check status appears separately from historical claims. Missing or oversized required files produce an error.

By default, related files compete for the remaining token budget. To remove the combined size limit for `focus` and `context`, set `budget = "unlimited"` at the top level of `.contextforge/config.toml`. For one request, use `--budget unlimited`. Selection rules, per-file limits and privacy filters still apply.

ContextForge cannot detect a chat reset or recover a decision that only appeared in conversation. If your assistant misses the cue, ask it to run `contextforge focus` before editing. No snapshot ID is needed.

## Revisit code with less repetition

Start a new conversation with full context. If you expect several edits in one conversation, ask your assistant to save the first snapshot and request only changes while the previous packet is still available.

```sh
contextforge context "case-fold" --file search.py --snapshot
contextforge context "case-fold" --file search.py --since SNAPSHOT_ID
```

Replace `SNAPSHOT_ID` with the ID printed by the last call. Changed files come back in full. After a reset or summary, start again with `--snapshot`. Plain `context` always returns a complete selection.

For Python or Luau projects, try `--dependencies` with `--file` to prioritize imported code and tests under the same budget. Pin any file that must be present. Both options are independent and opt-in.

[How it works and what the benchmarks measured](docs/incremental.md)

## How the pieces fit

- **Instructions** live in a small managed block in `AGENTS.md`, `CLAUDE.md` and a dedicated `.cursor/rules/contextforge.mdc`. Existing instructions remain in place. Review warnings about overrides and overlapping rules. Conflicting natural-language instructions still need judgment.
- **Project knowledge** lives in `.contextforge/project.md` and `rules.md`. Workflows, standards, decision records and templates load on demand. Keep the first two short.
- **Feature work** lives under `.contextforge/specs/<slug>/` in `requirements.md`, `design.md` and `tasks.md`. The files are ordinary Markdown. Small fixes can skip specs.
- **Continuity** comes from `.contextforge/handoff.md` and the checklists. Commit them to share progress across machines. Each checkout verifies the source independently. A handoff replaces the previous one, so use separate branches for concurrent work.
- **Evidence** comes from explicit checks. A changed snapshot, failed check or unverified clone blocks CLI task completion when checks are configured. This is a guard for the workflow. Anyone editing Markdown can still change a checkbox.

See the [worked example](docs/example.md) and [command and safety reference](docs/reference.md).

## Maintain or remove

To install the current version from GitHub, run the following command in the environment where you installed ContextForge.

```sh
python -m pip install --upgrade --force-reinstall "git+https://github.com/SpeedyNinja306/ContextForge.git"
contextforge --version
```

Preview with `contextforge init --dry-run`, then re-run `contextforge init` to add missing files and upgrade intact managed instructions. Use the same `--agents` selection as before. Existing project records, customized workflows and edited instruction blocks are preserved. Review changes to the bundled templates manually after upgrades.

Run `contextforge detach --dry-run` and then `contextforge detach` to remove intact managed instructions. Keep or remove the remaining project records as appropriate. To uninstall the CLI, use `python -m pip uninstall contextforge-engineering`.

## Develop this tool

Clone this repository, run `python -m pip install .` and then `python -m unittest discover -s tests -v`. To work from source without installing, use `python -m contextforge --help` from the clone. Integration tests create temporary projects, run real checks and clone a local Git repository. They need no model access.

GitHub Actions runs the suite on Linux and Windows. Each job also exercises the installed CLI outside the source tree so missing package files are caught before users run setup.
