"""Where the tables of an area stand, for the map on the Tables screen.

An area is drawn 1000 units wide and as deep as its tables need. A place is the top left corner of a table and its size.
"""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOM_WIDTH = 1000
ROOM_DEPTH = 2000


class Place(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=80, le=400)
    h: int = Field(ge=80, le=400)
    shape: Literal["rect", "round"]


def read_place(value: Any) -> dict[str, Any] | None:
    """The place if it is a full one inside the room. Tables that nobody arranged yet have none."""
    try:
        place = Place.model_validate(value)
    except ValidationError:
        return None
    if place.x + place.w > ROOM_WIDTH or place.y + place.h > ROOM_DEPTH:
        return None
    return place.model_dump()
