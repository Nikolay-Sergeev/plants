# Plants

## Release workflow

For every requested change to Plants, run the relevant checks, commit the change, push it to `origin/main`, and deploy that exact revision to `nikolai-server`. Apply this workflow to changes to `AGENTS.md` too. Follow any branch or release limits the user explicitly gives for the task, and keep unrelated working-tree edits out of the commit.

Update `CHANGELOG.md` under **Unreleased** in the same commit. Use Conventional Commit messages such as `feat(journal): group entries by day` or `fix(auth): open sign-in after a connection failure`.

For a versioned release, move the pending entries into a dated release section and set the same version in `app/main.py`. The Docker workflow and the home-server homepage read the app version. Verify the Plants tile shows the new version after deployment.

Use the existing Plants Docker Compose deployment and the shared deployment lock. The operations runbook is in `../plants/README.md` in the home-server workspace. Preserve the plant database, photos, and previous release for rollback. Recreate only the Plants service.

Verify the remote branch tip, the deployed revision, container health, and the live HTTPS endpoint before reporting completion. Report the commit, push, and deployment results, along with any step that remains blocked.
