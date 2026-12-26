"""Compatibility entry point for the full Twitch clip import."""
if __name__ == "__main__" and not __package__:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.clip_sync import (
    TwitchClipAPIError, purge_deleted_clips, refresh_clip_metrics, sync_clips, sync_clips_window,
)

__all__ = [
    "TwitchClipAPIError", "purge_deleted_clips", "refresh_clip_metrics", "sync_clips", "sync_clips_window",
]

if __name__ == "__main__":
    from pipeline.orchestrator.import_clips import main

    main()
