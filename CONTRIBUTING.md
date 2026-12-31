# Working on COI Command Center

1. Open an issue with the problem and observable acceptance criteria.
2. Start from an updated main branch with `git switch main` and `git pull --ff-only`. Create a branch such as `feat/12-resource-history` or `fix/13-month-boundary`.
3. Make focused commits. Run `python -m unittest discover -s reporter -v` and `git diff --cached --check` before pushing. Public CI skips nine replay tests because the captures are private. Include synthetic tests for new calculations.
4. Push the branch and open a PR linking the issue. Review Files changed, exercise the acceptance criteria and address findings on the branch. Wait for both CI jobs before merging.
5. Squash merge after review, delete the remote branch and update local main. For solo work, record self-review findings in a PR comment.

Keep the game API read-only. Never attach private captures to public issues or PRs.
