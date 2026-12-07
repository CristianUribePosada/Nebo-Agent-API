import os
import sys
from dotenv import load_dotenv
from google import genai
from google.genai.errors import APIError


def main() -> None:
    """Verifica la conexión con la API de Gemini usando google-genai."""
    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("Error: GEMINI_API_KEY no está configurada en el archivo .env.")
        sys.exit(1)

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents="Responde únicamente con: 'Conexión exitosa con Gemini 3.5 Flash-Lite'.",
        )
        print("Respuesta de Gemini:", response.text.strip())
    except APIError as e:
        print(f"Error de la API de Gemini (verifica tu clave o cuota): {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error inesperado: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
