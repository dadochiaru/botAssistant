
    
  

import asyncio
import os
import random
import time
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from google import genai
from google.genai import errors


app = FastAPI(title="NyxAI")


# ============================================================
# CONFIGURAZIONE
# ============================================================

MODELLO_PRINCIPALE = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.8-flash"
)

MODELLO_ALTERNATIVO = os.getenv(
    "GEMINI_FALLBACK_MODEL",
    ""
).strip()

ERRORI_RIPROVABILI = {408, 429, 500, 502, 503, 504}


# ============================================================
# MODELLI DATI
# ============================================================

class Messaggio(BaseModel):
    ruolo: Literal["user", "assistant"]
    testo: str = Field(min_length=1, max_length=2000)


class RichiestaChat(BaseModel):
    messaggi: list[Messaggio] = Field(
        min_length=1,
        max_length=40
    )


# ============================================================
# GEMINI
# ============================================================

ISTRUZIONI_NYX = """
Ti chiami NyxAI.

Sei un assistente AI intelligente, preciso e versatile.

Regole:
- Rispondi in italiano, salvo diversa richiesta.
- Comprendi il contesto della conversazione.
- Non inventare informazioni.
- Se non conosci una risposta, dichiaralo.
- Spiega gli argomenti in modo chiaro e organizzato.
- Adatta il livello di dettaglio alla richiesta.
- Quando serve, utilizza elenchi e codice formattato.
- Mantieni memoria del contesto presente nella cronologia.
"""


def genera_con_retry(client, modello, cronologia, configurazione):
    """
    Effettua fino a tre tentativi in caso di errori temporanei.
    """

    for tentativo in range(3):
        try:
            return client.models.generate_content(
                model=modello,
                contents=cronologia,
                config=configurazione
            )

        except errors.APIError as errore:

            if (
                errore.code not in ERRORI_RIPROVABILI
                or tentativo == 2
            ):
                raise

            attesa = (2 ** (tentativo + 1)) + random.uniform(0, 0.5)

            print(

