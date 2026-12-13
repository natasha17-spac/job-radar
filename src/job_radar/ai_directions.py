import re

AI_DIRECTIONS = {
    "genai": {
        "label": "GenAI / LLM",
        "terms": (
            "generative ai",
            "genai",
            "large language model",
            "llm",
            "rag",
            "prompt engineering",
            "langchain",
            "llamaindex",
            "vector database",
            "vector db",
        ),
    },
    "machine_learning": {
        "label": "Machine learning",
        "terms": (
            "machine learning",
            "deep learning",
            "pytorch",
            "tensorflow",
            "scikit-learn",
            "scikit learn",
            "xgboost",
            "lightgbm",
            "neural network",
        ),
    },
    "data_science": {
        "label": "Data science",
        "terms": (
            "data science",
            "data scientist",
            "statistical modeling",
            "statistics",
            "data mining",
        ),
    },
    "computer_vision": {
        "label": "Computer vision",
        "terms": (
            "computer vision",
            "opencv",
            "image processing",
            "object detection",
            "image recognition",
        ),
    },
    "nlp": {
        "label": "NLP",
        "terms": (
            "natural language processing",
            "nlp",
            "text mining",
            "text classification",
        ),
    },
    "mlops": {
        "label": "MLOps",
        "terms": (
            "mlops",
            "machine learning operations",
            "model deployment",
            "model serving",
            "feature store",
            "mlflow",
            "kubeflow",
        ),
    },
}


def _contains_term(text: str, term: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(term).replace(r"\ ", r"[\s-]+")
    return re.search(pattern + r"(?![a-z0-9])", text) is not None


def matching_ai_directions(offer: dict, offer_skills: list[dict]) -> set[str]:
    searchable = [str(offer.get("title") or "").casefold()]
    searchable.extend(str(skill.get("skill") or "").casefold() for skill in offer_skills)
    return {
        direction
        for direction, definition in AI_DIRECTIONS.items()
        if any(
            _contains_term(text, term)
            for text in searchable
            for term in definition["terms"]
        )
    }


def matches_ai_segment(
    offer: dict, offer_skills: list[dict], segment: str
) -> bool:
    direction = segment.removeprefix("direction:")
    return (
        segment.startswith("direction:")
        and direction in matching_ai_directions(offer, offer_skills)
    )
