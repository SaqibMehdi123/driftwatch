"""SKILL.md manifest parser.

AAIF SKILL.md format: YAML frontmatter between ``---`` markers followed by
markdown body (the skill instructions). The frontmatter carries at minimum
``name`` and ``description``; optional fields (``version``, ``metadata``,
``license``, ``compatibility``...) are preserved as-is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


class ManifestError(ValueError):
    pass


@dataclass
class SkillManifest:
    """Parsed SKILL.md: frontmatter fields + markdown body (instructions)."""

    name: str
    description: str
    body: str = ""
    fields: dict = field(default_factory=dict)  # all frontmatter fields
    source_path: str = ""

    @property
    def version(self) -> str:
        return str(self.fields.get("version", ""))

    @property
    def license(self) -> str:
        return str(self.fields.get("license", ""))

    # ---- discoverability scoring inputs (used by M3 evaluator) -----------
    @property
    def has_usage(self) -> bool:
        lowered = self.body.lower()
        return "usage" in lowered or "how to use" in lowered or "example" in lowered

    def to_meta(self) -> dict:
        """Serializable metadata stored alongside the skill row."""
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "license": self.license,
            "has_description": bool(self.description),
            "has_body": bool(self.body.strip()),
            "has_usage": self.has_usage,
            "fields": {
                k: v for k, v in self.fields.items() if k not in ("name", "description")
            },
        }


def parse_manifest(content: str, source_path: str = "") -> SkillManifest:
    """Parse SKILL.md content. Raises ManifestError on invalid input."""
    if not content or not content.strip():
        raise ManifestError(f"{source_path}: empty SKILL.md")
    match = FRONTMATTER_RE.match(content)
    raw_body_start = 0
    if not match:
        # Frontmatter is mandatory per the AAIF spec.
        raise ManifestError(f"{source_path}: missing YAML frontmatter")
    raw = match.group(1)
    raw_body_start = match.end()
    try:
        fields = yaml.safe_load(raw) or {}
    except yaml.YAMLError as e:
        raise ManifestError(f"{source_path}: invalid YAML frontmatter: {e}") from e
    if not isinstance(fields, dict):
        raise ManifestError(f"{source_path}: frontmatter must be a mapping")
    name = fields.get("name")
    if not name or not isinstance(name, str) or not name.strip():
        raise ManifestError(f"{source_path}: frontmatter missing 'name'")
    description = fields.get("description") or ""
    if not isinstance(description, str):
        raise ManifestError(f"{source_path}: 'description' must be a string")
    body = content[raw_body_start:]
    return SkillManifest(
        name=name.strip(),
        description=description.strip(),
        body=body,
        fields=fields,
        source_path=source_path,
    )
