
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
                f"Gemini {modello}: errore {errore.code}. "
                f"Tentativo {tentativo + 2}/3 "
                f"tra {attesa:.1f} secondi."
            )

            time.sleep(attesa)


def rispondi(messaggi: list[Messaggio]) -> str:

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY non configurata su Render"
        )

    cronologia = []

    for messaggio in messaggi:
        cronologia.append({
            "role": (
                "user"
                if messaggio.ruolo == "user"
                else "model"
            ),
            "parts": [
                {"text": messaggio.testo}
            ]
        })

    configurazione = {
        "system_instruction": ISTRUZIONI_NYX,
        "temperature": 0.7,
        "max_output_tokens": 2048
    }

    with genai.Client(api_key=api_key) as client:

        # DIAGNOSTICA TEMPORANEA: stampa i modelli utilizzabili
        # con questa API key e con il metodo generateContent.
        try:
            print("=== MODELLI GEMINI DISPONIBILI ===")
            for modello in client.models.list():
                azioni = getattr(modello, "supported_actions", None) or []
                if "generateContent" in azioni:
                    print("MODELLO DISPONIBILE:", modello.name)
            print("=== FINE ELENCO MODELLI ===")
        except Exception as errore_lista:
            print(
                "ERRORE ELENCO MODELLI:",
                type(errore_lista).__name__,
                str(errore_lista)
            )

        try:
            risposta = genera_con_retry(
                client,
                MODELLO_PRINCIPALE,
                cronologia,
                configurazione
            )

        except errors.APIError as errore:

            # Il modello alternativo viene usato
            # solo per errori temporanei.

            if (
                errore.code not in ERRORI_RIPROVABILI
                or not MODELLO_ALTERNATIVO
                or MODELLO_ALTERNATIVO == MODELLO_PRINCIPALE
            ):
                raise

            print(
                f"Modello principale non disponibile: "
                f"{MODELLO_PRINCIPALE}. "
                f"Passaggio a {MODELLO_ALTERNATIVO}."
            )

            risposta = genera_con_retry(
                client,
                MODELLO_ALTERNATIVO,
                cronologia,
                configurazione
            )

        testo = risposta.text

        if not testo:
            raise RuntimeError(
                "Gemini ha restituito una risposta vuota"
            )

        return testo


# ============================================================
# API CHAT
# ============================================================

@app.post("/chat")
async def chat(richiesta: RichiestaChat):

    if richiesta.messaggi[-1].ruolo != "user":
        raise HTTPException(
            status_code=400,
            detail="L'ultimo messaggio deve essere dell'utente"
        )

    try:
        testo = await asyncio.to_thread(
            rispondi,
            richiesta.messaggi
        )

        return {"risposta": testo}

    except errors.APIError as errore:

        print(
            f"ERRORE GEMINI: codice={errore.code}, "
            f"messaggio={errore.message}"
        )

        if errore.code in ERRORI_RIPROVABILI:
            raise HTTPException(
                status_code=503,
                detail="Gemini è temporaneamente non disponibile. Riprova tra poco."
            )

        raise HTTPException(
            status_code=502,
            detail=f"Errore API Gemini (codice {errore.code})."
        )

    except Exception as errore:

        print(
            f"ERRORE RISPOSTA: "
            f"{type(errore).__name__}: {errore}"
        )

        raise HTTPException(
            status_code=502,
            detail="Errore durante la generazione della risposta."
        )


# ============================================================
# INTERFACCIA GRAFICA
# ============================================================

