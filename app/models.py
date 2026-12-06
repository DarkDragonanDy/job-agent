"""Shared data model passed between agents, the database and the web layer."""
from dataclasses import asdict, dataclass


@dataclass
class SearchRequest:
    query: str              # free text: the user's own words and tags
    city: str = ""          # optional city filter
    remote: bool = False    # remote-only filter
    job_type: str = ""      # "", "full-time", "part-time", "contract"
    limit: int = 10         # max jobs to return

    def to_dict(self):
        return asdict(self)


@dataclass
class Job:
    company: str
    title: str
    url: str
    location: str = ""
    salary: str | None = None   # None when the posting has no salary
    description: str = ""
    score: int | None = None    # 0-100 match with the candidate profile
    score_reason: str = ""

    def to_dict(self):
        return asdict(self)
