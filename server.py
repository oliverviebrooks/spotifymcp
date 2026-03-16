"""
Spotify MCP Server

Exposes Spotify controls as MCP tools so any compatible AI agent
(Claude, OpenAI, etc.) can control Spotify playback, search the catalog,
manage playlists, and more.

Setup:
    1. Create a Spotify app at https://developer.spotify.com/dashboard
    2. Add http://localhost:8888/callback as a Redirect URI in the app settings
    3. Copy .env.example to .env and fill in your credentials
    4. Run: spotify-auth    (one-time OAuth login)
    5. Run: spotify-mcp     (starts the MCP server)
"""

import os
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import TransportSecuritySettings

from spotify_client import SpotifyAuth, SpotifyClient

load_dotenv()

_allowed_hosts = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]

mcp = FastMCP(
    "Spotify",
    host=os.environ.get("MCP_HOST", "0.0.0.0"),
    port=int(os.environ.get("MCP_PORT", "8080")),
    transport_security=TransportSecuritySettings(
        allowed_hosts=["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "host.docker.internal", "host.docker.internal:*"] + _allowed_hosts,
    ),
)

# ── Client singleton ─────────────────────────────────────────────────────────

_client: Optional[SpotifyClient] = None


def get_client() -> SpotifyClient:
    global _client
    if _client is None:
        client_id = os.environ.get("SPOTIFY_CLIENT_ID")
        client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
        redirect_uri = os.environ.get(
            "SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback"
        )
        token_path = os.environ.get("SPOTIFY_TOKEN_PATH")

        if not client_id or not client_secret:
            raise RuntimeError(
                "SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET must be set. "
                "Copy .env.example to .env and fill in your credentials."
            )

        auth = SpotifyAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            token_path=token_path,
        )
        _client = SpotifyClient(auth)
    return _client


# ── Helpers ──────────────────────────────────────────────────────────────────


def _format_track(track: dict) -> dict:
    """Flatten a Spotify track object to the fields an agent cares about."""
    if not track:
        return {}
    artists = ", ".join(a["name"] for a in track.get("artists", []))
    album = track.get("album", {})
    return {
        "id": track.get("id"),
        "uri": track.get("uri"),
        "name": track.get("name"),
        "artists": artists,
        "album": album.get("name"),
        "duration_ms": track.get("duration_ms"),
        "popularity": track.get("popularity"),
        "explicit": track.get("explicit"),
        "external_url": track.get("external_urls", {}).get("spotify"),
        "preview_url": track.get("preview_url"),
    }


def _format_artist(artist: dict) -> dict:
    return {
        "id": artist.get("id"),
        "uri": artist.get("uri"),
        "name": artist.get("name"),
        "genres": artist.get("genres", []),
        "popularity": artist.get("popularity"),
        "followers": artist.get("followers", {}).get("total"),
        "external_url": artist.get("external_urls", {}).get("spotify"),
    }


def _format_album(album: dict) -> dict:
    artists = ", ".join(a["name"] for a in album.get("artists", []))
    return {
        "id": album.get("id"),
        "uri": album.get("uri"),
        "name": album.get("name"),
        "artists": artists,
        "release_date": album.get("release_date"),
        "total_tracks": album.get("total_tracks"),
        "album_type": album.get("album_type"),
        "external_url": album.get("external_urls", {}).get("spotify"),
    }


def _format_playlist(pl: dict) -> dict:
    return {
        "id": pl.get("id"),
        "uri": pl.get("uri"),
        "name": pl.get("name"),
        "owner": pl.get("owner", {}).get("display_name"),
        "description": pl.get("description"),
        "total_tracks": pl.get("tracks", {}).get("total"),
        "public": pl.get("public"),
        "external_url": pl.get("external_urls", {}).get("spotify"),
    }


# ── Playback tools ───────────────────────────────────────────────────────────


