# ci-action: the text of an issue runs as shell in cp.yml, with the release token (security)

- URL: https://untill.atlassian.net/jira/browse/AIR-5587
- ID: AIR-5587
- State: in-progress
- Author: Maksim Geraskin
- Labels: none
- Assignees: Denis Gribanov

## Description

**Security, high.** `ci-action` and `voedger` are public: until this is fixed, please do not describe the problem in an issue, a commit, or a pull request there.

**State:** the workflow `cp.yml` of `voedger/voedger` is disabled since 2026-12-28 18:32, so an issue `cprc` or `cprelease` there does nothing. Cherry-picks in `voedger/voedger` are by hand until the fix. Please do not enable it before step 4. The other repositories that call it, `airs-bp3`, `web-portals`, and `airc-backoffice2`, are private and work as before.

## Problem

`.github/workflows/cp.yml` of `untillpro/ci-action` writes the title and the body of the issue into its shell scripts by `${{ inputs.issue-title }}` and `${{ inputs.issue-body }}`. GitHub puts the text into the script before the shell reads it, so a command in the issue text is run.

- The step "Check Issue" prints both above the check of the organization and the team, so the check comes too late
- "Determine target branch" and "Parse issue description for commit SHAs" do the same after the check
- `rc.yml`, line 50, prints the title in the same way

## Who can use it

`cp.yml` of `voedger/voedger` calls it for every new issue whose title starts with `cprc` or `cprelease`, with the secret `REPOREADING_TOKEN`. The repository is public, so while the workflow was enabled, anyone with a GitHub account could open such an issue. In `airs-bp3`, `web-portals`, and `airc-backoffice2`, which are private, it takes access to the repository.

The token pushes to the branches rc and release. What else it can do is not checked.

Found by reading the code. It was not tried, and it is not known whether anyone has used it.

## To do

1. Done on 2026-12-28: the workflow `cp.yml` in `voedger/voedger` is disabled
2. Look through the past issues of `voedger/voedger` titled `cprc` or `cprelease`, and the runs of the workflow, for authors outside the team. If there are any, or it cannot be told, replace `REPOREADING_TOKEN`
3. In `ci-action`, `cp.yml` and `rc.yml`:
   - pass the title, the body, and the user to the steps by `env:`, and use them as `"$title"`, `"$body"`, `"$user"`, never by `${{ }}` inside `run:`
   - check the membership of the team in a job of its own, before anything reads the issue
4. Try one cherry-pick in a private repository, e.g. `airs-bp3`: the callers take the workflow from `main`, so the change reaches all of them at once
5. Enable the workflow in `voedger/voedger` again: `gh workflow enable cp.yml -R voedger/voedger`

## Done when

- No `run:` of `ci-action` has the title or the body of an issue by `${{ }}`
- An issue `cprc` whose body holds a harmless command, e.g. `$(echo test)`, does not run it
- The past issues are looked through, and the token is replaced if needed
- The workflow in `voedger/voedger` is enabled again
