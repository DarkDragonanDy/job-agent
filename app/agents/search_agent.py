"""Search agent: turns a SearchRequest into a list of open jobs.

Sources are interchangeable. Each source has a `name` and a
`search(request) -> list[Job]` method, so new ones (Adzuna, Indeed,
JSearch...) can be added later without touching the rest of the app.
"""
import json
import logging
import os
import re
from pathlib import Path

from models import Job, SearchRequest

log = logging.getLogger(__name__)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "mock_jobs.json"


class MockSource:
    """Returns fake jobs from a local file. Free, fast and predictable,
    so it is used for automated tests and when no API key is set."""

    name = "mock"

    def __init__(self, path: Path = FIXTURES):
        self.jobs = json.loads(path.read_text())

    def search(self, req: SearchRequest) -> list[Job]:
        terms = [t for t in re.findall(r"\w+", req.query.lower()) if len(t) > 2]
        results = []
        for item in self.jobs:
            text = f"{item['title']} {item['description']}".lower()
            if terms and not any(t in text for t in terms):
                continue
            if req.remote and "remote" not in item["location"].lower():
                continue
            if req.job_type and item.get("job_type") != req.job_type:
                continue
            if req.city and not req.remote and req.city.lower() not in item["location"].lower():
                continue
            results.append(_to_job(item))
        return results[: req.limit]


class ClaudeSearchSource:
    """Asks Claude to search the web for open postings and return JSON."""

    name = "claude"

    SYSTEM = (
        "You are a job search agent. Use web search to find job postings that are "
        "OPEN right now and match the user's request. Prefer the company's own "
        "careers page or its ATS (Greenhouse, Lever, Ashby, Workday) over job "
        "aggregators. Never invent jobs, companies, salaries or links: every job "
        "must come from a page you actually saw in search results. If the posting "
        "does not state a salary, use null.\n\n"
        "Finish your answer with ONLY a JSON array inside a ```json code block. "
        "Each item: {\"company\": str, \"title\": str, \"location\": str, "
        "\"salary\": str or null, \"url\": str, \"description\": str} where "
        "description is 1-2 sentences with the key requirements."
    )

    def __init__(self, client, model: str, max_searches: int = 5):
        self.client = client
        self.model = model
        self.max_searches = max_searches

    def search(self, req: SearchRequest) -> list[Job]:
        messages = [{"role": "user", "content": build_prompt(req)}]
        tools = [{"type": "web_search_20250305", "name": "web_search",
                  "max_uses": self.max_searches}]

        # A long search turn can be paused by the API ("pause_turn");
        # sending the paused message back continues it.
        for _ in range(3):
            response = self.client.messages.create(
                model=self.model, max_tokens=8000, system=self.SYSTEM,
                messages=messages, tools=tools,
            )
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})

        text = "".join(b.text for b in response.content if b.type == "text")
        jobs = [_to_job(item) for item in extract_json_array(text)
                if item.get("url") and item.get("title")]
        log.info("Claude search returned %d jobs", len(jobs))
        return jobs[: req.limit]


def build_prompt(req: SearchRequest) -> str:
    lines = [f"Find up to {req.limit} open jobs for this request: {req.query}"]
    if req.remote:
        lines.append("Only remote positions.")
    elif req.city:
        lines.append(f"Location: {req.city} (or remote that allows this location).")
    if req.job_type:
        lines.append(f"Employment type: {req.job_type}.")
    return "\n".join(lines)


def extract_json_array(text: str) -> list[dict]:
    """Pull the JSON array out of Claude's answer (last ```json block,
    or the outermost [ ... ] as a fallback)."""
    blocks = re.findall(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    candidate = blocks[-1] if blocks else text[text.find("["): text.rfind("]") + 1]
    try:
        data = json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        log.warning("Could not parse JSON from search answer")
        return []
    return [d for d in data if isinstance(d, dict)]


def _to_job(item: dict) -> Job:
    return Job(
        company=str(item.get("company") or "Unknown"),
        title=str(item.get("title") or ""),
        url=str(item.get("url") or ""),
        location=str(item.get("location") or ""),
        salary=item.get("salary") or None,
        description=str(item.get("description") or ""),
    )


def get_source():
    """JOB_SOURCE=claude|mock. Without an API key we always fall back to mock."""
    wanted = os.getenv("JOB_SOURCE", "claude")
    if wanted == "claude" and os.getenv("ANTHROPIC_API_KEY"):
        import anthropic
        return ClaudeSearchSource(
            anthropic.Anthropic(),
            model=os.getenv("CLAUDE_SEARCH_MODEL", "claude-sonnet-5-5"),
            max_searches=int(os.getenv("CLAUDE_MAX_SEARCHES", "5")),
        )
    if wanted == "claude":
        log.warning("ANTHROPIC_API_KEY is not set: using mock job source")
    return MockSource()