@mcp.tool()
def get_currently_playing() -> dict:
    """
    Get the currently playing track or episode, including playback state
    (is_playing, progress_ms, shuffle, repeat, device).
    Returns {"status": "nothing_playing"} if nothing is active.
    """
    client = get_client()
    data = client.get_currently_playing()
    if not data or not data.get("item"):
        return {"status": "nothing_playing"}

    item = data["item"]
    result = {
        "is_playing": data.get("is_playing"),
        "progress_ms": data.get("progress_ms"),
        "type": data.get("currently_playing_type"),
    }

    if data.get("currently_playing_type") == "track":
        result["track"] = _format_track(item)
    else:
        result["item"] = {"name": item.get("name"), "uri": item.get("uri")}

    return result


@mcp.tool()
def get_playback_state() -> dict:
    """
    Get full playback state: device, volume, shuffle, repeat mode,
    currently playing item, and progress.
    """
    client = get_client()
    data = client.get_playback_state()
    if not data:
        return {"status": "no_active_device"}

    device = data.get("device", {})
    result = {
        "is_playing": data.get("is_playing"),
        "progress_ms": data.get("progress_ms"),
        "shuffle_state": data.get("shuffle_state"),
        "repeat_state": data.get("repeat_state"),
        "device": {
            "id": device.get("id"),
            "name": device.get("name"),
            "type": device.get("type"),
            "volume_percent": device.get("volume_percent"),
            "is_active": device.get("is_active"),
        },
    }

    item = data.get("item")
    if item and data.get("currently_playing_type") == "track":
        result["track"] = _format_track(item)

    return result


@mcp.tool()
def pause() -> dict:
    """Pause playback on the active device."""
    get_client().pause()
    return {"status": "paused"}


@mcp.tool()
def resume() -> dict:
    """
    Resume playback on the active device.
    Requires something to have been playing previously in this session.
    If nothing is queued, use play_uri instead.
    """
    from spotify_client import SpotifyAPIError
    try:
        get_client().play()
        return {"status": "playing"}
    except SpotifyAPIError as e:
        if e.status_code == 404:
            return {
                "error": "No active playback context. Nothing is queued to resume. "
                         "Use play_uri to start playing something."
            }
        raise


@mcp.tool()
def play_uri(
    uri: str,
    offset_position: Optional[int] = None,
    position_ms: Optional[int] = None,
    device_id: Optional[str] = None,
) -> dict:
    """
    Start playing a Spotify URI (track, album, artist, or playlist).

    Args:
        uri: Spotify URI, e.g. "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"
             or "spotify:album:..." or "spotify:playlist:..."
        offset_position: For albums/playlists, which track index to start at (0-based).
        position_ms: Start position within the track in milliseconds.
        device_id: Target device ID (from get_devices). Defaults to active device.

    Examples:
        play_uri("spotify:track:4iV5W9uYEdYUVa79Axb7Rh")
        play_uri("spotify:album:1ATL5GLyefJaxhQzSPVrLX", offset_position=3)
    """
    item_type = uri.split(":")[1] if ":" in uri else "unknown"

    # Tracks and episodes use uris[], everything else uses context_uri
    if item_type in ("track", "episode"):
        get_client().play(uris=[uri], position_ms=position_ms, device_id=device_id)
    else:
        offset = {"position": offset_position} if offset_position is not None else None
        get_client().play(
            context_uri=uri,
            offset=offset,
            position_ms=position_ms,
            device_id=device_id,
        )

    return {"status": "playing", "uri": uri}


@mcp.tool()
def next_track(device_id: Optional[str] = None) -> dict:
    """Skip to the next track."""
    get_client().next_track(device_id=device_id)
    return {"status": "skipped_to_next"}


@mcp.tool()
def previous_track(device_id: Optional[str] = None) -> dict:
    """Go back to the previous track."""
    get_client().previous_track(device_id=device_id)
    return {"status": "went_to_previous"}


@mcp.tool()
def seek(position_ms: int, device_id: Optional[str] = None) -> dict:
    """
    Seek to a position in the current track.

    Args:
        position_ms: Position in milliseconds. E.g. 30000 = 30 seconds.
    """
    get_client().seek(position_ms=position_ms, device_id=device_id)
    return {"status": "seeked", "position_ms": position_ms}


