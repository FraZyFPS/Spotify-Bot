# Twitch Spotify Bot

A Twitch chat bot that reports the Spotify track currently playing. It can also list the queue and accept song requests or skip requests through Twitch channel point rewards.

## Setup

1. Install Python 3 and dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

2. Create a Spotify application and a Twitch application. Add these redirect URLs:

   - Spotify: `http://127.0.0.1:3000`
   - Twitch: `http://localhost:3000`

3. Copy `.env.example` to `.env` and fill in your own values. Keep `.env` private; it is excluded by `.gitignore`.

4. Generate the refresh tokens:

   ```sh
   python get_spotify_token.py
   python get_twitch_token.py
   ```

5. Add the generated refresh tokens to `.env`, load the environment, and start the bot:

   ```sh
   set -a
   source .env
   set +a
   python bot.py
   ```

## Configuration

The following variables are required:

| Variable | Purpose |
| --- | --- |
| `SPOTIFY_CLIENT_ID` | Your Spotify application client ID |
| `SPOTIFY_CLIENT_SECRET` | Your Spotify application client secret |
| `SPOTIFY_REFRESH_TOKEN` | Refresh token for the Spotify account playing music |
| `TWITCH_CLIENT_ID` | Your Twitch application client ID |
| `TWITCH_CLIENT_SECRET` | Your Twitch application client secret |
| `TWITCH_REFRESH_TOKEN` | Refresh token for the Twitch bot account |
| `TWITCH_BOT_USERNAME` | Twitch login name for the bot account |
| `TWITCH_CHANNEL` | Twitch channel name to join, without `#` |

Optional variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SONG_COMMAND` | `!song` | Command that reports the current and next track |
| `QUEUE_COMMAND` | `!queue` | Command that lists the current track and queue |
| `COOLDOWN_SECONDS` | `10` | Minimum delay between chat command replies |
| `ANNOUNCE_SONG_CHANGES` | `false` | Automatically announce when the track changes |
| `POLL_SECONDS` | `2` | How often to check for a track change |
| `DEFAULT_REQUESTER` | `channel` | Name shown for tracks that were not requested through the bot |
| `SKIP_REWARD_ID` | empty | Twitch channel point reward ID for skipping |
| `REQUEST_REWARD_ID` | empty | Twitch channel point reward ID for song requests |

Requester names are kept in memory and are forgotten when the bot restarts.

## Chat Commands

- `!song` shows the current track and next queued track.
- `!queue` shows the current track and up to five queued tracks.

## Channel Point Rewards

Enable **Require Viewer to Enter Text** for the skip and song request rewards. Set `SKIP_REWARD_ID` and `REQUEST_REWARD_ID` to the corresponding Twitch reward IDs. The bot logs the ID of any unrecognized reward it receives.

A song request can be a Spotify track link or a song name.

Channel point queueing and skipping require Spotify Premium and a `SPOTIFY_REFRESH_TOKEN` with `user-modify-playback-state`. The next-track queue and playback state also require `user-read-playback-state`.
