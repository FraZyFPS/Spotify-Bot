"""Twitch chat bot that posts what you're playing on Spotify."""
import os
import re
import socket
import ssl
import sys
import time

import requests

NOW_PLAYING_URL = "https://api.spotify.com/v1/me/player/currently-playing"
QUEUE_URL = "https://api.spotify.com/v1/me/player/queue"
SKIP_URL = "https://api.spotify.com/v1/me/player/next"
SEARCH_URL = "https://api.spotify.com/v1/search"
TRACK_LINK = re.compile(r"(?:spotify:track:|open\.spotify\.com/(?:intl-[\w-]+/)?track/)([A-Za-z0-9]{22})")

REQUIRED = (
    "SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_REFRESH_TOKEN",
    "TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_REFRESH_TOKEN",
    "TWITCH_BOT_USERNAME", "TWITCH_CHANNEL",
)


def log(msg):
    print(msg, flush=True)


class Token:
    """Access token kept fresh from a long-lived refresh token."""

    def __init__(self, url, client_id, client_secret, refresh_token):
        self.url = url
        self.data = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
        }
        self.value = ""
        self.expires = 0.0

    def get(self, force=False):
        if force or time.time() >= self.expires:
            r = requests.post(self.url, data=self.data, timeout=15)
            if not r.ok:
                # Include the server's reason; the status code alone is ambiguous.
                raise requests.HTTPError(
                    f"{r.status_code} from {self.url}: {r.text[:200]}", response=r)
            body = r.json()
            self.value = body["access_token"]
            self.expires = time.time() + body.get("expires_in", 3600) - 60
            self.data["refresh_token"] = body.get("refresh_token") or self.data["refresh_token"]
        return self.value


def now_playing(token):
    """Return (track_uri, chat message), or (None, None) when nothing is playing."""
    for attempt in (0, 1):
        r = requests.get(NOW_PLAYING_URL, timeout=15,
                         headers={"Authorization": f"Bearer {token.get(force=attempt == 1)}"})
        if r.status_code != 401:
            break
    if r.status_code == 204:
        return None, None
    r.raise_for_status()
    data = r.json()
    item = data.get("item")
    if not item or not data.get("is_playing") or data.get("currently_playing_type") != "track":
        return None, None
    artists = ", ".join(a["name"] for a in item.get("artists", []))
    text = f"Now playing: {item['name']} by {artists}"
    url = item.get("external_urls", {}).get("spotify")
    if url:
        text += f" {url}"
    return item.get("uri") or item.get("id"), text


class Requesters:
    """Who asked for which song. Kept in memory, so a restart forgets it."""

    def __init__(self, default):
        self.default = default
        self.pending = []  # (track uri, user) for requests that haven't played yet
        self.current = (None, default)

    def add(self, uri, user):
        self.pending.append((uri, user))

    @staticmethod
    def _take(pending, uri):
        for i, (wanted, user) in enumerate(pending):
            if wanted == uri:
                del pending[i]
                return user
        return None

    def playing(self, uri):
        """Return who requested the track that is playing now."""
        if uri != self.current[0]:
            self.current = (uri, self._take(self.pending, uri) or self.default)
        return self.current[1]

    def upcoming(self, tracks):
        """Return the requester of each queued track, in queue order."""
        left = list(self.pending)
        return [self._take(left, t.get("uri")) or self.default for t in tracks]


def credit(text, user):
    return f"{text} (requested by {user})"


def next_up(token):
    """Return the next queued track, or None if unavailable."""
    try:
        r = requests.get(QUEUE_URL, timeout=15,
                         headers={"Authorization": f"Bearer {token.get()}"})
        if not r.ok:
            log(f"Spotify queue error: {r.status_code} {r.text[:200]}")
            return None
        queue = r.json().get("queue") or []
    except requests.RequestException as e:
        log(f"Spotify queue error: {e}")
        return None
    if not queue or queue[0].get("type") != "track":
        return None
    return queue[0]


def with_next(uri, text, token, who):
    """Add requesters and the next track to a now-playing message."""
    text = credit(text, who.playing(uri))
    track = next_up(token)
    if not track:
        return text
    return f"{text} | Next: {credit(describe(track), who.upcoming([track])[0])}"


