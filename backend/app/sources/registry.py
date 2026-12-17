"""Every place jobs come from. `via` says who fetches it."""

SOURCES = {
    # key: (label, via, note)
    "linkedin_jobs": ("LinkedIn Jobs", "hermes", "Public listings, no sign-in"),
    "linkedin_posts": ("LinkedIn posts", "hermes", "Hiring posts. Needs your LinkedIn sign-in on the PC"),
    "x": ("X / Twitter", "hermes", "Hiring posts. Needs your X sign-in on the PC"),
    "naukri": ("Naukri", "hermes", "Public search. May show a CAPTCHA, so set up alert emails too"),
    "indeed": ("Indeed", "hermes", "Public search"),
    "foundit": ("Foundit (Monster)", "hermes", "Public search"),
    "instahyre": ("Instahyre", "hermes", "Public search"),
    "wellfound": ("Wellfound", "hermes", "Public search"),
    "weworkremotely": ("We Work Remotely", "feed", "Public RSS"),
    "remoteok": ("Remote OK", "feed", "Public API"),
    "remotive": ("Remotive", "feed", "Public API, jobs appear after 24 hours"),
    "himalayas": ("Himalayas", "feed", "Public API"),
    "jobicy": ("Jobicy", "feed", "Public API"),
    "arbeitnow": ("Arbeitnow", "feed", "Public API, mostly Germany"),
    "hackernews": ("HN Who is hiring", "feed", "Monthly thread"),
    "companies": ("Company career pages", "feed", "Greenhouse, Lever and Ashby boards you choose"),
    "email_alerts": ("Job-alert emails", "email", "Reads one Gmail label, read-only"),
    "shared": ("Shared by you", "manual", "Links and posts you save yourself"),
    "hunt": ("Claude Code web search", "claude", "Found by /hunt"),
}
HERMES = [k for k, v in SOURCES.items() if v[1] == "hermes"]

# Checked on 2026-12-17: live boards with openings in India or remote.
_GREENHOUSE = {
    "groww": "Groww", "razorpaysoftwareprivatelimited": "Razorpay", "rubrik": "Rubrik", "databricks": "Databricks",
    "mongodb": "MongoDB", "gitlab": "GitLab", "coinbase": "Coinbase", "twilio": "Twilio", "druva": "Druva",
    "inmobi": "InMobi", "hackerrank": "HackerRank", "zscaler": "Zscaler", "okta": "Okta", "elastic": "Elastic",
    "figma": "Figma", "airbnb": "Airbnb", "datadog": "Datadog", "samsara": "Samsara", "stripe": "Stripe",
    "observeai": "Observe.AI", "sumologic": "Sumo Logic", "newrelic": "New Relic", "roku": "Roku", "toast": "Toast",
    "highradius": "HighRadius",
}
_LEVER = {
    "cred": "CRED", "meesho": "Meesho", "paytm": "Paytm", "mindtickle": "Mindtickle", "zeta": "Zeta",
    "fampay": "FamPay", "jumpcloud": "JumpCloud", "hevodata": "Hevo Data",
}
_ASHBY = {
    "notion": "Notion", "sarvam": "Sarvam AI", "atlan": "Atlan", "composio": "Composio", "supabase": "Supabase",
    "linear": "Linear", "zapier": "Zapier", "posthog": "PostHog",
}
STARTER_BOARDS = [
    (ats, slug, name)
    for ats, boards in (("greenhouse", _GREENHOUSE), ("lever", _LEVER), ("ashby", _ASHBY))
    for slug, name in boards.items()
]
