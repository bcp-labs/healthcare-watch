# Healthcare watch

Three daily alerts for people who work with clinicians. Each posts to its own private Discord channel, and the same card goes to one private [Slack](#slack) channel. If nothing is new, nothing posts.

| Alert | What it watches |
|---|---|
| [E-prescribing watch](#e-prescribing-watch) | Final federal rules on e-prescribing and telemedicine prescribing |
| [CMS watch](#cms-watch) | CMS payment, billing, coverage and quality program changes |
| [Billing watch](#billing-watch) | Claim processing instructions, surprise billing disputes and audit findings |

## Slack
Slack is optional and uses one private channel for all three alerts.

1. In a Slack workspace you own, create a channel and an incoming webhook for it.
2. Add the webhook as the secret `SLACK_WEBHOOK_URL` in the `discord-post`, `cms-post` and `billing-post` environments.
3. Run **Slack test** from the Actions tab. You should see three test lines.

If Slack fails, the run shows a warning and Discord still gets the card. That card is not sent to Slack again.

## E-prescribing watch

### Problem
Federal prescribing rules change quietly, and people who work with doctors want to hear about it early.

### What it does
Once a day it asks the Federal Register for new **final** rules and corrections about e-prescribing and telemedicine prescribing. New ones are posted to Discord and Slack. If nothing is new, nothing posts.

```mermaid
flowchart LR
  A[Federal Register API] --> B[Fetch<br>no secrets]
  B --> C[AI draft<br>Claude token only]
  C --> D[Post<br>webhook only]
  B --> D
  D --> E[Discord]
  D --> F[Slack]
```

### Example (fake data)
Each alert is a card in Discord and Slack. In Discord, the side bar color shows timing: red is 30 days or less, yellow is 90 days or less, blue is later, green is already in effect and gray means no date is listed.

> **Did you know?**\
> **Example electronic prescribing rule**\
> **Final rule**\
> **Effective date not listed in the record. Check the source.**\
> **Say to a doctor (AI draft):** There is a new e-prescribing rule worth a look for your office.\
> **What changed (AI draft):** A made-up rule used to show the format.\
> **Who it affects (AI draft):** Prescribers in the made-up program\
> **Source:** Read the official rule

### How to use it
1. Create two GitHub environments, `claude-draft` and `discord-post`, each limited to the `main` branch.
2. Add the secret `CLAUDE_CODE_OAUTH_TOKEN` to `claude-draft` (from `claude setup-token`).
3. Add the secret `DISCORD_WEBHOOK_URL` to `discord-post`.
4. AI switch: add a repository variable `AI_DRAFTS` set to `on`. Any other value turns the AI step off, and alerts still post with the official facts.
5. Run it from the Actions tab, or wait for the daily schedule.

To post to Slack too, follow the [Slack steps](#slack).

Tests: `python3 -m unittest discover tests`

### Where a human stays in charge
The title, dates and link come from the official record. "What changed", "Who it affects" and the doctor sentence are AI drafts. With AI off, the official summary is shown instead. Read the source before repeating anything.

### Security
- Secrets live only in GitHub environment secrets. Nothing secret is in the code, this README or a web page.
- The Claude token and the Discord webhook are in separate jobs, so no job holds both.
- Only the schedule and a manual run can start the workflow.
- Claude runs with no tools, and its answer is rejected if it contains a number, a month (except May, which is also a common word), a link or a mention.
- Actions are pinned to exact commits, and Claude Code is pinned with a lock file. The e-prescribing code uses the standard library only. The CMS watch adds one pinned PDF reader.
- It never stores patient data, personal details or anything from an employer. It reads public records only.
- If a webhook leaks: delete it in Discord or Slack and make a new one. If the token leaks: revoke it in Claude's settings and make a new one.

### Limits
- It only sees the Federal Register. Agency FAQs, guidance and state laws are missed.
- A rule counts only if its title or official summary mentions the topic. A change buried inside a large payment rule can be missed.
- It looks back 45 days and posts up to 3 rules per run.
- GitHub can pause schedules in quiet public repos. The daily "last checked" commit is meant to prevent that.
- Not legal or clinical advice.

## CMS watch

### Problem
CMS changes that matter to clinicians are spread across newsletters, rules and PDF articles, and the small ones are easy to miss.

### What it does
This alert has its own Discord channel and also posts to Slack. It reads CMS's weekly provider newsletter (MLN Connects) and CMS final rules in the Federal Register, keeps the changes a clinician would care about and posts up to 3 cards a day. It is **off** until you turn it on.

### Example (fake data)

> **Example coverage reminder**\
> **Takes effect January 1 of a made-up year**\
> **Say to a clinician (AI draft):** You may want to check your chart notes before billing this service.\
> **What changed (AI draft):** A made-up reminder used to show the format.\
> **Who it affects (AI draft):** Clinicians billing the made-up service\
> **Key figures, quoted from the source:** "Made-up payment limit per visit is $1.00"\
> **Source:** Read the CMS article

When a newsletter item links to a CMS article (MLN Matters PDF), the card also copies its effective date and key figures word for word. The PDF is read in the step that holds no secrets and is never saved. It uses one library, `pypdf`, pinned to an exact version and checked by hash. Lists that contain billing codes are not quoted.

### How to use it
1. Make a new Discord channel and a webhook for it.
2. Create a GitHub environment called `cms-post`, limited to the `main` branch, and add the webhook there as the secret `DISCORD_WEBHOOK_URL`.
3. Add the repository variable `CMS_ALERT` set to `on`. `AI_DRAFTS` controls the AI step for both alerts.

To test that the sources load without posting anything, run **CMS watch** from the Actions tab with "check only" ticked.

### Where a human stays in charge
AI picks which items matter and writes the plain-English lines. Titles, links and quoted dates and figures are copied from the source. With AI off, simple keyword rules pick items, so expect more noise.

### Security and limits
- The CMS webhook and the Claude token are used in separate jobs. Both live in environment secrets.
- Page text is never saved to the repo or to run files. Sentences containing billing codes are dropped before the AI sees them and before anything is posted.
- One repo means a bad change on `main` could reach either alert's secrets, so review changes to the workflow files.
- It only sees the newsletter and final rules. National coverage decisions that skip the newsletter, proposed rules and state programs are missed.
- AAPC and AMA are not read, because their terms restrict automated access or reuse.
- It looks back 14 days, so older news is not sent when you turn it on. Items waiting behind the daily limit stay in line for up to 30 days.
- PDF articles are followed only on cms.gov. If one cannot be read, the card shows the newsletter text.

## Billing watch

### Problem
The rules for how claims get paid, disputed and audited often show up outside the newsletters people read.

### What it does
Posts up to 3 cards a day (soonest dates first, with room kept for notices and audits) to its own Discord channel and to Slack from three public sources:

- **CMS transmittals**, the written instructions to the contractors who process Medicare claims
- **CMS No Surprises notices** about billing dispute deadlines and process
- **HHS-OIG reports** on Medicare billing audits

It runs before the CMS watch. If a change is already in the newsletter, this alert leaves it alone, and the CMS watch skips what this one already sent. It is **off** until you turn it on.

### Example (fake data)

> **A made-up same-day visit may be paid less**\
> **Takes effect January 1 of a made-up year**\
> **In plain English (AI draft):** Once this starts, one of two same-day services pays less.\
> **Example (made up by AI):** Say a patient has a checkup and a small procedure in one appointment. The practice could be paid less for one of them.\
> **Say to a clinician (AI draft):** Once this takes effect, you may see a lower payment on one of the two services.\
> **Who it affects (AI draft):** Clinicians billing the made-up services\
> **Words to know:** short definitions from `glossary.json`\
> **Key figures, quoted from the source:** "The lower service is paid at 80 percent."\
> **Source:** Official title and link

A "Do this" line appears only when the source states a step for providers. The example is left off when the source does not say what the result would be. AI lines that state a future duty as if it applies today are left off too.

The tool reads CMS's summary, background and policy sections. It does not read new manual text, so cards for documents that carry it say so under "Before you rely on this".

When a card cannot say what changed, such as a code-only update, it is a short heads-up with no example and no countdown. If CMS states that policy did not change, the card quotes that line.

### How to use it
1. Make a new Discord channel and a webhook for it.
2. Create a GitHub environment called `billing-post`, limited to the `main` branch, and add the webhook there as the secret `DISCORD_WEBHOOK_URL`.
3. Add the repository variable `BILLING_ALERT` set to `on`.

To test that the sources load without posting anything, run **Billing watch** from the Actions tab with "check only" ticked.

### Where a human stays in charge
AI picks which items matter and writes the headline, plain-English lines and made-up example. Official titles, links, dates, figures and "Do this" lines are copied from the source. Long contractor timelines are cut after the first date, and the card says so. Definitions in `glossary.json` are written by hand, with a CMS page listed for each. An audit finding is labelled as a finding, because it is not a new rule. Read the source before repeating anything.

### Security and limits
- The billing webhook and the Claude token are used in separate jobs. Both live in environment secrets.
- The run files hold code-free excerpts and links, and the state file holds links and titles. Full pages and PDFs are never saved.
- Each site's `robots.txt` is checked first. If it disallows a page or cannot be read, that source is skipped and the run is marked failed.
- X12 code lists are never fetched or quoted, because X12's terms restrict automated access, copying and AI use. A code list update card shows its title and dates only.
- Commercial payers, Medicare contractor sites and state Medicaid programs are not read.
- It looks back 30 days. Items waiting behind the daily limit never expire.
- If the schedules run far apart from their set times, the two CMS alerts could repeat an item.
- Not legal, billing or coding advice.

## What I learned

- Clinicians love dates and clear hard facts, so the cards needed both.
- Medical billing can be confusing and overwhelming, especially for solo clinicians. So making it plain was necessary, without dumbing it down so much that experts would find it silly.
