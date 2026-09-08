"""
audio_engine.py
Responsible for:
1. YouTube Music search and continuous Radio Queue generation via `ytmusicapi`.
2. Direct audio stream extraction via `yt-dlp` (no downloading to disk).
3. Audio playback via `PyQt6.QtMultimedia` (QMediaPlayer + QAudioOutput).
4. Automatic transition to the next track when the current song ends (Autoplay).
"""

import threading
import logging
from typing import List, Dict, Optional, Callable
from PyQt6.QtCore import QObject, pyqtSignal, QUrl
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
import yt_dlp
from ytmusicapi import YTMusic

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")


class TrackInfo:
    """Represents a music track with its metadata."""
    def __init__(self, video_id: str, title: str, artist: str, duration: str = "", thumbnail_url: str = ""):
        self.video_id = video_id
        self.title = title
        self.artist = artist
        self.duration = duration
        self.thumbnail_url = thumbnail_url
        self.stream_url: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "video_id": self.video_id,
            "title": self.title,
            "artist": self.artist,
            "duration": self.duration,
            "thumbnail_url": self.thumbnail_url,
        }


class AudioEngine(QObject):
    """
    Manages music playback, queue progression, and track resolving.
    Emits PyQt signals to communicate cleanly with the UI.
    """
    # Signals for UI updates
    track_loaded = pyqtSignal(object)          # Emits TrackInfo when a track begins loading/playing
    playback_state_changed = pyqtSignal(bool)   # True = playing, False = paused
    position_changed = pyqtSignal(int)          # Current playback position in ms
    duration_changed = pyqtSignal(int)          # Total duration in ms
    queue_updated = pyqtSignal(list)            # Emits list of TrackInfo in current queue
    error_occurred = pyqtSignal(str)           # Emits error messages if streaming fails
    buffering_status = pyqtSignal(bool)         # True when buffering/resolving

    # Internal signal for thread-safe player source setting
    _stream_ready = pyqtSignal(object, str, list)

    def __init__(self):
        super().__init__()
        # Initialize YouTube Music API client (Guest mode: zero login required, no Google blocks)
        try:
            self.ytmusic = YTMusic()
        except Exception as e:
            logging.warning(f"Error initializing YTMusic: {e}. Retrying without locale...")
            self.ytmusic = YTMusic()

        # Audio playback setup
        self.player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.85)  # 85% default volume

        # Queue state
        self.queue: List[TrackInfo] = []
        self.current_index: int = -1
        self.current_track: Optional[TrackInfo] = None
        self._is_changing_track = False

        # Connect internal thread-safe dispatcher
        self._stream_ready.connect(self._apply_stream_and_play)

        # Connect QMediaPlayer native signals
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)

        # Configure yt-dlp for direct audio stream resolution
        self.ydl_opts = {
            "format": "bestaudio/best",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "skip_download": True,
        }

    # -----------------------------
    # Search & Queue Generation
    # -----------------------------

    def search_tracks(self, query: str, limit: int = 15) -> List[TrackInfo]:
        """
        Searches YouTube Music for songs matching the query.
        Also supports direct YouTube URLs.
        """
        query = query.strip()
        if not query:
            return []

        # Check if query is a direct YouTube URL
        if "youtube.com/watch" in query or "youtu.be/" in query:
            try:
                with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                    info = ydl.extract_info(query, download=False)
                    v_id = info.get("id", "")
                    title = info.get("title", "YouTube Track")
                    artist = info.get("uploader", "YouTube")
                    duration = info.get("duration_string", "")
                    thumb = info.get("thumbnail", "")
                    return [TrackInfo(v_id, title, artist, duration, thumb)]
            except Exception as e:
                logging.error(f"Error resolving direct URL {query}: {e}")

        results = []
        try:
            raw_results = self.ytmusic.search(query, filter="songs", limit=limit)
            for item in raw_results:
                video_id = item.get("videoId")
                if not video_id:
                    continue

                title = item.get("title", "Unknown Title")
                artists_list = item.get("artists", [])
                artist = ", ".join(a.get("name", "") for a in artists_list if "name" in a) or "Unknown Artist"
                duration = item.get("duration", "")
                
                thumbnails = item.get("thumbnails", [])
                thumbnail_url = thumbnails[-1].get("url", "") if thumbnails else ""

                track = TrackInfo(
                    video_id=video_id,
                    title=title,
                    artist=artist,
                    duration=duration,
                    thumbnail_url=thumbnail_url
                )
                results.append(track)
        except Exception as e:
            logging.error(f"Search error for '{query}': {e}")

        return results

    def fetch_radio_queue(self, video_id: str) -> List[TrackInfo]:
        """
        Uses YouTube Music's 'Watch Playlist' algorithm to fetch the radio queue
        for the given track, ensuring continuous endless autoplay.
        """
        recommended_tracks = []
        try:
            watch_playlist = self.ytmusic.get_watch_playlist(videoId=video_id, limit=25)
            tracks_data = watch_playlist.get("tracks", [])
            for item in tracks_data:
                v_id = item.get("videoId")
                if not v_id or v_id == video_id:
                    continue  # Skip current track to prevent immediate duplicate

                title = item.get("title", "Unknown Title")
                artists = item.get("artists", [])
                artist = ", ".join(a.get("name", "") for a in artists if "name" in a) if isinstance(artists, list) else str(artists)
                length = item.get("length", "")
                
                thumbnails = item.get("thumbnail", [])
                thumb_url = ""
                if isinstance(thumbnails, list) and thumbnails:
                    thumb_url = thumbnails[-1].get("url", "")
                elif isinstance(thumbnails, dict):
                    thumb_url = thumbnails.get("url", "")

                track = TrackInfo(
                    video_id=v_id,
                    title=title,
                    artist=artist or "YouTube Music",
                    duration=length,
                    thumbnail_url=thumb_url
                )
                recommended_tracks.append(track)
        except Exception as e:
            logging.error(f"Error fetching radio queue for {video_id}: {e}")

        return recommended_tracks

    # -----------------------------
    # Stream Extraction
    # -----------------------------

    def resolve_stream_url(self, video_id: str) -> Optional[str]:
        """
        Extracts the direct live HTTPS audio stream URL for a YouTube video.
        """
        video_url = f"https://www.youtube.com/watch?v={video_id}"
        try:
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=False)
                if "url" in info:
                    return info["url"]
                formats = info.get("formats", [])
                for f in reversed(formats):
                    if f.get("acodec") != "none" and f.get("url"):
                        return f["url"]
        except Exception as e:
            logging.error(f"Error extracting stream URL for {video_id}: {e}")
            self.error_occurred.emit(f"Could not load audio for track: {e}")
        return None

    # -----------------------------
    # Playback Controls
    # -----------------------------

    def play_track(self, track: TrackInfo, populate_radio: bool = True):
        """
        Initiates playback of a specific track. Runs resolution in a background thread.
        """
        self._is_changing_track = True
        self.current_track = track
        self.buffering_status.emit(True)
        self.track_loaded.emit(track)

        def _worker():
            try:
                # 1. Resolve direct audio stream URL
                stream_url = self.resolve_stream_url(track.video_id)
                if not stream_url:
                    self.buffering_status.emit(False)
                    self._is_changing_track = False
                    return

                # 2. Fetch radio recommendations if requested
                radio_tracks = []
                if populate_radio:
                    radio_tracks = self.fetch_radio_queue(track.video_id)

                # 3. Safely emit back to main thread
                self._stream_ready.emit(track, stream_url, radio_tracks)

            except Exception as ex:
                logging.error(f"Worker playback error: {ex}")
                self.buffering_status.emit(False)
                self._is_changing_track = False
                self.error_occurred.emit(str(ex))

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def _apply_stream_and_play(self, track: TrackInfo, stream_url: str, radio_tracks: list):
        """Executes strictly on the main Qt GUI thread."""
        try:
            track.stream_url = stream_url
            self.player.setSource(QUrl(stream_url))
            self.player.play()
            self.buffering_status.emit(False)
            self._is_changing_track = False

            if radio_tracks:
                self.queue = [track] + radio_tracks
                self.current_index = 0
                self.queue_updated.emit(self.queue)
        except Exception as e:
            logging.error(f"Error applying stream on main thread: {e}")
            self.buffering_status.emit(False)
            self._is_changing_track = False

    def toggle_play_pause(self):
        """Toggles between playing and paused states."""
        state = self.player.playbackState()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self.player.play()
        elif state == QMediaPlayer.PlaybackState.StoppedState:
            if self.current_track:
                self.play_track(self.current_track, populate_radio=False)
            elif self.queue:
                self.play_index(0)

    def play_next(self):
        """Advances to the next track in the queue."""
        if not self.queue:
            return
        if self.current_index + 1 < len(self.queue):
            self.current_index += 1
            next_track = self.queue[self.current_index]
            self.play_track(next_track, populate_radio=False)
        else:
            # If queue reached the end, fetch more radio tracks from the last track
            last_track = self.queue[-1]
            more_tracks = self.fetch_radio_queue(last_track.video_id)
            if more_tracks:
                self.queue.extend(more_tracks)
                self.queue_updated.emit(self.queue)
                self.current_index += 1
                self.play_track(self.queue[self.current_index], populate_radio=False)

    def play_previous(self):
        """Plays the previous track or restarts the current track if > 3s in."""
        if self.player.position() > 3000:
            self.player.setPosition(0)
            return

        if self.current_index > 0:
            self.current_index -= 1
            prev_track = self.queue[self.current_index]
            self.play_track(prev_track, populate_radio=False)
        else:
            self.player.setPosition(0)

    def play_index(self, index: int):
        """Plays a track at a specific index in the queue."""
        if 0 <= index < len(self.queue):
            self.current_index = index
            self.play_track(self.queue[index], populate_radio=False)

    def seek(self, position_ms: int):
        """Seeks to a position in milliseconds."""
        self.player.setPosition(position_ms)

    def set_volume(self, volume_percent: int):
        """Sets volume from 0 to 100."""
        clamped = max(0, min(100, volume_percent))
        self.audio_output.setVolume(clamped / 100.0)

    def get_volume(self) -> int:
        return int(self.audio_output.volume() * 100)

    # -----------------------------
    # Internal Signal Handlers
    # -----------------------------

    def _on_position_changed(self, pos_ms: int):
        self.position_changed.emit(pos_ms)

    def _on_duration_changed(self, dur_ms: int):
        self.duration_changed.emit(dur_ms)

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState):
        is_playing = (state == QMediaPlayer.PlaybackState.PlayingState)
        self.playback_state_changed.emit(is_playing)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus):
        # When media finishes, seamlessly trigger the next track (Continuous Autoplay)
        if status == QMediaPlayer.MediaStatus.EndOfMedia and not self._is_changing_track:
            logging.info("Track finished naturally. Autoplaying next song...")
            self.play_next()
