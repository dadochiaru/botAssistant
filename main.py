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

# Intestazioni identiche a quelle di dvbit/classeviva e Classeviva.py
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


def _get_con_fallback(session, tipo_utente, user_id, percorso):
    """GET su /parents/... ; se 404 riprova su /students/... (come l'integrazione HA)."""
    url = f"{BASE_URL}/{tipo_utente}/{user_id}/{percorso}"
    risposta = session.get(url, timeout=30)

    if risposta.status_code == 404 and tipo_utente == "parents":
        url = f"{BASE_URL}/students/{user_id}/{percorso}"
        risposta = session.get(url, timeout=30)

    if risposta.status_code != 200:
        raise ErroreClasseViva(
            f"API HTTP {risposta.status_code} su {url.replace(BASE_URL, '')}: "
            f"{risposta.text[:300]}"
        )
    return risposta.json()


def recupera_agenda(username, password, inizio, fine):
    username = username.strip()
    password = password.strip()

    # Diagnostica non sensibile: non stampa mai username o password
    print(
        f"LOGIN: uid_len={len(username)}, "
        f"inizia_con={username[:1]!r}, "
        f"finisce_con_lettera={username[-1:].isalpha()}"
    )
    apici = ("'", '"')
    print(
        f"PASSWORD: pass_len={len(password)}, "
        f"non_ascii={not password.isascii()}, "
        f"spazi_interni={' ' in password}, "
        f"apici_agli_estremi={password[:1] in apici or password[-1:] in apici}"
    )

    session = requests.Session()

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
    tipo_utente = "parents" if ident.startswith("G") else "students"

    session.headers.update({**HEADERS, "Z-Auth-Token": token})

    percorso = f"agenda/all/{inizio.strftime('%Y%m%d')}/{fine.strftime('%Y%m%d')}"
    dati = _get_con_fallback(session, tipo_utente, user_id, percorso)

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
        # Dettaglio temporaneo per il debug: l'endpoint e' protetto da Bearer.
        # A funzionamento verificato lo sostituiamo con un messaggio generico.
        raise HTTPException(502, f"Errore ClasseViva: {errore}")


# ---------------------------------------------------------------------------
# TEMPORANEO: diagnostica del login "web" (stesso flusso del browser e di
# Classeviva.py 1.3.0). Da rimuovere a debug finito.
# ---------------------------------------------------------------------------
WEB_BASE = "https://web.spaggiari.eu"
WEB_LOGIN_PAGE = f"{WEB_BASE}/home/app/default/login.php?target=&mode="
WEB_AUTH = f"{WEB_BASE}/auth-p7/app/default/AuthApi4.php?a=aLoginPwd"
WEB_WHOAMI = f"{WEB_BASE}/rest/w1/misc/whoami"

WEB_HEADERS = {
    "Z-Dev-ApiKey": "Tg1NWEwNGIgIC0K",
    "User-Agent": "CVVS/std/4.2.3 Android/12",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": WEB_BASE,
    "Referer": WEB_LOGIN_PAGE,
}


def diagnostica_web(username, password):
    esito = {}
    s = requests.Session()
    s.headers.update(WEB_HEADERS)

    r = s.get(WEB_LOGIN_PAGE, allow_redirects=True, timeout=30)
    esito["pagina_login_http"] = r.status_code

    r = s.post(
        WEB_AUTH,
        data={"cid": "", "uid": username.strip(), "pwd": password.strip(),
              "pin": "", "target": ""},
        timeout=30,
    )
    esito["login_web_http"] = r.status_code
    if r.status_code != 200:
        esito["login_web_corpo"] = r.text[:300]
        return esito

    try:
        esito["login_web_chiavi"] = list(r.json().keys())
    except Exception:
        esito["login_web_corpo"] = r.text[:300]

    w = s.get(WEB_WHOAMI, timeout=30)
    esito["whoami_http"] = w.status_code
    if w.status_code == 200:
        j = w.json()
        esito["whoami_chiavi"] = list(j.keys())
        esito["ident_inizia_con"] = str(j.get("ident", ""))[:1]
    else:
        esito["whoami_corpo"] = w.text[:300]
    return esito


@app.post("/diagnostica")
async def diagnostica(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    api_token = os.getenv("API_TOKEN")
    if not api_token or not credentials or not secrets.compare_digest(
        credentials.credentials, api_token
    ):
        raise HTTPException(401, "Non autorizzato")

    username = os.getenv("CLASSEVIVA_USERNAME", "")
    password = os.getenv("CLASSEVIVA_PASSWORD", "")
    try:
        return await asyncio.to_thread(diagnostica_web, username, password)
    except Exception as errore:
        print(f"ERRORE DIAGNOSTICA: {type(errore).__name__}: {errore}")
        raise HTTPException(502, f"Errore diagnostica: {errore}")
