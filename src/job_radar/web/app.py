from fastapi import FastAPI

app = FastAPI(title="job-radar")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
