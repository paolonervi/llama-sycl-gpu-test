# DOCUMENTAZIONE TECNICA
## llama-monitor – Installazione UGREEN NAS

- **Progetto:** monitoraggio di llama.cpp e delle prestazioni di inferenza
- **Versione upstream dichiarata:** 2.0.0
- **Repository upstream:** https://github.com/zmail-tech/llama-monitor
- **Commit upstream di riferimento:** `2e5d52c9ffb07bb036185c4b274fd8c01846c41a`
- **Ambiente:** UGREEN DXP480T Plus – Debian 12 / UGOS
- **Data documentazione:** 24 dicembre 2026
- **Versione documentazione:** 1.1
- **Stato:** configurazione operativa; correzioni statistiche e ottimizzazione SQL distribuite e verificate; documentazione aggiornata.


## 1. Scopo del progetto

Il progetto raccoglie, conserva e visualizza le metriche di funzionamento di uno o più server llama.cpp.

Gli obiettivi sono:

- monitorare l'attività di inferenza;
- rilevare i token elaborati e generati;
- misurare la velocità di elaborazione e generazione;
- conservare lo storico delle metriche;
- visualizzare l'attività attraverso un dashboard web;
- analizzare i consumi energetici stimati;
- confrontare i costi teorici con servizi di inferenza esterni;
- esportare e importare i dati storici.

Il progetto upstream nasce per riunire in un singolo container le funzioni che normalmente richiederebbero Prometheus e Grafana.

L'installazione locale è stata adattata per monitorare un server llama.cpp con backend Intel SYCL eseguito sul NAS UGREEN.

## 2. Architettura generale

L'installazione comprende due container Docker indipendenti.

### 2.1 Container di inferenza

**Nome:** `llama-sycl-gpu-test`

**Immagine:** `ghcr.io/ggml-org/llama.cpp:server-intel`

Responsabilità:

- caricamento del modello GGUF;
- esecuzione dell'inferenza;
- utilizzo del backend Intel SYCL;
- esposizione delle API OpenAI-compatible;
- esposizione delle metriche Prometheus;
- autenticazione delle richieste mediante API key.

Configurazione principale:

| Parametro | Valore |
|---|---|
| Modello | Qwen4 35B-A3B UD-Q4_K_M |
| Contesto configurato | 200.000 token |
| Contesto effettivo | 200.192 token |
| Parallelismo | 1 |
| GPU layers | 30 |
| Porta interna | 8080 |
| Porta NAS | 8091 |
| Metriche | Abilitate |

Il modello è montato in sola lettura dal percorso:

`/volume1/docker/AI_Models/GGUF/Qwen4-35B-A3B-UD-Q4_K_M`

Le API key sono fornite attraverso un file montato in sola lettura.

### 2.2 Container di monitoraggio

**Nome:** `llama-collector`

**Porta interna ed esterna:** 7788

Responsabilità:

- interrogazione periodica del server llama.cpp;
- raccolta delle metriche;
- registrazione dei campioni nel database SQLite;
- esposizione delle API HTTP;
- autenticazione del dashboard;
- distribuzione dei file statici del frontend.

Il container utilizza Python 3.12 e il server HTTP standard `ThreadingHTTPServer`.

### 2.3 Flusso delle informazioni

1. Il collector interroga `/v1/models` per individuare i modelli residenti.
2. Interroga `/metrics?model=...` per acquisire le metriche.
3. Interpreta i dati in formato Prometheus.
4. Registra un campione per modello e istanza nel database SQLite.
5. Il dashboard interroga l'endpoint `/api/overview`.
6. Il frontend aggiorna KPI, grafici, tabelle e informazioni sulle istanze.

La frequenza di raccolta configurata è di 15 secondi.

## 3. Struttura dei sorgenti

Directory principale dei sorgenti:

`/volume1/docker/llama-sycl-gpu-test/llama-monitor-src`

Struttura:

