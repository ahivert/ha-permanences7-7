"""Client for the Centres Médicaux 7/7 private API.

Home Assistant is not imported here so the client can be tested on its own.
Error messages never contain response bodies.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

import aiohttp

BASE_URL = "https://api-mobile.permanences7-7.fr/api"
LIST_TIMEOUT = aiohttp.ClientTimeout(total=45)
CENTRE_TIMEOUT = aiohttp.ClientTimeout(total=15)

_SMALL_WORDS = frozenset({"de", "du", "des", "sur", "en", "et", "le", "la", "les"})
_TEST_CENTRE = re.compile(r"^centre\s+test\b")
_LETTERS = re.compile(r"[^\W\d_]+")


class PermanencesError(Exception):
    """Network, HTTP or response shape problem."""


@dataclass(frozen=True, slots=True)
class CentreSummary:
    """A centre as listed by `/centres`."""

    id: str
    name: str
    postal_code: str
    city: str


@dataclass(frozen=True, slots=True)
class DoctorQueue:
    """One doctor's consultation and waiting queue, in call order."""

    doctor: str
    in_consultation: str | None
    waiting: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Centre:
    """A centre with its live queues."""

    id: str
    name: str
    waiting_count: int
    site_estimate: str | None
    queues: tuple[DoctorQueue, ...]


def display_name(nom: str) -> str:
    """Title-case an upper-case name, keeping small words lowercase."""

    def fix(match: re.Match[str]) -> str:
        word = match.group().lower()
        if match.start() > 0 and word in _SMALL_WORDS:
            return word
        return word.capitalize()

    return _LETTERS.sub(fix, " ".join(nom.split()))


def _is_test_centre(nom: str) -> bool:
    plain = unicodedata.normalize("NFKD", nom)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return bool(_TEST_CENTRE.match(" ".join(plain.split()).lower()))


def _optional(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return None if text in ("", "0") else text


def _parse_queue(item: dict[str, Any]) -> DoctorQueue:
    return DoctorQueue(
        doctor=str(item["nom_medecin"]),
        in_consultation=_optional(item["en_cours"]),
        waiting=tuple(
            t for t in (s.strip() for s in (item["attente"] or "").split(";")) if t
        ),
    )


def _parse_centre(data: dict[str, Any]) -> Centre:
    estimate = (data["tempsAttenteEstime"] or "").strip()
    return Centre(
        id=str(data["id"]),
        name=display_name(data["nom"]),
        waiting_count=int(data["enAttente"]),
        site_estimate=None if estimate in ("", "N/A") else estimate,
        queues=tuple(_parse_queue(item) for item in data["listeattente"]),
    )


class PermanencesClient:
    """Reads centres and queues; the session is injected."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def _get(self, path: str, limit: aiohttp.ClientTimeout) -> Any:
        try:
            async with self._session.get(
                f"{BASE_URL}{path}", timeout=limit
            ) as response:
                if not 200 <= response.status < 300:
                    raise PermanencesError(f"HTTP {response.status}")
                body = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise PermanencesError(f"request failed: {type(err).__name__}") from err
        try:
            return body["data"]
        except (KeyError, TypeError) as err:
            raise PermanencesError("unexpected response") from err

    async def list_centres(self) -> list[CentreSummary]:
        """All real centres, sorted by display name."""
        data = await self._get("/centres", LIST_TIMEOUT)
        try:
            centres = [
                CentreSummary(
                    id=str(item["id"]),
                    name=display_name(item["nom"]),
                    postal_code=item["code_postal"].strip(),
                    city=display_name(item["ville"].strip()),
                )
                for item in data
                if not _is_test_centre(item["nom"])
            ]
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            raise PermanencesError("unexpected response shape") from err
        return sorted(centres, key=lambda c: c.name)

    async def get_centre(self, centre_id: str) -> Centre:
        """One centre with its queues."""
        data = await self._get(f"/centres/{centre_id}", CENTRE_TIMEOUT)
        try:
            return _parse_centre(data)
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            raise PermanencesError("unexpected response shape") from err
