from typing import Annotated
from uuid import UUID

from langgraph.store.sqlite import SqliteStore
from pydantic import BaseModel, StringConstraints

PROFILE_COOKIE = "scout_profile"
Currency = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{3}$")]


class Preferences(BaseModel):
    currency: Currency | None = None
    review_plan: bool = False


def profile_id(value: str | None) -> str | None:
    if value:
        try:
            return UUID(value).hex
        except ValueError:
            return None
    return None


def load_preferences(store: SqliteStore, profile: str | None) -> Preferences:
    item = store.get(("browser", profile), "preferences") if profile else None
    return Preferences.model_validate(item.value) if item else Preferences()