PAGINA = """<!doctype html>
<html lang="it">

<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>NyxAI</title>

<style>

:root {
    color-scheme: dark;
    --bg: #0d0f17;
    --panel: #161a26;
    --testo: #e8eaf2;
    --tenue: #8b91a8;
    --accento: #7c6cf0;
    --utente: #2a2f48;
    --bordo: #252a3d;
}

* {
    box-sizing: border-box;
}

html, body {
    height: 100%;
    margin: 0;
}

body {
    background: var(--bg);
    color: var(--testo);
    font: 16px/1.5 system-ui, -apple-system,
          "Segoe UI", sans-serif;
    display: flex;
    flex-direction: column;
}

header {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 18px;
    border-bottom: 1px solid var(--bordo);
    background: var(--panel);
}

header h1 {
    font-size: 19px;
    margin: 0;
    letter-spacing: .5px;
}

header h1 span {
    color: var(--accento);
}

#stato {
    margin-left: auto;
    font-size: 12px;
    color: var(--tenue);
}

#chat {
    flex: 1;
    overflow-y: auto;
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.msg {
    max-width: 85%;
    padding: 11px 15px;
    border-radius: 14px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.msg.user {
    align-self: flex-end;
    background: var(--utente);
}

.msg.assistant {
    align-self: flex-start;
    background: var(--panel);
    border: 1px solid var(--bordo);
}

.msg.errore {
    align-self: center;
    color: #ff9a9a;
    font-size: 14px;
    background: transparent;
}

.msg.attesa {
    align-self: flex-start;
    background: var(--panel);
    border: 1px solid var(--bordo);
    color: var(--tenue);
    font-size: 14px;
}

form {
    display: flex;
    gap: 9px;
    padding: 12px 16px;
    border-top: 1px solid var(--bordo);
    background: var(--panel);
    padding-bottom: calc(
        12px + env(safe-area-inset-bottom, 0px)
    );
}

textarea {
    flex: 1;
    resize: none;
    max-height: 140px;
    min-height: 44px;
    padding: 10px 12px;
    border-radius: 12px;
    border: 1px solid var(--bordo);
    background: var(--bg);
    color: var(--testo);
    font: inherit;
    outline: none;
}

textarea:focus {
    border-color: var(--accento);
}

button {
    padding: 0 19px;
    border: 0;
    border-radius: 12px;
    background: var(--accento);
    color: #fff;
    font: inherit;
    font-weight: 600;
    cursor: pointer;
}

button:disabled {
    opacity: .5;
    cursor: default;
}

button:hover:not(:disabled) {
    filter: brightness(1.12);
}

@media (max-width: 600px) {
    #chat {
        padding: 12px;
    }

    .msg {
        max-width: 92%;
    }

    form {
        padding-left: 10px;
        padding-right: 10px;
    }

    button {
        padding: 0 14px;
    }
}

</style>
</head>

<body>

<header>
    <h1>Nyx<span>AI</span></h1>
    <div id="stato">Online</div>
</header>

<div id="chat"></div>

<form id="modulo">

    <textarea
        id="testo"
        rows="1"
        maxlength="2000"
        placeholder="Scrivi a NyxAI..."
    ></textarea>

    <button id="invia" type="submit">
        Invia
    </button>

</form>

<script>

const chat = document.getElementById('chat');
const modulo = document.getElementById('modulo');
const testo = document.getElementById('testo');
const invia = document.getElementById('invia');
const stato = document.getElementById('stato');

let storia = [];

function aggiungi(ruolo, contenuto) {

    const elemento = document.createElement('div');

    elemento.className = 'msg ' + ruolo;
    elemento.textContent = contenuto;

    chat.appendChild(elemento);

    chat.scrollTop = chat.scrollHeight;

    return elemento;
}

aggiungi(
    'assistant',
    'Ciao, sono NyxAI. Come posso aiutarti?'
);

testo.addEventListener('keydown', (e) => {

    if (
        e.key === 'Enter' &&
        !e.shiftKey &&
        !e.isComposing
    ) {
        e.preventDefault();
        modulo.requestSubmit();
    }

});

modulo.addEventListener('submit', async (e) => {

    e.preventDefault();

    const t = testo.value.trim();

    if (!t || invia.disabled) {
        return;
    }

    testo.value = '';

    aggiungi('user', t);

    storia.push({
        ruolo: 'user',
        testo: t
    });

    invia.disabled = true;
    testo.disabled = true;

    stato.textContent = 'Sta elaborando...';

    const indicatore = aggiungi(
        'attesa',
        'NyxAI sta elaborando...'
    );

    try {

        const risposta = await fetch('/chat', {

            method: 'POST',

            headers: {
                'Content-Type': 'application/json'
            },

            body: JSON.stringify({
                messaggi: storia.slice(-20)
            })

        });

        const dati = await risposta.json();

        if (!risposta.ok) {

            throw new Error(
                dati.detail || 'Errore del server.'
            );

        }

        if (
            typeof dati.risposta !== 'string' ||
            !dati.risposta.trim()
        ) {
            throw new Error('Risposta vuota ricevuta dal server.');
        }

        storia.push({
            ruolo: 'assistant',
            testo: dati.risposta
        });

        aggiungi('assistant', dati.risposta);

        stato.textContent = 'Online';

    } catch (errore) {

        aggiungi(
            'errore',
            'Errore: ' + errore.message
        );

        storia.pop();

        stato.textContent = 'Errore';

    } finally {

        indicatore.remove();

        invia.disabled = false;
        testo.disabled = false;

        testo.focus();

    }

});

</script>

</body>
</html>
"""


# ============================================================
# PAGINA PRINCIPALE
# ============================================================

@app.api_route(
    "/",
    methods=["GET", "HEAD"],
    response_class=HTMLResponse
)
def home():
    return PAGINA
