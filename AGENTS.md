# Plants

## Release workflow

For every requested change to Plants, run the relevant checks, commit the change, push it to `origin/main`, and deploy that exact revision to `nikolai-server`. Apply this workflow to changes to `AGENTS.md` too. Follow any branch or release limits the user explicitly gives for the task, and keep unrelated working-tree edits out of the commit.

Every commit is a releasable version. Use one Conventional Commit per release. Run `python scripts/release.py --prepare "type(scope): description"` before testing. A breaking change (`!` or a `BREAKING CHANGE:` footer) bumps major, `feat` bumps minor, and all other types bump patch. Use the same message for the commit. Include a breaking footer in the preparation message if applicable.

Replace the generated changelog summary with user-facing notes under the dated version. Never use a pending section. Commit the notes, app version in `app/main.py`, generated frontend version, module URLs and service worker together. Rerun preparation if assets change. Run the tests and complexity checks documented in README.md, then run `python scripts/release.py --check HEAD^` after committing and before pushing. Verify the app and home-server homepage Plants tile show the same version after deployment.

Use the existing Plants Docker Compose deployment and the shared deployment lock. The operations runbook is in `../plants/README.md` in the home-server workspace. Preserve the plant database, photos, and previous release for rollback. Recreate only the Plants service.

Verify the remote branch tip, the deployed revision, container health, and the live HTTPS endpoint before reporting completion. Report the commit, push, and deployment results, along with any step that remains blocked.