@mcp.tool()
def set_volume(volume_percent: int, device_id: Optional[str] = None) -> dict:
    """
    Set playback volume.

    Args:
        volume_percent: Volume level 0–100.
    """
    volume_percent = max(0, min(100, volume_percent))
    get_client().set_volume(volume_percent=volume_percent, device_id=device_id)
    return {"status": "volume_set", "volume_percent": volume_percent}


@mcp.tool()
def set_shuffle(state: bool, device_id: Optional[str] = None) -> dict:
    """
    Toggle shuffle on or off.

    Args:
        state: True to enable shuffle, False to disable.
    """
    get_client().set_shuffle(state=state, device_id=device_id)
    return {"status": "shuffle_set", "shuffle": state}


@mcp.tool()
def set_repeat(mode: str, device_id: Optional[str] = None) -> dict:
    """
    Set repeat mode.

    Args:
        mode: "off" | "track" (repeat current track) | "context" (repeat playlist/album)
    """
    if mode not in ("off", "track", "context"):
        return {"error": "mode must be 'off', 'track', or 'context'"}
    get_client().set_repeat(state=mode, device_id=device_id)
    return {"status": "repeat_set", "mode": mode}


@mcp.tool()
def add_to_queue(uri: str, device_id: Optional[str] = None) -> dict:
    """
    Add a track or episode to the playback queue.

    Args:
        uri: Spotify URI of the track or episode, e.g. "spotify:track:..."
    """
    get_client().add_to_queue(uri=uri, device_id=device_id)
    return {"status": "added_to_queue", "uri": uri}


@mcp.tool()
def get_queue() -> dict:
    """Get the current playback queue (currently playing + up next)."""
    client = get_client()
    data = client.get_queue()
    if not data:
        return {"queue": []}

    result: dict = {}
    if data.get("currently_playing"):
        result["currently_playing"] = _format_track(data["currently_playing"])
    result["queue"] = [_format_track(t) for t in data.get("queue", [])[:20]]
    return result


@mcp.tool()
def get_devices() -> list:
    """List all available Spotify devices (speakers, phones, computers, etc.)."""
    client = get_client()
    data = client.get_devices()
    devices = (data or {}).get("devices", [])
    return [
        {
            "id": d.get("id"),
            "name": d.get("name"),
            "type": d.get("type"),
            "is_active": d.get("is_active"),
            "volume_percent": d.get("volume_percent"),
            "is_private_session": d.get("is_private_session"),
            "is_restricted": d.get("is_restricted"),
        }
        for d in devices
    ]


@mcp.tool()
def activate_device(device_name: str, start_playing: bool = True) -> dict:
    """
    Activate a Spotify device by name so it becomes the active player.
    Does a case-insensitive partial match, so "desktop" matches "My Desktop".

    Args:
        device_name: Full or partial device name to search for.
        start_playing: If True (default), resume playback immediately after activating.
    """
    client = get_client()
    data = client.get_devices()
    devices = (data or {}).get("devices", [])

    matches = [d for d in devices if device_name.lower() in d.get("name", "").lower()]
    if not matches:
        available = [d["name"] for d in devices]
        return {"error": f"No device matching '{device_name}'. Available: {available}"}

    device = matches[0]
    client.transfer_playback(device_id=device["id"], play=start_playing)
    return {
        "status": "activated",
        "device": device.get("name"),
        "playing": start_playing,
    }


@mcp.tool()
def transfer_playback(device_id: str, start_playing: bool = False) -> dict:
    """
    Transfer playback to a different device.

    Args:
        device_id: Target device ID (get IDs from get_devices).
        start_playing: If True, start playing immediately after transfer.
    """
    get_client().transfer_playback(device_id=device_id, play=start_playing)
    return {"status": "transferred", "device_id": device_id}


