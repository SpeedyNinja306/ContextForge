# Command reference

Run `contextforge --help` or add `--help` to any command. Place global options before the command, e.g. `contextforge --root ../store --json status`. Without an explicit root, commands look upward from the current directory and stop at a project config or Git boundary. Init always targets the given directory or the current one.

| Command after `contextforge` | Effect |
| --- | --- |
| `init [--agents codex,claude,cursor] [--dry-run]` | Preview or create records and selected instructions. Detects common build manifests and comments out suggested checks. |
| `doctor` | Validate configuration, records, managed blocks and the handoff target. Warnings include draft gaps and missing checks. |
| `workflow onboard` | Print the local guide. Other modes are discuss, plan, spec, build and review. |
| `context "search" --file src/search.py --budget 4000` | Emit a focused Markdown bundle. Repeat `--file` for other mandatory files. Use `--json` for included and omitted paths. |
| `spec search --title "Search" [--brief "..."]` | Create a new draft. Fill in the Markdown files directly. Existing specs are never overwritten. |
| `task add search "AC1 Validate results"` | Append an unchecked task. Numbers follow current file order, starting at 1. |
| `task done search 1` | Check off a task with current passing evidence. When no checks exist, supply `--manual "what you observed"` to record the observation beside the task. |
| `task reopen search 1` | Reopen a task. Historical manual observations remain in the file. |
| `verify [--approve]` | Run reviewed checks in order and store a local receipt. |
| `handoff --summary "..." --next "..." [--spec search] [--file src/search.py] [--blockers "..."]` | Replace the project handoff with progress, evidence, blockers and the next action. |
| `focus [query] [--spec search] [--file path] [--budget 4000]` | Recover a complete selection from the current checkout. No previous packet or ID required. |
| `status` / `resume` | Show all specs and local checks, or read the handoff with the active checklist. If there is only one spec, it is the default. |
| `detach [--dry-run]` | Remove intact managed blocks. Preserve other instructions and project knowledge. |

Exit 0 indicates completion. Verify returns 1 for a failed, timed out or stale result. Doctor returns 1 for invalid records. Invalid configuration, arguments and operational errors return 2. `--json` emits machine-readable command results, including operational errors. Argument parsing and help still use normal terminal output.

## Configuration and trust

Edit `.contextforge/config.toml`. Example for a Python project with unittest tests in a tests directory:

```toml
schema = 1
budget = 4000
timeout = 120

[checks]
unit = ["python", "-m", "unittest", "discover", "-s", "tests"]
```

Use `budget = "unlimited"` above `[checks]` to disable the combined token limit for `focus` and `context`, including snapshots and updates. Omitting the key keeps the default of 4,000 estimated tokens. Numeric budgets accept integers from 1 to 1,000,000.

Override either setting for one call with `--budget unlimited` or a number such as `--budget 6000`. An unlimited selection can produce a large response. Token estimates still appear, and relevance, path, scan and per-file limits still apply.

Use the command that actually runs your tests in your environment. Check that your test runner collects the expected tests. An exit code of zero can also mean zero tests ran. Each check receives an argument array, project root as working directory, no interactive input, and a timeout of 1–86400 seconds. Shell pipelines are unsupported. Windows users may need an explicit executable such as `npm.cmd`.

**Review the repository as well as the arguments.** Commands run with your own permissions and environment. They can execute changed scripts and dependencies. Approval is bound to the checkout path and configured commands. Reusing the same path or switching branches can run different code under that approval. Run in an isolated environment if needed. Use a fresh absolute `CONTEXTFORGE_HOME` outside the checkout for a new trust scope. The default trust directory is `~/.contextforge/trust/`. Never let an agent grant its own approval.

Receipts in `.contextforge/runs/` contain statuses, timings and fingerprints. Command output is limited to a 4 KiB tail per check in the command result and omitted from receipts. Inspect output before sharing. On POSIX a timeout stops the process group. On Windows a child process can survive the direct process.

Source snapshots include file paths, modes and content, including many untracked and ignored files. They exclude task checklists, the handoff, local receipts, common generated files and build/cache directories listed in [verify.py](../contextforge/verify.py). Symlink targets are not traversed. External services, environment variables, dependencies in excluded directories and changes made then reverted during a run can escape detection. Run checks again when those inputs change. Large assets can make verification slower. Prefer tests that leave the checkout unchanged.

## Recover a task with focus

Use `contextforge focus` at a session boundary or after a summary. It reads the current working tree, including uncommitted changes. It does not run checks or consult snapshot IDs. It reports local verification independently of any claims in the handoff. Review discrepancies before editing. A summary can be wrong, and a passing check can miss a requirement.

1. The handoff selects the active spec. With no selection, a single spec is the default and multiple specs need `--spec`. A missing target fails explicitly. Selecting a different spec excludes the previous handoff and its saved paths. Work without specs can use the handoff alone.
2. Project overview, rules, active requirements, design, tasks, applicable handoff and every pinned file must fit in full. Repeat `handoff --file` for essential source, test and decision paths relative to the project root. Each handoff replaces the previous list. Only paths are recorded. Repeat `focus --file` for extra files this time only. Missing, excluded or oversized pins stop recovery. Correct the path or use a larger `--budget` if needed.
3. Related Python and Luau imports and tests, plus filename matches, can use the remaining space. The query defaults to the first open task, or the next action for work without a spec. Pin required data files, workflow guides and templates explicitly. Standard error lists up to five omitted candidates. Use `contextforge --json focus` for the full included and omitted lists. Candidates are a heuristic subset of the repository.
4. Read applicable directory instructions and inspect relevant omissions directly. Record new constraints during the build so the next recovery can find them. The CLI cannot observe when a chat loses context.

## Incremental options for context

| Option | Behavior |
| --- | --- |
| `--snapshot` | Emit the full selection and store its ordered section hashes. The snapshot ID appears on stderr or in JSON. |
| `--since ID` | Recompute the full selection, then reuse unchanged sections from the given packet. Save and use the latest returned ID for each update. Mutually exclusive with `--snapshot`. |
| `--dependencies` | Prefer one-hop imports and tests referencing explicit Python or Luau pins. Without source pins this has no effect. |

A full response replaces the previous selection. For a delta, retain only paths listed in the current order and replace the bodies supplied. Use full context after any loss of conversation history. Read the [protocol, limits and measurements](incremental.md) before integrating an automated consumer.

## Retrieval and privacy

Context selection uses file names and words in the first 4 KiB of text. It prioritizes the overview, rules, pinned files, matching spec slugs and handoff. It includes only whole files up to 128 KiB, scans at most 5,000 candidate files and 5,000 directories, and estimates one token per three UTF-8 bytes. Under a tight budget, raise the limit or inspect omitted dependencies directly. The estimate can differ from a model's actual token count.

Git ignore checks, path restrictions and sensitive filename filters reduce accidental exposure. Without Git ignore support, source below a `.gitignore` is conservatively excluded. Secrets embedded in ordinary text can still appear. Inspect selected files before sharing them. Your coding tool has its own permissions and data handling. These filters apply to CLI context selection, recovery and handoff file pins. Written summaries are not scanned for secrets.

## Sharing and upgrading

Track project records and chosen tool instructions. Exclude `.contextforge/runs/` and `.contextforge/local/`. Inspect existing ignore rules if setup preserved an old `.contextforge/.gitignore`. Never commit credentials or customer data. In a new checkout, review the current commands and code before approving. To upgrade, reinstall from the desired Git revision and review template differences before editing shared guidance. Re-run `init` with your chosen agents to upgrade intact managed blocks. Preview with `--dry-run`. Customized blocks and existing workflows stay in place.
