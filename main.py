import hashlib
import hmac
import json
import os

from fastapi import FastAPI, HTTPException, Request, Response

app = FastAPI(title="WhatsApp AI Bot")


@app.get("/")
def home():
    return {"status": "online", "server": "WhatsApp AI Bot"}


# --- 1. Verifica del webhook (GET) -----------------------------------------
# Meta chiama questo indirizzo quando salvi Callback URL e Verify token.
# Se il token coincide, bisogna rispondere 200 con il valore di hub.challenge.
@app.get("/webhook")
def verifica_webhook(request: Request):
    verify_token = os.getenv("WEBHOOK_VERIFY_TOKEN")
    if not verify_token:
        raise HTTPException(503, "WEBHOOK_VERIFY_TOKEN non configurato")

    p = request.query_params
    if (
        p.get("hub.mode") == "subscribe"
        and hmac.compare_digest(p.get("hub.verify_token", ""), verify_token)
    ):
        return Response(content=p.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403, "Verifica fallita")


# --- 2. Ricezione degli eventi (POST) --------------------------------------
# Meta firma il corpo grezzo con HMAC-SHA256 usando l'App Secret e invia la
# firma nell'intestazione X-Hub-Signature-256 ("sha256=<esadecimale>").
def firma_valida(corpo: bytes, intestazione: str, app_secret: str) -> bool:
    if not intestazione.startswith("sha256="):
        return False
    attesa = hmac.new(app_secret.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attesa, intestazione[len("sha256="):])


@app.post("/webhook")
async def ricevi_webhook(request: Request):
    app_secret = os.getenv("META_APP_SECRET")
    if not app_secret:
        raise HTTPException(503, "META_APP_SECRET non configurato")

    corpo = await request.body()
    intestazione = request.headers.get("X-Hub-Signature-256", "")
    if not firma_valida(corpo, intestazione, app_secret):
        raise HTTPException(401, "Firma non valida")

    try:
        dati = json.loads(corpo)
    except ValueError:
        raise HTTPException(400, "JSON non valido")

    # Struttura: entry[].changes[].value.messages[] (tipo, testo, mittente).
    # Nei log scriviamo solo il tipo e la lunghezza, non il contenuto.
    for entry in dati.get("entry", []):
        for change in entry.get("changes", []):
            valore = change.get("value", {})
            for msg in valore.get("messages", []):
                tipo = msg.get("type")
                testo = msg.get("text", {}).get("body", "") if tipo == "text" else ""
                print(f"MESSAGGIO RICEVUTO: tipo={tipo}, lunghezza_testo={len(testo)}")
            for stato in valore.get("statuses", []):
                print(f"STATO MESSAGGIO: {stato.get('status')}")

    # Meta si aspetta una risposta 200 rapida.
    return {"ok": True}
