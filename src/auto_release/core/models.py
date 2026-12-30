"""Модели манифеста релиза (Ф2)."""

from pydantic import BaseModel, Field


class CommitInfo(BaseModel):
    sha: str
    title: str
    author: str = ""
    card_ids: list[str] = Field(default_factory=list)


class RepoItem(BaseModel):
    repo: str
    role: str
    contour: str
    working_branch: str
    head_sha: str = ""
    prod_ref: str = ""
    has_changes: bool = False
    commits: list[CommitInfo] = Field(default_factory=list)
    changed_files: list[str] = Field(default_factory=list)
    changelog_entries: list[str] = Field(default_factory=list)
    card_ids: list[str] = Field(default_factory=list)
    version_current: str = ""
    version_candidate: str = ""
    prepared_release: bool = False
    gate_status: str = ""
    gate_web_url: str = ""
    error: str = ""


class Manifest(BaseModel):
    created_at: str
    items: list[RepoItem] = Field(default_factory=list)
    impact: dict = Field(default_factory=dict)
    dependencies: dict = Field(default_factory=dict)
    blast: dict = Field(default_factory=dict)
    completeness: dict = Field(default_factory=dict)

    @property
    def with_changes(self) -> list[RepoItem]:
        return [i for i in self.items if i.has_changes]

    @property
    def all_card_ids(self) -> list[str]:
        seen: dict[str, None] = {}
        for item in self.items:
            for card_id in item.card_ids:
                seen.setdefault(card_id)
        return list(seen)