@mcp.tool()
def get_recently_played(limit: int = 20) -> list:
    """
    Get recently played tracks.

    Args:
        limit: Number of tracks to return (max 50).
    """
    client = get_client()
    data = client.get_recently_played(limit=min(limit, 50))
    items = (data or {}).get("items", [])
    return [
        {
            "played_at": item.get("played_at"),
            "track": _format_track(item["track"]),
            "context_type": item.get("context", {}).get("type") if item.get("context") else None,
        }
        for item in items
    ]


# ── Search tools ─────────────────────────────────────────────────────────────


@mcp.tool()
def search(
    query: str,
    types: Optional[list[str]] = None,
    limit: int = 10,
    market: Optional[str] = None,
) -> dict:
    """
    Search the Spotify catalog.

    Args:
        query: Search query. Supports field filters:
               "artist:Radiohead", "album:OK Computer", "year:1997",
               "genre:rock", or free text like "dark side of the moon".
        types: Item types to search. Any subset of:
               ["track", "album", "artist", "playlist"]
               Defaults to all four.
        limit: Results per type, 1–50 (default 10).
        market: ISO country code to filter by market availability, e.g. "US".

    Returns a dict with keys for each type: tracks, albums, artists, playlists.
    """
    client = get_client()
    types = types or ["track", "album", "artist", "playlist"]
    data = client.search(query=query, types=types, limit=min(limit, 50), market=market)
    if not data:
        return {}

    result: dict = {}
    if "tracks" in data:
        result["tracks"] = [_format_track(t) for t in data["tracks"]["items"]]
    if "albums" in data:
        result["albums"] = [_format_album(a) for a in data["albums"]["items"]]
    if "artists" in data:
        result["artists"] = [_format_artist(a) for a in data["artists"]["items"]]
    if "playlists" in data:
        result["playlists"] = [
            _format_playlist(p) for p in data["playlists"]["items"] if p
        ]
    return result


# ── Track tools ──────────────────────────────────────────────────────────────


@mcp.tool()
def get_track(track_id: str) -> dict:
    """
    Get details for a specific track by its Spotify ID.

    Args:
        track_id: Spotify track ID (not URI), e.g. "4iV5W9uYEdYUVa79Axb7Rh"
    """
    data = get_client().get_track(track_id)
    return _format_track(data) if data else {"error": "track not found"}


@mcp.tool()
def get_track_audio_features(track_id: str) -> dict:
    """
    Get audio analysis features for a track: danceability, energy, key,
    loudness, mode, speechiness, acousticness, instrumentalness, liveness,
    valence, tempo, duration_ms, time_signature.

    Args:
        track_id: Spotify track ID, e.g. "4iV5W9uYEdYUVa79Axb7Rh"
    """
    data = get_client().get_track_audio_features(track_id)
    if not data:
        return {"error": "not found"}
    # Return only the useful numeric features
    keys = [
        "danceability", "energy", "key", "loudness", "mode",
        "speechiness", "acousticness", "instrumentalness",
        "liveness", "valence", "tempo", "duration_ms", "time_signature",
    ]
    return {k: data[k] for k in keys if k in data}


@mcp.tool()
def get_recommendations(
    seed_tracks: Optional[list[str]] = None,
    seed_artists: Optional[list[str]] = None,
    seed_genres: Optional[list[str]] = None,
    limit: int = 20,
    target_energy: Optional[float] = None,
    target_valence: Optional[float] = None,
    target_tempo: Optional[float] = None,
    target_danceability: Optional[float] = None,
) -> list:
    """
    Get track recommendations based on seeds. Up to 5 seeds total across all types.

    Args:
        seed_tracks: List of track IDs to seed from.
        seed_artists: List of artist IDs to seed from.
        seed_genres: List of genre names (get valid names from get_available_genres).
        limit: Number of recommendations (max 100).
        target_energy: Target energy 0.0–1.0.
        target_valence: Target positivity/happiness 0.0–1.0.
        target_tempo: Target BPM.
        target_danceability: Target danceability 0.0–1.0.
    """
    kwargs = {}
    if target_energy is not None:
        kwargs["target_energy"] = target_energy
    if target_valence is not None:
        kwargs["target_valence"] = target_valence
    if target_tempo is not None:
        kwargs["target_tempo"] = target_tempo
    if target_danceability is not None:
        kwargs["target_danceability"] = target_danceability

    data = get_client().get_recommendations(
        seed_tracks=seed_tracks,
        seed_artists=seed_artists,
        seed_genres=seed_genres,
        limit=min(limit, 100),
        **kwargs,
    )
    tracks = (data or {}).get("tracks", [])
    return [_format_track(t) for t in tracks]


