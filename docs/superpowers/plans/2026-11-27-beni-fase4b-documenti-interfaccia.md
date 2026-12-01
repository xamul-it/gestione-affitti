# Beni fase 4b — documenti sui raggruppamenti e interfaccia completa: piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** i raggruppamenti hanno documenti e scadenze propri (libretto della caldaia centralizzata, conformità degli impianti comuni, titoli edilizi dell'edificio, estratto di mappa del fondo…); la scheda del bene mostra anche i documenti dei raggruppamenti sopra di lui; la scheda del raggruppamento mostra le relazioni ereditate dai raggruppamenti superiori; l'albero e la scheda ricevono le rifiniture rinviate dalla 4a (issue #7). Facoltativo (Task 8, solo se l'utente approva la proposta): dato "ruralità" dell'unità e avviso sul `FONDO` (issue #6).

**Architecture:** nessuna tabella nuova. I documenti di un ramo sono righe di `core_documenti` con `entity_type = RAGGRUPPAMENTO` (enum Python già presente dalla 4a, colonna `varchar`): basta che le tipologie lo dichiarino nel manifest di immobili, sincronizzato all'avvio da `document_type_sync`. Il backend aggiunge l'etichetta dei rami (`entity_label_registry`), le relazioni ereditate in `relazioni_del_raggruppamento`, `cancellabile` nel dettaglio e due correzioni dell'albero. Il frontend riusa `DocumentiPanel` (core) con un nuovo modo di sola lettura per i documenti dei rami antenati sulla scheda del bene.

