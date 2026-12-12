# Beni fase 5 — selettore unico e "applica a tutti" — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un unico componente per scegliere beni e/o raggruppamenti (ricerca paginata) usato ovunque si sceglie un bene, e la creazione dello stesso diritto reale su tutti i beni di un raggruppamento con anteprima e transazione unica.

**Architecture:** Due rilasci indipendenti. **5a** (Task 1-3): rotta `GET /beni/cerca` che unisce beni e raggruppamenti con lo stesso filtro testuale di `GET /beni`, componente React `SelettoreBeni` nel modulo immobili, adottato da `CollegamentoForm`, `SceltaRamo` e `CaricamentoDocumenti`. **5b** (Task 4-6): servizio `applica_a_tutti.py` sopra `crea_relazione_bene`, due rotte sul raggruppamento (anteprima, conferma), modulo sulla scheda del raggruppamento.

**Tech Stack:** FastAPI + SQLAlchemy (PostgreSQL multi-schema), pytest; React + Vite, Vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-11-10-beni-catastali-design.md` (sezioni "Relazione unica" → "Applica a tutti i beni del ramo", "API" → Selettore, "Interfaccia", "Piano a fasi" punto 5).

**Branch:** `beni-fase5` da master (346739e).

## Global Constraints

- A video si dice sempre **"raggruppamento"**, mai "ramo" (revisione UX 4a). Nel codice i nomi esistenti con `ramo` restano.
- Permessi dei beni per tipo: `UNITA` ↔ `immobile.view`/`immobile.edit`, `TERRENO` ↔ `terreno.view`/`terreno.edit` (`_tipi_visibili`, `_PERMESSO_MODIFICA` in `routes/beni.py`). I raggruppamenti si vedono con uno dei due `.view`.
- Quote come frazione esatta (`fractions.Fraction`), mai percentuali; si confrontano solo quote **dello stesso tipo** di diritto (il confronto fra tipi diversi è l'issue #1, rinviata).
- I diritti reali stanno solo sui beni; "applica a tutti" crea normali relazioni dei beni, nessun legame col raggruppamento resta dopo.
- In costi/ricavi, contratti e calcoli si scelgono **solo beni, mai raggruppamenti**: il selettore lo garantisce con `cosa="beni"`.
- Nessuna migrazione in questa fase.
- Mai `git add docs` intero: `docs/visure/` contiene PDF reali non tracciati. Aggiungere i file uno per uno.
- Test e prove su `tenant_test_evolutivo`, mai script su `tenant_produzione`.

## Decisioni dell'utente (2026-12-12)

Confermate le proposte; l'utente non può ancora valutarne l'impatto operativo, quindi sono **rivedibili dopo l'uso** (annotarle nella spec come tali):

1. "Applica a tutti": i beni dove le quote **supererebbero l'intero** si **saltano** e si segnalano (non solo avviso).
2. Beni **non attivi** (`attivo=false`): saltati e segnalati.
3. Se l'utente non ha il `.edit` di **ogni** tipo di bene nel raggruppamento (sotto-raggruppamenti compresi) l'operazione è **bloccata** (403), come per le relazioni del raggruppamento.
4. "Ha già quel diritto": si controlla la **sovrapposizione delle date** col periodo nuovo, non solo i diritti aperti oggi.
5. Caricamento documenti: il selettore propone solo beni. **Restrizione emersa scrivendo il piano:** l'analisi del caricamento (`services/lettura_documenti/`) è costruita sulle unità (APE, differenze sui campi dell'unità), quindi in questa fase si scelgono **solo unità** (`tipoBene="UNITA"`); terreni e raggruppamenti nel caricamento → nuova issue GitHub (Task 7).

## Review Focus

- **Anteprima superata alla conferma** (un altro utente o un'altra scheda aggiunge un diritto tra anteprima e conferma): la conferma ricalcola e, se l'insieme dei beni da creare è diverso da quello visto, risponde 409 senza creare nulla. Test in Task 5.
- **Beni in sotto-raggruppamenti archiviati**: archiviare non cambia l'eredità, quindi quei beni sono inclusi (se attivi). Test in Task 4.
- **Errore su un solo bene durante la conferma** (es. duplicato non previsto da `RelazioneService.crea`): nessuna relazione creata (rollback), errore 400 col codice del bene. Test in Task 5.
- **Ricerca col selettore e permessi**: chi ha solo `terreno.view` non trova unità; i raggruppamenti archiviati non compaiono; `escludi_ramo` toglie anche i discendenti (spostare un raggruppamento sotto sé stesso). Test in Task 1.
- **Raggruppamento vuoto o con soli beni non attivi**: anteprima con zero beni da creare → il pulsante di conferma non compare e la rotta di conferma risponde 400 "Nessun bene a cui applicare il diritto". Test in Task 4 e 6.

---

## 5a — Selettore unico

### Task 1: Rotta `GET /beni/cerca`

**Files:**
- Modify: `backend/modules/immobili/routes/beni.py` (estrarre il filtro testuale da `get_beni`, nuova rotta **prima** di `/{bene_id}`)
- Modify: `backend/modules/immobili/schemas/bene.py`
- Test: `backend/tests/integration/test_modules/test_immobili/test_beni_cerca.py`

**Interfaces:**
- Produces:
  - `_filtra_testo(query, q: Optional[str])` in `routes/beni.py`: applica a una query su `Bene` lo stesso filtro di oggi (foglio/particella con zeri iniziali ignorati, altrimenti `ilike` su codice/indirizzo/comune); `get_beni` lo usa.
  - Schema `VoceSelettore { genere: "BENE" | "RAGGRUPPAMENTO", id: int, tipo_bene: Optional[str], tipo_raggruppamento: Optional[str], codice: Optional[str], etichetta: str, percorso: str }` e `RisultatiSelettore { voci: List[VoceSelettore], totale: int, altri: bool }`.
  - `GET /api/v1/beni/cerca?q=&cosa=beni|rami|tutti&tipo_bene=UNITA|TERRENO&escludi_ramo=<id>&solo_attivi=true&offset=0&limit=25` (limit max 100).
- Regole: beni filtrati per `_tipi_visibili` (403 se nessuno); raggruppamenti solo se l'utente ha uno dei due `.view`, solo `attivo=true`, cercati per `nome ilike`; `escludi_ramo` esclude quel raggruppamento e i suoi discendenti (`discendenti_ids`). `etichetta` del bene = `codice · descrizione o indirizzo`; del raggruppamento = nome. `percorso` = testo con `" › "` come in `raggruppamenti.py` (`_percorso_testo`; spostarlo in `services/raggruppamenti.py` come `percorso_testo(per_id, ramo)` e importarlo da entrambe le rotte). Ordine: raggruppamenti per percorso, poi beni per codice; paginazione sull'elenco unito. `solo_attivi` filtra `Bene.attivo`.

- [ ] **Step 1: Scrivere i test** (fixture e client come in `test_beni_api.py`):
  - `test_cerca_unisce_beni_e_raggruppamenti`: ramo "Edificio Forlì" + unità `codice` contenente "FORL" → `cosa=tutti, q=forl` ha entrambi, `genere` corretti, `totale == 2`.
  - `test_cerca_foglio_particella`: `q="040/0154"` trova il terreno foglio 40 particella 154.
  - `test_cerca_paginata`: 30 unità, `limit=25` → 25 voci, `altri is True`; `offset=25` → 5 voci, `altri is False`.
  - `test_cerca_solo_terreno_view_non_vede_unita`: utente con solo `terreno.view` → nessuna voce `tipo_bene == "UNITA"`.
  - `test_cerca_escludi_ramo_toglie_discendenti`: A ⊃ B ⊃ C, `cosa=rami&escludi_ramo=A` → nessuno fra A, B, C.
  - `test_cerca_non_mostra_raggruppamenti_archiviati`.
  - `test_cerca_cosa_beni_non_restituisce_raggruppamenti`.
- [ ] **Step 2:** `cd backend && pytest tests/integration/test_modules/test_immobili/test_beni_cerca.py -v` → FAIL (404/422).
- [ ] **Step 3:** Implementare schema, `_filtra_testo`, `percorso_testo`, rotta.
- [ ] **Step 4:** Stesso comando → PASS; poi `pytest tests/integration/test_modules/test_immobili/test_beni_api.py tests/integration/test_modules/test_immobili/test_raggruppamenti_api.py -v` → PASS (nessuna regressione).
- [ ] **Step 5: Commit** `feat(immobili): paginated search of beni and groupings`

### Task 2: Componente `SelettoreBeni`

**Files:**
- Create: `frontend/src/modules/immobili/components/Selettore/SelettoreBeni.jsx`, `SelettoreBeni.css`, `SelettoreBeni.test.jsx`
- Modify: `frontend/src/modules/immobili/services/immobiliAPI.js` (`beniAPI.cerca`)
- Modify: `frontend/src/modules/immobili/index.js` (export di `SelettoreBeni`, per gli altri moduli)

**Interfaces:**
- Consumes: `GET /beni/cerca` (Task 1).
- Produces:
  - `beniAPI.cerca({ q, cosa, tipoBene, escludiRamo, offset, limit })` → mappa su `q, cosa, tipo_bene, escludi_ramo, offset, limit`.
  - `<SelettoreBeni id label cosa="beni"|"rami"|"tutti" tipoBene escludiRamo escludiBeneId valore onChange suggeriti voceVuota autoFocus />`
    - `valore`: la `VoceSelettore` scelta o `null`; `onChange(voce | null)`.
    - `voceVuota`: se presente, prima opzione che sceglie `null` (es. "Nessun raggruppamento").
    - `suggeriti`: voci mostrate quando la ricerca è vuota (es. candidati del caricamento documenti).
    - `escludiBeneId`: toglie un bene dai risultati lato client (il bene stesso nel collegamento).
- Comportamento: campo `type="search"` con label; debounce 250 ms; lista risultati come pulsanti `aria-pressed` (stesso modello di `CollegamentoForm`), ogni voce mostra etichetta e, se presente, percorso in grigio; un raggruppamento si distingue col tipo (es. "Edificio"); pulsante **"Altri risultati"** se `altri` (carica la pagina successiva e accoda); "Nessun risultato" con `role="status"`; errore con `formatApiError` in `role="alert"`. Con `cosa="rami"` e ricerca vuota mostra la prima pagina senza filtro (i raggruppamenti sono pochi: così resta la scelta "a colpo d'occhio" di oggi).

- [ ] **Step 1: Test** (mock di `beniAPI.cerca` come negli altri test del modulo):
  - `mostra i risultati dopo la ricerca e sceglie una voce` → `onChange` chiamato con la voce.
  - `carica altri risultati in coda` → dopo il click su "Altri risultati" `cerca` chiamato con `offset: 25` e la lista ha le voci di entrambe le pagine.
  - `voceVuota sceglie null`.
  - `con cosa=rami carica la prima pagina senza testo`.
  - `mostra i suggeriti a ricerca vuota`.
  - `escludiBeneId toglie il bene dai risultati`.
- [ ] **Step 2:** `cd frontend && npx vitest run src/modules/immobili/components/Selettore` → FAIL.
- [ ] **Step 3:** Implementare (token e classi CSS del design system esistente, come `collegamento-risultati`).
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(immobili): shared picker of beni and groupings`

