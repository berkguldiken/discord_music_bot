#!/usr/bin/env python3
"""
Spotify API Test Script
Use this to test your Spotify API credentials and debug playlist issues.
"""

import os
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def test_spotify_credentials():
    """Test Spotify API credentials"""
    print("=== Spotify API Credentials Test ===\n")
    
    # Check environment variables
    client_id = os.getenv('SPOTIFY_CLIENT_ID')
    client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
    
    print(f"Client ID: {'✅ Set' if client_id else '❌ Not set'}")
    print(f"Client Secret: {'✅ Set' if client_secret else '❌ Not set'}")
    
    if not client_id or not client_secret:
        print("\n❌ Missing credentials! Please set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET")
        return False
    
    # Test API connection
    try:
        print("\n🔗 Testing API connection...")
        spotify = spotipy.Spotify(
            client_credentials_manager=SpotifyClientCredentials(
                client_id=client_id,
                client_secret=client_secret
            )
        )
        
        # Test with a known track
        print("📱 Testing with a known track...")
        test_track = spotify.track('4iV5W9uYEdYUVa79Axb7Rh')  # "Numb" by Linkin Park
        if test_track and test_track.get('name'):
            print(f"✅ API connection successful! Test track: {test_track['name']}")
        else:
            print("❌ API connection failed - no track data received")
            return False
            
    except Exception as e:
        print(f"❌ API connection failed: {e}")
        return False
    
    return True

def test_problematic_playlist():
    """Test the specific playlist that's causing the 404 error"""
    print("\n=== Testing Problematic Playlist ===\n")
    
    try:
        spotify = spotipy.Spotify(
            client_credentials_manager=SpotifyClientCredentials(
                client_id=os.getenv('SPOTIFY_CLIENT_ID'),
                client_secret=os.getenv('SPOTIFY_CLIENT_SECRET')
            )
        )
        
        # The problematic playlist ID from your error
        problematic_id = "37i9dQZF1E8PvWzWqNEXDO"
        print(f"🎵 Testing playlist ID: {problematic_id}")
        
        try:
            playlist_info = spotify.playlist(problematic_id)
            print(f"✅ Playlist found: {playlist_info.get('name', 'Unknown')}")
            print(f"📊 Tracks: {len(playlist_info.get('tracks', {}).get('items', []))}")
            print(f"🔗 Public: {playlist_info.get('public', 'Unknown')}")
            print(f"👤 Owner: {playlist_info.get('owner', {}).get('display_name', 'Unknown')}")
            
        except Exception as e:
            print(f"❌ Playlist error: {e}")
            
            # Try to get more specific error information
            if "404" in str(e):
                print("\n🔍 404 Error Analysis:")
                print("   - This playlist ID doesn't exist in Spotify's database")
                print("   - The playlist may have been deleted")
                print("   - The playlist ID might be malformed")
                print("   - Try using a different playlist URL")
            
            elif "401" in str(e):
                print("\n🔍 401 Error Analysis:")
                print("   - Authentication failed")
                print("   - Check your SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET")
                print("   - Ensure your Spotify app is properly configured")
            
            elif "403" in str(e):
                print("\n🔍 403 Error Analysis:")
                print("   - Access forbidden")
                print("   - The playlist might be private")
                print("   - You don't have permission to access this playlist")
            
            return False
            
    except Exception as e:
        print(f"❌ Error testing playlist: {e}")
        return False
    
    return True

def test_valid_playlist():
    """Test with a known valid playlist"""
    print("\n=== Testing Valid Playlist ===\n")
    
    try:
        spotify = spotipy.Spotify(
            client_credentials_manager=SpotifyClientCredentials(
                client_id=os.getenv('SPOTIFY_CLIENT_ID'),
                client_secret=os.getenv('SPOTIFY_CLIENT_SECRET')
            )
        )
        
        # Test with a popular public playlist
        test_playlist_id = "37i9dQZF1DXcBWIGoYBM5M"  # "Today's Top Hits"
        print(f"🎵 Testing with popular playlist: {test_playlist_id}")
        
        playlist_info = spotify.playlist(test_playlist_id)
        print(f"✅ Playlist found: {playlist_info.get('name', 'Unknown')}")
        print(f"📊 Tracks: {len(playlist_info.get('tracks', {}).get('items', []))}")
        print(f"🔗 Public: {playlist_info.get('public', 'Unknown')}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error testing valid playlist: {e}")
        return False

def main():
    """Main test function"""
    print("🎵 Spotify API Diagnostic Tool\n")
    
    # Test credentials first
    if not test_spotify_credentials():
        print("\n❌ Cannot proceed without valid credentials")
        return
    
    # Test the problematic playlist
    test_problematic_playlist()
    
    # Test with a valid playlist
    test_valid_playlist()
    
    print("\n=== Summary ===")
    print("✅ If you see green checkmarks above, your Spotify API is working correctly")
    print("❌ If you see red X marks, there are issues to resolve")
    print("\n💡 Use the !mtest command in your Discord bot to test connectivity")

if __name__ == "__main__":
    main()
