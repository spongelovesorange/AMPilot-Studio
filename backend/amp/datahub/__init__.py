"""AMP Data Hub package.

The Data Hub is the metadata/provenance layer under AMP Studio. It stores
database records, source attribution, assay-context records, and local indexes
without running broad web scraping or replacing wetlab decision making.
"""

from __future__ import annotations

from .search_service import AMPDatabaseService, get_amp_database_service

__all__ = ["AMPDatabaseService", "get_amp_database_service"]