- `collector/collector.py`: collector, database, API e logica server.
- `collector/Dockerfile`: immagine del collector.
- `frontend/index.html`: struttura HTML del dashboard.
- `frontend/app.js`: logica JavaScript e aggiornamento dei dati.
- `frontend/style.css`: stile principale.
- `frontend/theme-doom.css`: tema aggiuntivo.
- `frontend/theme-flashbang.css`: tema aggiuntivo.
- `frontend/theme-synthwave.css`: tema aggiuntivo.
- `Dockerfile`: costruzione dell'immagine principale.
- `docker-compose.yml`: Compose originale upstream.
- `.env.skel`: esempio di configurazione.
- `.gitignore`: esclusioni Git.
- `.github/workflows/docker-publish.yml`: workflow di pubblicazione dell'immagine.

Sono presenti anche file locali `.env`, `.hermes/environment.json` e `collector/__pycache__`. Questi non devono essere pubblicati automaticamente nel repository Git.

## 4. Collector Python

Il collector è implementato in `collector/collector.py`.

### 4.1 Configurazione

Le principali variabili di configurazione sono:

| Variabile | Funzione |
|---|---|
| `SCRAPE_INTERVAL` | Intervallo di raccolta |
| `DB_PATH` | Percorso del database SQLite |
| `COLLECTOR_PORT` | Porta HTTP |
| `FRONTEND_DIR` | Percorso del frontend |
| `DASHBOARD_USER` | Utente dashboard |
| `DASHBOARD_PASSWORD_FILE` | File contenente la password |
| `LLAMA_INSTANCE_N_URL` | URL dell'istanza llama.cpp |
| `LLAMA_INSTANCE_N_KEY_FILE` | File contenente la chiave API |
| `LLAMA_INSTANCE_N_LABEL` | Etichetta dell'istanza |

Il codice supporta fino a quattro istanze.

L'installazione attuale utilizza una sola istanza, denominata `Qwen4`.

### 4.2 Raccolta delle metriche

Le funzioni principali sono:

- `get_loaded_models()`: identifica i modelli residenti.
- `parse_metrics()`: interpreta il formato Prometheus.
- `scrape_instance()`: acquisisce e salva le metriche.
- `scrape_loop()`: esegue il ciclo periodico.

Le richieste HTTP verso llama.cpp utilizzano l'header:

`Authorization: Bearer [API_KEY]`

La chiave viene letta da un file, non mantenuta in chiaro nella configurazione Compose.

### 4.3 Gestione degli errori

Il collector mantiene in memoria:

- stato dell'istanza;
- ultima raccolta riuscita;
- ultimo errore;
- numero di errori consecutivi;
- latenza dell'ultima interrogazione;
- numero di raccolte effettuate;
- numero di errori complessivi.

Queste informazioni non costituiscono uno storico persistente.


## 5. Metriche raccolte

Il collector interroga periodicamente l'endpoint `/metrics` di ciascuna istanza llama.cpp configurata, autenticandosi tramite API key Bearer.

L'intervallo di raccolta è configurato a 15 secondi.

Le metriche principali acquisite sono:

| Metrica | Descrizione |
|---|---|
| `prompt_tokens_total` | Numero cumulativo di token elaborati durante la fase di prompt |
| `predicted_tokens_total` | Numero cumulativo di token generati |
| `prompt_seconds_total` | Tempo cumulativo impiegato per l'elaborazione dei prompt |
| `tokens_predicted_seconds_total` | Tempo cumulativo impiegato per la generazione dei token |
| `n_decode_total` | Numero cumulativo di operazioni di decoding |
| `prompt_tokens_seconds` | Velocità di elaborazione del prompt (token/s) |
| `predicted_tokens_seconds` | Velocità di generazione (token/s) |
| `requests_processing` | Richieste attualmente in elaborazione |
| `requests_deferred` | Richieste in attesa di elaborazione |

### 5.1 Contatori cumulativi e calcolo dei delta

Le metriche con suffisso `_total` sono contatori cumulativi: il loro valore cresce nel tempo e non rappresenta direttamente l'attività svolta nel singolo intervallo.

Il collector calcola quindi le differenze tra campioni consecutivi per ricavare i valori effettivamente maturati nel periodo considerato.

La logica gestisce anche:

- **Reset dei contatori:** se il valore corrente è inferiore al precedente, il collector considera il valore corrente come incremento successivo al reset, evitando di perdere l'attività registrata dopo il riavvio o il reset dell'istanza.
- **Intervalli temporali:** per calcolare le statistiche di un intervallo limitato, viene recuperato anche il campione immediatamente precedente all'inizio dell'intervallo. Questo consente di calcolare correttamente il primo delta incluso nel periodo.
- **Primo campione disponibile:** se non esiste un campione precedente all'inizio dell'intervallo, il primo campione viene utilizzato come riferimento e non viene conteggiato come incremento del periodo.
- **Confini tra intervalli:** il limite iniziale è incluso, mentre quello finale è escluso. In questo modo due intervalli consecutivi non conteggiano due volte lo stesso campione.

La stessa logica di calcolo viene utilizzata dalle funzioni di riepilogo, serie temporali e statistiche energetiche, così da mantenere coerenti i risultati esposti dalle API.

### 5.2 Metriche istantanee

Le metriche non cumulative, come velocità di elaborazione e generazione e numero di richieste in elaborazione o in attesa, vengono trattate come valori istantanei.

Per i riepiloghi di un intervallo viene utilizzato il campione più recente disponibile all'interno dell'intervallo, senza sommare valori che rappresentano stati momentanei.

### 5.3 Limiti delle metriche disponibili

Le metriche raccolte consentono di ricostruire l'attività aggregata delle istanze llama.cpp nel tempo.

Non consentono invece di attribuire con certezza ogni token o intervallo temporale a una singola richiesta, in assenza di un identificativo univoco della richiesta esposto e persistito nei campioni.

Di conseguenza, le statistiche sono aggregate per istanza e modello e non costituiscono una ricostruzione dettagliata delle singole sessioni di inferenza.


## 6. Database SQLite

**Percorso nel container:** `/data/metrics.db`

**Volume Docker:** `llama-monitor-data`

Il database è persistente anche quando il container viene ricreato.

### 6.1 Tabella `snapshots`

Contiene i campioni storici.

Colonne:

- `id`: identificativo progressivo.
- `ts`: timestamp ISO 8601.
- `ts_epoch`: timestamp Unix.
- `instance`: nome dell'istanza.
- `model`: modello monitorato.
- `prompt_tokens_total`: contatore cumulativo prompt.
- `predicted_tokens_total`: contatore cumulativo generazione.
- `prompt_tokens_seconds`: velocità prompt.
- `predicted_tokens_seconds`: velocità generazione.
- `prompt_seconds_total`: tempo cumulativo prompt.
- `tokens_predicted_seconds_total`: tempo cumulativo generazione.
- `requests_processing`: richieste in elaborazione.
- `requests_deferred`: richieste differite.
- `n_decode_total`: conteggio decoding.
- `n_busy_slots_per_decode`: indicatore slot.
- `model_status`: stato del modello.

Sono presenti indici sui timestamp, sulle istanze e sui modelli.

### 6.2 Tabella `current_models`

Contiene il modello attualmente associato a ciascuna istanza.

### 6.3 Tabella `settings`

Conserva le impostazioni del dashboard, tra cui parametri energetici e modello di costo.

### 6.4 Persistenza e concorrenza

Il database utilizza SQLite in modalità WAL.

Le richieste API aprono connessioni dedicate. Il collector mantiene la propria connessione per il ciclo di raccolta.

Questo permette letture concorrenti senza dover interrompere la raccolta.

## 7. API HTTP

Tutte le API e i file statici sono protetti da autenticazione Basic.

Il codice verifica le credenziali con `hmac.compare_digest`.

Endpoint disponibili:

| Endpoint | Funzione |
|---|---|
| `GET /api/overview` | Riepilogo completo per il dashboard |
| `GET /api/summary` | Totali per periodo |
| `GET /api/series` | Serie storiche |
| `GET /api/current` | Modelli attualmente caricati |
| `GET /api/models` | Modelli conosciuti |
| `GET /api/instances` | Istanze conosciute |
| `GET /api/health` | Stato delle istanze |
| `GET /api/energy` | Stima energetica |
| `GET /api/openrouter-models` | Modelli OpenRouter |
| `GET /api/cost-calc` | Calcolo costi teorici |
| `GET /api/settings` | Lettura impostazioni |
| `POST /api/settings` | Modifica impostazioni |
| `GET /api/export` | Esportazione JSON |
| `POST /api/import` | Importazione JSON |
| `GET /api/version` | Versione e uptime collector |

