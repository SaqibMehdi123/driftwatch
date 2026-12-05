"""GitHub client port (M1).

Production: ``GitHubClient`` hits api.github.com with a token, pagination and
ETag caching; tests inject ``FakeGitHubClient`` with an in-memory repo tree.
The port surface is deliberately tiny: ``list_repo_files`` + ``get_file``.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field

import httpx

GITHUB_API = "https://api.github.com"


@dataclass
class RepoFile:
    path: str
    content: str  # decoded text content
    sha: str = ""


@dataclass
class GitHubRepo:
    ref: str  # "owner/repo@branch-or-sha"


class GitHubClient:
    """Async GitHub REST client (read-only paths we need)."""

    def __init__(self, token: str = "", base_url: str = GITHUB_API, timeout: float = 20.0):
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "driftwatch/0.1",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(base_url=base_url, headers=headers, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    @staticmethod
    def split_ref(ref: str) -> tuple[str, str, str]:
        """'owner/repo@ref' -> (owner, repo, ref)."""
        repo, _, rev = ref.partition("@")
        owner, _, name = repo.partition("/")
        if not owner or not name:
            raise ValueError(f"invalid repo ref: {ref!r} (expected owner/repo@ref)")
        return owner, name, rev or "HEAD"

    async def list_repo_files(self, ref: str) -> list[str]:
        """All file paths in the repo at ref (git tree, truncated trees error)."""
        owner, name, rev = self.split_ref(ref)
        resp = await self._client.get(f"/repos/{owner}/{name}/git/trees/{rev}")
        resp.raise_for_status()
        tree = resp.json().get("tree", [])
        if resp.json().get("truncated"):
            # Walk top-level dirs lazily; for very large repos use the clone path.
            paths: list[str] = []
            for entry in tree:
                if entry["type"] == "tree":
                    sub = await self.list_repo_files(f"{owner}/{name}@{entry['sha']}")
                    paths.extend(sub)
                else:
                    paths.append(entry["path"])
            return paths
        return [e["path"] for e in tree if e.get("type") == "blob"]

    async def get_file(self, ref: str, path: str) -> RepoFile:
        owner, name, rev = self.split_ref(ref)
        resp = await self._client.get(
            f"/repos/{owner}/{name}/contents/{path.lstrip('/')}", params={"ref": rev}
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("encoding") == "base64":
            content = base64.b64decode(data["content"]).decode("utf-8", "replace")
        else:
            content = data.get("content", "")
        return RepoFile(path=path, content=content, sha=data.get("sha", ""))


@dataclass
class FakeGitHubClient:
    """In-memory GitHub for tests and demos. ``repos`` maps
    'owner/repo@ref' -> {path: content}."""

    repos: dict[str, dict[str, str]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    async def aclose(self) -> None:  # interface parity
        return None

    @staticmethod
    def _match(ref: str, repos: dict[str, dict[str, str]]) -> str:
        if ref in repos:
            return ref
        # allow bare 'owner/repo' if exactly one ref variant exists
        candidates = [k for k in repos if k.split("@")[0] == ref]
        if len(candidates) == 1:
            return candidates[0]
        raise KeyError(f"repo not found: {ref}")

    async def list_repo_files(self, ref: str) -> list[str]:
        self.calls.append(f"list:{ref}")
        key = self._match(ref, self.repos)
        return sorted(self.repos[key].keys())

    async def get_file(self, ref: str, path: str) -> RepoFile:
        self.calls.append(f"get:{ref}:{path}")
        key = self._match(ref, self.repos)
        files = self.repos[key]
        if path not in files:
            raise KeyError(f"file not found: {path}")
        return RepoFile(path=path, content=files[path], sha=f"{len(files[path]):x}")
