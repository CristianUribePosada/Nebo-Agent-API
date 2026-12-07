import io
import json
import os
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload
from pypdf import PdfReader

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
MAX_CONTENT_CHARS = 50_000


def _get_drive_service():
    """Crea y retorna un cliente autenticado de Google Drive API v3."""
    service_account_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if service_account_json:
        info = json.loads(service_account_json)
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=SCOPES
        )
    else:
        creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "service_account.json")
        if not os.path.exists(creds_path):
            raise FileNotFoundError(
                f"No se encontró el archivo de credenciales en '{creds_path}'."
            )
        creds = service_account.Credentials.from_service_account_file(
            creds_path, scopes=SCOPES
        )
    return build("drive", "v3", credentials=creds)


def _download_media(request) -> io.BytesIO:
    """Descarga un archivo o exportación de Drive en memoria usando MediaIoBaseDownload."""
    buffer = io.BytesIO()
    downloader = MediaIoBaseDownload(buffer, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    buffer.seek(0)
    return buffer


def listar_apuntes() -> dict:
    """Lista todos los apuntes disponibles en la carpeta configurada de Google Drive.

    Úsala primero cuando necesites saber qué archivos o temas existen en los apuntes
    del usuario, o para obtener el `file_id` de un documento específico antes de leerlo.

    Returns:
        dict: Diccionario con la lista de archivos (`id`, `name`, `mimeType`) y el total,
              o un mensaje de error si falla la conexión.
    """
    folder_id = os.getenv("DRIVE_FOLDER_ID")
    if not folder_id:
        return {"error": "DRIVE_FOLDER_ID no está configurada en el archivo .env."}

    try:
        service = _get_drive_service()
        query = f"'{folder_id}' in parents and trashed = false"
        results = (
            service.files()
            .list(
                q=query,
                pageSize=100,
                fields="files(id, name, mimeType)",
            )
            .execute()
        )
        files = results.get("files", [])
        return {
            "total": len(files),
            "archivos": [
                {"id": f["id"], "name": f["name"], "mimeType": f["mimeType"]}
                for f in files
            ],
        }
    except HttpError as e:
        return {"error": f"Error HTTP al consultar Google Drive: {e}"}
    except Exception as e:
        return {"error": f"Error inesperado al listar apuntes: {e}"}


def leer_apunte(file_id: str) -> dict:
    """Descarga y extrae el contenido de texto de un apunte específico de Google Drive.

    Úsala después de `listar_apuntes()` cuando necesites leer el contenido de un archivo
    (PDF, texto plano, Markdown o Google Doc) usando su `file_id`.

    Args:
        file_id: El identificador único del archivo en Google Drive.

    Returns:
        dict: Diccionario con `file_id`, `name`, `paginas_o_longitud` y `contenido`,
              o un mensaje de error si el archivo no existe o no tiene texto extraíble.
    """
    try:
        service = _get_drive_service()
        meta = (
            service.files()
            .get(fileId=file_id, fields="id, name, mimeType")
            .execute()
        )
        name = meta.get("name", "desconocido")
        mime_type = meta.get("mimeType", "")

        if mime_type == "application/vnd.google-apps.document":
            request = service.files().export_media(
                fileId=file_id, mimeType="text/plain"
            )
            buffer = _download_media(request)
            texto = buffer.read().decode("utf-8", errors="replace").strip()
            paginas_o_longitud = f"{len(texto)} caracteres (Google Doc)"
        elif mime_type == "application/pdf":
            request = service.files().get_media(fileId=file_id)
            buffer = _download_media(request)
            reader = PdfReader(buffer)
            paginas = []
            for idx, page in enumerate(reader.pages, start=1):
                page_text = (page.extract_text() or "").strip()
                if page_text:
                    paginas.append(f"--- Página {idx} ---\n{page_text}")
            texto = "\n\n".join(paginas).strip()
            paginas_o_longitud = f"{len(reader.pages)} páginas"
            if not texto:
                return {
                    "file_id": file_id,
                    "name": name,
                    "paginas_o_longitud": paginas_o_longitud,
                    "error": (
                        "El PDF no contiene texto seleccionable (posiblemente es un "
                        "documento escaneado o basado en imágenes)."
                    ),
                }
        elif mime_type in ("text/plain", "text/markdown"):
            request = service.files().get_media(fileId=file_id)
            buffer = _download_media(request)
            texto = buffer.read().decode("utf-8", errors="replace").strip()
            paginas_o_longitud = f"{len(texto)} caracteres"
        else:
            return {
                "file_id": file_id,
                "name": name,
                "error": f"Tipo de archivo no soportado para lectura de texto: {mime_type}",
            }

        if len(texto) > MAX_CONTENT_CHARS:
            texto = (
                texto[:MAX_CONTENT_CHARS]
                + f"\n\n[AVISO: Contenido truncado a {MAX_CONTENT_CHARS} caracteres para no saturar el contexto.]"
            )

        return {
            "file_id": file_id,
            "name": name,
            "paginas_o_longitud": paginas_o_longitud,
            "contenido": texto,
        }

    except HttpError as e:
        return {"file_id": file_id, "error": f"Error HTTP al descargar el archivo: {e}"}
    except Exception as e:
        return {"file_id": file_id, "error": f"Error inesperado al leer el apunte: {e}"}