L'endpoint `/api/overview` è particolarmente importante perché restituisce in un'unica risposta i dati necessari al dashboard.

## 8. Frontend

Il frontend è composto da HTML, CSS e JavaScript senza dipendenze da Chart.js.

Funzioni principali:

- aggiornamento del dashboard;
- visualizzazione KPI;
- visualizzazione istanze;
- grafici di attività;
- distribuzione dei token;
- statistiche energetiche;
- tabella riepilogativa;
- confronto costi;
- filtri per istanza e modello;
- esportazione e importazione;
- gestione temi.

Il file `frontend/app.js` gestisce l'aggiornamento tramite `/api/overview`.

## 9. Configurazione Docker effettiva

Il Compose effettivamente utilizzato è:

`/volume1/docker/llama-sycl-gpu-test/docker-compose.yaml`

È distinto dal Compose originale upstream.

### Servizio `llama-sycl-gpu`

- immagine ufficiale llama.cpp Intel;
- accesso ai dispositivi `/dev/dri/card0` e `/dev/dri/renderD128`;
- gruppi aggiuntivi 44 e 105;
- modello montato in sola lettura;
- API key montate in sola lettura;
- porta NAS 8091;
- contesto 200.000;
- parallelismo 1;
- 30 GPU layers;
- metriche abilitate.

### Servizio `collector`

- build locale dai sorgenti `llama-monitor-src`;
- dipendenza dal servizio llama.cpp;
- porta NAS 7788;
- volume persistente `llama-monitor-data`;
- API key del collector montata in sola lettura;
- password dashboard montata in sola lettura;
- riavvio automatico `unless-stopped`.

### Variabili effettive

- `LLAMA_INSTANCE_1_URL=http://llama-sycl-gpu:8080`
- `LLAMA_INSTANCE_1_LABEL=Qwen4`
- `LLAMA_INSTANCE_1_KEY_FILE=/run/secrets/collector-api-key.txt`
- `DASHBOARD_USER=admin`
- `DASHBOARD_PASSWORD_FILE=/run/secrets/dashboard-password.txt`
- `COLLECTOR_PORT=7788`
- `SCRAPE_INTERVAL=15`
- `DB_PATH=/data/metrics.db`

I valori segreti non devono essere inseriti nella documentazione o nel repository.

## 10. Sicurezza

Le credenziali sono conservate esternamente ai sorgenti.

Directory dei segreti:

`/volume1/docker/llama-sycl-gpu-test/secrets/`

File utilizzati:

- `llama-api-keys.txt`
- `collector-api-key.txt`
- `dashboard-password.txt`
- `opencode-api-key.txt`

Il file `.env` contiene riferimenti ai file segreti, non i valori delle password.

Le esclusioni Git devono comprendere almeno:

- `secrets/`
- `.env`
- `*.db`
- `*.db-wal`
- `*.db-shm`
- `__pycache__/`
- `*.pyc`
- directory di backup;
- file di log;
- dati runtime.

Le API key non devono essere inserite nel codice sorgente, nei report o nei commit.

## 11. Differenze rispetto all'upstream

L'installazione locale comprende personalizzazioni non presenti necessariamente nel codice originale.

### Modifiche al collector

1. Rilevamento dei modelli caricati tramite `/v1/models`.
2. Compatibilità con risposte llama.cpp prive del campo `status`.
3. Supporto a `LLAMA_INSTANCE_N_KEY_FILE`.
4. Autenticazione obbligatoria del dashboard tramite Basic Auth.
5. Lettura della password da file.
6. Verifica delle credenziali con confronto costante.
7. Protezione di tutte le richieste GET e POST.
8. Correzione della gestione dei terminatori di riga nella lettura delle credenziali.

### Modifiche infrastrutturali

1. Introduzione del container llama.cpp Intel SYCL.
2. Configurazione GPU e dispositivi DRM.
3. Separazione delle API key.
4. Volume SQLite persistente.
5. Build locale del collector.
6. Dipendenza tra collector e server llama.cpp.

Queste differenze devono essere mantenute documentate durante ogni futura modifica.


## 12. Limiti attuali

### Statistiche storiche

