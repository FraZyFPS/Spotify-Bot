"""Run on your own PC, once, to get the bot account's TWITCH_REFRESH_TOKEN.

In your Twitch app (dev.twitch.tv/console) add the redirect URL http://localhost:3000
"""
import getpass
import secrets
from urllib.parse import parse_qs, urlencode, urlparse

import requests

client_id = input("Twitch client ID: ").strip()
client_secret = getpass.getpass("Twitch client secret: ").strip()
state = secrets.token_urlsafe(16)
print("\nOpen this while logged in to Twitch as the BOT account:\n")
print("https://id.twitch.tv/oauth2/authorize?" + urlencode({
    "client_id": client_id, "redirect_uri": "http://localhost:3000",
    "response_type": "code", "scope": "chat:read chat:edit",
    "state": state, "force_verify": "true"}))
print("\nAfter approving, the page will fail to load. That's expected.")
query = parse_qs(urlparse(input("Paste the address bar URL here: ").strip()).query)
if query.get("state") != [state]:
    raise SystemExit("State mismatch. Run the script again.")
r = requests.post("https://id.twitch.tv/oauth2/token", timeout=15, data={
    "client_id": client_id, "client_secret": client_secret, "code": query["code"][0],
    "grant_type": "authorization_code", "redirect_uri": "http://localhost:3000"})
r.raise_for_status()
print("\nTWITCH_REFRESH_TOKEN=" + r.json()["refresh_token"])
