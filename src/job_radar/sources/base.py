from abc import ABC, abstractmethod

from job_radar.models import RawOffer


class Source(ABC):
    name: str

    @abstractmethod
    def fetch(self) -> list[RawOffer]:
        """Fetch all currently published offers."""
