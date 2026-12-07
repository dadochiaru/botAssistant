from fastapi import FastAPI
from datetime import date

app = FastAPI(title="ClasseViva Bot")


@app.get("/")
def home():
    return {
        "status": "online",
        "server": "ClasseViva Bot"
    }


@app.post("/riepilogo")
def riepilogo(data: dict):
    inizio = data.get("inizio")
    fine = data.get("fine")

    return {
        "stato": "successo",
        "inizio": inizio,
        "fine": fine,
        "messaggio": "Server ClasseViva funzionante!"
    }
