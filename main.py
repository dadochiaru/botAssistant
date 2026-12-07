
import os
import re
import asyncio
import secrets
import requests

from datetime import date
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

app = FastAPI(title="ClasseViva Bot")

bearer_scheme = HTTPBearer(auto_error=False)

BASE_URL = "https://web.spaggiari.eu/rest/v1"
LOGIN_URL = f"{BASE_URL}/auth/login"

HEADERS = {
    "content-type": "application/json",
    "Z-Dev-ApiKey": "Tg1NWEwNGIgIC0K",
    "User-Agent": "CVVS/std/4.2.3 Android/12",
}


class Periodo(BaseModel):
    inizio: date
    fine: date


def recupera_agenda(username, password, inizio, fine):
    session = requests.Session()

    # Autenticazione
    risposta = session.post(
        LOGIN_URL,
        headers=HEADERS,
        json={
            "ident": "null",
            "pass": password,
            "uid": username
        },
        timeout=20
    )

    if risposta.status_code != 200:
        raise Exception(
            f"Errore autenticazione HTTP {risposta.status_code}: "
            f"{risposta.text[:500]}"
        )

    dati = risposta.json()

    token = dati.get("token")
    ident = dati.get("ident", "")

    if not token or not ident:
        raise Exception("Risposta di autenticazione incompleta")

    user_id = re.sub(r"\D", "", ident)

    if ident.startswith("G"):
        tipo_utente = "parents"
    elif ident.startswith("S"):
        tipo_utente = "students"
    else:
        raise Exception("Tipo di account non riconosciuto")

    session.headers.update({
        **HEADERS,
        "Z-Auth-Token": token
    })

    # Recupero agenda
    data_inizio = inizio.strftime("%Y%m%d")
    data_fine = fine.strftime("%Y%m%d")

    percorso = f"agenda/all/{data_inizio}/{data_fine}"
    url = f"{BASE_URL}/{tipo_utente}/{user_id}/{percorso}"

    risposta = session.get(url, timeout=30)

    if risposta.status_code == 404 and tipo_utente == "parents":
        url = f"{BASE_URL}/students/{user_id}/{percorso}"
        risposta = session.get(url, timeout=30)

    if risposta.status_code != 200:
        raise Exception(
            f"Errore recupero agenda HTTP {risposta.status_code}: "
            f"{risposta.text[:500]}"
        )

    dati_agenda = risposta.json()

    return dati_agenda.get("agenda", [])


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
        eventi = await asyncio.to_thread(
            recupera_agenda,
            username,
            password,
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
