# Requirements brief: DevLink components in git, sync on purpose

**Status**: Draft. Direction agreed with the product owner; the open questions are in section 5. No GitHub issue created yet.
**Date**: 2026-12-09
**Stakeholder**: Harald Walker (product owner, maintainer)
**Input**: conversation with Harald after the 2026-12-09 deploy; Azure slot swap log; code as of `master` d4f1b397c.
**Related**: `.gitignore` (`frontend/devlink*/`), `.github/workflows/master_climateconnect-frontend-appservice(slot2).yml`, `frontend/package.json` (`devlink-sync`), `frontend/scripts/generate-devlink-registry.js`, `frontend/devlink-patches.css`, `frontend/webflow.json`

---

## 1. Problem

The Webflow DevLink export (`frontend/devlink/`, about 3.7 MB in 173 files) is not in git. The frontend deploy workflow runs `yarn devlink-sync` (Webflow export plus registry generation) on **every** build.

As a result:

- **Every master deploy ships what is currently published in Webflow,** unseen. A small, unrelated fix can carry Webflow changes with it.
- **There is no history:** nobody can tell which DevLink state was live at a given time, or what a deploy changed. `/api/version` shows the git SHA, which doesn't capture the DevLink state.
- **There is no rollback:** there is no previous DevLink version to return to.
- **A DevLink refresh is a rebuild with no commit.** Example: on 2026-12-07 the workflow was re-run manually on `e4b86fc2f`, then swapped. The only way to tell what changed is in Webflow.
- **Webflow CLI updates have broken the export in the past.** Such breakage then shows up attached to an unrelated deploy.

## 2. Direction (agreed)

A DevLink sync becomes a **conscious decision**, never a side effect of deploying code.

1. Commit `frontend/devlink/`, including the generated `componentRegistry.ts`, and remove the ignore entry.
2. Remove `yarn devlink-sync` from the deploy workflow. Builds use the committed files, so a build is fully reproducible from its SHA.
3. A sync happens in one of two ways:
   - a **manually triggered GitHub workflow** that runs the sync and opens a PR when the output has changed, so it needs no local setup
   - a **developer running `yarn devlink-sync` locally**, to test and debug export problems, then committing the result on its own branch
4. **Feature PRs don't contain DevLink changes.** DevLink changes come only in dedicated sync PRs.
5. **The visual check stays:** look at the sync branch locally, or merge it and check slot2 before swapping, as today. The difference is that the check covers one known, isolated change.
6. **Rollback means reverting the sync PR.**

## 3. Out of scope

- Updating DevLink components at runtime (not possible: components are compiled into the bundle).
- Changing `devlink-patches.css` or the registry script. They stay as they are and run as part of the sync.

## 4. Notes from the code

- Prettier and ESLint already ignore `devlink/` (`frontend/.prettierignore`, `frontend/.eslintrc.js`), so committed files won't be reformatted.
- The large landing page components (up to about 300 KB each, in `devlink/pageComponent/`) make diffs noisy. A `.gitattributes` entry (`frontend/devlink/** linguist-generated`) would collapse them in GitHub reviews. The repo has no `.gitattributes` yet.
- Developers' local `devlink/` folders will conflict with the committed version on first pull, so each developer needs a one-time `rm -rf frontend/devlink`.

## 5. Open questions

- **Q1:** Do sync PRs need a review, or do they auto-merge to slot2 once a check passes? A visual check before the swap is needed in either case.
- **Q2:** Should CI fail a PR that touches `frontend/devlink/` unless it is a sync PR (for example, branch prefix `devlink-sync/`)? Or is reviewer attention enough?
- **Q3:** Should a Webflow CLI update always come with a sync in the same PR, so export changes from the new CLI version are visible and tested together?
