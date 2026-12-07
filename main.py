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


class ErroreClasseViva(Exception):
    pass


def recupera_agenda(username: str, password: str, inizio: date, fine: date) -> list:
    username = username.strip()
    password = password.strip()

    # Diagnostica non sensibile per verificare la lettura delle variabili d'ambiente
    print(
        f"LOGIN: uid_len={len(username)}, "
        f"inizia_con={username[:1]!r}, "
        f"finisce_con_lettera={username[-1:].isalpha()}"
    )

    session = requests.Session()

    # 1. Autenticazione
    risposta = session.post(
        LOGIN_URL,
        headers=HEADERS,
        json={"ident": None, "pass": password, "uid": username},
        timeout=30,
    )

    if risposta.status_code != 200:
        raise ErroreClasseViva(
            f"Login HTTP {risposta.status_code}: {risposta.text[:300]}"
        )

    dati_login = risposta.json()
    token = dati_login.get("token", "")
    ident = dati_login.get("ident", "")

    if not token or not ident:
        raise ErroreClasseViva(
            f"Risposta di login incompleta (chiavi: {list(dati_login.keys())})"
        )

    user_id = re.sub(r"\D", "", ident)
    session.headers.update({**HEADERS, "Z-Auth-Token": token})

    # 2. Se l'account è Genitore (inizia con 'G'), recupera l'ID dello studente associato
    if ident.startswith("G"):
        url_cards = f"{BASE_URL}/parents/{user_id}/cards"
        r_cards = session.get(url_cards, timeout=30)

        if r_cards.status_code != 200:
            raise ErroreClasseViva(
                f"Errore recupero profili studente HTTP {r_cards.status_code}: {r_cards.text[:300]}"
            )

        cards = r_cards.json().get("cards", [])
        if not cards:
            raise ErroreClasseViva("Nessuno studente associato a questo account genitore")

        # Seleziona il primo studente associato (modifica l'indice se hai più figli)
        student_id = cards[0].get("usrId")
        if not student_id:
            raise ErroreClasseViva("Impossibile individuare usrId dello studente dalle cards")
    else:
        student_id = user_id

    # 3. Recupero eventi dell'agenda per lo studente
    percorso = f"agenda/all/{inizio.strftime('%Y%m%d')}/{fine.strftime('%Y%m%d')}"
    url_agenda = f"{BASE_URL}/students/{student_id}/{percorso}"
    risposta_agenda = session.get(url_agenda, timeout=30)

    if risposta_agenda.status_code != 200:
        raise ErroreClasseViva(
            f"API HTTP {risposta_agenda.status_code} su {url_agenda.replace(BASE_URL, '')}: "
            f"{risposta_agenda.text[:300]}"
        )

    dati = risposta_agenda.json()
    eventi = dati.get("agenda", [])
    return eventi if isinstance(eventi, list) else []


@app.get("/")
def home():
    return {"status": "online", "server": "ClasseViva Bot"}


@app.post("/riepilogo")
async def riepilogo(
    periodo: Periodo,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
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

    if not username or not password:
        raise HTTPException(503, "Credenziali non configurate")

    if periodo.fine < periodo.inizio:
        raise HTTPException(400, "La data finale precede quella iniziale")

    try:
        eventi = await asyncio.to_thread(
            recupera_agenda, username, password, periodo.inizio, periodo.fine
        )

        return {
            "stato": "successo",
            "inizio": periodo.inizio.isoformat(),
            "fine": periodo.fine.isoformat(),
            "numero_eventi": len(eventi),
            "eventi": eventi,
        }

    except Exception as errore:
        print(f"ERRORE CLASSEVIVA: {type(errore).__name__}: {errore}")
        raise HTTPException(502, f"Errore ClasseViva: {errore}")
