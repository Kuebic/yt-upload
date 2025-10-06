# YouTube Batch Upload Automation

A Python script for batch uploading videos to YouTube with automatic playlist organization and quota management.

## Features

- **Automatic Quota Tracking**: Monitors YouTube API quota usage and estimates remaining capacity
- **Batch Processing**: Uploads multiple videos from a folder with a single command
- **Playlist Organization**: Automatically groups videos by date into playlists
- **Retry Logic**: Handles failed uploads with automatic retry
- **Progress Tracking**: Real-time upload progress and status reporting
- **Quota Management**: Warns when quota is running low and stops before exceeding limits

## Prerequisites

- Python 3.6 or higher
- A Google Cloud Project with YouTube Data API v3 enabled
- OAuth 2.0 credentials from Google Cloud Console

## Installation

1. Clone this repository:
```bash
git clone <repository-url>
cd yt-upload
```

2. Create a virtual environment (recommended):
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install required packages:
```bash
pip install -r requirements.txt
```

## Setup

### 1. Get YouTube API Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the **YouTube Data API v3**
4. Create OAuth 2.0 credentials (Desktop application type)
5. Download the credentials JSON file
6. Save it as `credentials.json` in the project directory

### 2. First-Time Authentication

On first run, the script will open a browser window for OAuth authentication. After authorizing, a `token.json` file will be created for subsequent runs.

## Usage

### Filename Format

Videos must follow this naming convention:
```
YYYYMMDD_#-Video Title.ext
```

- `YYYYMMDD`: Date (e.g., 20241215)
- `#`: Order number (e.g., 1, 2, 3)
- `Video Title`: Your video title
- `.ext`: Video extension (mp4, avi, mov, mkv, flv, wmv, webm)

**Examples:**
```
20241215_1-My First Video.mp4
20241215_2-My Second Video.mp4
20241216_1-Another Day Video.mp4
```

### Running the Script

```bash
python youtube_batch_upload.py /path/to/video/folder
```

The script will:
1. Scan the folder for video files
2. Parse filenames and group by date
3. Estimate quota usage
4. Create playlists for each date
5. Upload videos in order
6. Add videos to their respective playlists

### Example

```bash
python youtube_batch_upload.py ./videos
```

## Quota Information

- **Default daily quota**: 10,000 units
- **Video upload cost**: 1,600 units (~6 videos per day)
- **Playlist operations**: 50-100 units per operation

The script tracks quota usage and will stop before exceeding your daily limit.

### Request More Quota

To increase your daily quota limit, visit:
https://support.google.com/youtube/contact/yt_api_form

## Configuration

### Privacy Settings

By default, videos are uploaded as **unlisted**. To change this, edit the `DEFAULT_PRIVACY_STATUS` constant in the script:

```python
DEFAULT_PRIVACY_STATUS = 'unlisted'  # Options: 'public', 'private', 'unlisted'
```

### Retry Settings

Adjust retry behavior in the script:

```python
MAX_RETRIES = 3        # Number of retry attempts
RETRY_DELAY = 5        # Seconds between retries
```

## Troubleshooting

### Authentication Issues

If you encounter authentication errors:
1. Delete `token.json`
2. Run the script again to re-authenticate

### Quota Exceeded

If you hit quota limits:
- Wait until midnight Pacific Time for quota reset
- Request a quota increase from Google
- Reduce the number of videos uploaded per batch

### Invalid Filename Format

Ensure all video files follow the `YYYYMMDD_#-Title.ext` format. Files that don't match will be skipped.

## Security Notes

- Never commit `credentials.json` or `token.json` to version control
- Keep your API credentials secure
- The `.gitignore` file is configured to exclude these sensitive files

## License

MIT License

## Contributing

Pull requests are welcome. For major changes, please open an issue first to discuss what you would like to change.
