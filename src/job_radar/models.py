from dataclasses import dataclass, field


@dataclass
class RawOffer:
    external_id: str
    source: str
    url: str
    title: str
    company: str
    description: str = ""
    seniority: str = "unknown"
    work_mode: str = "unknown"
    language_of_ad: str = "unknown"
    city: str = ""
    locations: list[dict] = field(default_factory=list)
    languages: list[dict] = field(default_factory=list)
    salaries: list[dict] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
