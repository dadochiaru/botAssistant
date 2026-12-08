import asyncio
import os
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

app = FastAPI(title="NyxAI")
bearer_scheme = HTTPBearer(auto_error=False)


class Messaggio(BaseModel):
    ruolo: Literal["user", "assistant"]
    testo: str = Field(min_length=1, max_length=2000)


class RichiestaChat(BaseModel):
    messaggi: list[Messaggio] = Field(min_length=1, max_length=40)


def verifica_accesso(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    codice = os.getenv("ACCESS_CODE")
    print("ACCESS_CODE presente:", codice is not None)
    print("ACCESS_CODE vuoto:", not bool(codice))
    if not codice:
        raise HTTPException(503, "ACCESS_CODE non configurato")
    if not credentials or not secrets.compare_digest(
        credentials.credentials.encode(), codice.encode()
    ):
        raise HTTPException(401, "Codice d'accesso non valido")


def rispondi(messaggi: list[Messaggio]) -> str:
    # ------------------------------------------------------------------
    # PUNTO DI INTEGRAZIONE: qui collegherai il modello (Gemini).
    # Riceve la conversazione (ultimi messaggi, dal piu' vecchio al piu'
    # recente) e deve restituire il testo della risposta.
    # La chiave del modello va letta con os.getenv(...) da una variabile
    # d'ambiente su Render, mai scritta nel codice.
    # ------------------------------------------------------------------
    ultimo = messaggi[-1].testo
    return (
        "Sono NyxAI e il server funziona. Il modello AI non è ancora "
        f"collegato. Hai scritto: «{ultimo}»"
    )


@app.post("/chat", dependencies=[Depends(verifica_accesso)])
async def chat(richiesta: RichiestaChat):
    if richiesta.messaggi[-1].ruolo != "user":
        raise HTTPException(400, "L'ultimo messaggio deve essere dell'utente")
    try:
        testo = await asyncio.to_thread(rispondi, richiesta.messaggi)
    except Exception as errore:
        print(f"ERRORE RISPOSTA: {type(errore).__name__}: {errore}")
        raise HTTPException(502, "Errore nel generare la risposta")
    return {"risposta": testo}


PAGINA = """<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NyxAI</title>
<style>
  :root { color-scheme: dark; --bg:#0d0f17; --panel:#161a26; --testo:#e8eaf2;
          --tenue:#8b91a8; --accento:#7c6cf0; --utente:#2a2f48; --bordo:#252a3d; }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body { background: var(--bg); color: var(--testo);
         font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
         display: flex; flex-direction: column; }
  header { display: flex; align-items: center; gap: 12px; padding: 12px 16px;
           border-bottom: 1px solid var(--bordo); background: var(--panel); }
  header h1 { font-size: 18px; margin: 0; letter-spacing: .5px; }
  header h1 span { color: var(--accento); }
  header input { margin-left: auto; width: 150px; max-width: 40%; padding: 8px 10px;
                 border-radius: 8px; border: 1px solid var(--bordo);
                 background: var(--bg); color: var(--testo); font-size: 14px; }
  #chat { flex: 1; overflow-y: auto; padding: 16px; display: flex;
          flex-direction: column; gap: 10px; }
  .msg { max-width: 85%; padding: 10px 14px; border-radius: 14px;
         white-space: pre-wrap; overflow-wrap: anywhere; }
  .msg.user { align-self: flex-end; background: var(--utente); }
  .msg.assistant { align-self: flex-start; background: var(--panel);
                   border: 1px solid var(--bordo); }
  .msg.errore { align-self: center; color: #ff9a9a; font-size: 14px; }
  form { display: flex; gap: 8px; padding: 12px 16px; border-top: 1px solid var(--bordo);
         background: var(--panel); padding-bottom: calc(12px + env(safe-area-inset-bottom, 0px)); }
  textarea { flex: 1; resize: none; max-height: 140px; padding: 10px 12px;
             border-radius: 12px; border: 1px solid var(--bordo);
             background: var(--bg); color: var(--testo); font: inherit; }
  button { padding: 0 18px; border: 0; border-radius: 12px; background: var(--accento);
           color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
</style>
</head>
<body>
<header>
  <h1>Nyx<span>AI</span></h1>
  <input id="codice" type="password" placeholder="Codice d’accesso" autocomplete="off">
</header>
<div id="chat"></div>
<form id="modulo">
  <textarea id="testo" rows="1" maxlength="2000" placeholder="Scrivi a NyxAI…"></textarea>
  <button id="invia" type="submit">Invia</button>
</form>
<script>
  const chat = document.getElementById('chat');
  const modulo = document.getElementById('modulo');
  const testo = document.getElementById('testo');
  const invia = document.getElementById('invia');
  const codice = document.getElementById('codice');
  let storia = [];

  try { codice.value = localStorage.getItem('nyx_codice') || ''; } catch (e) {}
  codice.addEventListener('change', () => {
    try { localStorage.setItem('nyx_codice', codice.value); } catch (e) {}
  });

  function aggiungi(ruolo, contenuto) {
    const d = document.createElement('div');
    d.className = 'msg ' + ruolo;
    d.textContent = contenuto;
    chat.appendChild(d);
    chat.scrollTop = chat.scrollHeight;
  }

  aggiungi('assistant', 'Ciao, sono NyxAI. Inserisci il codice d’accesso in alto e scrivimi pure.');

  testo.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); modulo.requestSubmit(); }
  });

  modulo.addEventListener('submit', async (e) => {
    e.preventDefault();
    const t = testo.value.trim();
    if (!t) return;
    testo.value = '';
    aggiungi('user', t);
    storia.push({ ruolo: 'user', testo: t });
    invia.disabled = true;
    try {
      const r = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json',
                   'Authorization': 'Bearer ' + codice.value },
        body: JSON.stringify({ messaggi: storia.slice(-20) })
      });
      if (r.status === 401) { aggiungi('errore', 'Codice d’accesso non valido.'); storia.pop(); }
      else if (!r.ok) { aggiungi('errore', 'Errore del server (' + r.status + ').'); storia.pop(); }
      else {
        const dati = await r.json();
        aggiungi('assistant', dati.risposta);
        storia.push({ ruolo: 'assistant', testo: dati.risposta });
      }
    } catch (err) {
      aggiungi('errore', 'Impossibile contattare il server.'); storia.pop();
    }
    invia.disabled = false;
    testo.focus();
  });
</script>
</body>
</html>
"""


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def home():
    return PAGINA
