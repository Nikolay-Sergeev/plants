# Plants

This is the Nikolay-Sergeev/plants fork. Preserve fork features when bringing in upstream changes. See the [README](README.md) for the comparison with upstream and the guide to where changes belong.

## Prepare and test

Every change, including edits to this file, ships in one Conventional Commit. Push to `origin/main` and deploy that exact commit to `nikolai-server`. Respect any explicit branch or release limits from the user. Check the branch and working tree first and leave unrelated edits out of the release.

1. Choose the commit message. A breaking change (`!` or a `BREAKING CHANGE:` footer) bumps major, `feat` bumps minor, and other types bump patch.
2. Before testing, run `python scripts/release.py --prepare "type(scope): description"` with the full intended message, including any breaking footer. Rerun preparation if frontend assets change.
3. Replace the generated changelog summary with user-facing notes under the dated version. Never use a pending section. Review the notes, `app/main.py` version, generated frontend version, module URLs and service worker together.
4. From the repository root, use the [README development environment](README.md) with Chromium and Node 22.13+ and run all three checks.

```sh
ruff check app scripts --select F,C901
npx --yes eslint@10.17.0 --no-config-lookup --rule 'complexity: ["error", 15]' app/static/*.js
PYTHONPATH=. pytest -q
```

## Publish

Commit the reviewed files and generated changes with the preparation message. Run `python scripts/release.py --check HEAD^` before pushing. Verify that the remote `main` SHA matches the local commit.

Keep pull request code off the self-hosted runners. For trusted main builds, the lightweight runner tests the release and the Docker runner publishes the tested image to GHCR. Check the workflow for the pushed SHA. LAN deployment is a separate step.

## Deploy and verify

- Consult [the operations runbook](../plants/README.md). Check the current image in `/home/nikolai/plants` with `docker compose ps` because the runbook includes historical releases. Reserve `deploy.py` for initial installation.
- Hold the shared `/tmp/double-tt-verification.lock` with `flock` during deployment. The image build uses the same lock, so wait for the build outside the lock.
- Preserve the previous image and Compose file. Back up the SQLite database consistently and preserve the photos before upgrading. Rehearse migrations on a copy when the schema changes.
- Verify the image revision and version labels against the commit and prepared version. Pin the exact image in Compose and recreate only Plants with `docker compose up -d --wait --no-deps plants`.
- Check the running image revision, container health and trusted HTTPS response at [the status endpoint](https://plants.nikolai-server.lan/api/status). Confirm the app and home-server homepage Plants tile both show the released version.
- Report the version, commit, push, CI and LAN deployment results separately. Identify any blocked or unverified steps.