def spotify_call(token, method, url, **kwargs):
    r = requests.request(method, url, timeout=15,
                         headers={"Authorization": f"Bearer {token.get()}"}, **kwargs)
    if not r.ok:
        raise requests.HTTPError(f"{r.status_code} from Spotify: {r.text[:200]}", response=r)
    return r


def find_track(token, request):
    """Resolve a Spotify link or a search phrase to a track, or None if not found."""
    link = TRACK_LINK.search(request)
    if link:
        return spotify_call(token, "GET", f"https://api.spotify.com/v1/tracks/{link[1]}").json()
    if not request or "://" in request:
        return None
    r = spotify_call(token, "GET", SEARCH_URL,
                     params={"q": request[:200], "type": "track", "limit": 1})
    items = r.json()["tracks"]["items"]
    return items[0] if items else None


def describe(track):
    return f"{track['name']} by {', '.join(a['name'] for a in track.get('artists', []))}"


def queue_message(token, who, limit=5):
    """Return a chat message listing the current track and the next few in line."""
    data = spotify_call(token, "GET", QUEUE_URL).json()
    current = data.get("currently_playing")
    if not current:
        return "Nothing is playing on Spotify right now."
    parts = [f"Now: {credit(describe(current), who.playing(current.get('uri')))}"]
    tracks = (data.get("queue") or [])[:limit]
    for spot, (track, user) in enumerate(zip(tracks, who.upcoming(tracks)), 1):
        parts.append(f"{spot}. {credit(describe(track), user)}")
        # Keep whole entries within one Twitch message.
        if len(" | ".join(parts)) > 480:
            parts.pop()
            break
    return " | ".join(parts)


def parse_tags(line):
    if not line.startswith("@"):
        return {}
    return dict(t.partition("=")[::2] for t in line[1:].partition(" ")[0].split(";"))


def parse_privmsg(line):
    """Return (user, message) for a chat message line, else None."""
    if line.startswith("@"):
        line = line.partition(" ")[2]
    if not line.startswith(":") or " PRIVMSG #" not in line:
        return None
    prefix, _, rest = line[1:].partition(" PRIVMSG #")
    return prefix.split("!", 1)[0], rest.partition(" :")[2]


