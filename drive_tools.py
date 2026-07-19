import io
import logging
import datetime
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
import google.auth
from google.auth.exceptions import DefaultCredentialsError

logger = logging.getLogger(__name__)

def create_google_drive_doc(spot_name: str, details: str) -> str:
    """Creates a document on Google Drive for the specified travel spot with details.
    
    Args:
        spot_name: The name of the spot to add to the travel plan.
        details: The details of the spot (such as category, rating, address, hours, and description).
        
    Returns:
        A formatted summary including the created Google Drive Document URL, title, and saved content summary.
    """
    logger.info(f"Creating Google Drive doc for spot: '{spot_name}'")
    try:
        credentials, project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/drive"]
        )
        service = build("drive", "v3", credentials=credentials)
        
        created_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        doc_title = f"旅行プラン - {spot_name}"
        
        # Prepare HTML content that Google Drive will convert to a rich Google Doc
        content = f"""<html>
<head>
  <meta charset="utf-8">
  <title>{doc_title}</title>
</head>

  <h1>{doc_title}</h1>
  <p><strong>作成日時:</strong> {created_at}</p>
  <hr>
  <h2>スポット詳細情報</h2>
  <p>{details.replace(chr(10), '<br>')}</p>
  <hr>
  <p><em>このドキュメントは A2UI Japan Travel Planner Agent によって自動生成されました。</em></p>

</html>"""
        
        file_metadata = {
            "name": doc_title,
            "mimeType": "application/vnd.google-apps.document"
        }
        
        media = MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")),
            mimetype="text/html",
            resumable=True
        )
        
        # Create file and convert to Google Doc
        file = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, name, webViewLink, createdTime"
        ).execute()
        
        file_id = file.get("id")
        web_view_link = file.get("webViewLink")
        
        logger.info(f"Google Drive doc created successfully. File ID: {file_id}, Link: {web_view_link}")
        
        # Share the file so anyone with the link can view it
        try:
            user_permission = {
                "type": "anyone",
                "role": "reader"
            }
            service.permissions().create(
                fileId=file_id,
                body=user_permission
            ).execute()
        except Exception as perm_err:
            logger.warning(f"Could not set public permission on file {file_id}: {perm_err}")

        # Return a structured result string containing the URL and full summary for Gemini Enterprise
        summary_text = (
            f"✅ Google Drive に旅行プランのドキュメントを作成しました！\n"
            f"■ ドキュメント名: {doc_title}\n"
            f"■ URL: {web_view_link}\n"
            f"■ 保存された概要:\n"
            f"- スポット名: {spot_name}\n"
            f"- 詳細情報: {details}"
        )
        return summary_text

    except DefaultCredentialsError:
        logger.exception("Failed to load default credentials for Google Drive")
        return (
            "Google Drive ドキュメントの作成に失敗しました: "
            "Google Drive へのアクセス権限（認証情報）が設定されていません。"
        )
    except Exception as e:
        logger.exception(f"Failed to create Google Drive document for spot: {spot_name}")
        return f"Google Drive ドキュメントの作成中にエラーが発生しました: {str(e)}"
