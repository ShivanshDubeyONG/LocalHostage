"""Runs put together by the project they checked. A project is whatever site_name calls the live address."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

WORST_FIRST = ("fail", "blocked", "incomplete", "pass")

Row = dict[str, Any]


@dataclass
class Project:
    name: str
    runs: list[Row] = field(default_factory=list)  # newest first
    checks: list[Row] = field(default_factory=list)  # the newest run of each thing that was checked
    sites: list[str] = field(default_factory=list)  # its addresses, without one that is already the name

    @property
    def slug(self) -> str:
        return "project-" + (re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-") or "unnamed")

    @property
    def lead(self) -> Row:
        """The check to look at first: the newest one with the worst verdict."""
        return min(self.checks, key=lambda r: WORST_FIRST.index(r["verdict"]))

    @property
    def row(self) -> Row:
        """The row of a project with one check: the project's name over the name of the check."""
        only = self.checks[0]
        return {**only, "title": self.name, "context": " · ".join((only["title"], *self.sites))}

    @property
    def detail(self) -> str:
        """What the result of the lead does not say: how many other checks there are."""
        bad = sum(r["verdict"] != "pass" for r in self.checks)
        if not bad:
            return f"{len(self.checks)} checks"
        return f"{self.lead['title']} · {bad} of {len(self.checks)} checks did not pass"


def by_project(rows: list[Row]) -> list[Project]:
    """Rows, newest first, as projects with the one that ran last on top."""
    found: dict[str, Project] = {}
    for r in rows:
        project = found.setdefault(r["project"], Project(r["project"]))
        project.runs.append(r)
        if r["site"] not in ("", project.name, *project.sites):
            project.sites.append(r["site"])
    for project in found.values():
        if len({r["site"] for r in project.runs}) > 1:  # then every row says which address it was
            project.runs = [{**r, "context": " · ".join(p for p in (r["context"], r["site"]) if p)} for r in project.runs]
        newest: dict[tuple[str, str, str], Row] = {}
        for r in project.runs:
            newest.setdefault((r["site"], r["kind"], r["checked"]), r)
        project.checks = list(newest.values())
    return list(found.values())
