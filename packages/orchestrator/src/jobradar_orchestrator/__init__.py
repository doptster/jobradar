from .boards import BoardSuggestion, dismiss_board, suggest_boards
from .email_sync import SyncResult, accept_suggestion, dismiss_suggestion, sync_mailbox
from .pipeline import CrawlPipeline, CrawlResult, build_profile, build_queries

__all__ = [
    "BoardSuggestion",
    "CrawlPipeline",
    "CrawlResult",
    "SyncResult",
    "accept_suggestion",
    "build_profile",
    "build_queries",
    "dismiss_board",
    "dismiss_suggestion",
    "suggest_boards",
    "sync_mailbox",
]