### Task 3: Adottare il selettore

**Files:**
- Modify: `frontend/src/modules/immobili/components/BeneScheda/CollegamentoForm.jsx` (sostituisce ricerca e lista interne: `cosa="beni"`, `tipoBene={tipoAltro}`, `escludiBeneId={beneId}`; `altro` = voce scelta, `altro_bene_id: altro.id`)
- Modify: `frontend/src/modules/immobili/components/Raggruppamenti/SceltaRamo.jsx` (il `<select>` diventa `SelettoreBeni cosa="rami" escludiRamo={escludiId} voceVuota={vuoto}`; `attuale` precaricato come `valore` usando `percorso` dal chiamante; firma di `SceltaRamo` invariata salvo nuova prop opzionale `attualePercorso`)
- Modify: `BeneScheda.jsx` e `RaggruppamentoScheda.jsx` solo per passare `attualePercorso`
- Modify: `frontend/src/modules/immobili/components/Documenti/CaricamentoDocumenti.jsx` (il `<select>` "Immobile" diventa `SelettoreBeni cosa="beni" tipoBene="UNITA" suggeriti={candidati come VoceSelettore}`; rimuovere `unitaImmobiliariAPI.getAll()` e la prop `unita`; il riepilogo mostra l'etichetta della voce scelta)
- Delete se non più usato: `opzioniRami` in `Raggruppamenti/rami.js` (e il suo test), solo se nessun altro lo importa
- Test: i test esistenti dei tre componenti, aggiornati

- [ ] **Step 1:** Aggiornare i test esistenti (`CollegamentiSection.test.jsx`, `RaggruppamentoScheda.test.jsx`, `BeneScheda.test.jsx`, test del caricamento documenti) perché mockino `beniAPI.cerca` invece di `beniAPI.getAll` / `raggruppamentiAPI.getAll` / `unitaImmobiliariAPI.getAll` e scelgano dal selettore; aggiungere `CaricamentoDocumenti: i candidati compaiono come suggeriti e la scelta rianalizza con unita_id`.
- [ ] **Step 2:** `cd frontend && npx vitest run src/modules/immobili` → FAIL sui test aggiornati.
- [ ] **Step 3:** Modificare i componenti.
- [ ] **Step 4:** `npx vitest run src/modules/immobili && npm run build` → PASS, build senza errori.
- [ ] **Step 5: Commit** `refactor(immobili): use the shared picker for links, moves and document upload`
- [ ] **Step 6: Rilascio 5a:** agente `revisione-ux` sui file dei Task 2-3, poi `verifica-test` (VERDE), poi skill `rilascio`. Nessuna migrazione.

---

## 5b — Applica a tutti i beni del raggruppamento

### Task 4: Servizio `applica_a_tutti`

**Files:**
- Create: `backend/modules/immobili/services/applica_a_tutti.py`
- Test: `backend/tests/integration/test_modules/test_immobili/test_applica_a_tutti.py`

**Interfaces:**
- Consumes: `crea_relazione_bene` (`services/relazioni_bene.py:169`), `discendenti_ids` (`services/raggruppamenti.py:109`), `parse_quota`, `Relazione.quota_frazione`, tipi da `RuoloDisponibile` (`famiglia`, `ammette_quota`).
- Produces:
  - `@dataclass EsitoBene: bene_id: int, codice: str, tipo_bene: str, percorso: str, crea: bool, motivo: Optional[str]`
  - `anteprima_applica(db, raggruppamento_id: int, soggetto_id: int, tipo: str, *, quota: Optional[str], data_inizio: Optional[date], data_fine: Optional[date]) -> List[EsitoBene]`
  - `applica_a_tutti(db, tenant_schema, user_id, raggruppamento_id, soggetto_id, tipo, *, quota, data_inizio, data_fine, note, beni_attesi: List[int]) -> Tuple[List[int], List[EsitoBene], List[str]]` → (id relazioni create, esiti saltati, avvisi). Solo `flush`, il commit lo fa la rotta.
  - Eccezioni: `ValueError` (input non valido, tipo non della famiglia `diritti_reali`, nessun bene da creare); `AnteprimaSuperata(ValueError)` se `sorted(beni da creare) != sorted(beni_attesi)`.
- Regole (in quest'ordine; il primo motivo che scatta vince):
  1. Beni = tutti i `Bene` con `raggruppamento_id` in `discendenti_ids(raggruppamento_id)`, inclusi quelli in sotto-raggruppamenti archiviati; ordinati per percorso e codice.
  2. `attivo=false` → motivo `"Bene non attivo"`.
  3. Esiste una relazione dello stesso soggetto e tipo sul bene il cui periodo **si sovrappone** a `[data_inizio, data_fine]` (estremi `None` = illimitati) → `"Il soggetto ha già questo diritto nel periodo"`.
  4. Se il tipo ammette quota e c'è una quota: somma delle quote dello stesso tipo sul bene **valide alla data `data_inizio`** (oggi se assente) + quota nuova `> 1` → `"Le quote supererebbero l'intero ({somma}/{…} esatto, es. 3/2)"`. Aggiungere a `relazioni_bene.py` `somma_quote_al(db, bene_id, tipo, d: date) -> Fraction` (stesso filtro di `somma_quote_aperte` ma con `_valida_il(r, d)`).
  5. Altrimenti `crea=True`.
- `applica_a_tutti` ricalcola l'anteprima, verifica `beni_attesi`, poi chiama `crea_relazione_bene` per ogni bene da creare e raccoglie gli avvisi.

- [ ] **Step 1: Test** (dati con soggetto, raggruppamento A ⊃ B, B archiviato, unità e terreni; tipo `proprieta`):
  - `test_anteprima_include_sotto_raggruppamenti_archiviati`
  - `test_salta_bene_non_attivo` (motivo esatto)
  - `test_salta_se_diritto_sovrapposto`: diritto esistente 2020-01-01→2022-12-31, nuovo da 2022-06-01 → saltato; nuovo da 2023-01-01 → creato.
  - `test_salta_se_quote_oltre_intero`: esistente `proprieta` 1/2 di un altro soggetto, nuovo 2/3 → saltato; nuovo 1/2 → creato (somma esatta 1).
  - `test_quote_di_tipo_diverso_non_contano`: esistente `nuda_proprieta` 1/1, nuovo `proprieta` 1/1 → creato.
  - `test_tipo_non_diritto_reale_rifiutato` (`conduttore` → ValueError).
  - `test_nessun_bene_da_creare_errore`.
  - `test_applica_crea_relazioni_normali_dei_beni`: `entity_type == "IMMOBILE"`, una per bene da creare, nessun riferimento al raggruppamento.
  - `test_applica_anteprima_superata`: `beni_attesi` diverso → `AnteprimaSuperata`, nessuna relazione creata.
- [ ] **Step 2:** `cd backend && pytest tests/integration/test_modules/test_immobili/test_applica_a_tutti.py -v` → FAIL.
- [ ] **Step 3:** Implementare `somma_quote_al` e il servizio.
- [ ] **Step 4:** Stesso comando + `test_relazioni_bene.py` → PASS.
- [ ] **Step 5: Commit** `feat(immobili): apply a real right to every bene of a grouping (service)`

### Task 5: Rotte di anteprima e conferma

**Files:**
- Modify: `backend/modules/immobili/routes/raggruppamenti.py`
- Modify: `backend/modules/immobili/schemas/relazioni_bene.py`
- Test: `backend/tests/integration/test_modules/test_immobili/test_applica_a_tutti_api.py`

**Interfaces:**
- Consumes: Task 4.
- Produces:
  - Schemi: `ApplicaDiritto { soggetto_id: int, tipo: str, quota: Optional[str], data_inizio: Optional[date], data_fine: Optional[date], note: Optional[str] }`, `ApplicaDirittoConferma(ApplicaDiritto) { beni_attesi: List[int] }`, `EsitoBeneOut` (campi di `EsitoBene`), `AnteprimaApplica { esiti: List[EsitoBeneOut] }`, `ApplicaRisultato { creati: int, saltati: List[EsitoBeneOut], avvisi: List[str] }`.
  - `POST /api/v1/raggruppamenti/{id}/applica-diritto/anteprima` → 200 `AnteprimaApplica` (nessuna scrittura).
  - `POST /api/v1/raggruppamenti/{id}/applica-diritto` → 201 `ApplicaRisultato`; 409 su `AnteprimaSuperata` con detail `"I beni del raggruppamento sono cambiati: rifai l'anteprima"`; 400 sugli altri `ValueError` (rollback, nessuna relazione creata).
- Permessi (entrambe le rotte): `_verifica(current_user, _MODIFICA, "soggetto.view", "soggetto.edit")` + `_verifica_eredita(db, current_user, ramo)` (`.edit` di ogni tipo di bene contenuto, decisione 3).

- [ ] **Step 1: Test:**
  - `test_anteprima_non_scrive`
  - `test_conferma_crea_e_restituisce_saltati`
  - `test_conferma_409_se_anteprima_superata`
  - `test_conferma_rollback_su_errore`: forzare un `ValueError` sul secondo bene (monkeypatch di `crea_relazione_bene`) → 400, zero relazioni create.
  - `test_403_senza_edit_di_ogni_tipo`: raggruppamento misto, utente con solo `immobile.edit` → 403 su entrambe.
  - `test_403_senza_soggetto_edit`
- [ ] **Step 2:** `pytest tests/integration/test_modules/test_immobili/test_applica_a_tutti_api.py -v` → FAIL.
- [ ] **Step 3:** Implementare schemi e rotte (gestione errori come `_errori` nello stesso file).
- [ ] **Step 4:** Stesso comando + `test_raggruppamenti_api.py` → PASS.
- [ ] **Step 5: Commit** `feat(immobili): preview and apply routes for a right on a grouping`

### Task 6: Interfaccia sulla scheda del raggruppamento

**Files:**
- Create: `frontend/src/modules/immobili/components/Raggruppamenti/ApplicaDirittoForm.jsx`, `ApplicaDirittoForm.test.jsx`
- Modify: `frontend/src/modules/immobili/components/Raggruppamenti/RaggruppamentoScheda.jsx` (pulsante "Applica un diritto a tutti i beni", visibile se il raggruppamento ha beni o sotto-raggruppamenti)
- Modify: `frontend/src/modules/immobili/services/immobiliAPI.js` (`raggruppamentiAPI.anteprimaApplica(id, dati)`, `raggruppamentiAPI.applica(id, dati)`)

**Interfaces:**
- Consumes: rotte del Task 5; `SoggettoPicker`; `relazioniAPI.getTipi('IMMOBILE', 'diritti_reali')`; `normalizzaQuota` da `BeneScheda/RelazioneBeneForm.jsx`.
- Produces: `<ApplicaDirittoForm ramoId nomeRamo onClose(creati: boolean) />` in `FormModal`.
- Flusso: campi soggetto, tipo, quota (solo se `ammette_quota`), dal, al, note → **"Mostra i beni"** chiama l'anteprima → tabella "Si crea" / "Si salta: motivo" con conteggi → **"Crea N diritti"** (assente se N = 0, con messaggio "Nessun bene a cui applicare il diritto") invia `beni_attesi` = id con `crea`. Modificare un campo dopo l'anteprima la annulla (va rifatta). Su 409 mostra il messaggio e rifà l'anteprima. Al successo toast "Creati N diritti, saltati M beni" + avvisi come toast, `onClose(true)`.

- [ ] **Step 1: Test:**
  - `mostra anteprima con creati e saltati e motivi`
  - `conferma invia beni_attesi e chiude`
  - `modificare un campo annulla l'anteprima`
  - `nessun bene da creare: niente pulsante di conferma`
  - `su 409 rifà l'anteprima`
- [ ] **Step 2:** `cd frontend && npx vitest run src/modules/immobili/components/Raggruppamenti` → FAIL.
- [ ] **Step 3:** Implementare. Testi a video con "raggruppamento", mai "ramo".
- [ ] **Step 4:** Stesso comando + `npm run build` → PASS.
- [ ] **Step 5: Commit** `feat(immobili): apply a right to every bene from the grouping page`

### Task 7: Documentazione, issue e rilascio 5b

**Files:**
- Modify: `docs/superpowers/specs/2026-11-10-beni-catastali-design.md` (intestazione e stato: fase 4c fatta, fase 5 fatta; sezione "Import visure": la ruralità si legge dalle visure dalla 4c-3; nel punto 5 del piano a fasi le decisioni 1-5 del 2026-12-12 con "rivedibili dopo l'uso"; selettore nel caricamento documenti solo unità)
- Modify: `docs/modules/immobili.md` (selettore unico, rotta `/beni/cerca`, "applica a tutti" con regole e limiti)

- [ ] **Step 1:** Aggiornare i due documenti.
- [ ] **Step 2:** Aprire l'issue con `gh issue create` (titolo "Caricamento documenti: scelta di terreni e raggruppamenti", corpo: l'analisi è costruita sulle unità, APE e differenze sui campi dell'unità; serve decidere cosa fa per terreni e raggruppamenti).
- [ ] **Step 3: Commit** `docs(immobili): phase 5 picker and apply-to-all` (aggiungere i due file per nome).
- [ ] **Step 4: Rilascio 5b:** `revisione-ux` sui file del Task 6, `verifica-test` (VERDE), skill `rilascio`. Nessuna migrazione. Aggiornare la memoria `project_beni_catastali.md`.
