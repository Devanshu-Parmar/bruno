"""
BRUNO — Music Tool
Controls music via Spotify. Search, play, pause, skip, queue.
"""

from typing import Optional, Dict, Any, List

from config import settings
from tools.base_tool import BaseTool


class MusicTool(BaseTool):
    name = "music"
    description = "Control music playback via Spotify. Play songs, pause, skip, see what's playing."
    category = "lifestyle"
    requires_internet = True
    actions = {
        "play_music": "Play a song, artist, album, or playlist",
        "pause_music": "Pause current playback",
        "resume_music": "Resume paused music",
        "next_track": "Skip to next track",
        "previous_track": "Go to previous track",
        "current_track": "Show what's currently playing",
        "search_music": "Search for songs without playing",
        "set_volume": "Set playback volume",
        "toggle_shuffle": "Turn shuffle on or off",
        "toggle_repeat": "Set repeat mode (off, track, context)",
        "list_playlists": "List user's playlists",
        "play_playlist": "Play a specific playlist by name",
        "play_liked": "Play user's liked songs",
        "add_to_playlist": "Add current song to a playlist",
        "play_random": "Play a random/surprise song",
    }

    def __init__(self):
        super().__init__()
        self._spotify = None
        self._is_premium = False
        self._last_search_results: List[Dict] = []

    async def initialize(self):
        """Initialize Spotify connection."""
        try:
            from auth.spotify_auth import get_spotify_client, is_spotify_configured
            
            if not is_spotify_configured():
                self.logger.info("Spotify not configured — music tool limited")
                self._initialized = True
                return

            self._spotify = get_spotify_client()
            
            if self._spotify:
                try:
                    user = self._spotify.current_user()
                    product = user.get("product", "unknown")
                    name = user.get("display_name", "Unknown")
                    self._is_premium = product == "premium"
                    self.logger.info(f"Spotify ready: {name} (product={product})")
                except Exception as e:
                    # Don't fail init if user check fails
                    self.logger.warning(f"Spotify user check failed: {e}")
                    self._is_premium = True  # Assume premium, let playback fail gracefully
                    
        except Exception as e:
            self.logger.warning(f"Spotify init failed: {e}")
            self._spotify = None

        self._initialized = True

    
    def _ensure_device_active(self) -> bool:
        """Make sure Spotify is open and a device is active. Auto-launch if needed."""
        try:
            devices = self._spotify.devices()
            device_list = devices.get("devices", [])
            
            if device_list:
                return True
            
            # No device — try to launch Spotify
            self.logger.info("No active Spotify device. Attempting to launch Spotify...")
            import subprocess
            import time as _time
            import os
            
            # Windows: try common Spotify paths
            spotify_paths = [
                os.path.expanduser("~\\AppData\\Roaming\\Spotify\\Spotify.exe"),
                "C:\\Program Files\\Spotify\\Spotify.exe",
                "C:\\Program Files (x86)\\Spotify\\Spotify.exe",
                os.path.expandvars("%LOCALAPPDATA%\\Microsoft\\WindowsApps\\Spotify.exe"),
            ]
            
            launched = False
            for path in spotify_paths:
                if os.path.exists(path):
                    subprocess.Popen([path], shell=False)
                    launched = True
                    self.logger.info(f"Launched Spotify from: {path}")
                    break
            
            if not launched:
                # Try shell start
                try:
                    subprocess.Popen(["start", "spotify:"], shell=True)
                    launched = True
                    self.logger.info("Launched Spotify via URI")
                except Exception:
                    pass
            
            if launched:
                # Wait for Spotify to register as a device
                for i in range(10):
                    _time.sleep(1.5)
                    devices = self._spotify.devices()
                    device_list = devices.get("devices", [])
                    if device_list:
                        self.logger.info(f"Spotify device found after {(i+1)*1.5}s")
                        return True
                
                self.logger.warning("Spotify launched but no device appeared")
                return False
            
            self.logger.warning("Could not find Spotify executable")
            return False
            
        except Exception as e:
            self.logger.error(f"Device check error: {e}")
            return False
        

    def play_random(self, **kwargs) -> Dict[str, Any]:
        """Play a random/surprise song from various genres."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        import random

        # Random genres/moods/decades to pick from
        random_queries = [
            "top hits 2024", "90s hits", "2000s pop", "classic rock",
            "indie hits", "chill vibes", "feel good", "party hits",
            "acoustic covers", "lo-fi beats", "jazz classics",
            "80s synth", "hip hop classics", "summer hits",
            "workout motivation", "love songs", "throwback hits",
            "bollywood hits", "EDM bangers", "R&B classics",
            "alt rock", "pop punk", "country hits", "latin pop",
            "k-pop hits", "anime openings", "movie soundtracks",
        ]

        query = random.choice(random_queries)
        
        try:
            results = self._spotify.search(q=query, limit=20, type="track")
            tracks = results.get("tracks", {}).get("items", [])

            if not tracks:
                return self._play_track("top hits")

            # Pick random track from results
            track = random.choice(tracks)
            track_name = track["name"]
            artist_name = track["artists"][0]["name"]
            duration_ms = track["duration_ms"]
            duration_str = f"{duration_ms // 60000}:{(duration_ms % 60000) // 1000:02d}"

            self._ensure_device_active()

            try:
                self._spotify.start_playback(uris=[track["uri"]])
            except Exception:
                devices = self._spotify.devices()
                device_list = devices.get("devices", [])
                if device_list:
                    self._spotify.start_playback(device_id=device_list[0]["id"], uris=[track["uri"]])
                else:
                    return {"formatted": "No Spotify device found. Open Spotify and try again."}

            return {
                "success": True,
                "played": True,
                "track": track_name,
                "artist": artist_name,
                "genre": query,
                "formatted": f"🎲 Surprise! Playing '{track_name}' by {artist_name} ({duration_str})\nFrom: {query}",
            }

        except Exception as e:
            return {"error": f"Random play error: {e}"}

    # ════════════════════════════════════════════════════════
    # PLAY
    # ════════════════════════════════════════════════════════

    def play_music(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Play a song, artist, album, or playlist."""
         # DEBUG
        print(f"DEBUG play_music: query='{query}', kwargs={list(kwargs.keys())}")
        self.logger.info(f"play_music called: query='{query}'")
        if not self._spotify:
            return {"error": "Spotify not connected. Set up credentials in .env"}

        if not query:
            return self.resume_music()

        query_lower = query.lower().strip()
        
        # Clean "play" from the start if present
        if query_lower.startswith("play "):
            query_lower = query_lower[5:].strip()
            query = query[5:].strip() if query.lower().startswith("play ") else query

        self.logger.info(f"play_music called with query: '{query}'")

        try:
                       # ── User's own playlist ──
            if "my playlist" in query_lower or "my list" in query_lower:
                playlist_name = query_lower
                for prefix in ["my playlist ", "my list ", "playlist "]:
                    playlist_name = playlist_name.replace(prefix, "").strip()
                if playlist_name:
                    self.logger.info(f"Searching user playlist: '{playlist_name}'")
                    result = self._play_user_playlist(playlist_name)
                    if result and result.get("played"):
                        return result
                    elif result and result.get("formatted"):
                        # Playlist found but didn't play — try direct
                        return result
                
                # If we reach here, playlist name extraction failed
                # Try the full query as playlist name
                clean_name = query_lower.replace("my playlist", "").replace("my list", "").strip()
                if clean_name:
                    result = self._play_user_playlist(clean_name)
                    if result:
                        return result

            # ── Liked songs ──
            if any(w in query_lower for w in [
                "liked songs", "liked", "my songs", "my music", 
                "favorites", "favourites", "saved songs",
            ]):
                return self.play_liked()

            # ── Random/surprise ──
            if any(w in query_lower for w in [
                "random", "surprise", "anything", "whatever",
                "something", "any song",
            ]):
                return self.play_random()

            # ── General playlist search ──
            if any(w in query_lower for w in [
                "playlist", "mix", "chill", "party", "workout",
                "sleep", "focus", "lofi", "study", "relax",
            ]):
                result = self._play_playlist(query)
                if result:
                    return result

            # ── Album search ──
            if "album" in query_lower:
                result = self._play_album(query.replace("album", "").strip())
                if result:
                    return result

            # ── Artist search ──
            if any(w in query_lower for w in ["by ", "from ", "songs by", "music by"]):
                artist_name = query_lower
                for prefix in ["songs by ", "music by ", "by ", "from "]:
                    artist_name = artist_name.replace(prefix, "").strip()
                result = self._play_artist(artist_name)
                if result:
                    return result

            # ── Default: search for track ──
            return self._play_track(query)

        except Exception as e:
            self.logger.error(f"Play error: {e}")
            return {"error": f"Playback error: {str(e)}"}

    def _play_track(self, query: str) -> Dict[str, Any]:
        """Search and play a specific track."""
        try:
            results = self._spotify.search(q=query, limit=5, type="track")
            tracks = results.get("tracks", {}).get("items", [])

            if not tracks:
                return {"formatted": f"No tracks found for '{query}'."}

            track = tracks[0]
            track_name = track["name"]
            artist_name = track["artists"][0]["name"]
            album_name = track["album"]["name"]
            duration_ms = track["duration_ms"]
            duration_str = f"{duration_ms // 60000}:{(duration_ms % 60000) // 1000:02d}"

            # Store search results for follow-up
            self._last_search_results = [
                {"name": t["name"], "artist": t["artists"][0]["name"], "uri": t["uri"]}
                for t in tracks
            ]

                       # ── Actually try to play ──
            play_error = None
            played = False

            # Ensure Spotify is open
            self._ensure_device_active()

            # Attempt 1: Play on current active device
            try:
                self._spotify.start_playback(uris=[track["uri"]])
                played = True
                self.logger.info(f"Playing '{track_name}' by {artist_name}")
            except Exception as e:
                play_error = str(e)
                self.logger.warning(f"Direct play failed: {e}")

                        # Attempt 2: Find a device and play on it
            if not played:
                try:
                    devices = self._spotify.devices()
                    device_list = devices.get("devices", [])
                    
                    if device_list:
                        device = None
                        for d in device_list:
                            if d.get("is_active"):
                                device = d
                                break
                        if not device:
                            device = device_list[0]
                        
                        device_id = device["id"]
                        self._spotify.start_playback(device_id=device_id, uris=[track["uri"]])
                        played = True
                        self.logger.info(f"Playing on {device['name']}")
                    else:
                        self.logger.warning("No Spotify devices found even after launch attempt")
                except Exception as e2:
                    play_error = str(e2)
                    self.logger.error(f"Device play failed: {e2}")

            # ── Return based on result ──
            if played:
                return {
                    "success": True,
                    "played": True,
                    "track": track_name,
                    "artist": artist_name,
                    "album": album_name,
                    "duration": duration_str,
                    "formatted": f"🎵 Playing '{track_name}' by {artist_name} ({duration_str})",
                }
            else:
                if "403" in str(play_error) or "Forbidden" in str(play_error):
                    err = "Spotify Premium is required for playback control."
                elif "404" in str(play_error) or "No active device" in str(play_error).lower():
                    err = "No active Spotify device. Open Spotify and play any song for a second, then try again."
                else:
                    err = f"Playback failed: {play_error}"
                
                return {
                    "success": False,
                    "played": False,
                    "track": track_name,
                    "artist": artist_name,
                    "error": err,
                    "formatted": f"Found '{track_name}' by {artist_name}, but couldn't play it.\n{err}",
                }

        except Exception as e:
            self.logger.error(f"Track search/play error: {e}")
            return {"error": f"Error: {e}"}

    def _play_artist(self, artist_name: str) -> Optional[Dict[str, Any]]:
        """Play top tracks by an artist."""
        try:
            results = self._spotify.search(q=f"artist:{artist_name}", limit=1, type="artist")
            artists = results.get("artists", {}).get("items", [])

            if not artists:
                return None

            artist = artists[0]
            artist_uri = artist["uri"]
            display_name = artist["name"]

            # Get top tracks
            top_tracks = self._spotify.artist_top_tracks(artist["id"])
            tracks = top_tracks.get("tracks", [])

            if tracks:
                uris = [t["uri"] for t in tracks[:10]]
                try:
                    self._spotify.start_playback(uris=uris)
                except Exception:
                    devices = self._spotify.devices()
                    device_list = devices.get("devices", [])
                    if device_list:
                        self._spotify.start_playback(device_id=device_list[0]["id"], uris=uris)
                    else:
                        return {
                            "formatted": f"Found {display_name}'s top tracks, but no Spotify device is active."
                        }

                track_list = ", ".join(t["name"] for t in tracks[:3])
                return {
                    "success": True,
                    "artist": display_name,
                    "formatted": f"🎵 Playing {display_name}'s top tracks: {track_list}...",
                }

            return None

        except Exception as e:
            self.logger.error(f"Artist play error: {e}")
            return None

    def _play_playlist(self, query: str) -> Optional[Dict[str, Any]]:
        """Search and play a playlist."""
        try:
            # Clean query
            clean_query = query.lower()
            for word in ["play", "playlist", "put on", "start"]:
                clean_query = clean_query.replace(word, "").strip()

            results = self._spotify.search(q=clean_query, limit=1, type="playlist")
            playlists = results.get("playlists", {}).get("items", [])

            if not playlists:
                return None

            playlist = playlists[0]
            playlist_name = playlist["name"]
            owner = playlist["owner"]["display_name"]

            try:
                self._spotify.start_playback(context_uri=playlist["uri"])
            except Exception:
                devices = self._spotify.devices()
                device_list = devices.get("devices", [])
                if device_list:
                    self._spotify.start_playback(
                        device_id=device_list[0]["id"],
                        context_uri=playlist["uri"],
                    )
                else:
                    return {
                        "formatted": f"Found playlist '{playlist_name}', but no Spotify device is active."
                    }

            return {
                "success": True,
                "playlist": playlist_name,
                "owner": owner,
                "formatted": f"🎵 Playing playlist '{playlist_name}' by {owner}",
            }

        except Exception as e:
            self.logger.error(f"Playlist play error: {e}")
            return None

    def _play_album(self, query: str) -> Optional[Dict[str, Any]]:
        """Search and play an album."""
        try:
            results = self._spotify.search(q=query, limit=1, type="album")
            albums = results.get("albums", {}).get("items", [])

            if not albums:
                return None

            album = albums[0]
            album_name = album["name"]
            artist_name = album["artists"][0]["name"]

            try:
                self._spotify.start_playback(context_uri=album["uri"])
            except Exception:
                devices = self._spotify.devices()
                device_list = devices.get("devices", [])
                if device_list:
                    self._spotify.start_playback(
                        device_id=device_list[0]["id"],
                        context_uri=album["uri"],
                    )
                else:
                    return {
                        "formatted": f"Found album '{album_name}', but no Spotify device is active."
                    }

            return {
                "success": True,
                "album": album_name,
                "artist": artist_name,
                "formatted": f"🎵 Playing album '{album_name}' by {artist_name}",
            }

        except Exception as e:
            self.logger.error(f"Album play error: {e}")
            return None

    def _search_and_suggest(self, query: str) -> Dict[str, Any]:
        """For free users: search and show what was found (can't play)."""
        try:
            results = self._spotify.search(q=query, limit=5, type="track")
            tracks = results.get("tracks", {}).get("items", [])

            if not tracks:
                return {"formatted": f"No tracks found for '{query}'."}

            lines = [f"Found these tracks for '{query}':"]
            for i, t in enumerate(tracks, 1):
                lines.append(f"  {i}. '{t['name']}' by {t['artists'][0]['name']}")
            lines.append("\n⚠️ Spotify Premium required for playback control.")
            lines.append("Open Spotify and play manually, or upgrade to Premium.")

            return {
                "tracks": [
                    {"name": t["name"], "artist": t["artists"][0]["name"]}
                    for t in tracks
                ],
                "formatted": "\n".join(lines),
            }

        except Exception as e:
            return {"error": f"Search error: {e}"}

    # ════════════════════════════════════════════════════════
    # PLAYBACK CONTROLS
    # ════════════════════════════════════════════════════════

    def pause_music(self, **kwargs) -> Dict[str, Any]:
        """Pause current playback."""
        if not self._spotify:
            return {"error": "Spotify not connected."}
        # Premium check handled by Spotify API — will return 403 if not premium

        try:
            self._spotify.pause_playback()
            return {"success": True, "formatted": "⏸️ Music paused."}
        except Exception as e:
            error_str = str(e)
            if "403" in error_str:
                return {"formatted": "Spotify Premium required for playback control."}
            if "404" in error_str or "No active device" in error_str:
                return {"formatted": "No active Spotify playback to pause."}
            return {"error": f"Pause error: {e}"}

    def resume_music(self, **kwargs) -> Dict[str, Any]:
        """Resume paused playback."""
        if not self._spotify:
            return {"error": "Spotify not connected."}
                # Premium check handled by Spotify API — will return 403 if not premium

        try:
            self._spotify.start_playback()
            return {"success": True, "formatted": "▶️ Music resumed."}
        except Exception as e:
            if "404" in str(e):
                return {"formatted": "No active Spotify session. Try 'play [song name]'."}
            return {"error": f"Resume error: {e}"}

    def next_track(self, **kwargs) -> Dict[str, Any]:
        """Skip to next track."""
        if not self._spotify:
            return {"error": "Spotify not connected."}
                # Premium check handled by Spotify API — will return 403 if not premium

        try:
            self._spotify.next_track()
            
            # Wait briefly then get new track info
            import time
            time.sleep(0.5)
            
            playing = self._spotify.current_playback()
            if playing and playing.get("item"):
                item = playing["item"]
                return {
                    "success": True,
                    "track": item["name"],
                    "artist": item["artists"][0]["name"],
                    "formatted": f"⏭️ Now playing: '{item['name']}' by {item['artists'][0]['name']}",
                }
            return {"success": True, "formatted": "⏭️ Skipped to next track."}
        except Exception as e:
            return {"error": f"Next track error: {e}"}

    def previous_track(self, **kwargs) -> Dict[str, Any]:
        """Go to previous track."""
        if not self._spotify:
            return {"error": "Spotify not connected."}
                # Premium check handled by Spotify API — will return 403 if not premium

        try:
            self._spotify.previous_track()
            
            import time
            time.sleep(0.5)
            
            playing = self._spotify.current_playback()
            if playing and playing.get("item"):
                item = playing["item"]
                return {
                    "success": True,
                    "track": item["name"],
                    "artist": item["artists"][0]["name"],
                    "formatted": f"⏮️ Now playing: '{item['name']}' by {item['artists'][0]['name']}",
                }
            return {"success": True, "formatted": "⏮️ Playing previous track."}
        except Exception as e:
            return {"error": f"Previous track error: {e}"}

    def current_track(self, **kwargs) -> Dict[str, Any]:
        """Show what's currently playing."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        try:
            playing = self._spotify.current_playback()

            if not playing or not playing.get("item"):
                return {"formatted": "Nothing is playing on Spotify right now."}

            item = playing["item"]
            track_name = item["name"]
            artist_name = item["artists"][0]["name"]
            album_name = item["album"]["name"]
            is_playing = playing.get("is_playing", False)
            
            # Progress
            progress_ms = playing.get("progress_ms", 0)
            duration_ms = item.get("duration_ms", 0)
            progress_str = f"{progress_ms // 60000}:{(progress_ms % 60000) // 1000:02d}"
            duration_str = f"{duration_ms // 60000}:{(duration_ms % 60000) // 1000:02d}"

            status = "▶️ Playing" if is_playing else "⏸️ Paused"
            
            # Volume
            device = playing.get("device", {})
            volume = device.get("volume_percent", "?")
            device_name = device.get("name", "Unknown")

            return {
                "track": track_name,
                "artist": artist_name,
                "album": album_name,
                "is_playing": is_playing,
                "progress": progress_str,
                "duration": duration_str,
                "device": device_name,
                "volume": volume,
                "formatted": (
                    f"{status}: '{track_name}' by {artist_name}\n"
                    f"Album: {album_name}\n"
                    f"Progress: {progress_str} / {duration_str}\n"
                    f"Device: {device_name} (Volume: {volume}%)"
                ),
            }

        except Exception as e:
            return {"error": f"Current track error: {e}"}

    def search_music(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Search for songs without playing them."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        try:
            results = self._spotify.search(q=query, limit=5, type="track")
            tracks = results.get("tracks", {}).get("items", [])

            if not tracks:
                return {"formatted": f"No tracks found for '{query}'."}

            self._last_search_results = [
                {"name": t["name"], "artist": t["artists"][0]["name"], "uri": t["uri"]}
                for t in tracks
            ]

            lines = [f"🔍 Results for '{query}':"]
            for i, t in enumerate(tracks, 1):
                duration_ms = t["duration_ms"]
                dur = f"{duration_ms // 60000}:{(duration_ms % 60000) // 1000:02d}"
                lines.append(f"  {i}. '{t['name']}' by {t['artists'][0]['name']} ({dur})")
            
            if self._is_premium:
                lines.append("\nSay 'play the first one' to start playing.")

            return {
                "tracks": self._last_search_results,
                "count": len(tracks),
                "formatted": "\n".join(lines),
            }

        except Exception as e:
            return {"error": f"Search error: {e}"}
        

        # ════════════════════════════════════════════════════════
    # SHUFFLE & REPEAT
    # ════════════════════════════════════════════════════════

    def toggle_shuffle(self, state: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Toggle shuffle on/off."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        # Determine desired state
        query_lower = (state or query or "").lower()
        
        if any(w in query_lower for w in ["on", "enable", "start", "yes", "true"]):
            shuffle_state = True
        elif any(w in query_lower for w in ["off", "disable", "stop", "no", "false"]):
            shuffle_state = False
        else:
            # Toggle: check current state and flip
            try:
                playback = self._spotify.current_playback()
                if playback:
                    shuffle_state = not playback.get("shuffle_state", False)
                else:
                    shuffle_state = True
            except Exception:
                shuffle_state = True

        try:
            self._spotify.shuffle(shuffle_state)
            status = "on 🔀" if shuffle_state else "off"
            return {
                "success": True,
                "shuffle": shuffle_state,
                "formatted": f"Shuffle turned {status}",
            }
        except Exception as e:
            return {"error": f"Shuffle error: {e}"}

    def toggle_repeat(self, state: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Set repeat mode: off, track (one song), context (playlist/album)."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        query_lower = (state or query or "").lower()

        if any(w in query_lower for w in ["one", "song", "track", "single", "this"]):
            repeat_state = "track"
        elif any(w in query_lower for w in ["all", "on", "enable", "playlist", "album", "context", "yes"]):
            repeat_state = "context"
        elif any(w in query_lower for w in ["off", "disable", "stop", "no", "none"]):
            repeat_state = "off"
        else:
            # Cycle: off → context → track → off
            try:
                playback = self._spotify.current_playback()
                current = playback.get("repeat_state", "off") if playback else "off"
                cycle = {"off": "context", "context": "track", "track": "off"}
                repeat_state = cycle.get(current, "off")
            except Exception:
                repeat_state = "context"

        try:
            self._spotify.repeat(repeat_state)
            
            display = {
                "off": "off",
                "track": "on (single song 🔂)",
                "context": "on (playlist/album 🔁)",
            }
            
            return {
                "success": True,
                "repeat": repeat_state,
                "formatted": f"Repeat turned {display.get(repeat_state, repeat_state)}",
            }
        except Exception as e:
            return {"error": f"Repeat error: {e}"}

    # ════════════════════════════════════════════════════════
    # PLAYLISTS
    # ════════════════════════════════════════════════════════

    def list_playlists(self, **kwargs) -> Dict[str, Any]:
        """List user's playlists."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        try:
            results = self._spotify.current_user_playlists(limit=20)
            playlists = results.get("items", [])

            if not playlists:
                return {"formatted": "You don't have any playlists."}

            lines = ["🎶 Your playlists:"]
            for i, pl in enumerate(playlists, 1):
                lines.append(f"  {i}. {pl['name']}")

            lines.append(f"\nSay 'play my playlist [name]' to start one.")

            return {
                "playlists": [
                    {"name": pl["name"], "id": pl["id"], "uri": pl["uri"]}
                    for pl in playlists
                ],
                "count": len(playlists),
                "formatted": "\n".join(lines),
            }

        except Exception as e:
            return {"error": f"Playlist list error: {e}"}

    def play_playlist(self, name: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Play a specific playlist by name — searches user's playlists first."""
        playlist_name = name or query
        if not playlist_name:
            return self.list_playlists()

        result = self._play_user_playlist(playlist_name)
        if result:
            return result

        # Fallback to public search
        return self._play_playlist(playlist_name)

    def _play_user_playlist(self, name: str) -> Optional[Dict[str, Any]]:
        """Search user's own playlists by name and play."""
        try:
            print(f"DEBUG _play_user_playlist: searching for '{name}'")
            
            results = self._spotify.current_user_playlists(limit=50)
            playlists = results.get("items", [])
            name_lower = name.lower().strip()

            if not playlists:
                return {"formatted": "You don't have any playlists yet."}

            best_match = None
            best_score = 0

            for pl in playlists:
                pl_name_lower = pl["name"].lower()
                score = 0
                
                if pl_name_lower == name_lower:
                    score = 100
                elif name_lower in pl_name_lower:
                    score = 50
                elif pl_name_lower in name_lower:
                    score = 40
                else:
                    for word in name_lower.split():
                        if len(word) > 2 and word in pl_name_lower:
                            score += 15

                if score > best_score:
                    best_score = score
                    best_match = pl

            print(f"DEBUG best_match: '{best_match['name'] if best_match else None}' score={best_score}")

            if best_match and best_score >= 10:
                self._ensure_device_active()
                
                print(f"DEBUG playing playlist URI: {best_match['uri']}")
                
                try:
                    self._spotify.start_playback(context_uri=best_match["uri"])
                    print("DEBUG direct play SUCCESS")
                except Exception as e:
                    print(f"DEBUG direct play failed: {e}")
                    devices = self._spotify.devices()
                    device_list = devices.get("devices", [])
                    if device_list:
                        self._spotify.start_playback(
                            device_id=device_list[0]["id"],
                            context_uri=best_match["uri"],
                        )
                        print("DEBUG device play SUCCESS")
                    else:
                        return {
                            "formatted": f"Found playlist '{best_match['name']}' but no active Spotify device."
                        }

                return {
                    "success": True,
                    "played": True,
                    "playlist": best_match["name"],
                    "formatted": f"🎶 Playing your playlist '{best_match['name']}'",
                }
            else:
                pl_names = [pl["name"] for pl in playlists[:10]]
                return {
                    "formatted": (
                        f"Couldn't find a playlist called '{name}'.\n"
                        f"Your playlists: {', '.join(pl_names)}"
                    ),
                }

        except Exception as e:
            self.logger.error(f"User playlist play error: {e}")
            print(f"DEBUG playlist error: {e}")
            return None

    def add_to_playlist(self, playlist_name: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Add the currently playing song to a playlist."""
        if not self._spotify:
            return {"error": "Spotify not connected."}

        try:
            # Get current track
            playing = self._spotify.current_playback()
            if not playing or not playing.get("item"):
                return {"formatted": "Nothing is playing right now."}

            track = playing["item"]
            track_name = track["name"]
            track_uri = track["uri"]
            artist_name = track["artists"][0]["name"]

            # Find playlist
            pname = playlist_name or query
            if not pname:
                return {"formatted": f"Which playlist should I add '{track_name}' to? Say the playlist name."}

            playlists = self._spotify.current_user_playlists(limit=50)
            target = None
            pname_lower = pname.lower()
            
            for pl in playlists.get("items", []):
                if pname_lower in pl["name"].lower():
                    target = pl
                    break

            if not target:
                return {"formatted": f"Couldn't find a playlist called '{pname}'. Say 'show my playlists' to see them."}

            # Add track
            self._spotify.playlist_add_items(target["id"], [track_uri])

            return {
                "success": True,
                "formatted": f"✅ Added '{track_name}' by {artist_name} to '{target['name']}'",
            }

        except Exception as e:
            return {"error": f"Add to playlist error: {e}"}

    def set_volume(self, volume: int = 50, query: str = "", **kwargs) -> Dict[str, Any]:
        """Set playback volume (0-100)."""
        if not self._spotify:
            return {"error": "Spotify not connected."}
        if not self._is_premium:
            return {"formatted": "Spotify Premium required for volume control."}

        # Try to extract volume from query
        if query and not volume:
            import re
            match = re.search(r'(\d+)', query)
            if match:
                volume = int(match.group(1))

        volume = max(0, min(100, volume))

        try:
            self._spotify.volume(volume)
            return {
                "success": True,
                "volume": volume,
                "formatted": f"🔊 Volume set to {volume}%",
            }
        except Exception as e:
            return {"error": f"Volume error: {e}"}