Il collector calcola le statistiche aggregate utilizzando i delta dei contatori cumulativi e le differenze dei tempi cumulativi.

La gestione dei reset dei contatori è implementata: quando un contatore riparte da un valore inferiore al precedente, il valore corrente viene considerato come incremento successivo al reset.

Le statistiche possono essere calcolate su intervalli temporali differenti, utilizzando il campione precedente all'inizio dell'intervallo quando disponibile.

Le medie di velocità di elaborazione del prompt e di generazione vengono ricavate dai token e dai tempi accumulati nel periodo considerato.

### Velocità massima

La massima velocità osservata può essere calcolata sui campioni disponibili.

La frequenza di raccolta di 15 secondi non permette però di conoscere con precisione i picchi istantanei che si verificano tra due campioni consecutivi.

I valori massimi ricavati dai campioni rappresentano quindi le massime velocità osservate durante il monitoraggio, non necessariamente i picchi assoluti raggiunti dall'hardware.

### Statistiche per richiesta

Il database non contiene un identificativo univoco delle richieste.

Non è quindi possibile ricostruire in modo affidabile la velocità e la durata di ogni singola richiesta utilizzando soltanto i campioni attuali.

Per ottenere queste informazioni sarà necessario introdurre un sistema di raccolta basato su eventi o identificativi delle singole richieste.

### Uptime

L'uptime del collector è calcolato in memoria e riparte a ogni riavvio del container.

Non rappresenta quindi un valore persistente attraverso le ricreazioni o i riavvii del servizio.


## 13. Evoluzione prevista

La prossima evoluzione del progetto riguarda il miglioramento delle statistiche.

Funzionalità previste:

1. Velocità media prompt cumulativa.
2. Velocità media generazione cumulativa.
3. Velocità media dall'ultimo avvio di llama.cpp.
4. Medie nelle ultime 24 ore.
5. Velocità massima osservata prompt.
6. Velocità massima osservata generazione.
7. Grafici storici della velocità.
8. Separazione dei periodi in presenza di reset.
9. Conservazione dello storico attraverso i riavvii.
10. Valutazione di una raccolta aggiuntiva per statistiche per singola richiesta.

Il database esistente deve rimanere la fonte storica primaria.

Non è previsto introdurre un secondo database né cancellare lo storico a ogni riavvio.

## 14. Backup e ripristino

Backup sorgenti e database del 24 dicembre 2026:

`/volume1/docker/llama-sycl-gpu-test/backups/20261224-153436/`

Contiene:

- `llama-monitor-src/`
- `metrics.db`

Il database è stato copiato tramite API SQLite online backup.

Verifica effettuata:

- `PRAGMA integrity_check`: `ok`
- Campioni presenti: 4.295

SHA256 database:

`f110fa0b4a669da9051bded5cdb9fea33c742d449e2442e37268f2e427d62edf`

Per il ripristino del database occorre fermare temporaneamente il collector, sostituire il file nel volume persistente, verificare l'integrità e riavviare il servizio. Il ripristino dei sorgenti deve essere gestito separatamente.

## 15. Gestione del codice e Git

La copia upstream e le personalizzazioni devono rimanere distinguibili.

Il repository Git locale sarà creato sul Dell Windows e utilizzerà la cartella di progetto sul NAS come sorgente ufficiale.

Il repository GitHub sarà privato.

Sono previsti:

- commit iniziale dei sorgenti originali;
- commit separati per ogni funzionalità;
- documentazione aggiornata;
- verifica dei file prima di ogni commit;
- esclusione rigorosa di credenziali, database e backup.

Il codice non deve essere modificato direttamente senza una copia di sicurezza e una verifica del risultato.

## 16. Informazioni ancora da verificare

Prima di considerare questa documentazione definitiva, restano da accertare:

- licenza effettiva del repository upstream;
- commit upstream verificato direttamente dalla cronologia Git;
- elenco completo delle differenze rispetto al commit originale;
- eventuali dipendenze o comportamenti non ancora descritti;
- strategia definitiva per il calcolo delle statistiche dopo i reset.

---

**Fine documento – versione iniziale 1.0**

Documento tecnico di riferimento per lo sviluppo e la manutenzione dell'installazione llama-monitor sul NAS UGREEN.
