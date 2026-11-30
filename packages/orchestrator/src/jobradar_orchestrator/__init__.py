from .email_sync import SyncResult, accept_suggestion, dismiss_suggestion, sync_mailbox
from .pipeline import CrawlPipeline, CrawlResult, build_profile, build_queries

__all__ = [
    "CrawlPipeline",
    "CrawlResult",
    "SyncResult",
    "accept_suggestion",
    "build_profile",
    "build_queries",
    "dismiss_suggestion",
    "sync_mailbox",
]
