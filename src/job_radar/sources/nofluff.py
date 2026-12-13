from job_radar.models import RawOffer
from job_radar.sources.base import Source


class NoFluffSource(Source):
    name = "nofluff"

    def fetch(self) -> list[RawOffer]:
        raise NotImplementedError("NoFluffJobs adapter is planned for stage 7")
