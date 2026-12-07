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

WEB_BASE = "https://" + "web.spaggiari.eu"
WEB_LOGIN_PAGE = f"{WEB_BASE}/home/app/default/login.php?target=&mode="
WEB_AUTH_URL = f"{WEB_BASE}/auth-p7/app/default/AuthApi4.php?a=aLoginPwd"
WEB_WHOAMI_URL = f"{WEB_BASE}/rest/w1/misc/whoami"
WEB_REST_BASE = f"{WEB_BASE}/rest/w1"

WEB_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": WEB_BASE,
    "Referer": WEB_LOGIN_PAGE,
}


class Periodo(BaseModel):
    inizio: date
    fine: date


class ErroreClasseViva(Exception):
    pass


def recupera_agenda(username: str, password: str, inizio: date, fine: date) -> list:
    username = username.strip()
    password = password.strip()
    import hashlib
    impronta = hashlib.sha256(password.encode("utf-8")).hexdigest()[:12]
    print(f"DEBUG PASS: len={len(password)}, sha256_parziale={impronta}, repr_ascii={[ord(c) for c in password]}")


    print(
        f"LOGIN WEB: uid_len={len(username)}, "
        f"inizia_con={username[:1]!r}, "
        f"finisce_con_lettera={username[-1:].isalpha()}"
    )

    session = requests.Session()
    session.headers.update(WEB_HEADERS)

    # 1. Apre la pagina iniziale per inizializzare i cookie di sessione (PHPSESSID)
    r_init = session.get(WEB_LOGIN_PAGE, allow_redirects=True, timeout=30)
    if r_init.status_code != 200:
        raise ErroreClasseViva(
            f"Pagina login non raggiungibile HTTP {r_init.status_code}"
        )

    # 2. Esegue il login esattamente come il browser (accetta asterischi e simboli)
    r_login = session.post(
        WEB_AUTH_URL,
        data={
            "cid": "",
            "uid": username,
            "pwd": password,
            "pin": "",
            "target": "",
        },
        timeout=30,
    )

    if r_login.status_code != 200:
        raise ErroreClasseViva(
            f"Login Web HTTP {r_login.status_code}: {r_login.text[:300]}"
        )

    try:
        dati_login = r_login.json()
    except Exception:
        raise ErroreClasseViva(
            f"Risposta login web non valida (non JSON): {r_login.text[:300]}"
        )

    errore_web = dati_login.get("error")
    if errore_web:
        raise ErroreClasseViva(f"Credenziali rifiutate dal portale web: {errore_web}")

    # 3. Recupera l'identità e l'ID utente tramite whoami
    r_who = session.get(WEB_WHOAMI_URL, timeout=30)
    if r_who.status_code != 200:
        raise ErroreClasseViva(
            f"Errore whoami HTTP {r_who.status_code}: {r_who.text[:300]}"
        )

    dati_who = r_who.json()
    ident = str(dati_who.get("ident", ""))
    if not ident:
        raise ErroreClasseViva(
            f"Ident non trovato in whoami (chiavi: {list(dati_who.keys())})"
        )

    user_id = re.sub(r"\D", "", ident)

    # 4. Se è un account Genitore (G...), recupera l'ID dello studente associato
    if ident.startswith("G"):
        url_cards = f"{WEB_REST_BASE}/parents/{user_id}/cards"
        r_cards = session.get(url_cards, timeout=30)

        if r_cards.status_code != 200:
            raise ErroreClasseViva(
                f"Errore recupero profili studente HTTP {r_cards.status_code}: {r_cards.text[:300]}"
            )

        cards = r_cards.json().get("cards", [])
        if not cards:
            raise ErroreClasseViva("Nessuno studente associato a questo account genitore")

        student_id = cards[0].get("usrId")
        if not student_id:
            raise ErroreClasseViva("Impossibile individuare usrId dello studente dalle cards")
    else:
        student_id = user_id

    # 5. Recupera gli eventi dell'agenda per lo studente
    percorso = f"agenda/all/{inizio.strftime('%Y%m%d')}/{fine.strftime('%Y%m%d')}"
    url_agenda = f"{WEB_REST_BASE}/students/{student_id}/{percorso}"
    r_agenda = session.get(url_agenda, timeout=30)

    if r_agenda.status_code != 200:
        raise ErroreClasseViva(
            f"Agenda HTTP {r_agenda.status_code} su {url_agenda}: {r_agenda.text[:300]}"
        )

    dati_agenda = r_agenda.json()
    eventi = dati_agenda.get("agenda", [])
    return eventi if isinstance(eventi, list) else []


@app.get("/")
def home():
    return {"status": "online", "server": "ClasseViva Bot (Web Login)"}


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
