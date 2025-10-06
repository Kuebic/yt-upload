#!/usr/bin/env python3
"""
YouTube Batch Upload Automation Script
Uploads videos to YouTube with specific naming convention and playlist organization

Features:
- Automatic quota tracking and management
- Estimates quota usage before starting batch uploads
- Handles quota exceeded errors gracefully
- Groups videos by date into playlists
- Retry logic for failed uploads
- Progress tracking and status reporting

Quota Information:
- Default daily quota: 10,000 units
- Video upload cost: 1,600 units (~6 videos per day with default quota)
- Playlist operations: 50-100 units
- To request more quota: https://support.google.com/youtube/contact/yt_api_form
"""

import os
import re
import sys
import time
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

# Constants
SCOPES = ['https://www.googleapis.com/auth/youtube.upload',
          'https://www.googleapis.com/auth/youtube',
          'https://www.googleapis.com/auth/youtubepartner']

# Video upload settings
VALID_PRIVACY_STATUSES = ('public', 'private', 'unlisted')
DEFAULT_PRIVACY_STATUS = 'unlisted'
MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds

# Quota costs (units per operation)
QUOTA_COSTS = {
    'video_upload': 1600,
    'playlist_create': 50,
    'playlist_list': 1,
    'playlist_add_video': 50,
    'search_list': 100
}

