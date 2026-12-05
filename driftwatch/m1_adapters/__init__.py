"""M1 - Harness adapters and ingestion.

Parses SKILL.md manifests and evals/evals.json (AAIF convention), fetches
repository trees through a GitHub client port, and upserts skills.
"""

from .evals_io import (  # noqa: F401
    load_evals_dict,
    parse_evals_content,
    validate_evals,
    write_evals_content,
)
from .github import FakeGitHubClient, GitHubClient, GitHubRepo, RepoFile  # noqa: F401
from .ingester import RepoSnapshot, discover_skills, ingest_repo  # noqa: F401
from .manifest import SkillManifest, parse_manifest  # noqa: F401
