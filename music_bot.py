import discord
from discord.ext import commands
import yt_dlp
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
import asyncio
import time
import os
import re
import json
import uuid
from datetime import datetime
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
        self.played_songs = []  # Track all songs that have been played
        self.current_song_message = None
        self.current_playlist_context = None  # {'name': str, 'tracks': list[dict]}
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
        
        # Playlist storage
        self.playlists_file = 'server_playlists.json'
        self.server_playlists = self.load_playlists()
        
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

    # Playlist Commands
    @commands.command(name='plcreate')
    async def create_playlist(self, ctx, *, playlist_name):
        """Create a new server playlist"""
        if not playlist_name or len(playlist_name.strip()) == 0:
            await ctx.send(embed=self.create_embed("Error", "Please provide a playlist name", discord.Color.red()))
            return
        
        playlist_name = playlist_name.strip()
        
        # Check if playlist name already exists
        server_playlists = self.get_server_playlists(ctx.guild.id)
        for playlist in server_playlists.values():
            if playlist['name'].lower() == playlist_name.lower():
                await ctx.send(embed=self.create_embed("Error", f"A playlist named '{playlist_name}' already exists in this server", discord.Color.red()))
                return
        
        # Create the playlist
        playlist_data = self._create_playlist_data(
            ctx.guild.id, 
            playlist_name, 
            ctx.author.id, 
            ctx.author.display_name
        )
        
        embed = self.create_embed(
            "Playlist Created", 
            f"**{playlist_name}** has been created successfully!\nUse `!playlist_add` to add songs to it.", 
            discord.Color.green()
        )
        embed.add_field(name="Creator", value=ctx.author.display_name, inline=True)
        embed.add_field(name="Songs", value="0", inline=True)
        await ctx.send(embed=embed)

    @commands.command(name='playlist_list', aliases=['pllist'])
    async def list_playlists(self, ctx):
        """List all playlists in the server with interactive selection"""
        server_playlists = self.get_server_playlists(ctx.guild.id)
        
        if not server_playlists:
            await ctx.send(embed=self.create_embed("No Playlists", "This server has no playlists yet. Create one with `!plcreate`", discord.Color.orange()))
            return
        
        # Create select options for playlists with songs
        options = []
        for playlist in server_playlists.values():
            song_count = len(playlist['songs'])
            if song_count > 0:  # Only show playlists with songs
                options.append(discord.SelectOption(
                    label=playlist['name'],
                    description=f"{song_count} songs • Created by {playlist['creator_name']}",
                    value=playlist['name']
                ))
        
        if not options:
            await ctx.send(embed=self.create_embed("No Playlists", "No playlists with songs found. Add some songs to playlists first!", discord.Color.orange()))
            return
        
        # Create and send the view
        view = self.PlaylistSelectView(server_playlists, self, ctx)
        view.children[0].options = options[:25]  # Discord limit is 25 options
        
        embed = self.create_embed(
            "🎵 Server Playlists", 
            f"Found {len(server_playlists)} playlist(s). Choose one to play:", 
            discord.Color.blue()
        )
        
        # Add playlist info
        for playlist in server_playlists.values():
            song_count = len(playlist['songs'])
            created_date = datetime.fromisoformat(playlist['created_at']).strftime("%Y-%m-%d")
            embed.add_field(
                name=f"🎵 {playlist['name']}", 
                value=f"**Songs:** {song_count} | **Creator:** {playlist['creator_name']} | **Created:** {created_date}", 
                inline=False
            )
        
        view.message = await ctx.send(embed=embed, view=view)

    @commands.command(name='playlist_add', aliases=['pladd'])
    async def add_to_playlist(self, ctx, playlist_name, *, song_query):
        """Add a song to a playlist"""
        # Find the playlist
        server_playlists = self.get_server_playlists(ctx.guild.id)
        target_playlist = None
        playlist_id = None
        
        for pid, playlist in server_playlists.items():
            if playlist['name'].lower() == playlist_name.lower():
                target_playlist = playlist
                playlist_id = pid
                break
        
        if not target_playlist:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' not found. Use `!playlist_list` to see available playlists", discord.Color.red()))
            return
        
        # Get song information (similar to play command)
        loading_message = await self.animated_loading(ctx, "Adding song to playlist")
        
        try:
            song_data = None
            
            # Check if it's a URL
            if song_query.startswith('http://') or song_query.startswith('https://'):
                if self.is_spotify_url(song_query) and 'track/' in song_query:
                    # Handle Spotify track
                    track_info = self.extract_spotify_track_info(song_query)
                    if track_info:
                        song_data = {
                            'title': track_info['title'],
                            'artist': track_info['artist'],
                            'track_name': track_info['track_name'],
                            'url': song_query,
                            'search_query': track_info['search_query'],
                            'thumbnail': track_info['thumbnail'],
                            'duration': track_info['duration'],
                            'added_by': ctx.author.display_name,
                            'added_at': datetime.now().isoformat()
                        }
                else:
                    # Handle YouTube URL
                    with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                        info = ydl.extract_info(song_query, download=False)
                        if info:
                            if 'entries' in info:
                                video_info = info['entries'][0]
                            else:
                                video_info = info
                            
                            song_data = {
                                'title': video_info.get('title', 'Unknown Title'),
                                'url': song_query,
                                'thumbnail': video_info.get('thumbnail', ''),
                                'duration': self.format_duration(video_info.get('duration')),
                                'added_by': ctx.author.display_name,
                                'added_at': datetime.now().isoformat()
                            }
            else:
                # Search YouTube
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    search_results = ydl.extract_info(f"ytsearch:{song_query}", download=False)
                    if search_results and search_results.get('entries'):
                        result = search_results['entries'][0]
                        song_data = {
                            'title': result.get('title', 'Unknown Title'),
                            'url': f"https://www.youtube.com/watch?v={result['id']}",
                            'thumbnail': result.get('thumbnail', ''),
                            'duration': self.format_duration(result.get('duration')),
                            'added_by': ctx.author.display_name,
                            'added_at': datetime.now().isoformat()
                        }
            
            if not song_data:
                await loading_message.delete()
                await ctx.send(embed=self.create_embed("Error", "Could not find song information", discord.Color.red()))
                return
            
            # Add to playlist
            success = self.add_song_to_playlist(ctx.guild.id, playlist_id, song_data)
            
            if success:
                await loading_message.delete()
                embed = self.create_embed(
                    "Song Added", 
                    f"**{song_data['title']}** has been added to **{playlist_name}**", 
                    discord.Color.green()
                )
                embed.set_thumbnail(url=song_data.get('thumbnail', ''))
                embed.add_field(name="Duration", value=song_data.get('duration', 'Unknown'), inline=True)
                embed.add_field(name="Added by", value=ctx.author.display_name, inline=True)
                await ctx.send(embed=embed)
            else:
                await loading_message.delete()
                await ctx.send(embed=self.create_embed("Error", "Failed to add song to playlist", discord.Color.red()))
                
        except Exception as e:
            await loading_message.delete()
            await ctx.send(embed=self.create_embed("Error", f"An error occurred: {str(e)}", discord.Color.red()))

    @commands.command(name='playlist_show', aliases=['plshow'])
    async def show_playlist(self, ctx, *, playlist_name):
        """Show songs in a specific playlist"""
        server_playlists = self.get_server_playlists(ctx.guild.id)
        target_playlist = None
        
        for playlist in server_playlists.values():
            if playlist['name'].lower() == playlist_name.lower():
                target_playlist = playlist
                break
        
        if not target_playlist:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' not found", discord.Color.red()))
            return
        
        songs = target_playlist['songs']
        if not songs:
            embed = self.create_embed(
                f"🎵 {target_playlist['name']}", 
                "This playlist is empty", 
                discord.Color.orange()
            )
        else:
            # Calculate total duration
            total_seconds = 0
            for song in songs:
                duration_str = song.get('duration', '0:00')
                if isinstance(duration_str, int):
                    total_seconds += duration_str
                elif isinstance(duration_str, str) and duration_str != 'Unknown':
                    # Parse duration string (format: MM:SS or HH:MM:SS)
                    parts = duration_str.split(':')
                    if len(parts) == 2:  # MM:SS
                        total_seconds += int(parts[0]) * 60 + int(parts[1])
                    elif len(parts) == 3:  # HH:MM:SS
                        total_seconds += int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
            
            # Format total duration
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            if hours > 0:
                total_duration = f"{hours}:{minutes:02d}:{seconds:02d}"
            else:
                total_duration = f"{minutes}:{seconds:02d}"
            
            # Build song list
            song_list = []
            for i, song in enumerate(songs, 1):
                song_list.append(f"{i}. {song['title']}")
            
            # Split into chunks if too long for one embed
            song_text = '\n'.join(song_list)
            max_desc_length = 4000  # Leave some room for header
            
            if len(song_text) > max_desc_length:
                # Split the songs into multiple messages
                chunks = []
                current_chunk = []
                current_length = 0
                
                for song_line in song_list:
                    line_length = len(song_line) + 1  # +1 for newline
                    if current_length + line_length > max_desc_length:
                        chunks.append('\n'.join(current_chunk))
                        current_chunk = [song_line]
                        current_length = line_length
                    else:
                        current_chunk.append(song_line)
                        current_length += line_length
                
                if current_chunk:
                    chunks.append('\n'.join(current_chunk))
                
                # Send first chunk with header
                embed = self.create_embed(
                    f"🎵 {target_playlist['name']}", 
                    f"**{len(songs)} songs** | **Created by:** {target_playlist['creator_name']} | **Total duration:** {total_duration}\n\n{chunks[0]}", 
                    discord.Color.blue()
                )
                await ctx.send(embed=embed)
                
                # Send remaining chunks
                for chunk in chunks[1:]:
                    embed = self.create_embed(
                        f"🎵 {target_playlist['name']} (continued)", 
                        chunk, 
                        discord.Color.blue()
                    )
                    await ctx.send(embed=embed)
            else:
                # All songs fit in one embed
                embed = self.create_embed(
                    f"🎵 {target_playlist['name']}", 
                    f"**{len(songs)} songs** | **Created by:** {target_playlist['creator_name']} | **Total duration:** {total_duration}\n\n{song_text}", 
                    discord.Color.blue()
                )
                await ctx.send(embed=embed)

    @commands.command(name='playlist_play', aliases=['plplay'])
    async def play_playlist(self, ctx, *, playlist_name):
        """Play a server playlist"""
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return
        
        # Find the playlist
        server_playlists = self.get_server_playlists(ctx.guild.id)
        target_playlist = None
        
        for playlist in server_playlists.values():
            if playlist['name'].lower() == playlist_name.lower():
                target_playlist = playlist
                break
        
        if not target_playlist:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' not found", discord.Color.red()))
            return
        
        if not target_playlist['songs']:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' is empty", discord.Color.red()))
            return
        
        # Connect to voice channel
        channel = ctx.message.author.voice.channel
        if not ctx.voice_client:
            vc = await channel.connect()
            vc.bitrate = 384000
        elif ctx.voice_client.channel != channel:
            await ctx.voice_client.move_to(channel)
            ctx.voice_client.bitrate = 384000
        
        # Add all songs to queue
        added_count = 0
        for song in target_playlist['songs']:
            if song.get('search_query'):
                # Spotify track that needs to be resolved
                self.song_queue.append({
                    'url': None,
                    'title': song['title'],
                    'thumbnail': song.get('thumbnail', ''),
                    'duration': song.get('duration', 'Unknown'),
                    'spotify_search': song['search_query']
                })
            else:
                # Regular YouTube track
                self.song_queue.append({
                    'url': song['url'],
                    'title': song['title'],
                    'thumbnail': song.get('thumbnail', ''),
                    'duration': song.get('duration', 'Unknown')
                })
            added_count += 1
        
        # Play first song if nothing is playing
        if not ctx.voice_client.is_playing():
            first_song = self.song_queue.pop(0)
            if first_song.get('spotify_search'):
                # Resolve Spotify track
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    search_results = ydl.extract_info(f"ytsearch:{first_song['spotify_search']}", download=False)
                    if search_results and search_results.get('entries'):
                        yt_result = search_results['entries'][0]
                        first_song['url'] = f"https://www.youtube.com/watch?v={yt_result['id']}"
                        first_song['title'] = yt_result.get('title', first_song['title'])
                        first_song['thumbnail'] = yt_result.get('thumbnail', first_song['thumbnail'])
                        first_song['duration'] = self.format_duration(yt_result.get('duration'))
            
            await self.play_song(ctx, first_song['url'], first_song['title'], first_song['thumbnail'], first_song['duration'])
        
        embed = self.create_embed(
            "Playlist Added to Queue", 
            f"Added **{added_count} songs** from **{playlist_name}** to the queue", 
            discord.Color.green()
        )
        await ctx.send(embed=embed)

    @commands.command(name='playlist_remove', aliases=['plremove'])
    async def remove_from_playlist(self, ctx, playlist_name, song_number):
        """Remove a song from a playlist by number"""
        try:
            song_index = int(song_number) - 1
        except ValueError:
            await ctx.send(embed=self.create_embed("Error", "Please provide a valid song number", discord.Color.red()))
            return
        
        # Find the playlist
        server_playlists = self.get_server_playlists(ctx.guild.id)
        target_playlist = None
        playlist_id = None
        
        for pid, playlist in server_playlists.values():
            if playlist['name'].lower() == playlist_name.lower():
                target_playlist = playlist
                playlist_id = pid
                break
        
        if not target_playlist:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' not found", discord.Color.red()))
            return
        
        # Remove the song
        removed_song = self.remove_song_from_playlist(ctx.guild.id, playlist_id, song_index)
        
        if removed_song:
            embed = self.create_embed(
                "Song Removed", 
                f"**{removed_song['title']}** has been removed from **{playlist_name}**", 
                discord.Color.green()
            )
        else:
            embed = self.create_embed(
                "Error", 
                f"Song number {song_number} not found in playlist '{playlist_name}'", 
                discord.Color.red()
            )
        
        await ctx.send(embed=embed)

    @commands.command(name='playlist_delete', aliases=['pldelete'])
    async def delete_playlist(self, ctx, *, playlist_name):
        """Delete a playlist (only creator can delete)"""
        server_playlists = self.get_server_playlists(ctx.guild.id)
        target_playlist = None
        playlist_id = None
        
        for pid, playlist in server_playlists.items():
            if playlist['name'].lower() == playlist_name.lower():
                target_playlist = playlist
                playlist_id = pid
                break
        
        if not target_playlist:
            await ctx.send(embed=self.create_embed("Error", f"Playlist '{playlist_name}' not found", discord.Color.red()))
            return
        
        # Check if user is the creator
        if target_playlist['creator_id'] != ctx.author.id:
            await ctx.send(embed=self.create_embed("Error", "Only the playlist creator can delete this playlist", discord.Color.red()))
            return
        
        # Delete the playlist
        deleted_playlist = self.delete_server_playlist(ctx.guild.id, playlist_id)
        
        if deleted_playlist:
            embed = self.create_embed(
                "Playlist Deleted", 
                f"**{deleted_playlist['name']}** has been deleted", 
                discord.Color.green()
            )
        else:
            embed = self.create_embed("Error", "Failed to delete playlist", discord.Color.red())
        
        await ctx.send(embed=embed)

    @commands.command(name='playlist_help', aliases=['plhelp'])
    async def playlist_help(self, ctx):
        """Show help for playlist commands"""
        embed = self.create_embed(
            "🎵 Playlist Commands Help", 
            "Here are all the available playlist commands for this server:", 
            discord.Color.blue()
        )
        
        embed.add_field(
            name="📝 Create & Manage", 
            value="`!playlist_create <name>` - Create a new playlist\n`!playlist_list` - List all server playlists\n`!playlist_show <name>` - Show songs in a playlist", 
            inline=False
        )
        
        embed.add_field(
            name="🎵 Add & Remove Songs", 
            value="`!playlist_add <playlist> <song>` - Add song to playlist\n`!playlist_remove <playlist> <number>` - Remove song by number", 
            inline=False
        )
        
        embed.add_field(
            name="▶️ Play & Delete", 
            value="`!playlist_play <name>` - Play a playlist\n`!playlist_delete <name>` - Delete playlist (creator only)", 
            inline=False
        )
        
        embed.add_field(
            name="💡 Tips", 
            value="• You can add songs by name, YouTube URL, or Spotify URL\n• Only playlist creators can delete their playlists\n• All playlists are server-specific", 
            inline=False
        )
        
        embed.add_field(
            name="Shortcuts", 
            value="`!plcreate`, `!pllist`, `!plshow`, `!pladd`, `!plplay`, `!plremove`, `!pldelete`", 
            inline=False
        )
        
        await ctx.send(embed=embed)

    # Interactive UI Components
    class PlaylistSelectView(discord.ui.View):
        def __init__(self, playlists, bot_instance, ctx):
            super().__init__(timeout=60)
            self.playlists = playlists
            self.bot_instance = bot_instance
            self.ctx = ctx
        
        @discord.ui.select(
            placeholder="Choose a playlist to play...",
            options=[]
        )
        async def select_playlist(self, interaction: discord.Interaction, select: discord.ui.Select):
            if not interaction.user.voice:
                await interaction.response.send_message("You need to be in a voice channel to play music!", ephemeral=True)
                return
            
            playlist_name = select.values[0]
            await interaction.response.defer()
            
            # Find and play the selected playlist
            server_playlists = self.bot_instance.get_server_playlists(self.ctx.guild.id)
            target_playlist = None
            
            for playlist in server_playlists.values():
                if playlist['name'] == playlist_name:
                    target_playlist = playlist
                    break
            
            if not target_playlist or not target_playlist['songs']:
                await interaction.followup.send("Playlist not found or empty!", ephemeral=True)
                return
            
            # Connect to voice channel
            channel = interaction.user.voice.channel
            if not self.ctx.voice_client:
                vc = await channel.connect()
                vc.bitrate = 384000
            elif self.ctx.voice_client.channel != channel:
                await self.ctx.voice_client.move_to(channel)
                self.ctx.voice_client.bitrate = 384000
            
            # Add all songs to queue
            added_count = 0
            for song in target_playlist['songs']:
                if song.get('search_query'):
                    self.bot_instance.song_queue.append({
                        'url': None,
                        'title': song['title'],
                        'thumbnail': song.get('thumbnail', ''),
                        'duration': song.get('duration', 'Unknown'),
                        'spotify_search': song['search_query']
                    })
                else:
                    self.bot_instance.song_queue.append({
                        'url': song['url'],
                        'title': song['title'],
                        'thumbnail': song.get('thumbnail', ''),
                        'duration': song.get('duration', 'Unknown')
                    })
                added_count += 1
            
            # Play first song if nothing is playing
            if not self.ctx.voice_client.is_playing():
                first_song = self.bot_instance.song_queue.pop(0)
                if first_song.get('spotify_search'):
                    # Resolve Spotify track
                    search_opts = self.bot_instance.ydl_opts.copy()
                    search_opts['default_search'] = 'ytsearch'
                    search_opts['extract_flat'] = True
                    
                    with yt_dlp.YoutubeDL(search_opts) as ydl:
                        search_results = ydl.extract_info(f"ytsearch:{first_song['spotify_search']}", download=False)
                        if search_results and search_results.get('entries'):
                            yt_result = search_results['entries'][0]
                            first_song['url'] = f"https://www.youtube.com/watch?v={yt_result['id']}"
                            first_song['title'] = yt_result.get('title', first_song['title'])
                            first_song['thumbnail'] = yt_result.get('thumbnail', first_song['thumbnail'])
                            first_song['duration'] = self.bot_instance.format_duration(yt_result.get('duration'))
                
                await self.bot_instance.play_song(self.ctx, first_song['url'], first_song['title'], first_song['thumbnail'], first_song['duration'])
            
            embed = self.bot_instance.create_embed(
                "Playlist Added to Queue", 
                f"Added **{added_count} songs** from **{playlist_name}** to the queue", 
                discord.Color.green()
            )
            await interaction.followup.send(embed=embed)
            # Track current playlist context for jump functionality
            try:
                self.bot_instance.current_playlist_context = {
                    'name': target_playlist['name'],
                    'tracks': target_playlist['songs']
                }
            except Exception:
                pass
        
        async def on_timeout(self):
            # Disable all buttons when view times out
            for item in self.children:
                item.disabled = True
            try:
                await self.message.edit(view=self)
            except:
                pass

    class PlaylistJumpOrSelectView(discord.ui.View):
        def __init__(self, bot_instance, ctx, current_playlist_context, server_playlists):
            super().__init__(timeout=60)
            self.bot_instance = bot_instance
            self.ctx = ctx
            self.current_playlist_context = current_playlist_context
            self.server_playlists = server_playlists

            # If a playlist is running, add a track jump select
            if current_playlist_context and current_playlist_context.get('tracks'):
                tracks = current_playlist_context['tracks'][:25]  # Discord limit 25
                options = []
                for i, track in enumerate(tracks):
                    title = track.get('title') or track.get('track_name') or 'Unknown'
                    options.append(discord.SelectOption(label=f"{i+1}. {title}"[:100], value=str(i)))

                select = discord.ui.Select(placeholder="Jump to a song in current playlist...", options=options, custom_id="jump_track_select")
                select.callback = self.on_jump_select
                self.add_item(select)

            # Always add server playlist selector as extra
            playlist_options = []
            for pl in self.server_playlists.values():
                song_count = len(pl.get('songs', []))
                if song_count > 0:
                    playlist_options.append(discord.SelectOption(
                        label=pl['name'][:100],
                        description=f"{song_count} songs"[:100],
                        value=pl['name']
                    ))

            if playlist_options:
                pl_select = discord.ui.Select(placeholder="Or select a server playlist to play...", options=playlist_options[:25], custom_id="server_playlist_select")
                pl_select.callback = self.on_playlist_select
                self.add_item(pl_select)

        async def on_jump_select(self, interaction: discord.Interaction):
            try:
                await interaction.response.defer(ephemeral=True)
            except Exception:
                pass
            try:
                idx_str = interaction.data.get('values', ['0'])[0]
                idx = int(idx_str)
                await self.bot_instance.jump_to_song_from_current_playlist(self.ctx, idx)
                await interaction.followup.send(f"Jumped to song #{idx+1}.", ephemeral=True)
            except Exception as e:
                await interaction.followup.send(f"Failed to jump: {e}", ephemeral=True)

        async def on_playlist_select(self, interaction: discord.Interaction):
            try:
                await interaction.response.defer(ephemeral=True)
            except Exception:
                pass
            try:
                selected_name = interaction.data.get('values', [None])[0]
                if not selected_name:
                    await interaction.followup.send("Invalid selection.", ephemeral=True)
                    return
                # Reuse existing interactive playlist play flow
                server_playlists = self.server_playlists
                target_playlist = None
                for pl in server_playlists.values():
                    if pl['name'] == selected_name:
                        target_playlist = pl
                        break
                if not target_playlist or not target_playlist.get('songs'):
                    await interaction.followup.send("Playlist not found or empty.", ephemeral=True)
                    return

                # Set current playlist context
                self.bot_instance.current_playlist_context = {
                    'name': target_playlist['name'],
                    'tracks': target_playlist['songs']
                }

                # Ensure voice connection
                channel = interaction.user.voice.channel if interaction.user.voice else None
                if channel:
                    if not self.ctx.voice_client:
                        vc = await channel.connect()
                        vc.bitrate = 384000
                    elif self.ctx.voice_client.channel != channel:
                        await self.ctx.voice_client.move_to(channel)
                        self.ctx.voice_client.bitrate = 384000

                # Queue all songs
                added_count = 0
                for song in target_playlist['songs']:
                    if song.get('search_query') and not song.get('url'):
                        self.bot_instance.song_queue.append({
                            'url': None,
                            'title': song.get('title', 'Unknown'),
                            'thumbnail': song.get('thumbnail', ''),
                            'duration': song.get('duration', 'Unknown'),
                            'spotify_search': song['search_query']
                        })
                    else:
                        self.bot_instance.song_queue.append({
                            'url': song.get('url'),
                            'title': song.get('title', 'Unknown'),
                            'thumbnail': song.get('thumbnail', ''),
                            'duration': song.get('duration', 'Unknown')
                        })
                    added_count += 1

                # Play first if idle
                if self.ctx.voice_client and not self.ctx.voice_client.is_playing() and self.bot_instance.song_queue:
                    first_song = self.bot_instance.song_queue.pop(0)
                    if first_song.get('spotify_search'):
                        search_opts = self.bot_instance.ydl_opts.copy()
                        search_opts['default_search'] = 'ytsearch'
                        search_opts['extract_flat'] = True
                        with yt_dlp.YoutubeDL(search_opts) as ydl:
                            search_results = ydl.extract_info(f"ytsearch:{first_song['spotify_search']}", download=False)
                            if search_results and search_results.get('entries'):
                                yt_result = search_results['entries'][0]
                                first_song['url'] = f"https://www.youtube.com/watch?v={yt_result['id']}"
                                first_song['title'] = yt_result.get('title', first_song['title'])
                                first_song['thumbnail'] = yt_result.get('thumbnail', first_song['thumbnail'])
                                first_song['duration'] = self.bot_instance.format_duration(yt_result.get('duration'))
                    await self.bot_instance.play_song(self.ctx, first_song['url'], first_song['title'], first_song['thumbnail'], first_song['duration'])

                await interaction.followup.send(f"Added {added_count} songs from {selected_name}.", ephemeral=True)
            except Exception as e:
                await interaction.followup.send(f"Failed to start playlist: {e}", ephemeral=True)

    @commands.command(name='playlist_play_interactive', aliases=['plplayi'])
    async def play_playlist_interactive(self, ctx):
        """Play a playlist with interactive selection"""
        if not ctx.message.author.voice:
            await ctx.send(embed=self.create_embed("Error", "You are not connected to a voice channel", discord.Color.red()))
            return
        
        server_playlists = self.get_server_playlists(ctx.guild.id)
        
        if not server_playlists:
            await ctx.send(embed=self.create_embed("No Playlists", "This server has no playlists yet. Create one with `!playlist_create`", discord.Color.orange()))
            return
        
        # Create select options
        options = []
        for playlist in server_playlists.values():
            song_count = len(playlist['songs'])
            if song_count > 0:  # Only show playlists with songs
                options.append(discord.SelectOption(
                    label=playlist['name'],
                    description=f"{song_count} songs • Created by {playlist['creator_name']}",
                    value=playlist['name']
                ))
        
        if not options:
            await ctx.send(embed=self.create_embed("No Playlists", "No playlists with songs found. Add some songs to playlists first!", discord.Color.orange()))
            return
        
        # Create and send the view
        view = self.PlaylistSelectView(server_playlists, self, ctx)
        view.children[0].options = options[:25]  # Discord limit is 25 options
        
        embed = self.create_embed(
            "🎵 Select a Playlist to Play", 
            "Choose a playlist from the dropdown below:", 
            discord.Color.blue()
        )
        
        view.message = await ctx.send(embed=embed, view=view)

    @commands.command(name='playlist_quickstart', aliases=['plquick'])
    async def playlist_quickstart(self, ctx):
        """Quick start guide for playlists"""
        embed = self.create_embed(
            "🚀 Playlist Quick Start Guide", 
            "Get started with server playlists in just a few steps!", 
            discord.Color.green()
        )
        
        embed.add_field(
            name="Step 1: Create a Playlist", 
            value="`!playlist_create My Awesome Playlist`", 
            inline=False
        )
        
        embed.add_field(
            name="Step 2: Add Songs", 
            value="`!playlist_add My Awesome Playlist Never Gonna Give You Up`\n`!playlist_add My Awesome Playlist https://youtube.com/watch?v=...`", 
            inline=False
        )
        
        embed.add_field(
            name="Step 3: Play Your Playlist", 
            value="`!playlist_play My Awesome Playlist`\nOr use the interactive version: `!playlist_play_interactive`", 
            inline=False
        )
        
        embed.add_field(
            name="Step 4: Manage Your Playlist", 
            value="`!playlist_show My Awesome Playlist` - View songs\n`!playlist_remove My Awesome Playlist 1` - Remove song #1", 
            inline=False
        )
        
        embed.add_field(
            name="💡 Pro Tips", 
            value="• Use `!playlist_help` for all commands\n• Playlists are server-specific\n• Anyone can add songs, only creators can delete playlists\n• Supports YouTube URLs, Spotify URLs, and song names", 
            inline=False
        )
        
        await ctx.send(embed=embed)

    @commands.command(name='playlist_stats', aliases=['plstats'])
    async def playlist_stats(self, ctx):
        """Show playlist statistics for the server"""
        server_playlists = self.get_server_playlists(ctx.guild.id)
        
        if not server_playlists:
            await ctx.send(embed=self.create_embed("No Playlists", "This server has no playlists yet", discord.Color.orange()))
            return
        
        total_playlists = len(server_playlists)
        total_songs = sum(len(playlist['songs']) for playlist in server_playlists.values())
        
        # Find most popular playlist (most songs)
        most_popular = max(server_playlists.values(), key=lambda p: len(p['songs']))
        
        # Count songs by source
        youtube_songs = 0
        spotify_songs = 0
        search_songs = 0
        
        for playlist in server_playlists.values():
            for song in playlist['songs']:
                if song.get('search_query'):
                    spotify_songs += 1
                elif song.get('url', '').startswith('https://www.youtube.com'):
                    youtube_songs += 1
                else:
                    search_songs += 1
        
        embed = self.create_embed(
            f"📊 Playlist Statistics for {ctx.guild.name}", 
            f"Server playlist overview and statistics", 
            discord.Color.blue()
        )
        
        embed.add_field(name="Total Playlists", value=str(total_playlists), inline=True)
        embed.add_field(name="Total Songs", value=str(total_songs), inline=True)
        embed.add_field(name="Most Popular", value=f"{most_popular['name']} ({len(most_popular['songs'])} songs)", inline=True)
        
        embed.add_field(
            name="Songs by Source", 
            value=f"🎵 YouTube: {youtube_songs}\n🎧 Spotify: {spotify_songs}\n🔍 Search: {search_songs}", 
            inline=False
        )
        
        # Show recent playlists
        recent_playlists = sorted(server_playlists.values(), key=lambda p: p['created_at'], reverse=True)[:3]
        recent_text = "\n".join([f"• {p['name']} ({len(p['songs'])} songs)" for p in recent_playlists])
        embed.add_field(name="Recent Playlists", value=recent_text or "None", inline=False)
        
        await ctx.send(embed=embed)

    def create_embed(self, title, description, color):
        embed = discord.Embed(title=title, description=description, color=color)
        embed.set_footer(text="🎵 MusicBot", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)
        return embed

    # Playlist Management Functions
    def load_playlists(self):
        """Load playlists from JSON file"""
        try:
            if os.path.exists(self.playlists_file):
                with open(self.playlists_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return {}
        except Exception as e:
            print(f"Error loading playlists: {e}")
            return {}

    def save_playlists(self):
        """Save playlists to JSON file"""
        try:
            with open(self.playlists_file, 'w', encoding='utf-8') as f:
                json.dump(self.server_playlists, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving playlists: {e}")

    def get_server_playlists(self, guild_id):
        """Get all playlists for a specific server"""
        return self.server_playlists.get(str(guild_id), {})

    def _create_playlist_data(self, guild_id, playlist_name, creator_id, creator_name):
        """Create a new playlist for a server"""
        playlist_id = str(uuid.uuid4())
        playlist_data = {
            'id': playlist_id,
            'name': playlist_name,
            'creator_id': creator_id,
            'creator_name': creator_name,
            'created_at': datetime.now().isoformat(),
            'songs': [],
            'description': f"Created by {creator_name}"
        }
        
        if str(guild_id) not in self.server_playlists:
            self.server_playlists[str(guild_id)] = {}
        
        self.server_playlists[str(guild_id)][playlist_id] = playlist_data
        self.save_playlists()
        return playlist_data

    def add_song_to_playlist(self, guild_id, playlist_id, song_data):
        """Add a song to a specific playlist"""
        if str(guild_id) in self.server_playlists and playlist_id in self.server_playlists[str(guild_id)]:
            self.server_playlists[str(guild_id)][playlist_id]['songs'].append(song_data)
            self.save_playlists()
            return True
        return False

    def remove_song_from_playlist(self, guild_id, playlist_id, song_index):
        """Remove a song from a playlist by index"""
        if (str(guild_id) in self.server_playlists and 
            playlist_id in self.server_playlists[str(guild_id)] and
            0 <= song_index < len(self.server_playlists[str(guild_id)][playlist_id]['songs'])):
            removed_song = self.server_playlists[str(guild_id)][playlist_id]['songs'].pop(song_index)
            self.save_playlists()
            return removed_song
        return None

    def delete_server_playlist(self, guild_id, playlist_id):
        """Delete a playlist"""
        if (str(guild_id) in self.server_playlists and 
            playlist_id in self.server_playlists[str(guild_id)]):
            deleted_playlist = self.server_playlists[str(guild_id)].pop(playlist_id)
            self.save_playlists()
            return deleted_playlist
        return None

    def get_playlist(self, guild_id, playlist_id):
        """Get a specific playlist"""
        if (str(guild_id) in self.server_playlists and 
            playlist_id in self.server_playlists[str(guild_id)]):
            return self.server_playlists[str(guild_id)][playlist_id]
        return None

    @commands.command(name='save_current_playlist', aliases=['saveplaylist', 'spl'])
    async def save_current_playlist(self, ctx, playlist_name, *, playlist_url):
        """Create a new server playlist from a YouTube or Spotify playlist URL"""
        if not playlist_name or len(playlist_name.strip()) == 0:
            await ctx.send(embed=self.create_embed("Error", "Please provide a playlist name", discord.Color.red()))
            return
        
        if not playlist_url or len(playlist_url.strip()) == 0:
            await ctx.send(embed=self.create_embed("Error", "Please provide a YouTube or Spotify playlist URL", discord.Color.red()))
            return
        
        playlist_name = playlist_name.strip()
        playlist_url = playlist_url.strip()
        
        # Check if playlist name already exists
        server_playlists = self.get_server_playlists(ctx.guild.id)
        for playlist in server_playlists.values():
            if playlist['name'].lower() == playlist_name.lower():
                await ctx.send(embed=self.create_embed("Error", f"A playlist named '{playlist_name}' already exists in this server", discord.Color.red()))
                return
        
        # Show loading animation
        loading_message = await self.animated_loading(ctx, f"Fetching playlist from URL")
        
        try:
            songs_to_add = []
            
            # Check if it's a Spotify playlist
            if self.is_spotify_url(playlist_url) and 'playlist/' in playlist_url:
                playlist_info = self.extract_spotify_playlist_info(playlist_url)
                if not playlist_info:
                    await loading_message.delete()
                    await ctx.send(embed=self.create_embed("Error", "Failed to fetch Spotify playlist. Make sure the URL is valid and the playlist is public.", discord.Color.red()))
                    return
                
                # Convert Spotify tracks to song data
                for track in playlist_info['tracks']:
                    song_data = {
                        'title': track['title'],
                        'url': '',
                        'thumbnail': track.get('thumbnail', ''),
                        'duration': 'Unknown',
                        'search_query': track['search_query'],
                        'added_by': ctx.author.display_name,
                        'added_at': datetime.now().isoformat()
                    }
                    songs_to_add.append(song_data)
            
            # Try to fetch as YouTube playlist (works for any yt_dlp supported playlist)
            else:
                with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                    playlist_info = ydl.extract_info(playlist_url, download=False)
                    
                    print(f"Debug SPL: playlist_info keys: {playlist_info.keys() if playlist_info else 'None'}")
                    print(f"Debug SPL: entries count: {len(playlist_info.get('entries', [])) if playlist_info else 0}")
                    
                    if not playlist_info or 'entries' not in playlist_info:
                        await loading_message.delete()
                        await ctx.send(embed=self.create_embed("Error", "Failed to fetch playlist. Make sure the URL is valid.", discord.Color.red()))
                        return
                    
                    # Extract video information
                    for idx, entry in enumerate(playlist_info['entries']):
                        if entry:  # Some entries might be None if video is unavailable
                            print(f"Debug SPL: Entry {idx} - title: {entry.get('title')}, id: {entry.get('id')}, url: {entry.get('url')}")
                            
                            # Build URL from entry (handles flat extraction)
                            video_url = entry.get('url')
                            if not video_url and entry.get('id'):
                                video_url = f"https://www.youtube.com/watch?v={entry['id']}"
                            
                            song_data = {
                                'title': entry.get('title', 'Unknown Title'),
                                'url': video_url,
                                'thumbnail': entry.get('thumbnail', ''),
                                'duration': self.format_duration(entry.get('duration')),
                                'added_by': ctx.author.display_name,
                                'added_at': datetime.now().isoformat()
                            }
                            songs_to_add.append(song_data)
                            print(f"Debug SPL: Added song {idx+1}: {song_data['title']}")
                    
                    print(f"Debug SPL: Total songs added: {len(songs_to_add)}")
            
            if not songs_to_add:
                await loading_message.delete()
                await ctx.send(embed=self.create_embed("Error", "No songs found in the playlist", discord.Color.red()))
                return
            
            # Create the playlist
            playlist_data = self._create_playlist_data(
                ctx.guild.id, 
                playlist_name, 
                ctx.author.id, 
                ctx.author.display_name
            )
            
            # Add all songs to the playlist
            added_count = 0
            for song_data in songs_to_add:
                self.add_song_to_playlist(ctx.guild.id, playlist_data['id'], song_data)
                added_count += 1
            
            await loading_message.delete()
            
            embed = self.create_embed(
                "Playlist Created", 
                f"**{playlist_name}** has been created with **{added_count} songs**!", 
                discord.Color.green()
            )
            embed.add_field(name="Creator", value=ctx.author.display_name, inline=True)
            embed.add_field(name="Songs Added", value=str(added_count), inline=True)
            embed.add_field(name="Source", value="Spotify" if self.is_spotify_url(playlist_url) else "YouTube", inline=True)
            await ctx.send(embed=embed)
            
        except Exception as e:
            await loading_message.delete()
            await ctx.send(embed=self.create_embed("Error", f"An error occurred while fetching the playlist: {str(e)}", discord.Color.red()))
            print(f"Error in save_current_playlist: {e}")
            import traceback
            traceback.print_exc()

    @commands.command(name='clear_session', aliases=['clearsession', 'cs'])
    async def clear_session(self, ctx):
        """Clear the current session history (played songs and queue)"""
        self.played_songs.clear()
        self.song_queue.clear()
        await ctx.send(embed=self.create_embed("Session Cleared", "Current session history has been cleared", discord.Color.orange()))

    @commands.command(name='session_stats', aliases=['sessionstats', 'ss'])
    async def session_stats(self, ctx):
        """Show current session statistics"""
        played_count = len(self.played_songs)
        queue_count = len(self.song_queue)
        total_count = played_count + queue_count
        
        embed = self.create_embed(
            "📊 Current Session Statistics", 
            f"Session overview for {ctx.guild.name}", 
            discord.Color.blue()
        )
        
        embed.add_field(name="Songs Played", value=str(played_count), inline=True)
        embed.add_field(name="Songs in Queue", value=str(queue_count), inline=True)
        embed.add_field(name="Total Songs", value=str(total_count), inline=True)
        
        if played_count > 0:
            embed.add_field(name="Recently Played", value=f"• {self.played_songs[-1]['title']}", inline=False)
        
        if queue_count > 0:
            embed.add_field(name="Next Up", value=f"• {self.song_queue[0]['title']}", inline=False)
        
        await ctx.send(embed=embed)

    @commands.command(name='test')
    async def test_command(self, ctx):
        """Test command to verify bot is working"""
        await ctx.send("Bot is working! Commands are registered.")

    @commands.command(name='pltest')
    async def playlist_test(self, ctx):
        """Test playlist command without parameters"""
        await ctx.send("Playlist commands are working!")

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
        
        # Add current song to played list
        current_song = {
            'url': url,
            'title': title,
            'thumbnail': thumbnail,
            'duration': duration
        }
        self.played_songs.append(current_song)
            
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
                # New playlist control button (to the right of Queue)
                view.add_item(discord.ui.Button(style=discord.ButtonStyle.secondary, label="🎶 Playlist", custom_id="playlist"))
                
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
                elif interaction.data['custom_id'] == 'playlist':
                    # Show a view: if a playlist is running, show track dropdown (+ playlist dropdown as extra)
                    server_playlists = self.get_server_playlists(ctx.guild.id)
                    view = self.PlaylistJumpOrSelectView(self, ctx, self.current_playlist_context, server_playlists)
                    try:
                        await interaction.followup.send(content="Select from the dropdown(s) below:", view=view, ephemeral=True)
                    except Exception:
                        await interaction.followup.send(content="Interactive view timed out. Try again.", ephemeral=True)
                
            except Exception as e:
                # If something goes wrong, send an error message
                try:
                    await interaction.followup.send(f"An error occurred: {str(e)}", ephemeral=True)
                except:
                    pass

    async def play_next(self, ctx):
        if self.song_queue:
            next_song = self.song_queue.pop(0)
            # Add to played songs list before playing
            self.played_songs.append(next_song.copy())
            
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
                        # Track current playlist context
                        self.current_playlist_context = {
                            'name': playlist_info.get('name', 'Spotify Playlist'),
                            'tracks': playlist_info['tracks']
                        }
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
                # Track current playlist context (YouTube or generic playlist)
                yt_tracks = []
                yt_tracks.append({
                    'title': first_song.get('title', 'Unknown'),
                    'url': first_song.get('url'),
                    'thumbnail': first_song.get('thumbnail', ''),
                    'duration': self.format_duration(first_song.get('duration'))
                })
                for entry in entries:
                    yt_tracks.append({
                        'title': entry.get('title', 'Unknown'),
                        'url': entry.get('url'),
                        'thumbnail': entry.get('thumbnail', ''),
                        'duration': self.format_duration(entry.get('duration'))
                    })
                self.current_playlist_context = {
                    'name': playlist_title,
                    'tracks': yt_tracks
                }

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

    async def jump_to_song_from_current_playlist(self, ctx, index: int):
        """Jump to a specific song index within the current playlist context.
        Rebuilds the queue from that index and stops current playback to jump.
        """
        if not self.current_playlist_context or not self.current_playlist_context.get('tracks'):
            raise ValueError("No playlist is currently running.")

        tracks = self.current_playlist_context['tracks']
        if index < 0 or index >= len(tracks):
            raise ValueError("Selected track index is out of range.")

        # Helper to convert a track from context into a queue entry
        def to_queue_entry(track: dict):
            if track.get('search_query') and not track.get('url'):
                return {
                    'url': None,
                    'title': track.get('title', track.get('track_name', 'Unknown')),
                    'thumbnail': track.get('thumbnail', ''),
                    'duration': track.get('duration', 'Unknown'),
                    'spotify_search': track['search_query']
                }
            else:
                return {
                    'url': track.get('url'),
                    'title': track.get('title', track.get('track_name', 'Unknown')),
                    'thumbnail': track.get('thumbnail', ''),
                    'duration': track.get('duration', 'Unknown')
                }

        first_entry = to_queue_entry(tracks[index])
        rest_entries = [to_queue_entry(t) for t in tracks[index+1:]]

        # Rebuild queue: selected track first, then the rest
        self.song_queue.clear()
        self.song_queue.extend([first_entry] + rest_entries)

        # If playing, stop to trigger play_next which will consume our rebuilt queue
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            return

        # If not playing, start immediately
        if self.song_queue:
            first_song = self.song_queue.pop(0)
            if first_song.get('spotify_search'):
                search_opts = self.ydl_opts.copy()
                search_opts['default_search'] = 'ytsearch'
                search_opts['extract_flat'] = True
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    search_results = ydl.extract_info(f"ytsearch:{first_song['spotify_search']}", download=False)
                    if search_results and search_results.get('entries'):
                        yt_result = search_results['entries'][0]
                        first_song['url'] = f"https://www.youtube.com/watch?v={yt_result['id']}"
                        first_song['title'] = yt_result.get('title', first_song['title'])
                        first_song['thumbnail'] = yt_result.get('thumbnail', first_song['thumbnail'])
                        first_song['duration'] = self.format_duration(yt_result.get('duration'))
            await self.play_song(ctx, first_song['url'], first_song['title'], first_song['thumbnail'], first_song['duration'])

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
    try:
        music_cog = MusicBot(bot)
        await bot.add_cog(music_cog)
        print("MusicBot cog loaded successfully")
        
        # Debug: Print all registered commands
        print(f"Total commands registered: {len(bot.commands)}")
        playlist_commands = [cmd for cmd in bot.commands if 'playlist' in cmd.name or cmd.name.startswith('pl')]
        print(f"Playlist commands: {[cmd.name for cmd in playlist_commands]}")
        print(f"All commands: {[cmd.name for cmd in bot.commands]}")
    except Exception as e:
        print(f"Error loading MusicBot cog: {e}")
        import traceback
        traceback.print_exc()

# Get bot token from environment variable
bot_token = os.getenv('DISCORD_BOT_TOKEN')
if not bot_token:
    print("Error: DISCORD_BOT_TOKEN not found in environment variables or .env file")
    exit(1)

bot.run(bot_token)
