# Review

Use for audits and code review. Keep the review read-only unless the user also asks for fixes.

1. Establish the change under review. Check the requested revision, staged and unstaged edits, and new files as applicable. Compare against the intended base. Distinguish existing defects from regressions.
2. Trace each important requirement through the implementation and tests. Inspect failure paths, permission boundaries, data integrity, compatibility and cleanup where relevant. Check that tests would fail if the behavior regressed.
3. Look for sensitive data, unrelated edits, weakened assertions, or checks removed to obtain a pass. Verify the evidence applies to the current changes. Follow project permissions for running checks. Treat unreviewed code and test commands as untrusted.
4. Report concrete findings in severity order. Give the file and line, triggering condition, observed or likely impact, and a way to reproduce or test each issue. Separate uncertainties from confirmed defects.

If there are no actionable findings, say so. Summarize the checks actually run and any remaining coverage gaps. Leave task completion and handoff records unchanged during a review.
