# Music Bot with Spotify Support & Server Playlists

A Discord music bot that can play music from both YouTube and Spotify using the same commands, with server-wide playlist management.

## Features

- **YouTube Support**: Play videos, search by name, and handle playlists
- **Spotify Support**: Play tracks and playlists from Spotify
- **Server Playlists**: Create and manage playlists specific to each Discord server
- **Unified Commands**: Same commands work for both platforms
- **Queue Management**: Add songs to queue and manage playback
- **Interactive Controls**: Skip, stop, and queue management buttons
- **Interactive UI**: Dropdown menus for easy playlist selection

## Commands

### Music Playback
- `!mplay <song name or URL>` - Play a song from YouTube or Spotify
- `!mplaylist <playlist URL>` - Play a playlist from YouTube or Spotify
- `!mspotify <song name>` - Search Spotify for a song and play it
- `!mskip` - Skip the current song
- `!mstop` - Stop playback and disconnect
- `!mqueue` - Show the current queue
- `!mtest` - Test Spotify API connectivity

### Server Playlist Management
- `!playlist_create <name>` / `!plcreate <name>` - Create a new server playlist
- `!playlist_list` / `!pllist` - List all playlists in the server
- `!playlist_show <name>` / `!plshow <name>` - Show songs in a specific playlist
- `!playlist_add <playlist> <song>` / `!pladd <playlist> <song>` - Add song to playlist
- `!playlist_remove <playlist> <number>` / `!plremove <playlist> <number>` - Remove song by number
- `!playlist_play <name>` / `!plplay <name>` - Play a server playlist
- `!playlist_play_interactive` / `!plplayi` - Play playlist with interactive dropdown
- `!playlist_delete <name>` / `!pldelete <name>` - Delete playlist (creator only)
- `!playlist_stats` / `!plstats` - Show playlist statistics for the server
- `!save_current_playlist <name>` / `!saveplaylist <name>` / `!spl <name>` - Save current session as playlist
- `!clear_session` / `!clearsession` / `!cs` - Clear current session history
- `!session_stats` / `!sessionstats` / `!ss` - Show session statistics
- `!playlist_help` / `!plhelp` - Show playlist commands help
- `!playlist_quickstart` / `!plquick` - Quick start guide for playlists

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Spotify API Setup

To enable Spotify support, you need to create a Spotify app:

1. Go to [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
2. Create a new app
3. Copy the Client ID and Client Secret
4. Set these as environment variables:

**Windows (PowerShell):**
```powershell
$env:SPOTIFY_CLIENT_ID="your_client_id_here"
$env:SPOTIFY_CLIENT_SECRET="your_client_secret_here"
$env:DISCORD_BOT_TOKEN="your_discord_bot_token_here"
```

**Windows (Command Prompt):**
```cmd
set SPOTIFY_CLIENT_ID=your_client_id_here
set SPOTIFY_CLIENT_SECRET=your_client_secret_here
set DISCORD_BOT_TOKEN=your_discord_bot_token_here
```

**Linux/Mac:**
```bash
export SPOTIFY_CLIENT_ID="your_client_id_here"
export SPOTIFY_CLIENT_SECRET="your_client_secret_here"
export DISCORD_BOT_TOKEN="your_discord_bot_token_here"
```

**Or create a `.env` file in your project root:**
```env
SPOTIFY_CLIENT_ID=your_spotify_client_id_here
SPOTIFY_CLIENT_SECRET=your_spotify_client_secret_here
DISCORD_BOT_TOKEN=your_discord_bot_token_here
```



### 4. FFmpeg

Make sure FFmpeg is installed and accessible in your system PATH, or set the `FFMPEG_PATH` environment variable.

## Usage Examples

### YouTube
- `!mplay despacito` - Search and play "despacito" on YouTube
- `!mplay https://www.youtube.com/watch?v=dQw4w9WgXcQ` - Play specific YouTube video
- `!mplaylist https://www.youtube.com/playlist?list=...` - Play YouTube playlist

### Spotify
- `!mplay https://open.spotify.com/track/...` - Play Spotify track
- `!mplaylist https://open.spotify.com/playlist/...` - Play Spotify playlist

### Server Playlists
- `!playlist_create My Favorites` - Create a new playlist
- `!playlist_add My Favorites Never Gonna Give You Up` - Add song by name
- `!playlist_add My Favorites https://youtube.com/watch?v=...` - Add song by URL
- `!playlist_play My Favorites` - Play the entire playlist
- `!playlist_play_interactive` - Choose from a dropdown menu
- `!playlist_list` - List playlists with interactive selection
- `!playlist_show My Favorites` - View all songs in the playlist
- `!playlist_remove My Favorites 1` - Remove the first song
- `!saveplaylist My YouTube Mix` - Save current session as a playlist
- `!sessionstats` - Show how many songs played/remaining
- `!clearsession` - Clear session history

## How It Works

### Music Playback
The bot automatically detects whether you're using a YouTube or Spotify URL:

- **YouTube URLs**: Played directly using yt-dlp
- **Spotify URLs**: The bot extracts track/playlist information and searches YouTube for the audio, then plays the YouTube version
- **Text searches**: Always search YouTube for the best audio quality

This approach ensures high-quality audio playback while maintaining compatibility with Spotify's extensive music library.

### Server Playlists
The playlist system is designed to be server-specific and collaborative:

- **Server Isolation**: Each Discord server has its own set of playlists stored in `server_playlists.json`
- **Collaborative**: Anyone in the server can add songs to any playlist
- **Creator Control**: Only the playlist creator can delete their playlists
- **Multiple Sources**: Playlists can contain songs from YouTube, Spotify, or search queries
- **Interactive UI**: Use dropdown menus for easy playlist selection
- **Persistent Storage**: Playlists are saved to disk and persist between bot restarts

### Playlist Data Structure
Each playlist contains:
- Unique ID and name
- Creator information
- Creation timestamp
- List of songs with metadata (title, URL, duration, thumbnail, etc.)
- Song addition tracking (who added what and when)

## Notes

- Spotify integration requires valid API credentials
- The bot searches YouTube for Spotify tracks to ensure high audio quality
- All commands work the same way regardless of the source platform
- Queue management works seamlessly between YouTube and Spotify content

## Troubleshooting

### Spotify API Issues

If you're getting errors with Spotify playlists or tracks:

1. **Test your connection**: Use `!mtest` to verify Spotify API connectivity
2. **Check credentials**: Ensure your `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET` are correct
3. **Verify playlist access**: Make sure the playlist is public and accessible
4. **Check playlist ID**: Ensure the playlist ID in the URL is valid (should be 22 characters)

### Common Error Messages

- **"Resource not found (404)"**: The playlist ID is invalid, the playlist was deleted, or it's private
- **"Authentication failed (401)"**: Check your Spotify API credentials
- **"Access forbidden (403)"**: The playlist is private or restricted
- **"Connection test failed"**: There's an issue with your Spotify API setup

### Getting Help

If you continue to have issues:
1. Check the console output for detailed debug information
2. Verify your environment variables are set correctly
3. Ensure your Spotify app has the necessary permissions
4. Try using `!mtest` to diagnose connection issues