class Bot:
    def __init__(self, env):
        self.user = env["TWITCH_BOT_USERNAME"].strip().lower()
        self.channel = env["TWITCH_CHANNEL"].strip().lower().lstrip("#")
        self.command = env.get("SONG_COMMAND", "!song").lower()
        self.queue_command = env.get("QUEUE_COMMAND", "!queue").lower()
        self.cooldown = float(env.get("COOLDOWN_SECONDS", "10"))
        self.announce = env.get("ANNOUNCE_SONG_CHANGES", "false").lower() == "true"
        self.poll = max(1.0, float(env.get("POLL_SECONDS", "2")))
        self.spotify = Token("https://accounts.spotify.com/api/token",
                             env["SPOTIFY_CLIENT_ID"], env["SPOTIFY_CLIENT_SECRET"],
                             env["SPOTIFY_REFRESH_TOKEN"])
        self.twitch = Token("https://id.twitch.tv/oauth2/token",
                            env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"],
                            env["TWITCH_REFRESH_TOKEN"])
        self.skip_reward = env.get("SKIP_REWARD_ID", "")
        self.request_reward = env.get("REQUEST_REWARD_ID", "")
        self.who = Requesters(env.get("DEFAULT_REQUESTER", "channel"))
        self.sock = None
        self.last_reply = 0.0
        self.last_track = None

    def send(self, line):
        self.sock.sendall((line + "\r\n").encode())

    def say(self, text):
        text = " ".join(text.split())[:480]
        self.send(f"PRIVMSG #{self.channel} :{text}")
        log(f"> {text}")

    def handle(self, line):
        if line.startswith("PING"):
            self.send("PONG" + line[4:])
            return
        if "Login authentication failed" in line:
            self.twitch.get(force=True)
            raise ConnectionError("Twitch rejected the bot login")
        if f" JOIN #{self.channel}" in line and line.startswith(f":{self.user}!"):
            log(f"Joined #{self.channel} as {self.user}")
        if " NOTICE " in line:
            log(line)
        msg = parse_privmsg(line)
        if not msg:
            return
        reward = parse_tags(line).get("custom-reward-id")
        if reward:
            self.redeem(reward, *msg)
            return
        words = msg[1].split()
        command = words[0].lower() if words else ""
        if command in (self.command, self.queue_command) and time.time() - self.last_reply >= self.cooldown:
            self.last_reply = time.time()
            try:
                if command == self.queue_command:
                    text = queue_message(self.spotify, self.who)
                else:
                    uri, text = now_playing(self.spotify)
                    text = with_next(uri, text, self.spotify, self.who) if text else "Nothing is playing on Spotify right now."
            except requests.RequestException as e:
                log(f"Spotify error: {e}")
                return
            self.say(text)

    def redeem(self, reward, user, text):
        """Act on a channel point redemption that came with a chat message."""
        try:
            if reward == self.skip_reward:
                spotify_call(self.spotify, "POST", SKIP_URL)
                self.say(f"@{user} skipped the song.")
            elif reward == self.request_reward:
                track = find_track(self.spotify, text.strip())
                if not track:
                    self.say(f"@{user} I couldn't find that song.")
                    return
                spotify_call(self.spotify, "POST", QUEUE_URL, params={"uri": track["uri"]})
                self.who.add(track["uri"], user)
                artists = ", ".join(a["name"] for a in track["artists"])
                self.say(f"@{user} added to the queue: {track['name']} by {artists}")
            else:
                log(f"Unconfigured reward {reward} redeemed by {user}: {text}")
        except requests.RequestException as e:
            log(f"Spotify error: {e}")
            self.say(f"@{user} that didn't work, Spotify refused it.")

    def check_track(self):
        """Notice a new track and announce it if enabled. Return the seconds to wait before checking again."""
        try:
            track_id, text = now_playing(self.spotify)
        except requests.RequestException as e:
            log(f"Spotify error: {e}")
            # On a rate limit, wait as long as Spotify asks.
            if e.response is not None and e.response.status_code == 429:
                return float(e.response.headers.get("Retry-After", 30))
            return 10
        if track_id and track_id != self.last_track:
            self.last_track = track_id
            self.who.playing(track_id)
            if self.announce:
                self.say(with_next(track_id, text, self.spotify, self.who))
        return self.poll

    def run_once(self):
        token = self.twitch.get()
        raw = socket.create_connection(("irc.chat.twitch.tv", 6697), timeout=15)
        with ssl.create_default_context().wrap_socket(raw, server_hostname="irc.chat.twitch.tv") as self.sock:
            self.send("CAP REQ :twitch.tv/tags")
            self.send(f"PASS oauth:{token}")
            self.send(f"NICK {self.user}")
            self.send(f"JOIN #{self.channel}")
            self.sock.settimeout(1)
            buf, last_data, next_poll = b"", time.time(), time.time() + 5
            while True:
                try:
                    chunk = self.sock.recv(4096)
                    if not chunk:
                        raise ConnectionError("Twitch closed the connection")
                    last_data = time.time()
                    *lines, buf = (buf + chunk).split(b"\r\n")
                    for line in lines:
                        text = line.decode(errors="replace")
                        if text.startswith(":tmi.twitch.tv RECONNECT"):
                            raise ConnectionError("Twitch asked to reconnect")
                        self.handle(text)
                except socket.timeout:
                    pass
                # Twitch pings about every 5 minutes; silence means a dead link.
                if time.time() - last_data > 360:
                    raise ConnectionError("No data from Twitch")
                # Requests need watching even when announcements are off.
                if (self.announce or self.request_reward) and time.time() >= next_poll:
                    delay = self.check_track()
                    next_poll = time.time() + delay


def main():
    env = {k: v.strip() for k, v in os.environ.items()}
    missing = [k for k in REQUIRED if not env.get(k)]
    if missing:
        sys.exit("Missing variables: " + ", ".join(missing))
    bot = Bot(env)
    delay = 5
    while True:
        started = time.time()
        try:
            bot.run_once()
        except (OSError, requests.RequestException) as e:
            if time.time() - started > 60:
                delay = 5
            log(f"Disconnected: {e}. Retrying in {delay}s")
            time.sleep(delay)
            delay = min(delay * 2, 300)


if __name__ == "__main__":
    main()
