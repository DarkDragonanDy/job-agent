"""Match agent: scores each job 0-100 against the candidate profile.

Two scorers with the same interface `score(jobs, request) -> jobs`:
- ClaudeScorer: reads the profile and the jobs and judges the fit
- KeywordScorer: simple skill matching, free and predictable (tests, fallback)
"""
import json
import logging
import os
import re
from pathlib import Path

import yaml

from agents.search_agent import extract_json_array
from models import Job, SearchRequest

log = logging.getLogger(__name__)


def load_profile(path: str | None = None) -> dict:
    path = Path(path or os.getenv("PROFILE_PATH", "/config/profile.yaml"))
    if not path.exists():
        log.warning("Profile %s not found: scoring with an empty profile", path)
        return {"skills": []}
    return yaml.safe_load(path.read_text()) or {"skills": []}


class KeywordScorer:
    name = "keyword"

    def __init__(self, profile: dict):
        self.skills = [s.lower() for s in profile.get("skills", [])]

    def score(self, jobs: list[Job], req: SearchRequest) -> list[Job]:
        terms = {t for t in re.findall(r"\w+", req.query.lower()) if len(t) > 2}
        for job in jobs:
            text = f"{job.title} {job.description}".lower()
            skills = [s for s in self.skills
                      if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", text)]
            hits = [t for t in terms if t in text]
            job.score = min(100, 15 * len(skills) + 10 * len(hits))
            job.score_reason = ("Matches: " + ", ".join(skills)) if skills else "No profile skills found"
        return jobs


class ClaudeScorer:
    name = "claude"

    SYSTEM = (
        "You compare job postings with a candidate profile and score the fit "
        "from 0 to 100. Be strict and honest: judge only from the information "
        "given, never assume skills the profile does not list. Seniority "
        "mismatch should lower the score a lot. Answer with ONLY a JSON array "
        "in a ```json block: [{\"index\": int, \"score\": int, "
        "\"reason\": \"one short sentence\"}]"
    )

    def __init__(self, client, model: str, profile: dict):
        self.client = client
        self.model = model
        self.profile = profile
        self.fallback = KeywordScorer(profile)

    def score(self, jobs: list[Job], req: SearchRequest) -> list[Job]:
        if not jobs:
            return jobs
        listing = [{"index": i, "company": j.company, "title": j.title,
                    "location": j.location, "description": j.description}
                   for i, j in enumerate(jobs)]
        prompt = (f"Candidate profile:\n{yaml.safe_dump(self.profile, allow_unicode=True)}\n"
                  f"User's search request: {req.query}\n\n"
                  f"Jobs:\n{json.dumps(listing, ensure_ascii=False, indent=1)}")
        try:
            response = self.client.messages.create(
                model=self.model, max_tokens=2000, system=self.SYSTEM,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(b.text for b in response.content if b.type == "text")
            results = {r["index"]: r for r in extract_json_array(text) if "index" in r}
        except Exception:  # network/API problems must not break the search
            log.exception("Claude scoring failed: using keyword scorer")
            return self.fallback.score(jobs, req)

        for i, job in enumerate(jobs):
            r = results.get(i)
            if r is None:
                self.fallback.score([job], req)
                continue
            job.score = max(0, min(100, int(r.get("score", 0))))
            job.score_reason = str(r.get("reason", ""))
        return jobs


def get_scorer(profile: dict):
    """SCORER=claude|keyword. Without an API key we always use keywords."""
    if os.getenv("SCORER", "claude") == "claude" and os.getenv("ANTHROPIC_API_KEY"):
        import anthropic
        return ClaudeScorer(anthropic.Anthropic(),
                            os.getenv("CLAUDE_SCORE_MODEL", "claude-haiku-5-5"),
                            profile)
    return KeywordScorer(profile)
