import os
import sys
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def main() -> None:
    """Lista los archivos de la carpeta configurada en Google Drive."""
    load_dotenv()

    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "service_account.json")
    folder_id = os.getenv("DRIVE_FOLDER_ID")

    if not folder_id:
        print("Error: DRIVE_FOLDER_ID no está configurada en el archivo .env.")
        sys.exit(1)

    if not os.path.exists(creds_path):
        print(f"Error: No se encontró el archivo de credenciales en '{creds_path}'.")
        sys.exit(1)

    try:
        creds = service_account.Credentials.from_service_account_file(
            creds_path, scopes=SCOPES
        )
        service = build("drive", "v3", credentials=creds)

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

        if not files:
            print("No se encontraron archivos en la carpeta (o no está compartida con la cuenta de servicio).")
            return

        print(f"Archivos encontrados en la carpeta ({len(files)}):")
        for f in files:
            print(f"- {f['name']} | ID: {f['id']} | Tipo: {f['mimeType']}")

    except HttpError as e:
        print(f"Error HTTP de Google Drive API: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error inesperado: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