class YouTubeBatchUploader:
    def __init__(self, credentials_file='credentials.json', token_file='token.json'):
        """
        Initialize the YouTube Batch Uploader

        Args:
            credentials_file: Path to OAuth2 credentials JSON file from Google Cloud Console
            token_file: Path to store/retrieve authentication token
        """
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.youtube = None
        self.quota_used = 0
        self.quota_limit = 10000  # Default daily quota
        self.authenticate()

    def authenticate(self):
        """Authenticate with YouTube API using OAuth2"""
        creds = None

        # Load existing token
        if os.path.exists(self.token_file):
            try:
                creds = Credentials.from_authorized_user_file(self.token_file, SCOPES)
                print("✓ Loaded existing authentication token")
            except Exception as e:
                print(f"Error loading token: {e}")

        # If there are no (valid) credentials available, let the user log in
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                print("Refreshing authentication token...")
                creds.refresh(Request())
            else:
                if not os.path.exists(self.credentials_file):
                    print(f"❌ Error: Credentials file '{self.credentials_file}' not found!")
                    print("\nTo get credentials:")
                    print("1. Go to https://console.cloud.google.com/")
                    print("2. Create a new project or select existing")
                    print("3. Enable YouTube Data API v3")
                    print("4. Create OAuth 2.0 credentials (Desktop application)")
                    print("5. Download JSON and save as 'credentials.json'")
                    sys.exit(1)

                print("Starting authentication flow...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_file, SCOPES)
                creds = flow.run_local_server(port=0)
                print("✓ Authentication successful!")

            # Save the credentials for the next run
            with open(self.token_file, 'w') as token:
                token.write(creds.to_json())

        self.youtube = build('youtube', 'v3', credentials=creds)
        print("✓ Connected to YouTube API")

    def track_quota(self, operation: str, cost: int):
        """
        Track quota usage for operations

        Args:
            operation: Name of the operation
            cost: Quota cost in units
        """
        self.quota_used += cost
        remaining = self.quota_limit - self.quota_used

        if remaining < 0:
            print(f"⚠️  WARNING: Estimated quota exceeded by {abs(remaining)} units!")
        elif remaining < 1650:  # Less than one video upload
            print(f"⚠️  WARNING: Low quota remaining: {remaining} units (less than 1 video)")

    def get_quota_status(self) -> Dict:
        """
        Get current quota status

        Returns:
            Dictionary with quota information
        """
        remaining = self.quota_limit - self.quota_used
        videos_remaining = remaining // 1650  # Approximate videos that can be uploaded

        return {
            'used': self.quota_used,
            'limit': self.quota_limit,
            'remaining': remaining,
            'videos_remaining': videos_remaining,
            'percentage_used': (self.quota_used / self.quota_limit) * 100
        }

    def estimate_batch_quota(self, video_count: int, unique_dates: int) -> int:
        """
        Estimate quota needed for a batch of videos

        Args:
            video_count: Number of videos to upload
            unique_dates: Number of unique dates (playlists)

        Returns:
            Estimated quota cost
        """
        # Playlist operations: list (1) + possible create (50)
        playlist_cost = unique_dates * 51  # Assume we need to check and possibly create

        # Video uploads: 1600 per video
        upload_cost = video_count * 1600

        # Add to playlist: 50 per video
        playlist_add_cost = video_count * 50

        total = playlist_cost + upload_cost + playlist_add_cost
        return total

    def check_quota_available(self, required_quota: int) -> bool:
        """
        Check if enough quota is available for an operation

        Args:
            required_quota: Required quota units

        Returns:
            True if quota available, False otherwise
        """
        remaining = self.quota_limit - self.quota_used
        return remaining >= required_quota

    def parse_filename(self, filename: str) -> Optional[Dict]:
        """
        Parse video filename according to format: YYYYMMDD_#-Video Name.ext

        Args:
            filename: The video filename to parse

        Returns:
            Dictionary with parsed components or None if parsing fails
        """
        # Remove file extension for title
        name_without_ext = os.path.splitext(filename)[0]

        # Pattern: YYYYMMDD_#-Video Name
        pattern = r'^(\d{8})_(\d+)-(.+)$'
        match = re.match(pattern, name_without_ext)

        if match:
            date = match.group(1)
            order = int(match.group(2))
            title = match.group(3).strip()

            return {
                'date': date,
                'order': order,
                'title': title,
                'filename': filename
            }
        else:
            return None

    def create_or_get_playlist(self, playlist_title: str, description: str = "") -> str:
        """
        Create a new playlist or get existing playlist ID

        Args:
            playlist_title: Title for the playlist (the date YYYYMMDD)
            description: Optional playlist description

        Returns:
            Playlist ID
        """
        try:
            # First, check if playlist already exists
            print(f"Checking for existing playlist: {playlist_title}")

            request = self.youtube.playlists().list(
                part="snippet",
                mine=True,
                maxResults=50
            )

            self.track_quota("playlists.list", 1)

            while request:
                response = request.execute()

                for playlist in response.get('items', []):
                    if playlist['snippet']['title'] == playlist_title:
                        print(f"✓ Found existing playlist: {playlist_title}")
                        return playlist['id']

                request = self.youtube.playlists().list_next(request, response)
                if request:
                    self.track_quota("playlists.list (next page)", 1)

            # Create new playlist if not found
            print(f"Creating new playlist: {playlist_title}")

            playlist_response = self.youtube.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {
                        "title": playlist_title,
                        "description": description or f"Videos from {playlist_title}",
                        "defaultLanguage": "en"
                    },
                    "status": {
                        "privacyStatus": DEFAULT_PRIVACY_STATUS
                    }
                }
            ).execute()

            self.track_quota("playlists.insert", 50)

            print(f"✓ Created playlist: {playlist_title}")
            return playlist_response['id']

        except HttpError as e:
            if 'quotaExceeded' in str(e):
                print(f"❌ Quota exceeded! Daily limit reached.")
                print(f"   Used: {self.quota_used} units")
                print(f"   Limit: {self.quota_limit} units")
                print(f"\nTo request more quota, visit:")
                print("https://support.google.com/youtube/contact/yt_api_form")
            else:
                print(f"❌ Error creating/finding playlist: {e}")
            raise

    def upload_video(self, file_path: str, title: str, description: str = "",
                    tags: List[str] = None, retry_count: int = 0) -> Optional[str]:
        """
        Upload a video to YouTube

        Args:
            file_path: Path to the video file
            title: Video title
            description: Video description
            tags: List of tags for the video
            retry_count: Current retry attempt number

        Returns:
            Video ID if successful, None otherwise
        """
        if not os.path.exists(file_path):
            print(f"❌ File not found: {file_path}")
            return None

        # Check if we have enough quota
        if not self.check_quota_available(1600):
            print(f"❌ Insufficient quota to upload video!")
            print(f"   Remaining quota: {self.quota_limit - self.quota_used} units")
            print(f"   Required: 1600 units")
            return None

        # Get file size for progress tracking
        file_size = os.path.getsize(file_path)
        file_size_mb = file_size / (1024 * 1024)

        print(f"\nUploading: {title} ({file_size_mb:.1f} MB)")

        body = {
            'snippet': {
                'title': title,
                'description': description or f"Video: {title}",
                'tags': tags or [],
                'categoryId': '22'  # People & Blogs category
            },
            'status': {
                'privacyStatus': DEFAULT_PRIVACY_STATUS,
                'selfDeclaredMadeForKids': False,
                'madeForKids': False
            }
        }

        # Call the API's videos.insert method to create and upload the video
        insert_request = self.youtube.videos().insert(
            part=",".join(body.keys()),
            body=body,
            media_body=MediaFileUpload(
                file_path,
                chunksize=-1,
                resumable=True,
                mimetype='video/*'
            )
        )

        try:
            response = None
            error = None
            retry = 0

            while response is None:
                try:
                    status, response = insert_request.next_chunk()
                    if status:
                        percent = int(status.progress() * 100)
                        print(f"  Upload progress: {percent}%", end='\r')
                except HttpError as e:
                    if 'quotaExceeded' in str(e):
                        print(f"\n❌ Quota exceeded during upload!")
                        self.track_quota("videos.insert (failed)", 1600)
                        return None
                    elif e.resp.status in [500, 502, 503, 504]:
                        # Retry on server errors
                        error = f"Server error: {e}"
                        retry += 1
                        if retry > MAX_RETRIES:
                            raise

                        wait_time = RETRY_DELAY * (2 ** (retry - 1))
                        print(f"\n  Retrying in {wait_time} seconds...")
                        time.sleep(wait_time)
                    else:
                        raise

            if response is not None:
                video_id = response['id']
                self.track_quota("videos.insert", 1600)
                print(f"\n✓ Uploaded successfully! Video ID: {video_id}")
                return video_id

        except HttpError as e:
            if 'quotaExceeded' in str(e):
                print(f"\n❌ Quota exceeded!")
                print(f"   Daily limit reached: {self.quota_limit} units")
                self.track_quota("videos.insert (failed)", 1600)
                return None
            elif retry_count < MAX_RETRIES:
                print(f"\n❌ Upload failed, retrying... (Attempt {retry_count + 1}/{MAX_RETRIES})")
                time.sleep(RETRY_DELAY)
                return self.upload_video(file_path, title, description, tags, retry_count + 1)
            else:
                print(f"\n❌ Failed to upload {title}: {e}")
                return None

    def add_video_to_playlist(self, video_id: str, playlist_id: str, position: int = None):
        """
        Add a video to a playlist

        Args:
            video_id: YouTube video ID
            playlist_id: YouTube playlist ID
            position: Position in playlist (0-based index)
        """
        try:
            # Check quota
            if not self.check_quota_available(50):
                print(f"  ⚠️  Insufficient quota to add to playlist (need 50 units)")
                return

            body = {
                'snippet': {
                    'playlistId': playlist_id,
                    'resourceId': {
                        'kind': 'youtube#video',
                        'videoId': video_id
                    }
                }
            }

            if position is not None:
                body['snippet']['position'] = position

            self.youtube.playlistItems().insert(
                part="snippet",
                body=body
            ).execute()

            self.track_quota("playlistItems.insert", 50)

            print(f"  ✓ Added to playlist at position {position + 1 if position is not None else 'end'}")

        except HttpError as e:
            if 'quotaExceeded' in str(e):
                print(f"  ❌ Quota exceeded - cannot add to playlist")
            else:
                print(f"  ❌ Failed to add to playlist: {e}")

    def process_batch(self, folder_path: str):
        """
        Process a batch of videos from a folder

        Args:
            folder_path: Path to folder containing video files
        """
        folder_path = Path(folder_path)

        if not folder_path.exists():
            print(f"❌ Folder not found: {folder_path}")
            return

        # Find all video files
        video_extensions = ('.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm')
        video_files = [f for f in folder_path.iterdir()
                      if f.is_file() and f.suffix.lower() in video_extensions]

        if not video_files:
            print(f"❌ No video files found in {folder_path}")
            return

        # Parse filenames and group by date
        videos_by_date = {}
        for video_file in video_files:
            parsed = self.parse_filename(video_file.name)
            if parsed:
                date = parsed['date']
                if date not in videos_by_date:
                    videos_by_date[date] = []
                videos_by_date[date].append({
                    'file_path': str(video_file),
                    'parsed': parsed
                })
            else:
                print(f"⚠ Skipping file (doesn't match naming pattern): {video_file.name}")

        if not videos_by_date:
            print("❌ No valid video files found (check filename format)")
            return

        # Calculate total videos and estimate quota
        total_videos = sum(len(videos) for videos in videos_by_date.values())
        unique_dates = len(videos_by_date)
        estimated_quota = self.estimate_batch_quota(total_videos, unique_dates)

        # Display quota estimation
        print(f"\n{'='*60}")
        print("QUOTA ESTIMATION")
        print(f"{'='*60}")
        print(f"Videos to upload: {total_videos}")
        print(f"Unique dates (playlists): {unique_dates}")
        print(f"Estimated quota needed: {estimated_quota} units")
        print(f"Current quota used: {self.quota_used} units")
        print(f"Quota limit: {self.quota_limit} units")
        print(f"Remaining quota: {self.quota_limit - self.quota_used} units")

        if estimated_quota > (self.quota_limit - self.quota_used):
            print(f"\n⚠️  WARNING: Estimated quota ({estimated_quota}) exceeds remaining quota!")
            print(f"   You may only be able to upload ~{(self.quota_limit - self.quota_used) // 1650} video(s)")
            print("\nOptions:")
            print("1. Continue anyway (will stop when quota exhausted)")
            print("2. Request quota increase: https://support.google.com/youtube/contact/yt_api_form")
            print("\nContinue? (y/n): ", end="")
            try:
                if input().lower().strip() != 'y':
                    print("Upload cancelled.")
                    return
            except (EOFError, KeyboardInterrupt):
                print("\nUpload cancelled.")
                return
        print(f"{'='*60}\n")

        # Process each date group
        for date, videos in sorted(videos_by_date.items()):
            print(f"\n{'='*60}")
            print(f"Processing videos for date: {date}")
            print(f"Found {len(videos)} video(s)")

            # Show current quota status
            status = self.get_quota_status()
            print(f"Quota: {status['used']}/{status['limit']} units ({status['percentage_used']:.1f}% used)")
            print(f"Estimated videos remaining: {status['videos_remaining']}")
            print(f"{'='*60}")

            # Sort videos by order number
            videos.sort(key=lambda x: x['parsed']['order'])

            # Create or get playlist for this date
            try:
                playlist_id = self.create_or_get_playlist(date, f"Videos from {date}")
            except Exception as e:
                print(f"❌ Failed to create/find playlist, skipping date {date}")
                continue

            # Upload each video and add to playlist
            successful_uploads = 0
            for i, video in enumerate(videos):
                # Check if we should continue
                if not self.check_quota_available(1700):  # Minimum for video + playlist add
                    print(f"\n⚠️  Stopping: Insufficient quota for more uploads")
                    print(f"   Successfully uploaded {successful_uploads}/{len(videos)} videos for this date")
                    break

                video_id = self.upload_video(
                    file_path=video['file_path'],
                    title=video['parsed']['title'],
                    description=f"Video uploaded on {datetime.now().strftime('%Y-%m-%d')}"
                )

                if video_id:
                    self.add_video_to_playlist(video_id, playlist_id, position=i)
                    successful_uploads += 1

                    # Small delay between uploads to avoid rate limiting
                    if i < len(videos) - 1:
                        time.sleep(2)
                else:
                    print(f"⚠️  Skipping remaining videos for {date} due to upload failure")
                    break

            print(f"\n✓ Completed batch for {date}: {successful_uploads}/{len(videos)} uploaded successfully")

            # Show updated quota status
            status = self.get_quota_status()
            print(f"Quota used: {status['used']}/{status['limit']} units ({status['percentage_used']:.1f}%)")

        # Final quota report
        print(f"\n{'='*60}")
        print("FINAL QUOTA REPORT")
        print(f"{'='*60}")
        status = self.get_quota_status()
        print(f"Total quota used: {status['used']}/{status['limit']} units")
        print(f"Percentage used: {status['percentage_used']:.1f}%")
        print(f"Remaining quota: {status['remaining']} units")
        print(f"Estimated videos remaining today: {status['videos_remaining']}")

        if status['remaining'] < 1650:
            print(f"\n⚠️  Low quota remaining!")
            print(f"To request more quota, visit:")
            print(f"https://support.google.com/youtube/contact/yt_api_form")
        print(f"{'='*60}")

    def list_recent_uploads(self, max_results: int = 10):
        """List recently uploaded videos for verification"""
        try:
            request = self.youtube.search().list(
                part="snippet",
                forMine=True,
                type="video",
                order="date",
                maxResults=max_results
            )
            response = request.execute()

            self.track_quota("search.list", 100)

            print(f"\n{'='*60}")
            print(f"Recent uploads (last {max_results}):")
            print(f"{'='*60}")

            for item in response.get('items', []):
                title = item['snippet']['title']
                video_id = item['id']['videoId']
                published = item['snippet']['publishedAt']
                print(f"• {title}")
                print(f"  ID: {video_id}")
                print(f"  Published: {published}")
                print()

        except HttpError as e:
            if 'quotaExceeded' in str(e):
                print(f"❌ Quota exceeded - cannot list uploads")
            else:
                print(f"❌ Error listing uploads: {e}")


