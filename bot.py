import os
import time
import datetime
import pytz
import yt_dlp
import telegram
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.http import MediaFileUpload

# Configuration from environment
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_USER_ID = os.getenv("TELEGRAM_USER_ID")
CHANNEL_ID = os.getenv("CHANNEL_ID")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
CHECK_INTERVAL = 30 * 60  # every 30 minutes

# Telegram bot
bot = telegram.Bot(token=TELEGRAM_BOT_TOKEN)

# YouTube client
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]

def get_authenticated_service():
    flow = InstalledAppFlow.from_client_secrets_file("client_secrets.json", SCOPES)
    creds = flow.run_console(port=0)
    return build("youtube", "v3", credentials=creds)

yt = get_authenticated_service()

def send_message(text):
    bot.send_message(chat_id=int(TELEGRAM_USER_ID), text=text)

def get_latest_video():
    resp = yt.search().list(part="snippet", channelId=CHANNEL_ID, order="date", type="video", maxResults=1).execute()
    items = resp.get("items", [])
    if not items:
        return None
    vid = items[0]["id"]["videoId"]
    return vid

def get_upload_details(video_id):
    resp = yt.videos().list(part="snippet", id=video_id).execute()
    item = resp["items"][0]["snippet"]
    return item["title"], item.get("description", ""), item.get("tags", [])

def upload_clip(filepath, title, description, tags):
    body = {
        "snippet": {"title": title, "description": description, "tags": tags},
        "status": {"privacyStatus": "unlisted"},
    }
    media = MediaFileUpload(filepath, chunksize=-1, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
    return response["id"]

def download_section(video_url, section):
    ydl_opts = {
        "format": "bv[fps<=30]+ba/b[fps<=30]",
        "download_sections": f"*{section}",
        "outtmpl": "clip.%(ext)s"
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(video_url)
        return ydl.prepare_filename(info)

def is_completed_live(video_id):
    resp = yt.videos().list(part="liveStreamingDetails", id=video_id).execute()
    details = resp["items"][0].get("liveStreamingDetails", {})
    return "actualEndTime" in details

def main_loop():
    tz = pytz.timezone(TIMEZONE)
    last_checked = None
    notified_for = None

    while True:
        now = datetime.datetime.now(tz)
        if 19 <= now.hour < 23:  # between 7 PM and 11 PM IST
            vid = get_latest_video()
            if vid and vid != last_checked and is_completed_live(vid):
                send_message("Livestream ended! Send reply with timestamps (e.g. 00:15:50- or 00:10:00-00:40:00).")
                notified_for = vid
                last_checked = vid

            updates = bot.get_updates(timeout=10)
            for u in updates:
                if str(u.message.chat.id) == TELEGRAM_USER_ID and notified_for:
                    ts = u.message.text.strip()
                    video_url = f"https://www.youtube.com/watch?v={notified_for}"
                    filepath = download_section(video_url, ts)
                    title, desc, tags = get_upload_details(last_checked)
                    upload_clip(filepath, title, desc, tags)
                    send_message("Uploaded unlisted clip.")
                    notified_for = None

        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main_loop()
