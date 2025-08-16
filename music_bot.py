import discord
from discord.ext import commands
import yt_dlp
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
import asyncio
import time
import os
import re
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Bot setup
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

# Music bot class
class MusicBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.song_queue = []
        self.current_song_message = None
        self.FFMPEG_OPTIONS = {
            'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
            'options': '-vn -filter:a "volume=0.5"'
        }
        self.ydl_opts = {
            'format': 'bestaudio/best',
            'extract_flat': 'in_playlist',
            'nocheckcertificate': True,
            'ignoreerrors': False,
            'quiet': True,
            'no_warnings': True,
            'default_search': 'auto',
            'source_address': '0.0.0.0',
            'cookiesfrombrowser': ('firefox',),
            'extractor_args': {'youtube': {'player_client': ['android']}},
            'http_headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
        }
        # Specify the full path to FFmpeg executable
        self.ffmpeg_executable = os.getenv('FFMPEG_PATH', 'ffmpeg')
        self.inactive_timer = None  # Add this line
        self.TIMEOUT_SECONDS = 120  # 3 minutes timeout
        
        # Initialize Spotify client (you'll need to set these environment variables)
        try:
            print("Debug: Initializing Spotify client...")
            client_id = os.getenv('SPOTIFY_CLIENT_ID')
            client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
            print(f"Debug: Spotify Client ID: {client_id[:10] if client_id else 'None'}...")
            print(f"Debug: Spotify Client Secret: {client_secret[:10] if client_secret else 'None'}...")
            
            self.spotify = spotipy.Spotify(
                client_credentials_manager=SpotifyClientCredentials(
                    client_id=client_id,
                    client_secret=client_secret
                )
            )
            print("Debug: Spotify client initialized successfully")
        except Exception as e:
            self.spotify = None
            print(f"Warning: Spotify credentials not found or invalid. Spotify features will be disabled. Error: {e}")

    async def animated_loading(self, ctx, title):
        loading_frames = ["🎵 ", "🎵 .", "🎵 ..", "🎵 ..."]
        loading_message = await ctx.send(embed=self.create_embed("Processing", f"{loading_frames[0]}{title}", discord.Color.blue()))
        
        for _ in range(2):  # Number of animation cycles
            for frame in loading_frames:
                try:
                    await loading_message.edit(embed=self.create_embed("Processing", f"{frame}{title}", discord.Color.blue()))
                    await asyncio.sleep(0.5)  # Controls animation speed
                except:
                    pass
        
        return loading_message

    def is_spotify_url(self, url):
        """Check if the URL is a Spotify URL"""
        return 'open.spotify.com' in url or 'spotify.com' in url

    def extract_spotify_track_info(self, spotify_url):
        """Extract track information from Spotify URL"""
        if not self.spotify:
            return None
            
        try:
            # Extract track ID from URL
            if 'track/' in spotify_url:
                track_id = spotify_url.split('track/')[1].split('?')[0]
                track_info = self.spotify.track(track_id)
                
                # Get artist and track name for search
                artist = track_info['artists'][0]['name']
                track_name = track_info['name']
                album = track_info['album']['name']
                duration_ms = track_info['duration_ms']
                duration = duration_ms // 1000  # Convert to seconds
                
                # Create search query
                search_query = f"{artist} {track_name}"
                
                return {
                    'title': f"{track_name} - {artist}",
                    'artist': artist,
                    'track_name': track_name,
                    'album': album,
                    'duration': duration,
                    'search_query': search_query,
                    'thumbnail': track_info['album']['images'][0]['url'] if track_info['album']['images'] else None
                }
        except Exception as e:
            print(f"Error extracting Spotify track info: {e}")
            return None
        return None

    def test_spotify_connection(self):
        """Test if Spotify API is working correctly"""
        if not self.spotify:
            return False, "Spotify client not initialized"
        
        try:
            # Try to get a simple track to test API connectivity
            test_track = self.spotify.track('4iV5W9uYEdYUVa79Axb7Rh')  # A popular track ID
            if test_track and test_track.get('name'):
                return True, "Spotify API connection successful"
            else:
                return False, "Spotify API returned invalid data"
        except Exception as e:
            return False, f"Spotify API test failed: {str(e)}"

    def extract_spotify_playlist_info(self, spotify_url):
        """Extract playlist information from Spotify URL"""
        if not self.spotify:
            print("Debug: Spotify client not available")
            return None
            
        try:
            print(f"Debug: Extracting playlist from URL: {spotify_url}")
            # Extract playlist ID from URL
            if 'playlist/' in spotify_url:
                playlist_id = spotify_url.split('playlist/')[1].split('?')[0]
                print(f"Debug: Extracted playlist ID: {playlist_id}")
                
                # Validate playlist ID format (should be 22 characters)
                if len(playlist_id) != 22:
                    print(f"Debug: Invalid playlist ID length: {len(playlist_id)} (expected 22)")
                    return None
                
                # Try to get playlist info with better error handling
                try:
                    print(f"Debug: Calling Spotify API for playlist: {playlist_id}")
                    playlist_info = self.spotify.playlist(playlist_id, fields='name,tracks.items(track(name,artists,album(images)))')
                    print(f"Debug: Successfully got playlist info: {playlist_info.get('name', 'Unknown')}")
                except Exception as api_error:
                    print(f"Debug: Spotify API error: {api_error}")
                    if "404" in str(api_error):
                        print(f"Debug: Playlist not found. Possible reasons:")
                        print(f"  - Playlist ID {playlist_id} doesn't exist")
                        print(f"  - Playlist is private or restricted")
                        print(f"  - Authentication issues with Spotify API")
                    elif "401" in str(api_error):
                        print(f"Debug: Authentication failed. Check Spotify credentials.")
                    elif "403" in str(api_error):
                        print(f"Debug: Access forbidden. Playlist might be private.")
                    return None
                
                if not playlist_info or 'tracks' not in playlist_info:
                    print("Debug: No playlist data or tracks found")
                    return None
                
                tracks = []
                track_items = playlist_info['tracks'].get('items', [])
                print(f"Debug: Found {len(track_items)} track items")
                
                for item in track_items:
                    track = item.get('track')
                    if track and track.get('name') and track.get('artists'):
                        artist = track['artists'][0]['name']
                        track_name = track['name']
                        search_query = f"{artist} {track_name}"
                        
                        tracks.append({
                            'title': f"{track_name} - {artist}",
                            'artist': artist,
                            'track_name': track_name,
                            'search_query': search_query,
                            'thumbnail': track['album']['images'][0]['url'] if track['album'].get('images') else None
                        })
                    else:
                        print(f"Debug: Skipping invalid track item: {item}")
                
                print(f"Debug: Successfully processed {len(tracks)} tracks")
                if tracks:
                    return {
                        'name': playlist_info.get('name', 'Unknown Playlist'),
                        'tracks': tracks
                    }
                else:
                    print("Debug: No valid tracks found in playlist")
                    return None
            else:
                print("Debug: URL doesn't contain playlist/")
                return None
                
        except Exception as e:
            print(f"Error extracting Spotify playlist info: {e}")
            import traceback
            traceback.print_exc()
            return None
        return None

    @commands.command(name='mplay')
    async def play(self, ctx, *, query):
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return

        # Send animated loading message
        loading_message = await self.animated_loading(ctx, "Fetching your song")

        channel = ctx.message.author.voice.channel
        if not ctx.voice_client:
            vc = await channel.connect()
            vc.bitrate = 384000
        elif ctx.voice_client.channel != channel:
            await ctx.voice_client.move_to(channel)
            ctx.voice_client.bitrate = 384000

        try:
            # Check if the query is a URL
            if not (query.startswith('http://') or query.startswith('https://')):
                # If not a URL, search YouTube
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    try:
                        # Search for the video
                        search_results = ydl.extract_info(f"ytsearch:{query}", download=False)
                        if not search_results or not search_results.get('entries'):
                            await loading_message.delete()
                            await ctx.send(embed=self.create_embed("Error", "No results found", discord.Color.red()))
                            return
                        # Get the first result's URL
                        url = f"https://www.youtube.com/watch?v={search_results['entries'][0]['id']}"
                        title = search_results['entries'][0].get('title', 'Unknown Title')
                        thumbnail = search_results['entries'][0].get('thumbnail', '')
                        duration = self.format_duration(search_results['entries'][0].get('duration'))
                        
                        # Play the song
                        if ctx.voice_client.is_playing():
                            self.song_queue.append({
                                'url': url,
                                'title': title,
                                'thumbnail': thumbnail,
                                'duration': duration
                            })
                            embed = self.create_embed("Song Added to Queue", f"**{title}**\nDuration: {duration}", discord.Color.green())
                            embed.set_thumbnail(url=thumbnail)
                            await loading_message.delete()
                            await ctx.send(embed=embed)
                        else:
                            await loading_message.delete()
                            await self.play_song(ctx, url, title, thumbnail, duration)
                        return
                        
                    except Exception as e:
                        await loading_message.delete()
                        await ctx.send(embed=self.create_embed("Error", f"Search error: {str(e)}", discord.Color.red()))
                        return
            else:
                url = query

            # Handle Spotify URLs
            if self.is_spotify_url(url):
                if 'track/' in url:
                    # Single track
                    track_info = self.extract_spotify_track_info(url)
                    if not track_info:
                        await loading_message.delete()
                        await ctx.send(embed=self.create_embed("Error", "Could not extract Spotify track information", discord.Color.red()))
                        return
                    
                    # Search YouTube for the track
                    search_query = track_info['search_query']
                    search_opts = self.ydl_opts.copy()
                    search_opts['default_search'] = 'ytsearch'
                    search_opts['extract_flat'] = True
                    
                    with yt_dlp.YoutubeDL(search_opts) as ydl:
                        try:
                            search_results = ydl.extract_info(f"ytsearch:{search_query}", download=False)
                            if not search_results or not search_results.get('entries'):
                                await loading_message.delete()
                                await ctx.send(embed=self.create_embed("Error", f"No YouTube results found for: {track_info['title']}", discord.Color.red()))
                                return
                            
                            # Get the first result
                            yt_result = search_results['entries'][0]
                            yt_url = f"https://www.youtube.com/watch?v={yt_result['id']}"
                            yt_title = yt_result.get('title', track_info['title'])
                            yt_thumbnail = yt_result.get('thumbnail', track_info['thumbnail'])
                            yt_duration = self.format_duration(yt_result.get('duration', track_info['duration']))
                            
                            # Play the song
                            if ctx.voice_client.is_playing():
                                self.song_queue.append({
                                    'url': yt_url,
                                    'title': yt_title,
                                    'thumbnail': yt_thumbnail,
                                    'duration': yt_duration
                                })
                                embed = self.create_embed("Spotify Track Added to Queue", f"**{track_info['title']}**\nDuration: {yt_duration}", discord.Color.green())
                                embed.set_thumbnail(url=yt_thumbnail)
                                await loading_message.delete()
                                await ctx.send(embed=embed)
                            else:
                                await loading_message.delete()
                                await self.play_song(ctx, yt_url, yt_title, yt_thumbnail, yt_duration)
                            return
                            
                        except Exception as e:
                            await loading_message.delete()
                            await ctx.send(embed=self.create_embed("Error", f"Error searching YouTube for Spotify track: {str(e)}", discord.Color.red()))
                            return
                            
                elif 'playlist/' in url:
                    # Playlist - handle in playlist command
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Info", "Use `!mplaylist` command for Spotify playlists", discord.Color.blue()))
                    return
                else:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "Unsupported Spotify URL format", discord.Color.red()))
                    return

            # Handle YouTube URLs (existing logic)
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                try:
                    info = ydl.extract_info(url, download=False)
                    if not info:
                        raise ValueError("Could not extract video information")
                    
                    if 'entries' in info:
                        # It's a playlist
                        video_info = info['entries'][0]
                    else:
                        # It's a single video
                        video_info = info

                    if not video_info:
                        raise ValueError("Could not get video information")

                    title = video_info.get('title', 'Unknown Title')
                    thumbnail = video_info.get('thumbnail', '')
                    duration = self.format_duration(video_info.get('duration'))

                    # Verify we have a valid URL
                    if not video_info.get('url'):
                        raise ValueError("Could not get playable URL")

                    if ctx.voice_client.is_playing():
                        # If music is already playing, add to queue
                        self.song_queue.append({
                            'url': url,
                            'title': title,
                            'thumbnail': thumbnail,
                            'duration': duration
                        })
                        embed = self.create_embed("Song Added to Queue", f"**{title}**\nDuration: {duration}", discord.Color.green())
                        embed.set_thumbnail(url=thumbnail)
                        await loading_message.delete()
                        await ctx.send(embed=embed)
                    else:
                        # If no music is playing, play immediately
                        await loading_message.delete()
                        await self.play_song(ctx, url, title, thumbnail, duration)

                except Exception as e:
                    await loading_message.delete()
                    error_msg = f"Extraction error: {str(e)}"
                    print(error_msg)  # Print to console for debugging
                    await ctx.send(embed=self.create_embed("Error", error_msg, discord.Color.red()))
                    return

        except Exception as e:
            await loading_message.delete()
            error_msg = f"General error: {str(e)}"
            print(error_msg)  # Print to console for debugging
            await ctx.send(embed=self.create_embed("Error", error_msg, discord.Color.red()))
            return

    async def play_song(self, ctx, url, title, thumbnail, duration):
        if self.inactive_timer:
            self.inactive_timer.cancel()
            
        try:
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise ValueError("Could not extract video information")
                
                url2 = info.get('url')
                if not url2:
                    raise ValueError("Could not get playable URL")
                
                duration_seconds = info.get('duration', 0)
                
                # Stop any existing progress bar task
                if hasattr(self, 'progress_bar_task'):
                    self.progress_bar_task.cancel()
                
                source = discord.FFmpegPCMAudio(url2, executable=self.ffmpeg_executable, **self.FFMPEG_OPTIONS)
                ctx.voice_client.play(source, after=lambda e: asyncio.run_coroutine_threadsafe(self.play_next(ctx), self.bot.loop))

                embed = self.create_embed(
                    "Now Playing",
                    f"**{title}**\n{self.create_progress_bar(0, duration_seconds)}",
                    discord.Color.blue()
                )
                embed.set_thumbnail(url=thumbnail)
                
                # Create button components
                view = discord.ui.View()
                view.add_item(discord.ui.Button(style=discord.ButtonStyle.primary, label="⏭️ Skip", custom_id="skip"))
                view.add_item(discord.ui.Button(style=discord.ButtonStyle.secondary, label="🔁 Loop", custom_id="loop"))
                view.add_item(discord.ui.Button(style=discord.ButtonStyle.danger, label="⏹️ Stop", custom_id="stop"))
                view.add_item(discord.ui.Button(style=discord.ButtonStyle.success, label="📜 Queue", custom_id="queue"))
                
                # Send new embed with button controls
                self.current_song_message = await ctx.send(embed=embed, view=view)
                
                # Start new progress bar task
                self.progress_bar_task = asyncio.create_task(self.update_progress_bar(ctx, title, thumbnail, duration_seconds))
                
        except Exception as e:
            error_message = f"Error playing song: {str(e)}"
            print(error_message)  # For debugging
            await ctx.send(embed=self.create_embed("Error", error_message, discord.Color.red()))
            # Try to play next song if there is one
            await self.play_next(ctx)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.message and self.current_song_message and interaction.message.id == self.current_song_message.id:
            try:
                # Acknowledge the interaction first
                await interaction.response.defer()
                
                ctx = await self.bot.get_context(interaction.message)
                if interaction.data['custom_id'] == 'skip':
                    await self.skip(ctx)
                elif interaction.data['custom_id'] == 'loop':
                    # Implement loop functionality
                    await interaction.followup.send("Loop functionality not implemented yet.", ephemeral=True)
                elif interaction.data['custom_id'] == 'stop':
                    if ctx.voice_client and ctx.voice_client.is_connected():
                        await self.stop(ctx)
                    else:
                        await interaction.followup.send("I'm not connected to a voice channel.", ephemeral=True)
                elif interaction.data['custom_id'] == 'queue':
                    await self.show_queue(ctx)
                
            except Exception as e:
                # If something goes wrong, send an error message
                try:
                    await interaction.followup.send(f"An error occurred: {str(e)}", ephemeral=True)
                except:
                    pass

    async def play_next(self, ctx):
        if self.song_queue:
            next_song = self.song_queue.pop(0)
            
            # Check if this is a Spotify track that needs to be resolved
            if next_song.get('spotify_search'):
                # Search YouTube for the Spotify track
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                try:
                    with yt_dlp.YoutubeDL(search_opts) as ydl:
                        search_results = ydl.extract_info(f"ytsearch:{next_song['spotify_search']}", download=False)
                        if search_results and search_results.get('entries'):
                            yt_result = search_results['entries'][0]
                            next_song['url'] = f"https://www.youtube.com/watch?v={yt_result['id']}"
                            next_song['title'] = yt_result.get('title', next_song['title'])
                            next_song['thumbnail'] = yt_result.get('thumbnail', next_song['thumbnail'])
                            next_song['duration'] = self.format_duration(yt_result.get('duration'))
                except Exception as e:
                    print(f"Error resolving Spotify track: {e}")
                    # Skip this track and try the next one
                    await self.play_next(ctx)
                    return
            
            await self.play_song(ctx, next_song['url'], next_song['title'], next_song['thumbnail'], next_song['duration'])
        else:
            embed = self.create_embed("Queue Empty", "No more songs in the queue", discord.Color.orange())
            await ctx.send(embed=embed)
            self.current_song_message = None
            # Start the inactivity timer when queue is empty
            self.reset_timer(ctx)

    @commands.command(name='mskip')
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            embed = self.create_embed("Skipped", "Skipped the current song", discord.Color.green())
            await ctx.send(embed=embed)
        else:
            embed = self.create_embed("Error", "No song is currently playing", discord.Color.red())
            await ctx.send(embed=embed)

    @commands.command(name='mplaylist')
    async def playlist(self, ctx, *, url):
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return

        # Send loading message
        loading_message = await ctx.send(embed=self.create_embed("Processing", "🎵 Fetching playlist...", discord.Color.blue()))

        try:
            channel = ctx.message.author.voice.channel
            if not ctx.voice_client:
                await channel.connect()
            elif ctx.voice_client.channel != channel:
                await ctx.voice_client.move_to(channel)

            # Handle Spotify playlists
            if self.is_spotify_url(url) and 'playlist/' in url:
                print(f"Debug: Processing Spotify playlist: {url}")
                if not self.spotify:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "Spotify integration is not configured", discord.Color.red()))
                    return
                
                # Test Spotify API connection first
                connection_ok, connection_msg = self.test_spotify_connection()
                if not connection_ok:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Spotify API Error", f"Connection test failed: {connection_msg}", discord.Color.red()))
                    return
                
                playlist_info = self.extract_spotify_playlist_info(url)
                print(f"Debug: Extracted playlist info: {playlist_info}")
                if not playlist_info:
                    await loading_message.delete()
                    # Try to provide more specific error information
                    if "37i9dQZF1E8PvWzWqNEXDO" in url:
                        error_msg = "This playlist ID appears to be invalid or no longer exists. Please check the URL and try again."
                    else:
                        error_msg = "Could not extract Spotify playlist information. The playlist might be private, deleted, or the URL is invalid."
                    await ctx.send(embed=self.create_embed("Playlist Error", error_msg, discord.Color.red()))
                    return
                
                print(f"Debug: Playlist has {len(playlist_info['tracks'])} tracks")
                # Play the first song from the playlist
                first_track = playlist_info['tracks'][0]
                search_query = first_track['search_query']
                print(f"Debug: First track search query: {search_query}")
                
                # Search YouTube for the first track
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    try:
                        search_results = ydl.extract_info(f"ytsearch:{search_query}", download=False)
                        print(f"Debug: YouTube search results: {len(search_results.get('entries', [])) if search_results else 0}")
                        if not search_results or not search_results.get('entries'):
                            await loading_message.delete()
                            await ctx.send(embed=self.create_embed("Error", f"No YouTube results found for: {first_track['title']}", discord.Color.red()))
                            return
                        
                        # Get the first result
                        yt_result = search_results['entries'][0]
                        yt_url = f"https://www.youtube.com/watch?v={yt_result['id']}"
                        yt_title = yt_result.get('title', first_track['title'])
                        yt_thumbnail = yt_result.get('thumbnail', first_track['thumbnail'])
                        yt_duration = self.format_duration(yt_result.get('duration'))
                        
                        print(f"Debug: Playing first track: {yt_title}")
                        # Play the first song
                        await loading_message.delete()
                        await self.play_song(ctx, yt_url, yt_title, yt_thumbnail, yt_duration)
                        
                        # Add the rest to the queue
                        for track in playlist_info['tracks'][1:]:
                            self.song_queue.append({
                                'url': None,  # Will be resolved when played
                                'title': track['title'],
                                'thumbnail': track['thumbnail'],
                                'duration': 'Unknown',
                                'spotify_search': track['search_query']  # Store search query for later
                            })
                        
                        print(f"Debug: Added {len(playlist_info['tracks'])-1} tracks to queue")
                        queue_embed = self.create_embed(
                            "Spotify Playlist Added",
                            f"Added {len(playlist_info['tracks'])} songs from **{playlist_info['name']}** to the queue",
                            discord.Color.green()
                        )
                        await ctx.send(embed=queue_embed)
                        return
                        
                    except Exception as e:
                        print(f"Debug: Error in YouTube search: {e}")
                        await loading_message.delete()
                        await ctx.send(embed=self.create_embed("Error", f"Error searching YouTube for Spotify track: {str(e)}", discord.Color.red()))
                        return

            # Handle YouTube playlists (existing logic)
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                
                if 'entries' not in info:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "This doesn't seem to be a playlist", discord.Color.red()))
                    return

                playlist_title = info.get('title', 'Unknown Playlist')
                entries = info['entries']

                if not entries:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "This playlist is empty", discord.Color.red()))
                    return

                # Play the first song
                first_song = entries.pop(0)
                first_duration = self.format_duration(first_song.get('duration'))
                
                # Delete loading message before playing
                await loading_message.delete()
                
                await self.play_song(ctx, first_song['url'], first_song['title'], first_song.get('thumbnail', ''), first_duration)

                # Add the rest to the queue
                for entry in entries:
                    self.song_queue.append({
                        'url': entry['url'],
                        'title': entry['title'],
                        'thumbnail': entry.get('thumbnail', ''),
                        'duration': self.format_duration(entry.get('duration'))
                    })

                queue_embed = self.create_embed(
                    "Playlist Added",
                    f"Added {len(entries) + 1} songs from **{playlist_title}** to the queue",
                    discord.Color.green()
                )
                await ctx.send(embed=queue_embed)

        except Exception as e:
            await loading_message.delete()
            await ctx.send(embed=self.create_embed("Error", f"An error occurred: {str(e)}", discord.Color.red()))
            return

    def format_duration(self, duration):
        print(f"Debug: Received duration {duration} of type {type(duration)}")
        if duration is None:
            return "Unknown"
        try:
            minutes, seconds = divmod(int(float(duration)), 60)
            hours, minutes = divmod(minutes, 60)
            if hours > 0:
                return f"{hours}:{minutes:02d}:{seconds:02d}"
            else:
                return f"{minutes}:{seconds:02d}"
        except Exception as e:
            print(f"Debug: Error in format_duration: {e}")
            return "Unknown"

    @commands.command(name='mstop')
    async def stop(self, ctx):
        try:
            # Check if bot is in any voice channel
            if ctx.guild.voice_client:
                # Cancel any existing timer
                if self.inactive_timer:
                    self.inactive_timer.cancel()
                
                # Clear queue
                self.song_queue.clear()
                
                # Cancel the progress bar task if it exists
                if hasattr(self, 'progress_bar_task'):
                    self.progress_bar_task.cancel()
                
                # Stop playing if something is playing
                if ctx.guild.voice_client.is_playing():
                    ctx.guild.voice_client.stop()
                    # Set current_song_message to None before disconnecting
                    self.current_song_message = None
                
                # Disconnect
                await ctx.guild.voice_client.disconnect()
                
                embed = self.create_embed(
                    "Stopped",
                    "Disconnected from voice channel.",
                    discord.Color.red()
                )
                await ctx.send(embed=embed)
            else:
                embed = self.create_embed(
                    "Error",
                    "I'm not connected to a voice channel.",
                    discord.Color.red()
                )
                await ctx.send(embed=embed)
        except Exception as e:
            print(f"Error in stop command: {str(e)}")  # Debug print
            await ctx.send(embed=self.create_embed("Error", f"An error occurred: {str(e)}", discord.Color.red()))

    @commands.command(name='mqueue')
    async def show_queue(self, ctx):
        if not self.song_queue:
            embed = self.create_embed("Queue", "The queue is currently empty", discord.Color.orange())
        else:
            queue_list = "\n".join([f"{i+1}. {song['title']} - Duration: {song['duration']}" for i, song in enumerate(self.song_queue)])
            embed = self.create_embed("Current Queue", queue_list, discord.Color.blue())
        await ctx.send(embed=embed)

    @commands.command(name='mspotify')
    async def spotify_search(self, ctx, *, query):
        """Search Spotify for a song and play it"""
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return

        if not self.spotify:
            await ctx.send(embed=self.create_embed("Error", "Spotify integration is not configured", discord.Color.red()))
            return

        # Send loading message
        loading_message = await ctx.send(embed=self.create_embed("Processing", "🎵 Searching Spotify...", discord.Color.blue()))

        try:
            # Search Spotify
            results = self.spotify.search(q=query, type='track', limit=1)
            if not results['tracks']['items']:
                await loading_message.delete()
                await ctx.send(embed=self.create_embed("No Results", f"No Spotify tracks found for: {query}", discord.Color.orange()))
                return

            track = results['tracks']['items'][0]
            artist = track['artists'][0]['name']
            track_name = track['name']
            search_query = f"{artist} {track_name}"

            # Search YouTube for the track
            search_opts = self.ydl_opts.copy()
            search_opts['default_search'] = 'ytsearch'
            search_opts['extract_flat'] = True

            with yt_dlp.YoutubeDL(search_opts) as ydl:
                search_results = ydl.extract_info(f"ytsearch:{search_query}", download=False)
                if not search_results or not search_results.get('entries'):
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", f"No YouTube results found for: {track_name} - {artist}", discord.Color.red()))
                    return

                # Get the first result
                yt_result = search_results['entries'][0]
                yt_url = f"https://www.youtube.com/watch?v={yt_result['id']}"
                yt_title = yt_result.get('title', f"{track_name} - {artist}")
                yt_thumbnail = yt_result.get('thumbnail', '')
                yt_duration = self.format_duration(yt_result.get('duration'))

                # Connect to voice channel if not already connected
                channel = ctx.message.author.voice.channel
                if not ctx.voice_client:
                    await channel.connect()
                elif ctx.voice_client.channel != channel:
                    await ctx.voice_client.move_to(channel)

                # Play the song
                await loading_message.delete()
                if ctx.voice_client.is_playing():
                    self.song_queue.append({
                        'url': yt_url,
                        'title': yt_title,
                        'thumbnail': yt_thumbnail,
                        'duration': yt_duration
                    })
                    embed = self.create_embed("Song Added to Queue", f"**{yt_title}**\nDuration: {yt_duration}", discord.Color.green())
                    embed.set_thumbnail(url=yt_thumbnail)
                    await ctx.send(embed=embed)
                else:
                    await self.play_song(ctx, yt_url, yt_title, yt_thumbnail, yt_duration)

        except Exception as e:
            await loading_message.delete()
            await ctx.send(embed=self.create_embed("Error", f"Error searching Spotify: {str(e)}", discord.Color.red()))

    @commands.command(name='mtest')
    async def test_spotify(self, ctx):
        """Test Spotify API connectivity"""
        if not self.spotify:
            await ctx.send(embed=self.create_embed("Spotify Status", "❌ Spotify integration is not configured", discord.Color.red()))
            return
        
        # Test the connection
        connection_ok, connection_msg = self.test_spotify_connection()
        
        if connection_ok:
            embed = self.create_embed("Spotify Status", "✅ Spotify API connection successful", discord.Color.green())
            embed.add_field(name="Status", value="Connected and working", inline=False)
        else:
            embed = self.create_embed("Spotify Status", "❌ Spotify API connection failed", discord.Color.red())
            embed.add_field(name="Error", value=connection_msg, inline=False)
            embed.add_field(name="Troubleshooting", value="Check your SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET environment variables", inline=False)
        
        await ctx.send(embed=embed)

    @commands.command(name='mplaylist')
    async def playlist(self, ctx, *, url):
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return

        # Send loading message
        loading_message = await ctx.send(embed=self.create_embed("Processing", "🎵 Fetching playlist...", discord.Color.blue()))

        try:
            channel = ctx.message.author.voice.channel
            if not ctx.voice_client:
                await channel.connect()
            elif ctx.voice_client.channel != channel:
                await ctx.voice_client.move_to(channel)

            # Handle Spotify playlists
            if self.is_spotify_url(url) and 'playlist/' in url:
                print(f"Debug: Processing Spotify playlist: {url}")
                if not self.spotify:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "Spotify integration is not configured", discord.Color.red()))
                    return
                
                # Test Spotify API connection first
                connection_ok, connection_msg = self.test_spotify_connection()
                if not connection_ok:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Spotify API Error", f"Connection test failed: {connection_msg}", discord.Color.red()))
                    return
                
                playlist_info = self.extract_spotify_playlist_info(url)
                print(f"Debug: Extracted playlist info: {playlist_info}")
                if not playlist_info:
                    await loading_message.delete()
                    # Try to provide more specific error information
                    if "37i9dQZF1E8PvWzWqNEXDO" in url:
                        error_msg = "This playlist ID appears to be invalid or no longer exists. Please check the URL and try again."
                    else:
                        error_msg = "Could not extract Spotify playlist information. The playlist might be private, deleted, or the URL is invalid."
                    await ctx.send(embed=self.create_embed("Playlist Error", error_msg, discord.Color.red()))
                    return
                
                print(f"Debug: Playlist has {len(playlist_info['tracks'])} tracks")
                # Play the first song from the playlist
                first_track = playlist_info['tracks'][0]
                search_query = first_track['search_query']
                print(f"Debug: First track search query: {search_query}")
                
                # Search YouTube for the first track
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    try:
                        search_results = ydl.extract_info(f"ytsearch:{search_query}", download=False)
                        print(f"Debug: YouTube search results: {len(search_results.get('entries', [])) if search_results else 0}")
                        if not search_results or not search_results.get('entries'):
                            await loading_message.delete()
                            await ctx.send(embed=self.create_embed("Error", f"No YouTube results found for: {first_track['title']}", discord.Color.red()))
                            return
                        
                        # Get the first result
                        yt_result = search_results['entries'][0]
                        yt_url = f"https://www.youtube.com/watch?v={yt_result['id']}"
                        yt_title = yt_result.get('title', first_track['title'])
                        yt_thumbnail = yt_result.get('thumbnail', first_track['thumbnail'])
                        yt_duration = self.format_duration(yt_result.get('duration'))
                        
                        print(f"Debug: Playing first track: {yt_title}")
                        # Play the first song
                        await loading_message.delete()
                        await self.play_song(ctx, yt_url, yt_title, yt_thumbnail, yt_duration)
                        
                        # Add the rest to the queue
                        for track in playlist_info['tracks'][1:]:
                            self.song_queue.append({
                                'url': None,  # Will be resolved when played
                                'title': track['title'],
                                'thumbnail': track['thumbnail'],
                                'duration': 'Unknown',
                                'spotify_search': track['search_query']  # Store search query for later
                            })
                        
                        print(f"Debug: Added {len(playlist_info['tracks'])-1} tracks to queue")
                        queue_embed = self.create_embed(
                            "Spotify Playlist Added",
                            f"Added {len(playlist_info['tracks'])} songs from **{playlist_info['name']}** to the queue",
                            discord.Color.green()
                        )
                        await ctx.send(embed=queue_embed)
                        return
                        
                    except Exception as e:
                        print(f"Debug: Error in YouTube search: {e}")
                        await loading_message.delete()
                        await ctx.send(embed=self.create_embed("Error", f"Error searching YouTube for Spotify track: {str(e)}", discord.Color.red()))
                        return

            # Handle YouTube playlists (existing logic)
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                
                if 'entries' not in info:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "This doesn't seem to be a playlist", discord.Color.red()))
                    return

                playlist_title = info.get('title', 'Unknown Playlist')
                entries = info['entries']

                if not entries:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "This playlist is empty", discord.Color.red()))
                    return

                # Play the first song
                first_song = entries.pop(0)
                first_duration = self.format_duration(first_song.get('duration'))
                
                # Delete loading message before playing
                await loading_message.delete()
                
                await self.play_song(ctx, first_song['url'], first_song['title'], first_song.get('thumbnail', ''), first_duration)

                # Add the rest to the queue
                for entry in entries:
                    self.song_queue.append({
                        'url': entry['url'],
                        'title': entry['title'],
                        'thumbnail': entry.get('thumbnail', ''),
                        'duration': self.format_duration(entry.get('duration'))
                    })

                queue_embed = self.create_embed(
                    "Playlist Added",
                    f"Added {len(entries) + 1} songs from **{playlist_title}** to the queue",
                    discord.Color.green()
                )
                await ctx.send(embed=queue_embed)

        except Exception as e:
            await loading_message.delete()
            await ctx.send(embed=self.create_embed("Error", f"An error occurred: {str(e)}", discord.Color.red()))
            return

    def create_embed(self, title, description, color):
        embed = discord.Embed(title=title, description=description, color=color)
        embed.set_footer(text="🎵 MusicBot", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)
        return embed

    async def check_inactivity(self, ctx):
        await asyncio.sleep(self.TIMEOUT_SECONDS)
        if ctx.voice_client and not ctx.voice_client.is_playing():
            await ctx.voice_client.disconnect()
            embed = self.create_embed(
                "Auto Disconnect",
                "Disconnected due to inactivity (2 minutes without playing music)",
                discord.Color.orange()
            )
            await ctx.send(embed=embed)

    def reset_timer(self, ctx):
        if self.inactive_timer:
            self.inactive_timer.cancel()
        self.inactive_timer = asyncio.create_task(self.check_inactivity(ctx))

    def create_progress_bar(self, current, total, length=30):
        try:
            percentage = current / total
            position = int(length * percentage)
            
            # Create YouTube-like progress bar with '━' and '─'
            # Add '⚪' as the position indicator
            bar = '━' * position + '⚪' + '─' * (length - position - 1)
            timestamp = self.format_duration(int(current))
            total_time = self.format_duration(total)
            return f"`{timestamp}` {bar} `{total_time}`"
        except:
            return "Unable to create progress bar"

    async def update_progress_bar(self, ctx, title, thumbnail, total_duration):
        start_time = time.time()
        
        while ctx.voice_client and ctx.voice_client.is_playing():
            current_time = time.time() - start_time
            if current_time >= total_duration:  # Changed > to >=
                # Stop updating when song ends
                break
            
            progress_bar = self.create_progress_bar(current_time, total_duration)
            
            embed = self.create_embed(
                "Now Playing",
                f"**{title}**\n{progress_bar}",
                discord.Color.blue()
            )
            embed.set_thumbnail(url=thumbnail)
            
            # Update the current song message with new progress
            try:
                await self.current_song_message.edit(embed=embed)
            except discord.errors.RateLimitException:
                # If we hit rate limit, wait a bit longer
                await asyncio.sleep(2)
                continue
            except Exception as e:
                print(f"Progress bar update error: {e}")
                break
            
            await asyncio.sleep(1)

        # After song ends or stops, wait 5 seconds and then update the message
        await asyncio.sleep(5)
        try:
            if self.current_song_message:
                if not ctx.voice_client or not ctx.voice_client.is_playing():
                    embed = self.create_embed(
                        "Finished Playing",
                        f"**{title}**",
                        discord.Color.greyple()
                    )
                    await self.current_song_message.edit(embed=embed)
        except Exception as e:
            print(f"Final message update error: {e}")

# Bot events and setup
@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name}')
    await bot.add_cog(MusicBot(bot))

# Get bot token from environment variable
bot_token = os.getenv('DISCORD_BOT_TOKEN')
if not bot_token:
    print("Error: DISCORD_BOT_TOKEN not found in environment variables or .env file")
    exit(1)

bot.run(bot_token)
