# JobDash

A personal job search dashboard. It collects openings every day, removes repeats, scores each one against your profile, and keeps track of every application so that applying daily becomes a habit.

Built for one person applying in bulk, on a phone or a computer, with no paid services.

## Start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```
docker compose up -d --build
```

Open http://localhost:8420. The first screen asks for a setup code:

```
docker compose logs api
```

Look for "Your setup code is". After that, a five-step setup reads your CV and asks what you want. Jobs start arriving when you finish.

## What runs where

| Part | Where | Needs your PC on |
|---|---|---|
| Dashboard, tracker, CV files | Docker, on your PC or a VPS | Only if hosted there |
| We Work Remotely, Remote OK, Remotive, Himalayas, Jobicy, Arbeitnow, HN Who is hiring, company career pages | Docker, daily | No |
| Job-alert emails | Docker, daily | No |
| LinkedIn, X, Naukri, Indeed, Foundit, Instahyre, Wellfound | A reader on your PC, scheduled by Hermes | Yes |
| CV writing, web search for posts | Claude Code on your PC, with your own subscription | Yes |

## Connect the job sites (Hermes)

1. Install [Hermes](https://hermes-agent.nousresearch.com/docs) and [uv](https://docs.astral.sh/uv/).
2. In JobDash, open Settings, Job sources. Read the risk note, switch it on, and create a connection code.
3. Run the command it shows, in PowerShell, in this folder.
4. Run `hermes\signin.cmd` and sign in to LinkedIn and X once, with your email and password.
5. Run `hermes gateway install` so Hermes starts with Windows.

Every 30 minutes Hermes asks JobDash whether a run is due. Sites are opened once a day, in a visible window, without using any AI.

**The risk.** LinkedIn, X and Naukri forbid automated reading in their terms, and others may too. Your account could be restricted. The reader uses its own browser profile, only reads, keeps to your daily limit, and stops at any warning, sign-in page or CAPTCHA. It never tries to get around one. A stopped site stays off until you switch it back on.

Start with 5 items per site. To see what a site returns without saving anything:

```
hermes\.venv\Scripts\python.exe hermes\reader.py test linkedin_jobs
```

If a site changes its layout, run `/fix-reader naukri` in Claude Code. The rules for every site are in `hermes/readers.json`.

## Connect Claude Code

1. In Settings, Job sources, create a Claude Code connection code and run the command it shows.
2. Open a new terminal in this folder, run `claude`, and approve the `jobdash` server.

| Command | What it does |
|---|---|
| `/tailor` | Writes every CV in the queue. Queue jobs from any device. |
| `/profile` | Turns your uploaded CV into a clean profile |
| `/hunt` | Searches the web for hiring posts. Uses the most tokens, so run it now and then. |
| `/fix-reader <site>` | Repairs a page reader |

These run on Sonnet and count towards your Claude plan's usage limits. Each one can use only the tools it needs.

JobDash checks every tailored CV. Each line must trace back to your profile, and new numbers or skills block the download until you fix them. The check can't judge tone or opinion, so read a CV and letter before you send them.

## Use it on your phone

**Free, hosted on your PC.** Install [Tailscale](https://tailscale.com/download) on both devices, then on the PC:

```
tailscale serve --bg 8420
```

It prints a private `https://` address. Copy `.env.example` to `.env`, set `PUBLIC_URL` to that address, and run `docker compose up -d`. Open the address on your phone and choose Install app or Add to Home Screen. On Android, JobDash then appears in the Share menu, so you can send it any post you come across.

**On a VPS** (2 GB of memory is comfortable). Point a domain at the server, copy this folder there, and create `.env`:

```
BIND_ADDR=0.0.0.0
HTTP_PORT=80
HTTPS_PORT=443
SITE_ADDRESS=jobs.example.com
PUBLIC_URL=https://jobs.example.com
POSTGRES_PASSWORD=choose-a-long-one
```

Run `docker compose up -d --build`. Certificates are handled for you. Only ports 80 and 443 are open. Create your account straight away, then make new connection codes so Hermes and Claude Code point at the new address.

## Find email addresses

Add free keys under Settings, Email finder. Lookups run only when you press Find email. When one service runs out of free credits the next takes over, and saved answers cost nothing.

Use one account per service. Hunter allows only one per person and can block extras. Apollo's free API needs an account registered with a work email address.

## Back up

```
docker compose exec db pg_dump -U jobdash -Fc -f /tmp/jobdash.dump jobdash
docker compose cp db:/tmp/jobdash.dump ./backups/jobdash.dump
docker compose cp api:/data/secret.key ./backups/secret.key
```

Create the `backups` folder first. Keep both files: without `secret.key`, saved API keys can't be read. To restore the database:

```
docker compose cp ./backups/jobdash.dump db:/tmp/jobdash.dump
docker compose exec db pg_restore -U jobdash -d jobdash --clean --if-exists /tmp/jobdash.dump
```

`docker compose down` keeps your data. `docker compose down -v` deletes it.

## Change the code

```
# backend tests, in their own database
docker compose run --rm -v ./backend:/srv api pytest -q -p no:cacheprovider
# page reader tests, against sample pages
uv run --no-project --with-requirements hermes/requirements.txt --with pytest pytest hermes
# frontend with live reload, while the stack is running
cd frontend && npm install && npm run dev
```

After changing a database model, create a migration:

```
docker compose run --rm -u root -v ./backend:/srv api alembic revision --autogenerate -m "what changed"
```

## Limits

- It never applies for you. It opens the posting and asks whether you applied.
- Sites that show a CAPTCHA to automated browsers will give few or no results. Alert emails cover those.
- Alert emails and search pages carry short text, so those jobs are capped at 80% until you paste the full description.
- The match score comes from fixed rules, not AI. Use it to sort, not to decide.

## Credits

The CV approach (evidence for every claim, a check for copied phrases, reading the PDF as a tracking system would) is adapted from [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search) by Mads Lorentzen and contributors, MIT licence. Jobs link back to the site they came from, as those feeds ask.
