"""
BRUNO — Spotify Authentication
Handles OAuth for Spotify with proper cache management.
"""

from pathlib import Path
from typing import Optional

from config import settings
from config.logging_config import get_logger

logger = get_logger("auth.spotify")

# Cache path for token
SPOTIFY_CACHE_PATH = str(
    Path(settings.project_root) / "auth" / "credentials" / ".spotify_cache"
)

# All scopes Bruno needs
SPOTIFY_SCOPES = (
    "user-read-private "
    "user-read-email "
    "user-modify-playback-state "
    "user-read-playback-state "
    "user-read-currently-playing "
    "user-library-read "
    "playlist-read-private "
    "playlist-read-collaborative"
)


def get_spotify_client():
    """
    Get authenticated Spotify client.
    First time: opens browser for OAuth login.
    After that: uses cached token.
    """
    if not settings.spotify.client_id or settings.spotify.client_id == "your_client_id_here":
        logger.info(
            "Spotify not configured. Set SPOTIFY_CLIENT_ID and "
            "SPOTIFY_CLIENT_SECRET in .env"
        )
        return None

    try:
        import spotipy
        from spotipy.oauth2 import SpotifyOAuth

        # Ensure credentials directory exists
        Path(SPOTIFY_CACHE_PATH).parent.mkdir(parents=True, exist_ok=True)

        auth_manager = SpotifyOAuth(
            client_id=settings.spotify.client_id,
            client_secret=settings.spotify.client_secret,
            redirect_uri=settings.spotify.redirect_uri,
            scope=SPOTIFY_SCOPES,
            cache_path=SPOTIFY_CACHE_PATH,
            open_browser=True,
        )

        sp = spotipy.Spotify(auth_manager=auth_manager)

        # Test connection
        user = sp.current_user()
        logger.info(f"Spotify authenticated as: {user.get('display_name', 'Unknown')}")
        
        return sp

    except ImportError:
        logger.error("spotipy not installed: pip install spotipy")
        return None
    except Exception as e:
        logger.error(f"Spotify auth error: {e}")
        return None


def is_spotify_configured() -> bool:
    """Check if Spotify credentials are set."""
    return bool(
        settings.spotify.client_id 
        and settings.spotify.client_id != "your_client_id_here"
        and settings.spotify.client_secret
    )