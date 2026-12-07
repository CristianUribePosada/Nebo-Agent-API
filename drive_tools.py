import gc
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
MAX_CONTENT_CHARS = 15_000

_drive_service = None


def _get_drive_service():
    """Crea, cachea y retorna un cliente autenticado de Google Drive API v3."""
    global _drive_service
    if _drive_service is not None:
        return _drive_service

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

    _drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
    return _drive_service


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


def _extraer_texto_pdf_acotado(buffer: io.BytesIO) -> tuple[str, int, bool]:
    """Extrae texto página a página deteniéndose al alcanzar MAX_CONTENT_CHARS."""
    reader = PdfReader(buffer)
    total_pages = len(reader.pages)
    fragmentos: list[str] = []
    acumulado = 0
    truncado = False

    try:
        for idx in range(total_pages):
            page_text = (reader.pages[idx].extract_text() or "").strip()
            if not page_text:
                continue

            bloque = f"--- Página {idx + 1} ---\n{page_text}"
            separador = "\n\n" if fragmentos else ""
            restante = MAX_CONTENT_CHARS - acumulado

            if restante <= 0:
                truncado = True
                break

            if len(separador) + len(bloque) > restante:
                parte_util = bloque[: max(0, restante - len(separador))]
                if parte_util:
                    fragmentos.append(f"{separador}{parte_util}")
                    acumulado += len(separador) + len(parte_util)
                truncado = True
                break

            fragmentos.append(f"{separador}{bloque}")
            acumulado += len(separador) + len(bloque)
    finally:
        del reader

    texto = "".join(fragmentos).strip()
    del fragmentos
    return texto, total_pages, truncado


def leer_apunte(file_id: str) -> dict:
    """Descarga y extrae el contenido de texto de un apunte específico de Google Drive.

    Úsala después de `listar_apuntes()` cuando necesites leer el contenido de un archivo
    (PDF, texto plano, Markdown o Google Doc) usando su `file_id`.
    """
    buffer: io.BytesIO | None = None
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
            raw_text = buffer.read().decode("utf-8", errors="replace").strip()
            truncado = len(raw_text) > MAX_CONTENT_CHARS
            texto = raw_text[:MAX_CONTENT_CHARS]
            paginas_o_longitud = f"{len(raw_text)} caracteres (Google Doc)"
            del raw_text
            if truncado:
                texto += (
                    f"\n\n[AVISO: Contenido truncado a {MAX_CONTENT_CHARS} caracteres "
                    "para optimizar memoria y contexto.]"
                )
        elif mime_type == "application/pdf":
            request = service.files().get_media(fileId=file_id)
            buffer = _download_media(request)
            texto, total_pages, truncado = _extraer_texto_pdf_acotado(buffer)
            paginas_o_longitud = f"{total_pages} páginas"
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
            if truncado:
                texto += (
                    f"\n\n[AVISO: Contenido truncado a {MAX_CONTENT_CHARS} caracteres "
                    "para optimizar memoria y contexto.]"
                )
        elif mime_type in ("text/plain", "text/markdown"):
            request = service.files().get_media(fileId=file_id)
            buffer = _download_media(request)
            raw_text = buffer.read().decode("utf-8", errors="replace").strip()
            truncado = len(raw_text) > MAX_CONTENT_CHARS
            texto = raw_text[:MAX_CONTENT_CHARS]
            paginas_o_longitud = f"{len(raw_text)} caracteres"
            del raw_text
            if truncado:
                texto += (
                    f"\n\n[AVISO: Contenido truncado a {MAX_CONTENT_CHARS} caracteres "
                    "para optimizar memoria y contexto.]"
                )
        else:
            return {
                "file_id": file_id,
                "name": name,
                "error": f"Tipo de archivo no soportado para lectura de texto: {mime_type}",
            }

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
    finally:
        if buffer is not None:
            buffer.close()
            del buffer
        gc.collect()