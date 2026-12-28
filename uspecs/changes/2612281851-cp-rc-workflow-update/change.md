---
change_id: 2612281851-cp-rc-workflow-update
type: fix
scope: [cp, rc]
issue_url: https://untill.atlassian.net/jira/browse/AIR-5587
---

# Change request: Issue text runs as shell code in the cherry-pick workflow

Refs:

- [AIR-5587: ci-action: the text of an issue runs as shell in cp.yml, with the release token (security)](./issue-AIR-5587.md)

## Why

The cherry-pick workflow runs for every new `cprc` or `cprelease` issue in its caller repositories, one of which is public, and it holds a token that can push to the `rc` and `release` branches. The text of an issue must stay data, or anyone who can open an issue can run commands with that token. The caller workflow in `voedger/voedger` stays disabled until this is fixed.

## What

Symptom: A command in the title or body of a `cprc` or `cprelease` issue runs on the runner of the cherry-pick job, which holds `git_token`.

```text
someone opens an issue titled cprc... or cprelease... in a caller repository
      |
      v
caller workflow (e.g. cp.yml of voedger/voedger) calls
ci-action .github/workflows/cp.yml with issue-title, issue-body, user, git_token
      |
      v
job cherry_pick, steps with run: scripts:
  "Check Issue" (lines 57-58, before the team check)     <-- fault: ${{ inputs.issue-title }} and
  "Determine target branch" (line 90)                         ${{ inputs.issue-body }} are expanded
  "Parse issue description for commit SHAs" (line 122)       into the script text before bash reads it
  (rc.yml "Check Issue", line 50, has the same ${{ inputs.issue-title }};
   rc.yml declares no issue-title input, so it expands to an empty string today)
      |
      v
bash parses the expanded text: $(...), backticks, or a closing quote
in the issue text become shell code
      |
      v
the command from the issue runs on the runner with git_token in reach   (symptom)
```

Corrected behavior: The workflows pass the issue title, body, and user to the steps only as environment variables, and check the team membership in a separate job before any step reads the issue, so no text from an issue runs as a command.

## How

Decisions:

- Keep the interfaces of both reusable workflows unchanged (input names and types, secret `git_token`), so no caller repository changes; the fix reaches every caller through `@main`
- Keep the whole fix inside `cp.yml` and `rc.yml`; the scripts that the workflows fetch from `main` at run time stay unchanged, so the workflow files alone carry the fix
- Apply the env-only rule to every value in the `run:` scripts of both workflows, not only to the issue title, body, and user: inputs, step outputs, and secrets also reach the scripts through `env:`, so a review can confirm mechanically that no `run:` contains `${{`
- Make the membership job fail closed: accept the user only when the team membership API answers 200 with state `active`; any other answer, including errors and pending invitations, stops the run. Drop the separate organization check, because it accepts any answer other than 404 and team membership already implies organization membership
- Validate the issue body before any git command: after splitting on whitespace, commas, and dots, every token must be a hex commit SHA of 7 to 40 characters, otherwise the run fails; an empty body stays valid for the existing voedger-update path of `airs-bp3`
- Do not print the issue title or body to the job log, and write step outputs to `$GITHUB_OUTPUT` instead of `::set-output`, so issue text cannot inject workflow commands
- Verify statically before merge (`actionlint` on both workflows, and no `${{` in any `run:`), and live after merge in a private caller as the issue describes; add no permanent test infrastructure, because the repository has no CI for its own workflows
- Commit the change folder only after the fix is on `main` and the `voedger/voedger` workflow is enabled again

Assumptions:

- All valid `cprc` and `cprelease` issue bodies are lists of hex commit SHAs, or empty; recent issues in all four caller repositories match this, but not every past issue was checked

Out of scope:

- The operational steps of the issue: the review of past issues and runs, the replacement of `REPOREADING_TOKEN`, and enabling the `voedger/voedger` workflow again
- `${{ inputs.* }}` in `run:` of the other workflows (for example `extra_env` in `ci.yml`): those inputs come from caller configuration, not from issue text
- Reducing the permissions of `REPOREADING_TOKEN` or of the checkout credentials
- Refreshing the line anchors in the generated usage document, which shift when the workflows change

References:

- [callers of the cherry-pick and release candidate workflows](../../../docs/ci-action-usages.md)
- [cherry-pick script that consumes the parsed commit list](../../../scripts/cp.sh)
- [usage document generator](../../../docs/generate-usage.sh)
- [script injection risks in GitHub Actions](https://docs.github.com/en/actions/reference/security/secure-use)
- [team membership API and its `state` field](https://docs.github.com/en/rest/teams/members#get-team-membership-for-a-user)
- [workflow commands and `$GITHUB_OUTPUT`](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands)

## Construction

- [x] update: [.github/workflows/cp.yml](../../../.github/workflows/cp.yml)
  - add: job `check_membership` as the first job, on `ubuntu-22.04` like the other jobs; it does not check out code and reads only `org`, `team`, `user`, and `git_token` through `env:`
    - get the team membership with `gh api orgs/$org/teams/$team/memberships/$user --jq .state`; continue only when the call succeeds and the state is `active`, otherwise fail with a message that names the user and the team
  - update: job `cherry_pick` gets `needs: check_membership`
  - remove: step "Check Issue" (the echoes of the inputs, the organization check, and the team check)
  - update: step "Determine target branch": read the title from `env:` as `"$title"`; match `cprelease*` as a prefix glob instead of the current regex; write `branch` to `$GITHUB_OUTPUT`
  - update: step "Verify if '$branch' branch exists": read `branch` from `env:`
  - update: step "Parse issue description for commit SHAs": read the body from `env:` and do not print it; split on whitespace (including CR), commas, and dots; fail when a token is not a hex SHA of 7 to 40 characters, without printing the token; write the space-separated `commits` list to `$GITHUB_OUTPUT`; keep an empty list valid
  - update: step "Cherry pick commits to branch": use `$github_token` from `env:` in the `git config ... insteadOf` line instead of `${{ secrets.git_token }}`
  - update: step "Close issue": print the `DEBUG` values from `$issue`, `$org`, `$repo` instead of `${{ inputs.* }}`; stop printing the fetched issue title
  - update: job `handle-failure` gets `needs: [check_membership, cherry_pick]`, so a failed gate is also reported on the issue

- [x] update: [.github/workflows/rc.yml](../../../.github/workflows/rc.yml)
  - add: job `check_membership`, the same as in `cp.yml`
  - update: job `make_rc` gets `needs: check_membership`
  - remove: step "Check Issue" (including the echo of the undeclared `inputs.issue-title`)
  - update: step "Re-create release branch": use `$GH_TOKEN`, which its `env:` already holds, in the `git config ... insteadOf` line instead of `${{ secrets.git_token }}`
  - update: job `handle-failure` gets `needs: [check_membership, make_rc]`

- [x] update: [README.md](../../../README.md)
  - update: section "cp.yml - Cherry Pick Workflow": the issue author must be an active member of `team`; the issue body is a list of commit SHAs (7 to 40 hex characters) separated by spaces, commas, dots, or new lines
  - update: section "rc.yml - Release Candidate Workflow": the issue author must be an active member of `team`

- [x] verify: both workflows before merge
  - `go run github.com/rhysd/actionlint/cmd/actionlint@v1.7.12 .github/workflows/cp.yml .github/workflows/rc.yml` reports no errors
  - no `run:` block in `cp.yml` or `rc.yml` contains `${{`
