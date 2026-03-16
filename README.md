# spotify-mcp

A Spotify MCP server that exposes Spotify controls as tools for any compatible AI agent. Built with a standalone `spotify_client` package so the API layer can be reused independently.

## Architecture

```
spotify_mcp/
├── spotify_client/     # Standalone Spotify API client (reusable)
│   ├── auth.py         # OAuth2 PKCE authentication
│   └── client.py       # Full Spotify API wrapper
├── server.py           # MCP server (FastMCP over Streamable HTTP)
├── authenticate.py     # One-time OAuth CLI
└── mcp_call.py         # CLI tool for testing tools directly
```

## Setup

### 1. Create a Spotify App

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
2. Create an app
3. Under **Edit Settings**, add a Redirect URI: `http://127.0.0.1:8888/callback`

### 2. Configure credentials

```bash
cp .env.example .env
```

Edit `.env`:
```
SPOTIFY_CLIENT_ID=your_client_id
SPOTIFY_CLIENT_SECRET=your_client_secret
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

### 3. Install dependencies

```bash
pip install -e .
```

### 4. Authenticate (one-time)

```bash
python3 authenticate.py
```

This opens a browser, logs you into Spotify, and saves tokens to `~/.spotify_tokens.json`.

### 5. Start the server

```bash
python3 server.py --http
```

Options:
```
MCP_HOST=0.0.0.0   # bind address (default: 0.0.0.0)
MCP_PORT=9000      # port (default: 8080)
MCP_ALLOWED_HOSTS= # comma-separated extra allowed Host headers
```

Example:
```bash
MCP_PORT=9000 python3 server.py --http
```

## Connecting to an AI client

| Setting | Value |
|---|---|
| Type | `MCP (Streamable HTTP)` |
| URL | `http://127.0.0.1:8080/mcp` |

If connecting from Docker: `http://host.docker.internal:8080/mcp`

## Testing tools directly

Use `mcp_call.py` to call any tool without an AI client:

```bash
# Check what's playing
python3 mcp_call.py get_currently_playing

# Playback control
python3 mcp_call.py resume
python3 mcp_call.py pause
python3 mcp_call.py next_track
python3 mcp_call.py previous_track
python3 mcp_call.py set_volume volume=60

# List available devices
python3 mcp_call.py get_devices

# Search
python3 mcp_call.py search query="Radiohead" types='["artist","album"]' limit=5

# Play a URI
python3 mcp_call.py play_uri uri="spotify:artist:4Z8W4fKeB5YxbusRsdQVPb"
```

## Available Tools

### Playback
| Tool | Description |
|---|---|
| `get_currently_playing` | Current track, progress, shuffle/repeat state |
| `get_playback_state` | Full playback state |
| `resume` | Resume playback |
| `pause` | Pause playback |
| `next_track` | Skip to next |
| `previous_track` | Skip to previous |
| `set_volume` | Set volume (0–100) |
| `set_shuffle` | Toggle shuffle |
| `set_repeat` | Set repeat mode (track/context/off) |
| `seek` | Seek to position |
| `play_uri` | Play a Spotify URI (track, album, artist, playlist) |
| `get_devices` | List available devices |
| `transfer_playback` | Transfer playback to a device |
| `activate_device` | Activate a device by name |
| `add_to_queue` | Add a track to the queue |
| `get_queue` | View the current queue |
| `get_recently_played` | Recently played tracks |

### Search & Catalog
| Tool | Description |
|---|---|
| `search` | Search tracks, albums, artists, playlists |
| `get_track` | Track details |
| `get_album` | Album details and tracks |
| `get_artist` | Artist details |
| `get_artist_top_tracks` | Artist's top tracks |
| `get_artist_albums` | Artist's albums |
| `get_related_artists` | Related artists |
| `get_recommendations` | Recommendations by seed tracks/artists/genres |
| `get_available_genres` | Available genre seeds |

### Library & Playlists
| Tool | Description |
|---|---|
| `get_my_playlists` | Your playlists |
| `get_playlist` | Playlist details |
| `create_playlist` | Create a new playlist |
| `add_tracks_to_playlist` | Add tracks to a playlist |
| `get_saved_tracks` | Your liked songs |
| `save_tracks` | Like tracks |
| `get_saved_albums` | Your saved albums |
| `get_top_tracks` | Your top tracks |
| `get_top_artists` | Your top artists |
| `get_followed_artists` | Artists you follow |
| `get_new_releases` | New releases |
| `get_featured_playlists` | Featured playlists |

## Using `spotify_client` in other projects

The `spotify_client` package is independent of the MCP server:

```python
from spotify_client import SpotifyAuth, SpotifyClient

auth = SpotifyAuth(
    client_id="...",
    client_secret="...",
    redirect_uri="http://127.0.0.1:8888/callback",
)
client = SpotifyClient(auth)

print(client.get_currently_playing())
client.pause()
client.set_volume(50)
```
