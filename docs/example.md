# Try a feature across two sessions

Use a disposable empty directory with ContextForge installed. This exercise uses the Python standard library and a real regression test. Run `git init` and `contextforge init` there.

## Session one · Specify the change

```sh
contextforge spec case-fold --title "Case-insensitive search" --brief "Match names regardless of case."
contextforge task add case-fold "AC1 Match mixed-case names without changing displayed spelling"
contextforge task add case-fold "AC2 Test equivalent Unicode spellings"
```

In `.contextforge/specs/case-fold/requirements.md`, enter the following under **Acceptance criteria**.

- AC1. Searching for `ALPHA` in `["Alpha", "Beta"]` returns `["Alpha"]` with the original spelling.
- AC2. Searching for `STRASSE` matches `Straße`.

In `design.md`, under **Approach**, record that the query and names use Python's `casefold()` for comparison. The returned names retain their original spelling. Under **Verification**, map AC1 and AC2 to examples in `check.py`.

Create `search.py` with the original behavior.

```python
def search(query, names):
    return [name for name in names if query == name]
```

Create `check.py` with the first requirement.

```python
from search import search
assert search("ALPHA", ["Alpha", "Beta"]) == ["Alpha"]
```

Under the existing `[checks]` header in `.contextforge/config.toml`, add `search = ["python", "check.py"]`. Inspect the two files and run `contextforge verify --approve`. The check should fail, and `contextforge task done case-fold 1` should refuse completion.

Replace the function body with `return [name for name in names if query.casefold() == name.casefold()]`, then run the commands below.

```sh
contextforge verify
contextforge task done case-fold 1
contextforge handoff --spec case-fold --file search.py --file check.py --summary "AC1 passed. Original spelling preserved." --next "Add a Unicode regression test for AC2."
```

## Session two · Resume and verify

Open a fresh terminal in the same folder. Or ask a new coding chat to continue the active task and show its evidence.

```sh
contextforge focus
```

For a larger task, try `contextforge focus --budget unlimited`. This removes the combined token limit for this call only. To keep that behavior for both `focus` and `context`, replace the existing `budget` line above `[checks]` in `.contextforge/config.toml` with `budget = "unlimited"`.

Compare the recovery output with both files on disk. It should include the complete current spec and both pinned files, even if no chat history remains. The first task should be checked. The second should be open. Append `assert search("STRASSE", ["Straße"]) == ["Straße"]` to `check.py` and run `contextforge status`. The previous receipt should now show as stale.

```sh
contextforge verify
contextforge task done case-fold 2
contextforge handoff --spec case-fold --file search.py --file check.py --summary "AC1 and AC2 passed." --next "Review the change before merging."
contextforge status
```

Both tasks should be checked. A fresh clone can read the shared handoff after you commit it. It will have no local proof until you approve and run its checks.

## Optional · Refresh within this same session

Run `contextforge context "case-fold" --file search.py --snapshot`. Keep its output and ID. Add a comment to `search.py`, then run the same command with `--since ID` in place of `--snapshot`. Substitute the actual ID. Verify that the new comment is visible and that unchanged sections are referenced. Tiny packets can fall back to a full response.

For the next conversation use a full read again. The persisted handoff still works even if you delete every local snapshot.
