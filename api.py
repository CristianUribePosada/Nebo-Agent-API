import os
from typing import Any
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agent_core import MODEL_ID, preguntar_agente

app = FastAPI(
    title="Nebo Agent API",
    description="API para consultar apuntes de estudio en Google Drive usando Gemini.",
    version="0.1.0",
)

allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "*")
origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class HistoryItem(BaseModel):
    role: str
    text: str


class AskRequest(BaseModel):
    pregunta: str
    historial: list[HistoryItem] | None = None


class AskResponse(BaseModel):
    respuesta: str
    fuentes: list[str]
    pasos: list[dict[str, Any]]


@app.get("/")
def root() -> dict[str, str]:
    """Endpoint raíz informativo."""
    return {
        "service": "Nebo Agent API",
        "status": "active",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
def health() -> dict[str, str]:
    """Comprueba que el servicio está activo."""
    return {"status": "ok", "model": MODEL_ID}


@app.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest) -> AskResponse:
    """Procesa una pregunta contra los apuntes de Google Drive."""
    if not payload.pregunta or not payload.pregunta.strip():
        raise HTTPException(
            status_code=400,
            detail="El campo 'pregunta' no puede estar vacío.",
        )

    historial_dicts = (
        [item.model_dump() for item in payload.historial]
        if payload.historial
        else None
    )

    try:
        resultado = preguntar_agente(
            pregunta=payload.pregunta,
            historial=historial_dicts,
        )
        return AskResponse(**resultado)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error interno: {e}")
