
import os
import secrets

from datetime import date
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

from aiocvv.client import ClassevivaClient

app = FastAPI(title="ClasseViva Bot")
bearer_scheme = HTTPBearer(auto_error=False)


class Periodo(BaseModel):
    inizio: date
    fine: date


async def recupera_agenda(username, password, student_id, inizio, fine):
    # Inizializzazione e autenticazione
    client = await ClassevivaClient(username, password)

    if client.me is None:
        raise Exception("Autenticazione non riuscita")

    # Recupero agenda dello studente
    risultato = await client.students.agenda(
        student_id=int(student_id),
        start=inizio,
        end=fine
    )

    if isinstance(risultato, dict):
        eventi = risultato.get("agenda", [])
    else:
        eventi = risultato

    return eventi if isinstance(eventi, list) else []


@app.get("/")
def home():
    return {
        "status": "online",
        "server": "ClasseViva Bot"
    }


@app.post("/riepilogo")
async def riepilogo(
    periodo: Periodo,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)
):
    api_token = os.getenv("API_TOKEN")

    if not api_token:
        raise HTTPException(503, "Token API non configurato")

    if not credentials or not secrets.compare_digest(
        credentials.credentials, api_token
    ):
        raise HTTPException(401, "Non autorizzato")

    username = os.getenv("CLASSEVIVA_USERNAME")
    password = os.getenv("CLASSEVIVA_PASSWORD")
    student_id = os.getenv("CLASSEVIVA_STUDENT_ID")

    if not username or not password or not student_id:
        raise HTTPException(503, "Credenziali non configurate")

    if periodo.fine < periodo.inizio:
        raise HTTPException(400, "La data finale precede quella iniziale")

    try:
        eventi = await recupera_agenda(
            username,
            password,
            student_id,
            periodo.inizio,
            periodo.fine
        )

        return {
            "stato": "successo",
            "inizio": periodo.inizio.isoformat(),
            "fine": periodo.fine.isoformat(),
            "numero_eventi": len(eventi),
            "eventi": eventi
        }

    except Exception as errore:
        print(
            f"ERRORE CLASSEVIVA: {type(errore).__name__}: {errore}"
        )
        raise HTTPException(
            502,
            "Errore durante il collegamento a ClasseViva"
        )
