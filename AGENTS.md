# Agent rules for this repository

Follow all of these rules on every task in this repo.

## Clean repo

- RULE-C01: Keep tooling and assistant platform traces out of the repo. No
  assistant or tool-platform names, ids, session hashes, paths, links or
  mentions in files, docs, configs, commits or branch names. Run
  `git grep -i` for the platform name before every commit and push.
- RULE-C02: No personal paths, emails, user names or other private product
  names in the public repo. Internal rule docs stay local and are never
  committed.
- RULE-C03: Commit author is `Alot1z`, using the GitHub noreply address already
  present in the repo history. No AI footer in commit messages.
- RULE-C04: Stage exact file paths by name, never `git add -A`. Check
  `git diff --cached --name-only` before commit.
- RULE-C05: Commit locally on a branch. Push only to the fork
  (`Alot1z/OpenMinisOD`) and only when auth already works. Never push
  upstream. Never open issues or pull requests upstream.
- RULE-C06: Keep the fork's GPLv3 license and headers. Do not create a new
  public repo without asking.

## How work is done

- RULE-C10: Use the BMad Method v7 flow for the whole repo: setup, brief, PRD,
  architecture, epics and stories, dev, code review. Keep `docs/bmad` current
  as you build.
- RULE-C11: Read the plan and the real files before changing them. Check the
  work against the brief: read changed files and command results. A report
  alone is not proof.
- RULE-C12: Use the available skills where they fit and say what each
  returned. If a skill is not reachable in the cloud, say so.
- RULE-C13: Name the tools you use and report what each returned. PC tools may
  be unreachable; say so and continue with what the cloud has.
- RULE-C14: One goal at a time, small verifiable steps. Decide small things
  yourself. Ask only for what only the owner can do.
- RULE-C15: Write simple English. Never claim a test passed or a step happened
  unless the command said so. Label each claim: captured, inspected, behaviour
  verified or data verified.

## Report format

End every report with: WHAT I FOUND, WHAT I CHOSE AND WHY, ALTERNATIVES
REJECTED, RISKS, SUGGESTIONS, DONE, TESTS (with real output), BLOCKED, OPEN,
NEXT, ACTIONS ONLY THE OWNER CAN DO, TOOLS/SKILLS/HOOKS with returns.

## Safety

- RULE-C20: Never read or print secrets, tokens or passwords. Never ask for
  them in chat.
- RULE-C21: Do not delete user data. Keep backups.
- RULE-C22: If a step fails, say what failed in plain words, then fix or wait.