**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL, React + Vite, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-11-10-beni-catastali-design.md` (sezioni "Raggruppamenti", "Eredità sui rami", "Documenti", "Interfaccia", "Piano a fasi" 4b). Issue: #7 (rifiniture 4a), #6 (avviso FONDO), #3 (permessi documenti per oggetto: **fuori** dalla 4b, resta limite noto).

## Global Constraints

- **Fuori dalla 4b** (4c): selettore unico paginato `/beni/cerca?rami=true`, "applica a tutti i beni del ramo", prestazioni di `relazioni_effettive` in massa e paginazione dell'albero (restano in #7 con rimando alla 4c). **Fuori del tutto**: permessi dei documenti per oggetto (#3).
- **Tipologie sui rami**, esattamente (costante `BENE_O_RAMO = ["IMMOBILE", "RAGGRUPPAMENTO"]` già nel manifest): `LIBRETTO_IMPIANTO`, `CONFORMITA_IMPIANTO`, `TITOLO_EDILIZIO`, `AGIBILITA`, `POLIZZA_FABBRICATO`, `ESTRATTO_MAPPA`, `CDU`, `ALTRO_IMMOBILE` passano a `BENE_O_RAMO`. Restano solo `IMMOBILE` (o come sono): `VISURA_CATASTALE`, `PLANIMETRIA_CATASTALE`, `VARIAZIONE_CATASTALE`, `APE`, `ATTO_PROVENIENZA`, `CONTRATTO_AFFITTO_AGRARIO`, `CONTRATTO_COMODATO`, `DELEGA_TERZO_RESPONSABILE`. Motivo: visura, planimetria, variazioni e APE sono per unità catastale; atti e contratti vanno sul bene o sulla relazione. Le tipologie non si filtrano per tipo di ramo (un `CDU` su un `EDIFICIO` è accettato): niente regola inventata.
- **Etichetta di un ramo** nei documenti e nelle scadenze: `f"{nome} ({TIPI_RAGGRUPPAMENTO[tipo]})"`, es. `"Corte Nord (Complesso)"`.
- **Relazioni ereditate sulla scheda del ramo**: quelle dei rami **antenati** (escluso il ramo stesso), con `provenienza` come sulla scheda del bene, in sola lettura. Valgono le stesse regole di lettura della 4a (vista di almeno un tipo di bene contenuto nel ramo).
- **Documenti dei rami antenati sulla scheda del bene**: un pannello in sola lettura per ogni ramo del percorso che ha documenti, dal più vicino al più lontano, titolo `"Documenti di {nome}"`, con link "Gestisci nel raggruppamento" a `/raggruppamenti/{id}`. I pannelli vuoti non si mostrano.
- **Cancellare un ramo**: rifiutato anche se ha **scadenze** (`core_scadenze` con `modulo = 'immobili'`, `entity_type = 'RAGGRUPPAMENTO'`), altrimenti resterebbero scadenze orfane. Messaggio: "Il raggruppamento ha relazioni, documenti o scadenze: archivialo" (cambia anche il testo di `cosaSale` in `RaggruppamentoScheda.jsx`).
- **Spostare dentro un ramo** (bene o ramo, anche creare un figlio): rifiutato se la destinazione **o un suo antenato** è archiviato → 422 "Il raggruppamento è archiviato". Gli spostamenti di rami prendono `pg_advisory_xact_lock(hashtext('immo_raggruppamenti'))` prima del controllo dei cicli.
- A video sempre "raggruppamento", mai "ramo" (revisione UX 4a). Codice e commenti in inglese, testi a video in italiano. Commit in inglese con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Branch `beni-fase4b`.
- Aggiornare `docs/modules/immobili.md` (e la spec: stato 4b, `cancellazione` con scadenze) nello stesso commit del codice che descrivono. Mai `git add docs` intero: `docs/visure` contiene PDF reali non tracciati.
- Nessuna migrazione di schema salvo Task 8. `tenant_test_nuovo` e `tenant_test_evolutivo` devono restare puliti (`scripts/tenant_prova.py`).

## Review Focus

1. **Libretto della caldaia centralizzata con scadenza** caricato su un edificio: la scadenza nasce sul raggruppamento, compare nella sezione scadenze della sua scheda, e il raggruppamento non si può più cancellare (409) → `test_libretto_su_ramo_crea_scadenza` e `test_delete_ramo_con_scadenza` in Task 1.
2. **APE o visura caricati su un raggruppamento** dall'API generica: 400/422 chiaro, nessun documento → `test_ape_su_ramo_rifiutato` in Task 1.
3. **Bene in un sottoraggruppamento di uno archiviato**: spostare un altro bene lì dentro → 422; il bene già dentro continua a vedere i documenti del raggruppamento archiviato (il percorso include i rami archiviati) → `test_sposta_sotto_archiviato` in Task 3; in Task 5 un caso di `BeneScheda.test.jsx` con un ramo del percorso archiviato che mostra comunque il suo pannello.
4. **Utente con solo `terreno.view`** su un edificio di sole unità dentro un complesso con conduttore: la scheda del sottoraggruppamento non gli mostra le relazioni ereditate dal complesso se non vede nessun bene contenuto → `test_ereditate_ramo_rispettano_permessi` in Task 2.
5. **Ramo con documenti solo sostituiti** (storico): `cancellabile` è `false` e "Elimina" è disattivato con la spiegazione visibile → `test_cancellabile` in Task 3, `RaggruppamentoScheda.test.jsx` in Task 6.

---

## File Structure

Backend
- `modules/immobili/__manifest__.py` — `entity_types` delle tipologie.
- `modules/immobili/__init__.py` — etichette `RAGGRUPPAMENTO`.
- `modules/immobili/services/raggruppamenti.py` — scadenze nel controllo di cancellazione, antenati archiviati, lock, `cancellabile`.
- `modules/immobili/services/relazioni_bene.py` — `relazioni_del_raggruppamento` con le ereditate.
- `modules/immobili/routes/raggruppamenti.py`, `schemas/raggruppamenti.py` — `cancellabile` nel dettaglio.

Frontend
- `core/components/Documenti/DocumentiPanel.jsx` (+ test) — props `readOnly`, `nascondiSeVuoto`, `azioneExtra`.
- `modules/immobili/components/Raggruppamenti/RaggruppamentoScheda.jsx`, `RaggruppamentiAlbero.jsx`, `PercorsoRamo.jsx`, `Raggruppamenti.css` (+ test).
- `modules/immobili/components/BeneScheda/BeneScheda.jsx` (+ test) — documenti dei rami antenati.
- `modules/immobili/components/Documenti/DocumentiImmobiliPage.jsx` (+ test) — anche i documenti dei raggruppamenti.

---

### Task 1: Tipologie documentali sui raggruppamenti, etichette, scadenze

**Files:**
- Modify: `backend/modules/immobili/__manifest__.py`, `backend/modules/immobili/__init__.py`, `backend/modules/immobili/services/raggruppamenti.py:33,138-150`
- Test: `backend/tests/integration/test_modules/test_immobili/test_documenti_raggruppamenti.py` (nuovo; fixture come `ctx` di `test_raggruppamenti_api.py`, upload via `POST /api/v1/documenti/upload` con `entity_type=RAGGRUPPAMENTO`)

**Interfaces:**
- Produces: `_raggruppamento_labels(db, ids) -> dict[int, str]` registrato con `entity_label_registry.register("RAGGRUPPAMENTO", …)`; `ha_storia(db, raggruppamento_id) -> bool` (rinomina di `ha_relazioni_o_documenti`, ora anche `core_scadenze`); costante `NON_CANCELLABILE = "Il raggruppamento ha relazioni, documenti o scadenze: archivialo"`.

- [ ] **Step 1: test che falliscono**
  - `test_tipi_del_ramo`: `GET /api/v1/documenti/tipi?entity_type=RAGGRUPPAMENTO` (rotta `get_tipi`) restituisce esattamente i codici `{LIBRETTO_IMPIANTO, CONFORMITA_IMPIANTO, TITOLO_EDILIZIO, AGIBILITA, POLIZZA_FABBRICATO, ESTRATTO_MAPPA, CDU, ALTRO_IMMOBILE}` tra quelli con `modulo == "immobili"` (più l'eventuale generico di anagrafica con `entity_types None`). Prima, nel test, `sync_document_types` coi manifest caricati.
  - `test_ape_su_ramo_rifiutato`: upload `tipo_codice=APE` su un ramo → 4xx con "non si applica a RAGGRUPPAMENTO"; nessuna riga in `core_documenti` per quel ramo.
  - `test_libretto_su_ramo_crea_scadenza`: upload `LIBRETTO_IMPIANTO` con `data_scadenza` su `e` → una `Scadenza` con `modulo="immobili"`, `entity_type="RAGGRUPPAMENTO"`, `entity_id=e.id`.
  - `test_etichetta_ramo`: `GET /api/v1/documenti/?entity_type=RAGGRUPPAMENTO&entity_id={e.id}` → `entity_label == f"{e.nome} (Edificio)"`.
  - `test_delete_ramo_con_scadenza`: una `Scadenza` manuale sul ramo, nessun documento né relazione → `DELETE` 409 col nuovo messaggio; aggiornare il messaggio atteso in `test_delete_ramo_con_relazioni` di `test_raggruppamenti_api.py`.
- [ ] **Step 2:** `pytest tests/integration/test_modules/test_immobili/test_documenti_raggruppamenti.py -v` → FAIL.
- [ ] **Step 3:** manifest (Global Constraints), etichetta, `ha_storia` con le tre tabelle (`core_scadenze` filtrata anche su `modulo = 'immobili'`).
- [ ] **Step 4:** test del file nuovo e `test_raggruppamenti_api.py` → PASS; `./run_tests.sh module immobili` verde.
- [ ] **Step 5:** `docs/modules/immobili.md`: tabella tipologie (colonna oggetti) e riga Raggruppamenti (cancellazione con scadenze). Commit `feat(immobili): documents and deadlines on raggruppamenti`.

### Task 2: Relazioni ereditate sulla scheda del raggruppamento

**Files:**
- Modify: `backend/modules/immobili/services/relazioni_bene.py:285-290`
- Test: `backend/tests/integration/test_modules/test_immobili/test_raggruppamenti_api.py`

**Interfaces:**
- Produces: `relazioni_del_raggruppamento(db, tenant_schema, raggruppamento_id, solo_correnti=False)` — stesse chiavi di oggi; le righe dei rami antenati hanno `provenienza = {raggruppamento_id, nome, tipo}`, quelle proprie `provenienza = None`. Ordine come `_per_famiglia`.

- [ ] **Step 1:** sostituire `test_relazioni_del_ramo_solo_proprie` con `test_relazioni_del_ramo_con_ereditate`: manutentore `a` su `c`, conduttore `b` su `e`; `GET /raggruppamenti/{e.id}/relazioni` → `godimento` = `[b]` con `provenienza None`, `incarichi` = `[a]` con `provenienza["raggruppamento_id"] == c.id`; `GET /raggruppamenti/{c.id}/relazioni` → solo `a`, senza provenienza. Nuovo `test_ereditate_ramo_rispettano_permessi`: sotto `c` un edificio `e2` con sola unità, conduttore su `c`; con `_as("terreno.view", "soggetto.view")` `GET /raggruppamenti/{e2.id}/relazioni` → 403 (la regola della 4a vale anche per le ereditate: nessun dato in più).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** `antenati(db, raggruppamento_id)` meno l'ultimo → oggetti `(RAGGRUPPAMENTO, id)` per `_relazioni_di`, come `relazioni_effettive`.
- [ ] **Step 4:** PASS, poi `./run_tests.sh module immobili`.
- [ ] **Step 5:** docs (riga Raggruppamenti: "la scheda mostra anche le relazioni ereditate"). Commit `feat(immobili): a raggruppamento shows the relations inherited from above`.

### Task 3: Rifiniture backend dell'albero (issue #7)

**Files:**
- Modify: `backend/modules/immobili/services/raggruppamenti.py` (`_destinazione`, `sposta_raggruppamento`), `routes/raggruppamenti.py:_dettaglio`, `schemas/raggruppamenti.py:RaggruppamentoDettaglio`
- Test: `backend/tests/integration/test_modules/test_immobili/test_raggruppamenti_service.py`, `test_raggruppamenti_api.py`

**Interfaces:**
- Consumes: `ha_storia` (Task 1).
- Produces: `RaggruppamentoDettaglio.cancellabile: bool` (= `not ha_storia`).

- [ ] **Step 1:** `test_sposta_sotto_archiviato`: `c` archiviato, `e` attivo sotto `c`; `sposta_bene(db, nuovo_bene, e.id)`, `crea_raggruppamento(…, padre_id=e.id)` e `sposta_raggruppamento(db, altro, e.id)` → `ValueError(ARCHIVIATO)`. `test_sposta_prende_il_lock`: con `db.execute` spiato (o `pg_locks` letto nella stessa transazione) dopo `sposta_raggruppamento` esiste un advisory lock della sessione. `test_cancellabile`: dettaglio di un ramo vuoto → `cancellabile True`; con un documento `SOSTITUITO` → `False`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** `_destinazione` usa `antenati(db, id)` e rifiuta se uno qualsiasi ha `attivo False`; lock all'inizio di `sposta_raggruppamento`.
- [ ] **Step 4:** PASS, `./run_tests.sh module immobili`.
- [ ] **Step 5:** commit `fix(immobili): no moves under an archived ancestor; tree moves are serialized`.

### Task 4: `DocumentiPanel` in sola lettura (core)

**Files:**
- Modify: `frontend/src/core/components/Documenti/DocumentiPanel.jsx`
- Test: `frontend/src/core/components/Documenti/__tests__/DocumentiPanel.test.jsx`

**Interfaces:**
- Produces: `DocumentiPanel({ entityType, entityId, title, readOnly = false, nascondiSeVuoto = false, azioneExtra = null })`. `readOnly`: niente "Carica" né "Elimina" (anteprima e scarica restano). `nascondiSeVuoto`: a caricamento finito senza documenti (e senza errore) il componente rende `null`. `azioneExtra`: nodo React mostrato nell'intestazione al posto di "Carica" (es. un link).

- [ ] **Step 1:** tre test: con `readOnly` non c'è il pulsante "Carica" né i pulsanti elimina, c'è "Scarica"; con `nascondiSeVuoto` e lista vuota il contenitore è vuoto (`container.firstChild === null`); con `azioneExtra` compare il nodo passato.
- [ ] **Step 2:** `cd frontend && npx vitest run src/core/components/Documenti/__tests__/DocumentiPanel.test.jsx` → FAIL.
- [ ] **Step 3:** implementare le tre props; nessun cambio di comportamento senza props.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** `docs/piattaforma.md` (componenti documenti: le tre props). Commit `feat(platform): read-only documents panel`.

### Task 5: Documenti e scadenze sulle schede

**Files:**
- Modify: `frontend/src/modules/immobili/components/Raggruppamenti/RaggruppamentoScheda.jsx`, `frontend/src/modules/immobili/components/BeneScheda/BeneScheda.jsx`
- Test: `RaggruppamentoScheda.test.jsx`, `BeneScheda.test.jsx`

**Interfaces:**
- Consumes: `DocumentiPanel` (Task 4); `bene.percorso` (`[{id, nome, tipo}]`, radice prima) già in `GET /beni/{id}`.

- [ ] **Step 1:** test: la scheda del ramo rende `DocumentiPanel` con `entityType="RAGGRUPPAMENTO"` e `entityId` del ramo, e `ScadenzeSection` con `modulo="immobili" entityType="RAGGRUPPAMENTO"`; la scheda di un bene con percorso `[C, E]` rende due pannelli `readOnly nascondiSeVuoto` titolati "Documenti di E" e "Documenti di C" in quest'ordine, ciascuno con il link "Gestisci nel raggruppamento" a `/raggruppamenti/{id}`; senza percorso nessun pannello in più.
- [ ] **Step 2:** FAIL (`npx vitest run src/modules/immobili/components/Raggruppamenti src/modules/immobili/components/BeneScheda`).
- [ ] **Step 3:** scheda del ramo: dopo "Contenuto" la sezione Soggetti (già con le ereditate dal Task 2; nota sotto: "Le relazioni dei raggruppamenti superiori sono in sola lettura"), poi `DocumentiPanel` titolo "Documenti", poi `ScadenzeSection`. Scheda del bene: i pannelli dei rami subito dopo i documenti propri (`[...percorso].reverse()`), con `key` legata a `versione` come il pannello proprio.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** docs (sezione interfaccia). Commit `feat(immobili): documents of raggruppamenti on their sheet and on the beni below`.

### Task 6: Rifiniture interfaccia dell'albero e della scheda (issue #7)

**Files:**
- Modify: `RaggruppamentiAlbero.jsx`, `RaggruppamentoScheda.jsx`, `Raggruppamenti.css`
- Test: `RaggruppamentiAlbero.test.jsx`, `RaggruppamentoScheda.test.jsx`

**Interfaces:**
- Consumes: `cancellabile` (Task 3).

- [ ] **Step 1:** test:
  - albero **espandibile**: ogni ramo con figli o beni ha un pulsante con `aria-expanded` e nome accessibile "Comprimi {nome}"/"Espandi {nome}"; un clic nasconde i figli; lo stato chiuso si ricorda in `localStorage` chiave `immobili.raggruppamenti.chiusi` (array di id), letto e scritto in `try/catch` (con `localStorage` che lancia l'albero rende comunque tutto aperto); di default tutto aperto.
  - cambiando "Mostra archiviati" a dati già caricati compare "Aggiornamento…" in una regione `aria-live="polite"` e la casella è disattivata finché la risposta non arriva.
  - scheda: con `cancellabile: false` "Elimina" è disattivato e compare il testo "Ha relazioni, documenti o scadenze: si può solo archiviare" collegato con `aria-describedby`; con `true` è attivo.
  - scheda: il percorso non ripete il nome del ramo (riceve `percorso.slice(0, -1)`, vuoto "Livello più alto").
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** implementare; CSS: il colore brand solo per `.albero-rami a`, `.raggruppamento__contenuto a`, `.percorso-ramo a` (non più `.raggruppamenti a`); sotto `@media (max-width: 480px)` rientro dei sotto-elenchi `var(--space-2)` (margin e padding).
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `fix(immobili): tree and raggruppamento sheet refinements`.

### Task 7: Pagina documenti di immobili anche per i raggruppamenti

**Files:**
- Modify: `frontend/src/modules/immobili/components/Documenti/DocumentiImmobiliPage.jsx`
- Test: `DocumentiImmobiliPage.test.jsx`

**Interfaces:**
- Consumes: etichette `RAGGRUPPAMENTO` (Task 1).

- [ ] **Step 1:** test: con un documento `IMMOBILE` e uno `RAGGRUPPAMENTO` restituiti da due chiamate `documentiAPI.list` (`entity_type` diverso, stessi altri parametri), la tabella mostra entrambi; la colonna si chiama "Bene o raggruppamento"; il link del secondo va a `/raggruppamenti/{entity_id}`; il filtro per tipologia elenca l'unione delle tipologie di `getTipi('IMMOBILE')` e `getTipi('RAGGRUPPAMENTO')` senza doppioni.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** due chiamate in `Promise.all`, unione ordinata come oggi; il caricamento unico (`CaricamentoDocumenti`) resta solo per i beni.
- [ ] **Step 4:** PASS; poi `npm run test:run` e `npm run build` verdi.
- [ ] **Step 5:** commit `feat(immobili): documents page lists raggruppamenti documents too`.

### Task 8 (solo se l'utente approva la proposta): ruralità dell'unità e avviso sul FONDO (issue #6)

Proposta, dall'Archivio Fiscale (DM MEF 26/7/2012 art. 1; DL 557/1993 art. 9; Ris. AdE 111/E/2007): la ruralità si legge in catasto, non si deduce. I fabbricati rurali hanno un classamento ordinario; quelli in **D/10** sono rurali strumentali senza altro; per gli altri la ruralità risulta da una **annotazione** negli atti catastali ("sussistenza dei requisiti di ruralità", abitativa o strumentale). Quindi: un campo che registra l'annotazione, D/10 vale da sé, e l'avviso usa solo questi due dati. La lettura automatica dell'annotazione dalle visure va nella fase 5 (oggi il parser scarta le annotazioni).

**Files:**
- Create: `backend/modules/immobili/migrations/2026112701_ruralita_unita.py` (`down_revision = "2026112502_raggruppamenti"`, `target_schema = "tenant"`, `ALTER TABLE immo_unita_immobiliari ADD COLUMN IF NOT EXISTS ruralita VARCHAR(20)`)
- Modify: `models/unita_immobiliare.py`, schemi dell'unità, `services/raggruppamenti.py`, `routes/raggruppamenti.py:_dettaglio`, `schemas/raggruppamenti.py`, `UnitaImmobiliareForm.jsx`, `DatiUnita.jsx`, `RaggruppamentoScheda.jsx`
- Test: `test_raggruppamenti_api.py`, test di migrazione come `test_migrazione_raggruppamenti.py`, `RaggruppamentoScheda.test.jsx`

**Interfaces:**
- Produces: `UnitaImmobiliare.ruralita: Optional[str]` in `{None, "ABITATIVA", "STRUMENTALE"}` (422 "Ruralità non valida" altrimenti); `avvisi_fondo(db, ramo, beni_visibili) -> list[str]`; `RaggruppamentoDettaglio.avvisi: List[str]` (vuota se il tipo non è `FONDO`).

- [ ] **Step 1:** test: `FONDO` con un'unità A/3 senza ruralità → `avvisi == ["{codice}: non risulta fabbricato rurale (né categoria D/10 né annotazione di ruralità)"]`; con `ruralita="ABITATIVA"` o categoria D/10 → `[]`; un'unità A/3 sotto un `EDIFICIO` dentro il `FONDO` conta (tutto il sotto-albero); `EDIFICIO` → `[]`; un'unità non visibile all'utente non compare nell'avviso; migrazione idempotente.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** implementare; form: tendina "Annotazione di ruralità in catasto" (— / Abitativa / Strumentale) con aiuto "Le unità in D/10 sono rurali senza annotazione"; scheda del ramo: avvisi in un riquadro di avviso (`role="status"`) sotto l'intestazione.
- [ ] **Step 4:** PASS; `scripts/tenant_prova.py evolutivo` e `nuovo` puliti.
- [ ] **Step 5:** docs + spec ("Controlli per tipo"), chiudere #6 col riferimento al commit. Commit `feat(immobili): rurality annotation and FONDO warning`.

### Task 9: Chiusura

- [ ] `./run_all_tests.sh` verde; `scripts/tenant_prova.py stato` pulito.
- [ ] Spec: stato "fasi 1–4b rilasciate", 4b segnata fatta nel "Piano a fasi".
- [ ] Issue #7: commento con le voci fatte (Task 3 e 6) e quelle rimaste (prestazioni, paginazione dell'albero → 4c); lasciarla aperta solo con quelle.
- [ ] Pipeline: `revisione-ux` (Task 4–7), revisione del codice, `verifica-test`, `rilascio`.
