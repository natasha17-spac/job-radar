import re
import unicodedata


def dedupe_key(
    company: str, title: str, salary: tuple[float, float] | None = None
) -> str:
    def clean(value: str) -> str:
        value = unicodedata.normalize("NFKD", value.lower())
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    salary_key = f"{salary[0]:.0f}-{salary[1]:.0f}" if salary else "unknown"
    return f"{clean(company)}|{clean(title)}|{salary_key}"
