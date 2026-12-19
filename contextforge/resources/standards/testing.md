# Testing changes

Start with an observable behavior. For a bug, try to make a focused test fail
on the original revision before fixing it. Include a boundary case and keep a
test for the behavior that should stay unchanged. Prefer the project's
existing test tools and fixtures. Avoid asserting private implementation
details or changing the expected result merely to match current output.

Record any acceptance criteria that require manual verification separately.
