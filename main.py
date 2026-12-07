
import os
import asyncio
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
    client = ClassevivaClient(username, password)

    # Login con account genitore
    login_ok = await client.login()

    if not login_ok:
        raise Exception("Autenticazione ClasseViva non riuscita")

    # Recupero agenda dello studente associato
    risultato = await client.students.agenda(
        student_id=int(student_id),
        start=inizio,
        end=fine
    )

    return risultato.get("agenda", [])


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
        raise HTTPException(
            status_code=503,
            detail="Token API non configurato"
        )

    if not credentials or not secrets.compare_digest(
        credentials.credentials, api_token
    ):
        raise HTTPException(
            status_code=401,
            detail="Non autorizzato"
        )

    username = os.getenv("CLASSEVIVA_USERNAME")
    password = os.getenv("CLASSEVIVA_PASSWORD")
    student_id = os.getenv("CLASSEVIVA_STUDENT_ID")

    if not username or not password or not student_id:
        raise HTTPException(
            status_code=503,
            detail="Credenziali o ID studente non configurati"
        )

    if periodo.fine < periodo.inizio:
        raise HTTPException(
            status_code=400,
            detail="La data finale precede quella iniziale"
        )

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
            status_code=502,
            detail="Errore durante il collegamento a ClasseViva"
        )