# ── Album tools ──────────────────────────────────────────────────────────────


@mcp.tool()
def get_album(album_id: str) -> dict:
    """
    Get album details by Spotify album ID.

    Args:
        album_id: Spotify album ID, e.g. "1ATL5GLyefJaxhQzSPVrLX"
    """
    data = get_client().get_album(album_id)
    if not data:
        return {"error": "album not found"}
    result = _format_album(data)
    result["tracks"] = [
        {
            "track_number": t.get("track_number"),
            "id": t.get("id"),
            "uri": t.get("uri"),
            "name": t.get("name"),
            "duration_ms": t.get("duration_ms"),
            "artists": ", ".join(a["name"] for a in t.get("artists", [])),
        }
        for t in data.get("tracks", {}).get("items", [])
    ]
    return result


# ── Artist tools ─────────────────────────────────────────────────────────────


@mcp.tool()
def get_artist(artist_id: str) -> dict:
    """
    Get artist details by Spotify artist ID.

    Args:
        artist_id: Spotify artist ID, e.g. "4Z8W4fKeB5YxbusRsdQVPb"
    """
    data = get_client().get_artist(artist_id)
    return _format_artist(data) if data else {"error": "artist not found"}


@mcp.tool()
def get_artist_top_tracks(artist_id: str, market: str = "US") -> list:
    """
    Get an artist's top tracks.

    Args:
        artist_id: Spotify artist ID.
        market: ISO country code for track availability (default "US").
    """
    data = get_client().get_artist_top_tracks(artist_id, market=market)
    tracks = (data or {}).get("tracks", [])
    return [_format_track(t) for t in tracks]


@mcp.tool()
def get_artist_albums(
    artist_id: str,
    include_groups: Optional[list[str]] = None,
    limit: int = 20,
) -> list:
    """
    Get an artist's albums.

    Args:
        artist_id: Spotify artist ID.
        include_groups: Filter by type. Any subset of:
                        ["album", "single", "appears_on", "compilation"]
                        Defaults to all.
        limit: Number of results (max 50).
    """
    data = get_client().get_artist_albums(
        artist_id, include_groups=include_groups, limit=min(limit, 50)
    )
    items = (data or {}).get("items", [])
    return [_format_album(a) for a in items]


@mcp.tool()
def get_related_artists(artist_id: str) -> list:
    """
    Get artists similar to a given artist.

    Args:
        artist_id: Spotify artist ID.
    """
    data = get_client().get_related_artists(artist_id)
    artists = (data or {}).get("artists", [])
    return [_format_artist(a) for a in artists]


# ── Playlist tools ───────────────────────────────────────────────────────────


@mcp.tool()
def get_my_playlists(limit: int = 50) -> list:
    """Get the current user's playlists (owned and followed)."""
    data = get_client().get_my_playlists(limit=min(limit, 50))
    items = (data or {}).get("items", [])
    return [_format_playlist(p) for p in items if p]


@mcp.tool()
def get_playlist(playlist_id: str) -> dict:
    """
    Get playlist details and first page of tracks.

    Args:
        playlist_id: Spotify playlist ID.
    """
    client = get_client()
    data = client.get_playlist(playlist_id)
    if not data:
        return {"error": "playlist not found"}

    result = _format_playlist(data)
    tracks_data = data.get("tracks", {}).get("items", [])
    result["tracks"] = [
        _format_track(item["track"])
        for item in tracks_data
        if item and item.get("track")
    ]
    return result


