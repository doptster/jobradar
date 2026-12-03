from .applied_with import applied_with_all, record_applied_with
from .boards import BoardSuggestion, dismiss_board, suggest_boards
from .email_sync import SyncResult, accept_suggestion, dismiss_suggestion, sync_mailbox
from .pipeline import CrawlPipeline, CrawlResult, build_profile, build_queries

__all__ = [
    "BoardSuggestion",
    "CrawlPipeline",
    "CrawlResult",
    "SyncResult",
    "accept_suggestion",
    "applied_with_all",
    "build_profile",
    "build_queries",
    "dismiss_board",
    "dismiss_suggestion",
    "record_applied_with",
    "suggest_boards",
    "sync_mailbox",
]
