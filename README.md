# Mappa elettorale · Milano

Dashboard con la mappa delle **sedi di votazione** e delle **sezioni elettorali** di Milano, i risultati per sede/sezione e la ricerca per indirizzo.

L'accesso richiede una password: nel repository e sul sito ci sono solo dati cifrati (`docs/e/`), che la pagina decifra nel browser.

- `docs/index.html` – la dashboard (MapLibre + mappa di base OpenFreeMap)
- `docs/e/` – dati cifrati (AES-GCM, chiave da PBKDF2 sulla password)
- `scripts/prepara_dati.py` – costruisce i dati in chiaro in `lavoro/` dalle fonti in `fonti/` (entrambe fuori dal repository)
- `scripts/cifra.py` – cifra `lavoro/` in `docs/e/`

Aggiungere un'elezione: nuova funzione in `prepara_dati.py` (voti per sezione + indicatori), poi `prepara_dati.py` e `cifra.py sigilla`.

Geografia: poligoni delle sezioni ricostruiti dai civici dello stradario elettorale 2022 (Comune di Milano) con coordinate ANNCSU; le sedi sono l'unione delle sezioni che votano nello stesso edificio.