@mcp.tool()
def get_playlist_tracks(
    playlist_id: str, limit: int = 50, offset: int = 0
) -> list:
    """
    Get tracks in a playlist with pagination.

    Args:
        playlist_id: Spotify playlist ID.
        limit: Number of tracks to return (max 50).
        offset: Pagination offset.
    """
    data = get_client().get_playlist_tracks(
        playlist_id, limit=min(limit, 50), offset=offset
    )
    items = (data or {}).get("items", [])
    return [
        _format_track(item["track"])
        for item in items
        if item and item.get("track")
    ]


@mcp.tool()
def create_playlist(
    name: str,
    description: str = "",
    public: bool = True,
) -> dict:
    """
    Create a new playlist for the current user.

    Args:
        name: Playlist name.
        description: Optional playlist description.
        public: Whether the playlist is public (default True).
    """
    data = get_client().create_playlist(
        name=name, description=description, public=public
    )
    return _format_playlist(data) if data else {"error": "failed to create playlist"}


@mcp.tool()
def add_tracks_to_playlist(
    playlist_id: str,
    track_uris: list[str],
    position: Optional[int] = None,
) -> dict:
    """
    Add tracks to a playlist.

    Args:
        playlist_id: Spotify playlist ID.
        track_uris: List of Spotify track URIs, e.g. ["spotify:track:..."]
        position: Insert at this position (0-based). Appends if not specified.
    """
    data = get_client().add_tracks_to_playlist(
        playlist_id, uris=track_uris, position=position
    )
    return {"status": "tracks_added", "snapshot_id": (data or {}).get("snapshot_id")}


@mcp.tool()
def remove_tracks_from_playlist(
    playlist_id: str, track_uris: list[str]
) -> dict:
    """
    Remove tracks from a playlist.

    Args:
        playlist_id: Spotify playlist ID.
        track_uris: List of Spotify track URIs to remove.
    """
    data = get_client().remove_tracks_from_playlist(playlist_id, uris=track_uris)
    return {
        "status": "tracks_removed",
        "snapshot_id": (data or {}).get("snapshot_id"),
    }


@mcp.tool()
def follow_playlist(playlist_id: str) -> dict:
    """Follow (save) a playlist to your library."""
    get_client().follow_playlist(playlist_id)
    return {"status": "followed", "playlist_id": playlist_id}


@mcp.tool()
def unfollow_playlist(playlist_id: str) -> dict:
    """Unfollow (remove) a playlist from your library."""
    get_client().unfollow_playlist(playlist_id)
    return {"status": "unfollowed", "playlist_id": playlist_id}


# ── Library tools ────────────────────────────────────────────────────────────


@mcp.tool()
def get_saved_tracks(limit: int = 50, offset: int = 0) -> list:
    """
    Get the user's liked/saved tracks.

    Args:
        limit: Number of tracks (max 50).
        offset: Pagination offset.
    """
    data = get_client().get_saved_tracks(limit=min(limit, 50), offset=offset)
    items = (data or {}).get("items", [])
    return [
        {"added_at": item.get("added_at"), **_format_track(item["track"])}
        for item in items
        if item and item.get("track")
    ]


@mcp.tool()
def save_tracks(track_ids: list[str]) -> dict:
    """
    Like/save tracks to your library.

    Args:
        track_ids: List of Spotify track IDs (not URIs).
    """
    get_client().save_tracks(track_ids)
    return {"status": "saved", "count": len(track_ids)}


@mcp.tool()
def remove_saved_tracks(track_ids: list[str]) -> dict:
    """
    Remove tracks from your liked/saved library.

    Args:
        track_ids: List of Spotify track IDs.
    """
    get_client().remove_saved_tracks(track_ids)
    return {"status": "removed", "count": len(track_ids)}


@mcp.tool()
def get_saved_albums(limit: int = 50, offset: int = 0) -> list:
    """Get albums saved to your library."""
    data = get_client().get_saved_albums(limit=min(limit, 50), offset=offset)
    items = (data or {}).get("items", [])
    return [
        {"added_at": item.get("added_at"), **_format_album(item["album"])}
        for item in items
        if item and item.get("album")
    ]


@mcp.tool()
def save_albums(album_ids: list[str]) -> dict:
    """Save albums to your library."""
    get_client().save_albums(album_ids)
    return {"status": "saved", "count": len(album_ids)}


