from job_radar.models import RawOffer
from job_radar.sources.base import Source


class TheProtocolSource(Source):
    name = "theprotocol"

    def fetch(self) -> list[RawOffer]:
        raise NotImplementedError("TheProtocol adapter is planned for stage 7")
