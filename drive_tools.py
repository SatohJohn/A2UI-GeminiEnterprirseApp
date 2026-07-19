import io
import logging
from googleapiclient.discovery import build
import google.auth
from google.auth.exceptions import DefaultCredentialsError

logger = logging.getLogger(__name__)

def create_google_drive_doc(spot_name: str, details: str) -> str:
    """Creates a document on Google Drive for the specified travel spot with details.
    
    Args:
        spot_name: The name of the spot to add to the travel plan.
        details: The details of the spot (such as category, rating, address, hours, and description).
        
    Returns:
        A message indicating success and the URL of the created document, or an error message.
    """
    try:
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/drive"]
        )
        service = build("drive", "v3", credentials=credentials)
        
        # Prepare HTML content that Google Drive can convert to Google Doc
        content = f"""<html>
<head>
  <meta charset="utf-8">
  <title>旅行プラン - {spot_name}</title>
</head>
<body>
  <h1>旅行プラン: {spot_name}</h1>
  <hr>
  <h3>スポット詳細</h3>
  <p>{details.replace(chr(10), '<br>')}</p>
</body>
</html>"""
        
        file_metadata = {
            "name": f"旅行プラン - {spot_name}",
            "mimeType": "application/vnd.google-apps.document"
        }
        
        from googleapiclient.http import MediaIoBaseUpload
        media = MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")),
            mimetype="text/html",
            resumable=True
        )
        
        # Create file and convert to Google Doc
        file = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, webViewLink"
        ).execute()
        
        file_id = file.get("id")
        web_view_link = file.get("webViewLink")
        
        # Share the file so anyone with the link can view it
        user_permission = {
            "type": "anyone",
            "role": "reader"
        }
        service.permissions().create(
            fileId=file_id,
            body=user_permission
        ).execute()
        
        return f"Google Driveにドキュメントを作成しました: {web_view_link}"
    except DefaultCredentialsError:
        logger.exception("Failed to load default credentials")
        return "Google Driveドキュメントの作成に失敗しました: デフォルトの認証情報が設定されていません。ローカル環境で実行する場合は `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/drive` を実行してください。"
    except Exception as e:
        logger.exception("Failed to create Google Drive document")
        return f"Google Driveドキュメントの作成に失敗しました: {str(e)}"
