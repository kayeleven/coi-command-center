# COI Command Center

## Starting a session

Use the [vision](docs/vision.md) for product direction and the [roadmap](docs/roadmap.md) for milestone planning. The roadmap takes precedence over local handoffs on sequencing. If present, `Agents/milestone-4-handoff.md` adds local test observations and setup notes. Check the current branch, recent commits and issue or PR state before relying on a handoff.

## Working agreements

- Read [CONTRIBUTING.md](CONTRIBUTING.md) for the Git workflow and [docs/design.md](docs/design.md) for diagnostic principles. Describe what the current build actually does, including which interface exposes a feature.
- Keep the game API read-only. Keep private snapshots, archived sources, local history, credentials and model weights out of commits, issues and PRs.
- Use the local `Agents/` directory for shared working documents between Codex and Claude. Create it as needed on a fresh checkout. Keep durable project guidance in the tracked `AGENTS.md` or `docs/`.
- Distinguish measured values, calculations, player observations and hypotheses. Preserve unknowns, separate partial periods from completed ones and avoid inferring delivery from island totals.

## Branches and verification

1. Link the work to an issue with observable acceptance criteria. Start a focused branch from updated main. Keep review fixes on the PR branch.
2. Add public synthetic tests for changed behavior. Run `python -m unittest discover -s reporter -v` from the repository root and explain skips. Exercise the affected interface when possible.
3. Inspect the staged diff, run `git diff --cached --check` and check for private data. Use focused commits. Include verification steps and remaining limitations in the PR.

## Claude review and maintainer decisions

- Codex has standing permission to request Claude review through the local mailbox without asking again. Once CI passes for the current PR head, send one request for a review-ready PR or a focused recheck of pushed fixes. Include the PR number, commit SHA and review scope. Do not send private material.
- Skip the request if the maintainer already arranged a pass or a request was sent for that commit. If the mailbox is unavailable, coordinate in chat. This permission covers local review requests only.
- Read the review summary, inline threads and PR discussion. Check each claim independently against the code, tests, acceptance criteria and product goals. Distinguish the reported problem from the proposed remedy.
- Bring each finding to the maintainer in chat with a link, evidence and a recommended disposition. Leave decisions here with the maintainer and Codex. A reviewer suggestion alone does not authorize a change or resolve a thread.
- After agreement, **fix now** with verification, **defer** to a linked issue with acceptance criteria, or **dispute** with a concrete explanation. A narrower fix can address a valid concern. If evidence is missing, keep the question open.
- With authorization, record the outcome on GitHub and link the commit, test evidence or follow-up issue before resolving the thread. Never bulk-resolve comments or count silence as agreement.
- Claude has standing permission to resolve review threads it started, once it has verified the fix or agreed outcome for each one. Leave other threads open unless the maintainer authorizes resolving them.
- One pass will usually suffice. There is no round quota. Consider another pass when changes introduce meaningful risk or a disagreement needs fresh review. Recheck affected behavior and CI after changes regardless of review count.
- Leave the merge decision to the maintainer. Squash merge only with authorization, required checks passing and conversations resolved. Then clean up the merged branch and sync main.
