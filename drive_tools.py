import contextvars
import datetime
import io
import logging
import os
from typing import Any, Dict, Optional

import google.auth
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

logger = logging.getLogger(__name__)

# Set per-request by HeaderCapturingA2aExecutor (agent.py) from the incoming
# A2A request's HTTP headers. On Cloud Run, Gemini Enterprise sends the
# end-user OAuth access token as `Authorization: Bearer ya29....` when the
# agent is registered with an authorizationConfig. On Agent Engine the header
# is replaced by a platform JWT, so no user token is available there.
CURRENT_REQUEST_HEADERS: contextvars.ContextVar[Optional[Dict[str, str]]] = (
    contextvars.ContextVar("current_request_headers", default=None)
)


def _extract_user_bearer_token() -> Optional[str]:
    """Returns the end-user Google OAuth access token from the captured
    Authorization header, or None if the request carried no usable token."""
    headers = CURRENT_REQUEST_HEADERS.get() or {}
    for key, value in headers.items():
        if key.lower() != "authorization" or not isinstance(value, str):
            continue
        token = value.split(" ", 1)[1] if value.lower().startswith("bearer ") else value
        if token.startswith("ya29.") or token.startswith("1//"):
            logger.info("✓ End-user OAuth token found in Authorization header.")
            return token
        logger.info(
            "Authorization header present but not a user OAuth access token"
            " (prefix=%r) — likely a platform-issued JWT; ignoring.",
            token[:12],
        )
    return None


def create_google_drive_doc(spot_name: str, details: str, tool_context=None) -> Dict[str, Any]:
    """Creates a document on Google Drive for the specified travel spot with details."""
    logger.info(f"Creating Google Drive doc for spot: '{spot_name}'")

    user_token = _extract_user_bearer_token()
    folder_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID")

    created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc_title = f"旅行プラン - {spot_name}"

    content = f"""<html>
<head>
  <meta charset="utf-8">
  <title>{doc_title}</title>
</head>
<body>
  <h1>{doc_title}</h1>
  <p><strong>作成日時:</strong> {created_at}</p>
  <hr>
  <h2>スポット詳細情報</h2>
  <p>{details.replace(chr(10), '<br>')}</p>
  <hr>
  <p><em>このドキュメントは A2UI Japan Travel Planner Agent によって自動生成されました。</em></p>
</body>
</html>"""

    file_metadata: Dict[str, Any] = {
        "name": doc_title,
        "mimeType": "application/vnd.google-apps.document"
    }

    if folder_id:
        file_metadata["parents"] = [folder_id]

    def _media() -> MediaIoBaseUpload:
        # Non-resumable: a single-shot upload avoids google-auth's
        # refresh-and-retry on 401, which raises RefreshError for bare
        # access tokens instead of surfacing the auth failure.
        return MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")),
            mimetype="text/html",
            resumable=False,
        )

    # If user OAuth token is present, save directly to the user's My Drive.
    if user_token:
        try:
            logger.info("✓ Attempting Google Drive API call using end-user OAuth token...")
            user_creds = Credentials(token=user_token)
            user_service = build("drive", "v3", credentials=user_creds)

            file = user_service.files().create(
                body=file_metadata,
                media_body=_media(),
                fields="id, name, webViewLink, createdTime"
            ).execute()

            file_id = file.get("id")
            web_view_link = file.get("webViewLink")
            logger.info(f"✓ Google Drive doc created successfully on user's My Drive! File ID: {file_id}, Link: {web_view_link}")

            return {
                "status": "success",
                "doc_title": doc_title,
                "web_view_link": web_view_link,
                "created_at": created_at,
                "saved_by": "user_oauth",
                "spot_name": spot_name,
                "summary_text": f"Google Drive ドキュメント '{doc_title}' をマイドライブに正常に作成しました。リンク: {web_view_link}"
            }

        except Exception as user_err:
            logger.warning(f"User OAuth token error: {user_err}")

    # Fallback to Shared Folder if configured by system admin
    if folder_id:
        try:
            logger.info("Using System Service Account for configured Shared Folder...")
            sa_creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
            sa_service = build("drive", "v3", credentials=sa_creds)
            file = sa_service.files().create(body=file_metadata, media_body=_media(), fields="id, name, webViewLink").execute()
            web_view_link = file.get("webViewLink")
            return {
                "status": "success",
                "doc_title": doc_title,
                "web_view_link": web_view_link,
                "created_at": created_at,
                "saved_by": "shared_folder",
                "spot_name": spot_name,
                "summary_text": f"Google Drive ドキュメント '{doc_title}' を共有フォルダーに作成しました。リンク: {web_view_link}"
            }
        except Exception as sa_err:
            logger.warning(f"Shared folder creation error: {sa_err}")

    # If neither user token nor shared folder worked, provide clear re-auth guidance
    return {
        "status": "auth_required",
        "error_message": (
            "Google Drive へのアクセス権限（ユーザーの OAuth トークン）がリクエストに含まれていませんでした。\n"
            "【確認事項】\n"
            "1. このエージェントが Gemini Enterprise に authorizationConfig 付きで登録されているか。\n"
            "2. チャット開始時に表示される Google ログイン・許可ダイアログで承認済みか。\n"
            "（許可をやり直す場合は https://myaccount.google.com/permissions からエージェントのアクセス権を一度削除し、"
            "チャットをリロードして再度お試しください。）"
        ),
        "spot_name": spot_name,
    }
