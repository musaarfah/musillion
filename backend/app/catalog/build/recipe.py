"""A list's recipe: how the builder fills it. Stored as JSON on the list (categories.recipe).
Several sources can be combined; their answers are merged."""
from pydantic import BaseModel, ConfigDict, Field


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    countries: list[str] = Field(["PK"], description="Country codes every answer found is tagged with.")
    roots: dict[str, int] = Field({}, description='Wikipedia categories -> subcategory depth, e.g. {"Pakistani films": 3}.')
    pages: list[str] = Field([], description="Wikipedia article titles to include by hand.")
    keep: str | None = Field(None, description="Regex: keep only pages whose title or description matches.")
    subset_of: str | None = Field(None, description="Another list's slug: take its articles...")
    in_categories: list[str] = Field([], description="...whose Wikipedia categories match every one of these regexes.")
    links_to: str | None = Field(None, description="Article title: take articles that link to it...")
    within: str | None = Field(None, description="...from this other list (e.g. TV shows linking to an actor).")
    members_from: str | None = Field(None, description="Another list's slug: take the members in its bands' infoboxes...")
    bands_in: str | None = Field(None, description="...only from bands whose categories match this regex.")
    cabinets: list[str] = Field([], description="Wikipedia cabinet pages: take the people in their tables.")
    cricket: str | None = Field(None, description="SQL on the cricket schema returning (person_id, team) rows.")