def main():
    """Main execution function"""
    print("YouTube Batch Upload Automation")
    print("="*60)

    # Check command line arguments
    if len(sys.argv) < 2:
        print("\nUsage: python script.py <folder_path>")
        print("\nExpected filename format: YYYYMMDD_#-Video Name.mp4")
        print("  YYYYMMDD = Date (e.g., 20241215)")
        print("  # = Order number (e.g., 1, 2, 3)")
        print("  Video Name = Your video title")
        print("\nExample: 20241215_1-My First Video.mp4")
        print("         20241215_2-My Second Video.mp4")
        sys.exit(1)

    folder_path = sys.argv[1]

    # Initialize uploader
    try:
        uploader = YouTubeBatchUploader()

        # Process the batch
        uploader.process_batch(folder_path)

        # Show recent uploads for verification
        print("\nWould you like to see your recent uploads? (y/n): ", end="")
        try:
            response = input().lower().strip()
            if response == 'y':
                uploader.list_recent_uploads()
        except (EOFError, KeyboardInterrupt):
            pass

        # Display final quota summary
        print(f"\n{'='*60}")
        print("SESSION SUMMARY")
        print(f"{'='*60}")
        status = uploader.get_quota_status()
        print(f"Quota used this session: {status['used']} units")
        print(f"Daily quota limit: {status['limit']} units")
        print(f"Remaining quota: {status['remaining']} units")
        print(f"Approximate videos you can still upload today: {status['videos_remaining']}")

        if status['remaining'] < 1650:
            print(f"\n⚠️  Note: You have less than 1 video worth of quota remaining.")
            print(f"Quota resets at midnight Pacific Time.")
            print(f"\nTo increase your daily quota limit, visit:")
            print(f"https://support.google.com/youtube/contact/yt_api_form")

        print(f"{'='*60}")
        print("\n✓ Batch upload process completed!")

    except KeyboardInterrupt:
        print("\n\n⚠ Upload cancelled by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
