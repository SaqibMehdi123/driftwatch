"""M6 - Reporting and certification.

Builds drift reports and the fleet compatibility matrix, renders them as
JSON/Markdown, and issues signed badges/attestations (HMAC-SHA256 over
canonical JSON). Evidence links point at stored runs - every claim in a
report traces to a reproducible run, which is the auditability promise.
"""

from .badges import badge_svg, make_attestation, verify_attestation  # noqa: F401
from .render import render_markdown  # noqa: F401
from .reports import build_drift_report, build_report_row, compatibility_matrix  # noqa: F401