@mcp.tool()
def remove_saved_albums(album_ids: list[str]) -> dict:
    """Remove albums from your library."""
    get_client().remove_saved_albums(album_ids)
    return {"status": "removed", "count": len(album_ids)}


# ── User / Discovery tools ───────────────────────────────────────────────────


@mcp.tool()
def get_current_user() -> dict:
    """Get the current user's Spotify profile."""
    data = get_client().get_current_user()
    if not data:
        return {"error": "could not fetch profile"}
    return {
        "id": data.get("id"),
        "display_name": data.get("display_name"),
        "email": data.get("email"),
        "country": data.get("country"),
        "product": data.get("product"),
        "followers": data.get("followers", {}).get("total"),
        "external_url": data.get("external_urls", {}).get("spotify"),
    }


@mcp.tool()
def get_top_tracks(
    time_range: str = "medium_term", limit: int = 20
) -> list:
    """
    Get the user's top tracks.

    Args:
        time_range: "short_term" (last 4 weeks), "medium_term" (last 6 months),
                    or "long_term" (all time). Default: "medium_term".
        limit: Number of results (max 50).
    """
    data = get_client().get_top_tracks(time_range=time_range, limit=min(limit, 50))
    return [_format_track(t) for t in (data or {}).get("items", [])]


@mcp.tool()
def get_top_artists(
    time_range: str = "medium_term", limit: int = 20
) -> list:
    """
    Get the user's top artists.

    Args:
        time_range: "short_term" (last 4 weeks), "medium_term" (last 6 months),
                    or "long_term" (all time). Default: "medium_term".
        limit: Number of results (max 50).
    """
    data = get_client().get_top_artists(time_range=time_range, limit=min(limit, 50))
    return [_format_artist(a) for a in (data or {}).get("items", [])]


@mcp.tool()
def get_followed_artists() -> list:
    """Get artists the current user follows."""
    data = get_client().get_followed_artists()
    artists = (data or {}).get("artists", {}).get("items", [])
    return [_format_artist(a) for a in artists]


@mcp.tool()
def follow_artist(artist_id: str) -> dict:
    """Follow an artist."""
    get_client().follow_artist(artist_id)
    return {"status": "following", "artist_id": artist_id}


@mcp.tool()
def unfollow_artist(artist_id: str) -> dict:
    """Unfollow an artist."""
    get_client().unfollow_artist(artist_id)
    return {"status": "unfollowed", "artist_id": artist_id}


@mcp.tool()
def get_new_releases(limit: int = 20, country: Optional[str] = None) -> list:
    """
    Get new album releases on Spotify.

    Args:
        limit: Number of results (max 50).
        country: ISO country code to filter releases, e.g. "US".
    """
    data = get_client().get_new_releases(limit=min(limit, 50), country=country)
    albums = (data or {}).get("albums", {}).get("items", [])
    return [_format_album(a) for a in albums]


@mcp.tool()
def get_featured_playlists(limit: int = 20, country: Optional[str] = None) -> list:
    """
    Get Spotify's featured playlists (editor picks, mood playlists, etc.).

    Args:
        limit: Number of results (max 50).
        country: ISO country code, e.g. "US".
    """
    data = get_client().get_featured_playlists(limit=min(limit, 50), country=country)
    playlists = (data or {}).get("playlists", {}).get("items", [])
    return [_format_playlist(p) for p in playlists if p]


@mcp.tool()
def get_available_genres() -> list:
    """Get the list of genre seeds available for recommendations."""
    data = get_client().get_available_genre_seeds()
    return (data or {}).get("genres", [])


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Spotify MCP Server")
    parser.add_argument(
        "--http",
        action="store_true",
        help="Run as Streamable HTTP server (for Open WebUI / browser clients)",
    )
    args = parser.parse_args()

    if args.http:
        mcp.run(transport="streamable-http")
    else:
        mcp.run()  # stdio (default, for Claude Desktop etc.)


if __name__ == "__main__":
    main()
