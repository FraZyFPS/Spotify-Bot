"""Run on your own PC, once, to get a SPOTIFY_REFRESH_TOKEN that can skip and queue songs.

In your Spotify app (developer.spotify.com/dashboard) add the redirect URI http://127.0.0.1:3000
"""
import getpass
import secrets
from urllib.parse import parse_qs, urlencode, urlparse

import requests

client_id = input("Spotify client ID: ").strip()
client_secret = getpass.getpass("Spotify client secret: ").strip()
state = secrets.token_urlsafe(16)
print("\nOpen this while logged in to the Spotify account that plays your music:\n")
print("https://accounts.spotify.com/authorize?" + urlencode({
    "client_id": client_id, "redirect_uri": "http://127.0.0.1:3000",
    "response_type": "code", "state": state, "show_dialog": "true",
    "scope": "user-read-currently-playing user-read-playback-state user-modify-playback-state"}))
print("\nAfter approving, the page will fail to load. That's expected.")
query = parse_qs(urlparse(input("Paste the address bar URL here: ").strip()).query)
if query.get("state") != [state]:
    raise SystemExit("State mismatch. Run the script again.")
r = requests.post("https://accounts.spotify.com/api/token", timeout=15,
                  auth=(client_id, client_secret), data={
                      "code": query["code"][0], "grant_type": "authorization_code",
                      "redirect_uri": "http://127.0.0.1:3000"})
r.raise_for_status()
print("\nSPOTIFY_REFRESH_TOKEN=" + r.json()["refresh_token"])
