"""
One-time Spotify OAuth2 authentication script.

Run this once to log in and save tokens to disk (~/.spotify_tokens.json).
After that, the MCP server will auto-refresh tokens as needed.

Usage:
    python authenticate.py
    # or, if installed:
    spotify-auth
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

from spotify_client import SpotifyAuth

load_dotenv()


def main():
    client_id = os.environ.get("SPOTIFY_CLIENT_ID")
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
    redirect_uri = os.environ.get(
        "SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback"
    )
    token_path = os.environ.get("SPOTIFY_TOKEN_PATH")

    if not client_id or not client_secret:
        print("Error: SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET must be set.")
        print("Copy .env.example to .env and fill in your credentials.")
        sys.exit(1)

    auth = SpotifyAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        token_path=token_path,
    )

    if auth.is_authenticated():
        print("Already authenticated. Testing token refresh...")
        try:
            token = auth.get_access_token()
            print(f"Token valid. Access token starts with: {token[:20]}...")
            answer = input("Re-authenticate anyway? [y/N] ").strip().lower()
            if answer != "y":
                print("Done.")
                return
        except Exception as e:
            print(f"Token refresh failed ({e}), re-authenticating...")

    auth.authenticate()
    print("\nSuccess! You can now start the MCP server:")
    print("  python server.py")
    print("  # or: spotify-mcp")


if __name__ == "__main__":
    main()
