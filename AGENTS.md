# Working on ContextForge

- The installable package is in `contextforge/`. Keep the CLI offline, deterministic, and compatible with Python 3.11+. Keep runtime dependencies in the standard library.
- Use `python -m contextforge --root <temporary-directory> init` to exercise setup. Preserve existing instructions and user-authored Markdown. Never write live verification trust into a checkout.
- Run `python -m unittest discover -s tests -v`. Add a regression test for fixes. For packaging changes, install the wheel into a fresh environment and run init and doctor outside the source tree.
- Update the command reference and example when behavior changes. Keep editor guidance compact and detailed procedures in the packaged workflow files.
