from job_radar.normalize.skills import classify_skill, normalize_skill


def test_aliases_are_case_insensitive_and_merge_duplicates() -> None:
    assert normalize_skill("Apache Kafka") == "Kafka"
    assert normalize_skill("apache kafka") == "Kafka"
    assert normalize_skill("Microsoft Azure") == "Azure"
    assert normalize_skill("Large Language Models") == "LLM"
    assert normalize_skill("  Docker  ") == "Docker"


def test_programming_languages_are_separated_from_technical_skills() -> None:
    for name in ("Python", "Java", "TypeScript", "C#", "Go", "Bash"):
        assert classify_skill(name) == "language", name
    assert classify_skill("SQL") == "database"
    for name in ("English", "German", "Angielski", "English communication"):
        assert classify_skill(name) == "spoken_language", name


def test_skills_are_classified_by_catalog() -> None:
    assert classify_skill("Kubernetes") == "devops"
    assert classify_skill("Azure DevOps") == "devops"
    assert classify_skill("Azure") == "cloud"
    assert classify_skill("Azure Data Factory") == "data"
    assert classify_skill("Cloud Security") == "security"
    assert classify_skill("Spring Boot") == "backend"
    assert classify_skill("LLM") == "ai"
    assert classify_skill("SAP FICO") == "enterprise"
    assert classify_skill("Stakeholder Management") == "management"
    assert classify_skill("HTML") == "frontend"
    assert classify_skill("Something Unheard Of") == "other"
