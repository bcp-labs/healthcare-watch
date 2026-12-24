# E-prescribing watch

## Problem
Federal prescribing rules change quietly, and people who work with doctors want to hear about it early.

## What it does
Once a day it asks the Federal Register for new **final** rules and corrections about e-prescribing and telemedicine prescribing. New ones are posted to a private Discord channel. If nothing is new, nothing posts.

```mermaid
flowchart LR
  A[Federal Register API] --> B[Fetch<br>no secrets]
  B --> C[AI draft<br>Claude token only]
  C --> D[Post<br>webhook only]
  B --> D
  D --> E[Discord]
```

## Example (fake data)
Each alert is a Discord card. The side bar color shows timing: red is 30 days or less, yellow is 90 days or less, blue is later, green is already in effect and gray means no date is listed.

> **Did you know?**
> **Example electronic prescribing rule**
> **Final rule**
> **Effective date not listed in the record. Check the source.**
> **Say to a doctor (AI draft):** There is a new e-prescribing rule worth a look for your office.
> **What changed (AI draft):** A made-up rule used to show the format.
> **Who it affects (AI draft):** Prescribers in the made-up program
> **Source:** Read the official rule

## How to use it
1. Create two GitHub environments, `claude-draft` and `discord-post`, each limited to the `main` branch.
2. Add the secret `CLAUDE_CODE_OAUTH_TOKEN` to `claude-draft` (from `claude setup-token`).
3. Add the secret `DISCORD_WEBHOOK_URL` to `discord-post`.
4. AI switch: add a repository variable `AI_DRAFTS` set to `on`. Any other value turns the AI step off, and alerts still post with the official facts.
5. Run it from the Actions tab, or wait for the daily schedule.

Tests: `python3 -m unittest discover tests`

## Where a human stays in charge
The title, dates and link come from the official record. "What changed", "Who it affects" and the doctor sentence are AI drafts. With AI off, the official summary is shown instead. Read the source before repeating anything.

## Security
- Secrets live only in GitHub environment secrets. Nothing secret is in the code, this README or a web page.
- The Claude token and the Discord webhook are in separate jobs, so no job holds both.
- Only the schedule and a manual run can start the workflow.
- Claude runs with no tools, and its answer is rejected if it contains a number, a month (except May, which is also a common word), a link or a mention.
- Actions are pinned to exact commits, and Claude Code is pinned with a lock file. The Python code uses the standard library only.
- It never stores patient data, personal details or anything from an employer. It reads public records only.
- If the webhook leaks: delete it in Discord and make a new one. If the token leaks: revoke it in Claude's settings and make a new one.

## Limits
- It only sees the Federal Register. Agency FAQs, guidance and state laws are missed.
- A rule counts only if its title or official summary mentions the topic. A change buried inside a large payment rule can be missed.
- It looks back 45 days and posts up to 3 rules per run.
- GitHub can pause schedules in quiet public repos. The daily "last checked" commit is meant to prevent that.
- Not legal or clinical advice.

## What I learned

