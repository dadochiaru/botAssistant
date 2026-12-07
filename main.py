
import os
import secrets

from datetime import date
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel
from classeviva import Utente

app = FastAPI(title="ClasseViva Bot")


class Periodo(BaseModel):
    inizio: date
    fine: date


@app.get("/")
def home():
    return {
        "status": "online",
        "server": "ClasseViva Bot"
    }


@app.post("/riepilogo")
async def riepilogo(
    periodo: Periodo,
    authorization: str | None = Header(default=None)
):
    # Controllo di sicurezza
    token = os.getenv("API_TOKEN")

    if not token:
        raise HTTPException(
            status_code=503,
            detail="Token API non configurato"
        )

    if not authorization or not secrets.compare_digest(
        authorization, f"Bearer {token}"
    ):
        raise HTTPException(
            status_code=401,
            detail="Non autorizzato"
        )

    # Recupero credenziali ClasseViva
    username = os.getenv("CLASSEVIVA_USERNAME")
    password = os.getenv("CLASSEVIVA_PASSWORD")

    if not username or not password:
        raise HTTPException(
            status_code=503,
            detail="Credenziali ClasseViva non configurate"
        )

    if periodo.fine < periodo.inizio:
        raise HTTPException(
            status_code=400,
            detail="La data finale precede quella iniziale"
        )

    try:
        # Autenticazione
        utente = Utente(username, password)
        await utente.accedi()

        # Recupero agenda
        eventi = await utente.agenda_da_a(
            inizio=periodo.inizio.isoformat(),
            fine=periodo.fine.isoformat()
        )

        return {
            "stato": "successo",
            "inizio": periodo.inizio.isoformat(),
            "fine": periodo.fine.isoformat(),
            "numero_eventi": len(eventi),
            "eventi": eventi
        }

    except Exception as errore:
        print(f"ERRORE CLASSEVIVA: {type(errore).__name__}: {errore}")
        raise HTTPException(
            status_code=502,
            detail="Errore durante il collegamento a ClasseViva"
        )
