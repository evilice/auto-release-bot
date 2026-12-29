"""Реестр целевых репозиториев и контуров релиза (docs/as-is.md)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RepoSpec:
    full_path: str
    local_dir: str
    role: str  # app | shell | standalone
    working_branch: str
    contour: str  # A | B
    prod_branch: str | None = None  # None → прод-теги (контур A)


APPS = [
    "fe/app-account-toolset",
    "fe/app-counterparties",
    "fe/app-documents",
    "fe/app-edo",
    "fe/app-organizations",
    "fe/app-online-trade",
    "fe/app-products",
    "fe/app-reports",
]

REGISTRY: list[RepoSpec] = [
    RepoSpec("tusoft/goods-manager", "goods-manager", "standalone", "develop", "A"),
    *[RepoSpec(p, p.split("/", 1)[1], "app", "development", "B", "prod/v1") for p in APPS],
    RepoSpec("fe/core-tudocs", "core-tudocs", "shell", "development", "B", "prod/v1"),
    RepoSpec(
        "fe/core-goods-manager-external",
        "core-goods-manager-external",
        "shell",
        "development",
        "B",
        "prod/v1",
    ),
]
