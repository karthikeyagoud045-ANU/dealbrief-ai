# GitHub collaboration — step by step

## Before starting

The five names supplied by the team are display names, not necessarily GitHub usernames. Collect each member's exact GitHub handle. Invite users by handle, not by display name.

## A. Create or verify the repository (team lead: Karthikeya)

From the project folder:

```bash
gh auth status
git status
git remote -v
```

If the repo does not exist on GitHub and no `origin` remote is configured:

```bash
gh repo create dealbrief-ai --private --source=. --remote=origin --push
```

If the GitHub repository already exists, connect it instead of creating a duplicate:

```bash
git remote add origin https://github.com/YOUR_USERNAME/dealbrief-ai.git
git push -u origin main
```

If `origin` already exists, do not add it again. Inspect it with `git remote -v` and correct it with `git remote set-url origin https://github.com/YOUR_USERNAME/dealbrief-ai.git` only if it points to the wrong repository.

## B. Invite the five teammates

1. Open `https://github.com/YOUR_USERNAME/dealbrief-ai`.
2. Select **Settings**.
3. Under **Access**, select **Collaborators** (the wording may appear as **Collaborators & teams**).
4. Select **Add people**.
5. Search and select each person's actual GitHub username.
6. Send the invitation.
7. Each teammate must accept the invitation before cloning/pushing.

On GitHub Free, personal repositories support unlimited collaborators. Keep Karthikeya as repository owner; do not give everybody Admin access. <https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository>

## C. Branch map

| Person | Branch |
|---|---|
| Karthikeya | `feat/workflow-karthikeya` |
| dhar | `feat/memory-dhar` |
| Dumbledor | `feat/llm-dumbledor` |
| Nishitha(J) | `feat/ui-nishitha` |
| Pranay(Pandu) | `feat/data-pranay` |
| Influencer | `feat/qa-influencer` |

## D. Each teammate's first-time setup

Replace `OWNER` with the repository owner's GitHub username. Each member runs:

```bash
git clone https://github.com/OWNER/dealbrief-ai.git
cd dealbrief-ai
git switch -c THEIR_ASSIGNED_BRANCH
```

Then install dependencies and work only on the files assigned to them. Before committing:

```bash
git status
git add PATHS_YOU_CHANGED
git commit -m "feat: describe the change"
git push -u origin THEIR_ASSIGNED_BRANCH
```

Open GitHub → Pull requests → New pull request. Set base to `main` and compare to the member's branch. Add a short summary, tests run and screenshots where useful.

## E. Team sync before each work session

Each member runs:

```bash
git switch THEIR_ASSIGNED_BRANCH
git fetch origin
git status
```

To bring latest main into a feature branch, if the team agrees to do so:

```bash
git merge origin/main
```

Resolve conflicts only in your own files. Do not use `git push --force` on shared branches.

## F. Main-branch protection

For a public repository on GitHub Free, set up branch protection for `main`:

Settings → Branches → Add branch protection rule → pattern `main` → require a pull request before merging → require one approval → require status checks after CI job names are known → block force pushes/deletions.

GitHub documents protected-branch availability by plan and repository visibility. For a private personal repository on GitHub Free, some branch protection features may require a paid plan. If not available, enforce the same rule as a team convention or consider making the repository public only after confirming it contains no secrets/private information. <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches>

## G. Suggested review rotation

- Karthikeya reviews dhar; dhar reviews Dumbledor.
- Dumbledor reviews Nishitha(J); Nishitha(J) reviews Pranay(Pandu).
- Pranay(Pandu) reviews Influencer; Influencer reviews Karthikeya.

The author must not be the only reviewer of their own PR.

## H. Important safety rules

- Never commit `.env`, API keys, access tokens or real customer transcripts.
- Commit `.env.example` with placeholder values only.
- Use synthetic meeting transcripts in the public demo.
- Do not share one another's personal GitHub credentials.
