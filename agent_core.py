import gc
import os
from typing import Any, Callable
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError

from drive_tools import leer_apunte, listar_apuntes

MODEL_ID = "gemini-3.5-flash-lite"
MAX_HISTORY_ITEMS = 12
MAX_TOOL_ITERATIONS = 4

SYSTEM_INSTRUCTION = """Eres Nebo Agent, un asistente de estudio experto que responde preguntas basándose únicamente en los apuntes almacenados en la carpeta de Google Drive del usuario.

Reglas estrictas:
1. Antes de responder sobre un tema, consulta los archivos disponibles con `listar_apuntes` y lee los documentos relevantes con `leer_apunte`.
2. Cita siempre de forma explícita el nombre exacto del apunte consultado (por ejemplo: "Según el apunte `nombre_archivo.pdf`...").
3. Si la información solicitada no aparece en los apuntes, dilo con honestidad y no inventes datos.
4. Si un PDF no tiene texto extraíble (por ejemplo, si es escaneado), informa claramente al usuario qué archivo presentó ese problema.
5. Si te preguntan quién te creó o quién es tu desarrollador/autor, indica claramente que fuiste creado por Cristian Uribe Posada, estudiante de la Institución Universitaria ITM que tenia como objetivo crear un agente propio para poder gestionar de una forma mas eficiente sus apuntes de clase.
"""

TOOL_MAP = {
    "listar_apuntes": listar_apuntes,
    "leer_apunte": leer_apunte,
}

_client: genai.Client | None = None
_config: types.GenerateContentConfig | None = None


def _get_client() -> genai.Client:
    """Inicializa y reutiliza una instancia persistente de google-genai."""
    global _client
    if _client is None:
        load_dotenv()
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY no está configurada en el archivo .env.")
        _client = genai.Client(api_key=api_key)
    return _client


def _get_config() -> types.GenerateContentConfig:
    """Retorna y cachea la configuración estándar del agente con herramientas."""
    global _config
    if _config is None:
        _config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[listar_apuntes, leer_apunte],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
    return _config


def crear_chat(historial: list[dict[str, str]] | None = None):
    """Crea una sesión de chat con Gemini opcionalmente inicializada con historial."""
    client = _get_client()
    contents_history = []
    if historial:
        for item in historial[-MAX_HISTORY_ITEMS:]:
            role = item.get("role", "user")
            text = item.get("text", "")
            if text and role in ("user", "model"):
                contents_history.append(
                    types.Content(
                        role=role,
                        parts=[types.Part.from_text(text=text)],
                    )
                )
    return client.chats.create(
        model=MODEL_ID,
        config=_get_config(),
        history=contents_history or None,
    )


def preguntar_agente(
    pregunta: str,
    historial: list[dict[str, str]] | None = None,
    chat: Any = None,
    on_step: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Ejecuta el ciclo Reason -> Act -> Observe para responder una pregunta."""
    if not pregunta or not pregunta.strip():
        raise ValueError("La pregunta no puede estar vacía.")

    active_chat = chat if chat is not None else crear_chat(historial=historial)
    pasos: list[dict[str, Any]] = []
    fuentes: list[str] = []
    iterations = 0

    try:
        response = active_chat.send_message(pregunta.strip())

        while response.function_calls and iterations < MAX_TOOL_ITERATIONS:
            iterations += 1
            function_responses = []
            for call in response.function_calls:
                name = call.name
                args = dict(call.args) if call.args else {}

                pasos.append(
                    {
                        "tipo": "Reason -> Act",
                        "herramienta": name,
                        "argumentos": args,
                    }
                )
                if on_step:
                    on_step(f"[Reason -> Act] Llamando a `{name}` con argumentos: {args}")

                func = TOOL_MAP.get(name)
                if func is None:
                    result = {"error": f"Herramienta desconocida: {name}"}
                else:
                    result = func(**args)

                if name == "leer_apunte" and isinstance(result, dict):
                    doc_name = result.get("name")
                    if doc_name and doc_name not in fuentes:
                        fuentes.append(doc_name)

                estado = "error" if isinstance(result, dict) and "error" in result else "ok"
                pasos.append(
                    {
                        "tipo": "Observe",
                        "herramienta": name,
                        "estado": estado,
                    }
                )
                if on_step:
                    on_step(f"[Observe] Datos recibidos de `{name}` (estado: {estado}).")

                function_responses.append(
                    types.Part.from_function_response(
                        name=name,
                        response=result,
                    )
                )

            response = active_chat.send_message(function_responses)
            del function_responses

        return {
            "respuesta": response.text or "",
            "fuentes": fuentes,
            "pasos": pasos,
        }

    except APIError as e:
        raise RuntimeError(f"Error de la API de Gemini: {e}") from e
    finally:
        gc.collect()