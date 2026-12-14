# Contabilità fase 1a — obbligazioni economiche e partite — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un contratto di piattaforma con cui i moduli espongono le loro obbligazioni economiche e ricevono l'esito del pagamento, e un modulo `contabilita` facoltativo con voci, conti, partite con quote per soggetto, incassi/pagamenti manuali e abbinamenti; le spese ricorrenti di immobili come primo modulo collegato.

**Architecture:** Servizio core `app/core/platform_services/obbligazioni.py` che legge dai manifest dei moduli attivi nel tenant (`obbligazioni_economiche`, `gestore_obbligazioni`, `voci_economiche`) e inoltra con chiamate sincrone nella transazione del chiamante (stesso schema di `object_permissions.py`). Nuovo modulo di tenant `backend/modules/contabilita` (prefisso `cont_`, dipende da `anagrafica_italiana` e `immobili`) che fa da gestore. Immobili espone le spese ricorrenti e, con il gestore attivo, mostra il pagato in sola lettura. Frontend: nuovo modulo `frontend/src/modules/contabilita` (pagine Partite e Conti, dialogo "Registra incasso/pagamento", sezione sulla scheda del bene via `immobile.detail.sections`).

**Tech Stack:** FastAPI + SQLAlchemy (PostgreSQL multi-schema), Alembic per modulo, pytest; React + Vite, Vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-13-contabilita-design.md` (§1, §2 senza posizioni/giroconti, §3 senza "Tra contitolari", §4, §5 fase 1a, "Scelte di dettaglio" 1-5, 7-9). Mappa: `2026-12-13-architettura-economica-design.md`.

**Branch:** `contabilita` (da master 5c370cc, contiene già spec e mappa).

## Global Constraints

- La contabilità è **facoltativa**: nessun modulo di dominio importa `contabilita`; tutto passa da `app.core.platform_services.obbligazioni`. Senza gestore nel tenant ogni funzione del core è un no-op e i moduli usano il loro "pagato" semplice.
- **Pagamento in un solo posto**: con gestore attivo il pagato del modulo è in sola lettura (aggiornato da `esito`); senza gestore si modifica nel modulo.
- Chiamate core **sincrone, nella transazione del chiamante, solo `flush`, mai `commit`**; se il destinatario fallisce, fallisce l'operazione (spec, scelta 4).
- Provider/esito/gestore chiamati **solo per moduli attivi nel tenant** (`relazioni_moduli.moduli_attivi`).
- Chiave di un'obbligazione: `"<modulo>:<tipo>:<id>"`, stabile.
- **Niente numero di versione** (scostamento dalla spec §1, deciso nel piano): un'obbligazione è "cambiata" se i suoi dati (direzione, voce, descrizione, importo, scadenza, competenza, beni, controparte, titolari, annullata) differiscono da quelli salvati nella partita. Le spese ricorrenti non hanno un contatore affidabile; il confronto dei dati è idempotente per costruzione. Colonna `versione_origine` quindi non creata.
- Importi `Decimal` / `Numeric(12,2)`, solo EUR, **mai negativi** in partite e abbinamenti; il segno solo in `cont_movimenti.importo` (+ entrata, − uscita).
- Quote come **frazione esatta** (`fractions.Fraction`, numeratore/denominatore non ridotti in tabella); importi delle quote arrotondati al centesimo con il **resto sulla quota maggiore** (a parità, la prima).
- Stati partita: `APERTA`, `PARZIALE`, `PAGATA`, `ANNULLATA`; "in ritardo" è solo una vista (aperta o parziale con `data_scadenza < oggi`).
- Permessi: `contabilita.view/create/edit/delete`; una partita con beni si vede solo con il `.view` del tipo di **ogni** suo bene (`UNITA` ↔ `immobile.view`, `TERRENO` ↔ `terreno.view`); totali solo sulle visibili.
- Tabelle di tenant con prefisso `cont_`, `module_short_code` `"cont"`, tabella `alembic_version_cont`.
- A video: "partita", "conto", "incasso", "pagamento", "quote"; mai "obbligazione" (termine tecnico del contratto) né "ramo".
- Ogni modulo autonomo anche nei test e negli esempi (guida §6.4): test in `tests/*/test_modules/test_contabilita/`, esempi con codici `CONT-ESEMPIO-*` creati tramite i modelli di immobili/anagrafica.
- Mai `git add docs` intero: `docs/visure/` contiene PDF reali. Aggiungere i file uno per uno.
- Prove con script solo su `tenant_test_evolutivo`/`tenant_test_nuovo`, mai su `tenant_produzione`.

## Review Focus

- **Contabilità disattivata o mai installata nel tenant**: creare, modificare, cancellare, segnare pagata una spesa ricorrente funziona come oggi, nessuna tabella `cont_*` toccata, `GET /obbligazioni/gestore` → `null`. Test in Task 1 e Task 8.
- **Abbinamento oltre il residuo** (due incassi sulla stessa rata, o importo del movimento minore della somma ripartita): rifiutato con 400 e nessun movimento creato. Test in Task 6.
- **Ricalcolo del modulo su una partita già pagata in parte o corretta a mano**: importo non toccato, `differenza_origine` valorizzata e mostrata; "accetta" la applica. Test in Task 7.
- **Riallineamento ripetuto** (comando lanciato due volte, o dopo una disattivazione): nessuna partita né movimento doppio. Test in Task 7.
- **Bene senza titolari o con diritto "ALTRO"**: la partita nasce con le quote calcolabili e `quote_da_completare = true`, non viene rifiutata. Test in Task 5.

---

### Task 1: Servizio core `obbligazioni`

**Files:**
- Create: `backend/app/core/platform_services/obbligazioni.py`
- Create: `backend/app/core/routes/obbligazioni.py` (+ registrazione nel punto dove sono incluse le altre rotte core, come `scadenze.py`)
- Modify: `backend/app/core/module_system/validator.py` solo se rifiuta chiavi di manifest sconosciute (aggiungere `obbligazioni_economiche`, `gestore_obbligazioni`, `voci_economiche`)
- Test: `backend/tests/integration/test_core/test_obbligazioni.py`

**Interfaces:**
- Produces (in `obbligazioni.py`):
  ```python
  Direzione = Literal["ENTRATA", "USCITA"]
  StatoEsito = Literal["APERTA", "PARZIALE", "PAGATA", "ANNULLATA"]

  @dataclass(frozen=True)
  class BeneImporto: bene_id: int; importo: Decimal
  @dataclass(frozen=True)
  class Titolare: soggetto_id: int; ruolo: str; quota: Fraction
  @dataclass(frozen=True)
  class Obbligazione:
      chiave: str; direzione: Direzione; voce: str; descrizione: str
      importo: Decimal; data_scadenza: date
      competenza_dal: Optional[date] = None; competenza_al: Optional[date] = None
      beni: tuple[BeneImporto, ...] = (); controparte_soggetto_id: Optional[int] = None
      controparte_testo: Optional[str] = None; titolari: Optional[tuple[Titolare, ...]] = None
      annullata: bool = False; link: Optional[str] = None
      scadenza_propria: bool = False
      pagato_importo: Decimal = Decimal("0"); pagato_il: Optional[date] = None  # pagamento semplice del modulo
  @dataclass(frozen=True)
  class Esito: chiave: str; stato: StatoEsito; importo_pagato: Decimal; data_ultimo_pagamento: Optional[date]

  def gestore(db: Session, tenant_schema: Optional[str]) -> Optional[str]
  def cambiata(db, tenant_schema, chiave: str) -> None          # inoltra a gestore: f(db, tenant_schema, chiave)
  def leggi(db, tenant_schema, chiave: str) -> Optional[Obbligazione]  # provider del modulo della chiave
  def elenca(db, tenant_schema, modulo: str) -> list[Obbligazione]     # tutte, comprese le annullate
  def esito(db, tenant_schema, e: Esito) -> None                 # chiama l'"esito" del modulo della chiave
  def moduli_con_obbligazioni(db, tenant_schema) -> list[str]
  def voci_dichiarate(db, tenant_schema) -> dict[str, list[dict]]   # {modulo: voci_economiche}
  ```
  Contratto del provider di un modulo: `obbligazioni(db, tenant_schema, chiave: Optional[str]) -> list[Obbligazione]` (con `chiave` → al più un elemento; `None` → tutte). Contratto di `esito` del modulo: `applica_esito(db, tenant_schema, e: Esito) -> None`. Contratto del gestore: `ricevi(db, tenant_schema, chiave: str) -> None`.
- Rotta: `GET /api/v1/obbligazioni/gestore` → `{"gestore": "contabilita" | null}` (utente autenticato, nessun permesso specifico).
- Regole: manifest letti come `_manifest_hooks` in `object_permissions.py` (tabella `Module`, filtrati da `moduli_attivi`); più gestori attivi → il primo per `technical_name` e un `logger.warning`; chiave di un modulo non attivo → `leggi` restituisce `None`, `esito` non fa nulla; hook non importabile → eccezione (non si nasconde: la scrittura deve fallire).

- [ ] **Step 1: Scrivere i test** con moduli finti: monkeypatch di una funzione interna `_manifest_attivi(db, tenant_schema) -> dict[str, dict]` e funzioni provider definite nel file di test (referenziate come `"tests.integration.test_core.test_obbligazioni:_provider"`):
  - `test_gestore_assente_e_cambiata_noop`: nessun manifest con `gestore_obbligazioni` → `gestore(...) is None`, `cambiata(...)` non chiama nulla.
  - `test_cambiata_inoltra_al_gestore`: il gestore finto registra le chiavi ricevute → `["finto:rata:1"]`.
  - `test_leggi_e_elenca_dal_provider`: `leggi(..., "finto:rata:1").importo == Decimal("100.00")`; `elenca(..., "finto")` restituisce anche quella `annullata=True`.
  - `test_esito_al_modulo_proprietario`: `esito(Esito("finto:rata:1", "PAGATA", Decimal("100.00"), date(2026, 12, 1)))` → il modulo finto riceve quell'esito.
  - `test_modulo_non_attivo_ignorato`: chiave `"spento:rata:1"` di modulo non tra gli attivi → `leggi` è `None`, `esito` non chiama.
  - `test_rotta_gestore`: client come in `test_beni_cerca.py` → `{"gestore": None}` senza gestore.
- [ ] **Step 2:** `cd backend && venv/bin/python -m pytest tests/integration/test_core/test_obbligazioni.py -v` → FAIL (ImportError).
- [ ] **Step 3:** Implementare `obbligazioni.py` e la rotta.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(core): economic obligations contract between modules`

### Task 2: Scheletro del modulo `contabilita` (modelli, migrazione, installazione)

**Files:**
- Create: `backend/modules/contabilita/{__manifest__.py,__init__.py}` (nessun ruolo proprio: bastano i permessi)
- Create: `backend/modules/contabilita/models/{__init__.py,conto.py,voce.py,partita.py,movimento.py}`
- Create: `backend/modules/contabilita/migrations/versions/2026121401_tabelle_contabilita.py`
- Create: `backend/modules/contabilita/seeds/__init__.py` (`seed_public`, `seed_tenant(db, tenant_id=None, tenant_schema=None, seed_test_data=False)`)
- Create: `backend/modules/contabilita/routes/__init__.py` (vuoto per ora, `get_routers()` restituisce `[]`)
- Test: `backend/tests/integration/test_modules/test_contabilita/test_seed_esempio.py`

**Interfaces:**
- Produces: manifest con `technical_name "contabilita"`, `module_short_code "cont"`, `schema_target "tenant"`, `migrations_path "migrations/versions"`, `dependencies ["anagrafica_italiana", "immobili"]`, `endpoints {"register": "seeds:seed_public", "install": "seeds:seed_tenant", "post_sync": ":post_sync"}`, `gestore_obbligazioni "contabilita.integrazione:ricevi"` (il modulo `integrazione` arriva nel Task 7: fino ad allora la chiave resta **commentata**), permessi `contabilita.view/create/edit/delete`, menu `Partite` (`/contabilita/partite`, `contabilita.view`, order 70) e `Conti` (`/contabilita/conti`, order 71), `tenant_tables` = le 8 tabelle sotto.
- Modelli (nomi di classe → tabella), colonne come nella spec §2 "Tabelle" senza posizioni e giroconti, più:
  - `Conto` → `cont_conti`; `ContoIntestatario` → `cont_conti_intestatari` (PK `conto_id, soggetto_id`, `numeratore`, `denominatore`, FK soggetto `ondelete RESTRICT`).
  - `Voce` → `cont_voci` (`codice` PK `String(50)`, `nome`, `tipo` COSTO|RICAVO, `natura` enum `NaturaVoce` con i 7 valori della spec, `modulo` nullable, `attivo`).
  - `Partita` → `cont_partite`, senza `versione_origine`, con in più `quote_da_completare Boolean not null default false`; `chiave_origine` UNIQUE nullable; `stato` salvato (aggiornato dal servizio) e indicizzato.
  - `PartitaBene` → `cont_partite_beni` (FK `immo_beni.id ondelete RESTRICT`); `PartitaQuota` → `cont_partite_quote`.
  - `Movimento` → `cont_movimenti` (`giroconto_id` **non** in 1a); `Abbinamento` → `cont_abbinamenti` (id proprio, FK movimento `CASCADE`, partita `RESTRICT`, `importo > 0` con CheckConstraint).
- Esempi (`seed_test_data=True`, idempotenti, ancorati al conto `nome = 'CONT-ESEMPIO Conto corrente'`): soggetto anagrafico e unità `CONT-ESEMPIO-U1` creati con i modelli di anagrafica/immobili, un conto con quel soggetto intestatario 1/1, una partita manuale ENTRATA voce `CANONE_LOCAZIONE` 500,00 sull'unità con quota 1/1, un movimento +300 e un abbinamento 300 (partita PARZIALE). Righe in tutte le 8 tabelle (le voci di base arrivano dal Task 3: in questo task il seed inserisce solo la voce `CANONE_LOCAZIONE` se manca).

- [ ] **Step 1: Test** `test_esempi_contabilita` e `test_senza_esempi` sul modello di `test_gestione_pec/test_seed_esempio.py`: ogni tabella `cont_*` cresce, ripetere non aggiunge righe, senza esempi non cambia nulla.
- [ ] **Step 2: Installare il modulo nel DB di sviluppo** (servono le tabelle in `tenant_qa_test`): `cd backend && venv/bin/python scripts/sync_modules.py`, poi abilitare e installare su `tenant_qa_test` e `tenant_principale` con `TenantModuleService.install_module_for_tenant(tenant_id, "contabilita", db, run_migrations=True, seed_test_data=False)` + `db.commit()` (one-off da shell Python). Atteso: tabelle `cont_*` e `alembic_version_cont` nei due schemi.
- [ ] **Step 3:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_seed_esempio.py -v` → PASS (dopo aver scritto modelli, migrazione e seed; il test fallisce prima dello Step 2).
- [ ] **Step 4:** `venv/bin/python scripts/tenant_prova.py nuovo` → nessun "ERRORE tabella creata dai modelli" e nessuna differenza schema/modelli.
- [ ] **Step 5: Commit** `feat(contabilita): module skeleton, tables and example data`

### Task 3: Catalogo delle voci

**Files:**
- Create: `backend/modules/contabilita/services/voci.py`
- Modify: `backend/modules/contabilita/__init__.py` (`post_sync(db, tenant_schema) -> dict`), `seeds/__init__.py` (chiama `sincronizza_voci`)
- Create: `backend/modules/contabilita/routes/voci.py` (`GET /api/v1/contabilita/voci?tipo=&solo_attive=true`)
- Test: `backend/tests/integration/test_modules/test_contabilita/test_voci.py`

**Interfaces:**
- Produces: `VOCI_BASE: list[dict]` (codice, nome, tipo, natura) con almeno: `IMU` IMPOSTA_BENE, `TARI` ORDINARIA, `CONSORZIO_BONIFICA` IMPOSTA_BENE, `CONDOMINIO_ORDINARIO` ORDINARIA, `CONDOMINIO_STRAORDINARIO` STRAORDINARIA, `MANUTENZIONE_ORDINARIA` ORDINARIA, `MANUTENZIONE_STRAORDINARIA` STRAORDINARIA, `PICCOLA_MANUTENZIONE` PICCOLA_MANUTENZIONE, `ASSICURAZIONE` IMPOSTA_BENE, `UTENZA_LUCE`/`UTENZA_GAS`/`UTENZA_ACQUA` ORDINARIA, `CANONE_LOCAZIONE` RICAVO (natura RICAVO_GODIMENTO), `ALTRO_COSTO` COSTO/ALTRO, `ALTRO_RICAVO` RICAVO/ALTRO.
  `sincronizza_voci(db, tenant_schema) -> SyncReport` (riusare `SyncReport` di `document_type_sync`): base + `obbligazioni.voci_dichiarate`; crea o aggiorna nome/tipo/natura/modulo; una voce non più dichiarata da nessuno → `attivo=false` (mai cancellata); codice dichiarato da due moduli → vale il primo per ordine alfabetico, errore nel report.
- [ ] **Step 1: Test**: `test_voci_base_create`, `test_voce_dichiarata_da_modulo` (manifest finto con `voci_economiche` → voce con `modulo="finto"`), `test_voce_non_piu_dichiarata_disattivata`, `test_sincronizza_idempotente`.
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_voci.py -v` → FAIL.
- [ ] **Step 3:** Implementare servizio, `post_sync`, rotta.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(contabilita): voci catalogue synced from manifests`

### Task 4: Conti

**Files:**
- Create: `backend/modules/contabilita/services/conti.py`, `schemas/conti.py`, `routes/conti.py`
- Test: `backend/tests/integration/test_modules/test_contabilita/test_conti_api.py`

**Interfaces:**
- Produces:
  - `saldo(db, conto_id: int, al: Optional[date] = None) -> Decimal` = `saldo_iniziale` + somma movimenti con `data >= data_saldo_iniziale` (e `<= al`).
  - `conto_tecnico(db) -> Conto`: crea se manca il conto `tecnico=True`, nome `"Pagamenti registrati prima della contabilità"`, tipo ALTRO, senza intestatari.
  - Rotte `/api/v1/contabilita/conti`: `GET` (elenco con `saldo`, `intestatari[{soggetto_id, nome, quota "1/2"}]`, filtro `attivi`), `GET /{id}`, `POST`, `PUT /{id}`, `DELETE /{id}` (solo senza movimenti, altrimenti 409 "Il conto ha movimenti: archivialo"). Permessi `contabilita.view/create/edit/delete`.
  - Intestatari in input `[{soggetto_id, quota: "1/2" | null}]`: tutte `null` → parti uguali; altrimenti devono sommare esattamente 1 (400 "Le quote degli intestatari devono sommare 1"). IBAN validato solo nel formato (2 lettere + 2 cifre + 11-30 alfanumerici, spazi tolti).
- [ ] **Step 1: Test**: `test_crea_conto_cointestato_parti_uguali` (2 intestatari → 1/2 e 1/2), `test_quote_intestatari_non_sommano_uno` (400), `test_saldo_conto` (iniziale 1000 + 200 − 50 → 1150), `test_elimina_conto_con_movimenti_409`, `test_conto_tecnico_unico` (due chiamate → stesso id).
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_conti_api.py -v` → FAIL.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(contabilita): bank and cash accounts with owners`

### Task 5: Partite e quote

**Files:**
- Create: `backend/modules/contabilita/services/quote.py`, `services/partite.py`, `schemas/partite.py`
- Test: `backend/tests/unit/test_modules/test_contabilita/test_quote.py`, `backend/tests/integration/test_modules/test_contabilita/test_partite.py`

**Interfaces:**
- Consumes: `immobili.services.ruoli_bene.ruoli_alla_data(db, bene_id, d) -> RuoliBene` (`titolari_godimento`, `proprietari`, `conduttori`: liste di `Soggetto` con `quota_esatta: Fraction`; `straordinarie_ai_proprietari: bool`; `avvisi: list[str]`).
- Produces:
  - `quote.soggetti_per_natura(ruoli: RuoliBene, natura: str) -> list[Soggetto]`:
    `IMPOSTA_BENE`, `RICAVO_GODIMENTO` → `titolari_godimento`; `ORDINARIA`, `PICCOLA_MANUTENZIONE` → `conduttori` se non vuoti, altrimenti `titolari_godimento`; `STRAORDINARIA` → `proprietari` se `straordinarie_ai_proprietari`, altrimenti `titolari_godimento`; `IMPOSTA_SOGGETTO`, `ALTRO` → `[]`.
  - `quote.ripartisci(importo: Decimal, quote: list[tuple[int, str, Fraction]]) -> list[tuple[int, str, Fraction, Decimal]]`: importi al centesimo, resto sulla quota maggiore (a parità la prima).
  - `quote.quote_partita(db, natura, beni: list[tuple[int, Decimal]], d: date) -> tuple[list[tuple[int, str, Fraction]], bool]`: per ogni bene i soggetti della natura pesati per `importo_bene / totale`; stesso soggetto e ruolo su più beni → frazioni sommate; il booleano è `quote_da_completare` (True se un bene ha avvisi, nessun soggetto, o la somma ≠ 1).
  - `partite.crea_partita(db, dati: PartitaIn, user_id: int, *, origine="MANUALE", chiave_origine=None, link_origine=None) -> Partita`; `partite.aggiorna_partita(db, partita, dati: PartitaIn, user_id) -> Partita` (imposta `modificata_a_mano=True` se origine MODULO); `partite.annulla_partita(db, partita, user_id, nota: str)` (rifiutata se ha abbinamenti: 409); `partite.ricalcola_stato(db, partita) -> str`.
  - `PartitaIn`: `direzione, voce_codice, descrizione, importo, data_scadenza, competenza_dal?, competenza_al?, controparte_soggetto_id?, controparte_testo?, beni: list[{bene_id, importo}]` (somma = importo, 400 altrimenti; un solo bene senza importo → tutto l'importo), `quote: Optional[list[{soggetto_id, ruolo, quota "a/b"}]]` (date → `manuale=True`, devono sommare 1), `note?`, `documento_id?`.
  - Data per le quote: `competenza_dal` se presente, altrimenti `data_scadenza`.
  - Scadenze: partita APERTA/PARZIALE con `data_scadenza` → `scadenze_collegate.apri_o_aggiorna(modulo="contabilita", entity_type="PARTITA", entity_id=partita.id, titolo=descrizione, ...)` salvo `scadenza_propria` (dal Task 7); PAGATA → `chiudi(..., COMPLETATA)`; ANNULLATA → `chiudi(..., ANNULLATA)`.
- [ ] **Step 1: Test unitari** (`test_quote.py`, `RuoliBene` costruiti a mano): `test_imposta_bene_va_all_usufruttuario`, `test_straordinaria_al_nudo_proprietario_con_usufrutto`, `test_ordinaria_al_conduttore`, `test_ordinaria_senza_conduttore_ai_titolari`, `test_ripartisci_resto_sulla_quota_maggiore` (`ripartisci(Decimal("100.00"), [(1,"x",Fraction(1,3)),(2,"x",Fraction(2,3))])` → 33,33 e 66,67; `[(1,..,1/3),(2,..,1/3),(3,..,1/3)]` → 33,34 / 33,33 / 33,33).
- [ ] **Step 2: Test di integrazione** (`test_partite.py`, beni e relazioni creati con i servizi di immobili): `test_partita_due_beni_quote_pesate` (bene A 600 di Mario, bene B 400 di Mario ½ e Lucia ½ → Mario 4/5, Lucia 1/5), `test_bene_senza_titolari_quote_da_completare` (partita creata, `quote_da_completare is True`, nessuna eccezione), `test_quote_manuali_non_ricalcolate`, `test_beni_non_sommano_importo_400`, `test_scadenza_aperta_e_chiusa` (crea → scadenza ATTIVA; annulla → ANNULLATA).
- [ ] **Step 3:** `venv/bin/python -m pytest tests/unit/test_modules/test_contabilita tests/integration/test_modules/test_contabilita/test_partite.py -v` → FAIL.
- [ ] **Step 4:** Implementare.
- [ ] **Step 5:** Stesso comando → PASS.
- [ ] **Step 6: Commit** `feat(contabilita): partite with shares from the roles of the beni`

### Task 6: Movimenti e abbinamenti

**Files:**
- Create: `backend/modules/contabilita/services/movimenti.py`, `schemas/movimenti.py`
- Test: `backend/tests/integration/test_modules/test_contabilita/test_movimenti.py`

**Interfaces:**
- Consumes: `partite.ricalcola_stato`, `obbligazioni.esito`.
- Produces:
  - `registra(db, conto_id: int, data: date, importo: Decimal, descrizione: str, abbinamenti: list[tuple[int, Decimal]], user_id: int, controparte_testo: Optional[str] = None) -> Movimento`: `importo` è positivo in input; il segno del movimento lo decide la direzione delle partite (tutte ENTRATA → +, tutte USCITA → −; miste → 400 "Un movimento non può incassare e pagare insieme"). Somma abbinamenti ≤ importo (il resto resta non abbinato); ogni abbinamento ≤ residuo della partita (400 con descrizione della partita); partita ANNULLATA → 400. Poi `ricalcola_stato` di ogni partita toccata, scadenze, e per quelle d'origine MODULO `obbligazioni.esito(...)` con `importo_pagato` = somma abbinamenti e `data_ultimo_pagamento` = data massima dei movimenti abbinati.
  - `abbina(db, movimento_id, partita_id, importo, user_id) -> Abbinamento` (stesse verifiche, anche sul non abbinato del movimento); `rimuovi_abbinamento(db, abbinamento_id, user_id)`; `elimina_movimento(db, movimento_id, user_id)` (toglie gli abbinamenti, ricalcola e propaga).
  - `residuo(db, partita) -> Decimal`.
- [ ] **Step 1: Test**: `test_incasso_parziale_poi_saldo` (500: +300 → PARZIALE, +200 → PAGATA e scadenza COMPLETATA), `test_un_bonifico_due_partite` (canone 500 + spese 80 con un movimento 580 → entrambe PAGATE), `test_abbinamento_oltre_residuo_400_nessun_movimento` (conteggio `cont_movimenti` invariato), `test_direzioni_miste_400`, `test_elimina_movimento_riapre_partita`, `test_esito_propagato_a_modulo` (partita con `chiave_origine` di un modulo finto come nel Task 1 → il finto riceve `PARZIALE` poi `PAGATA`).
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_movimenti.py -v` → FAIL.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(contabilita): manual receipts and payments matched to partite`

### Task 7: Gestore delle obbligazioni e riallineamento

**Files:**
- Create: `backend/modules/contabilita/integrazione.py`
- Modify: `backend/modules/contabilita/__manifest__.py` (scommentare `gestore_obbligazioni`), `services/partite.py` (rispettare `scadenza_propria`; colonna `scadenza_propria Boolean default false` aggiunta in **questo** task con migrazione `2026121402_scadenza_propria.py`)
- Test: `backend/tests/integration/test_modules/test_contabilita/test_integrazione.py`

**Interfaces:**
- Consumes: `obbligazioni.leggi/elenca/moduli_con_obbligazioni`, `partite.*`, `movimenti.registra`, `conti.conto_tecnico`.
- Produces:
  - `ricevi(db, tenant_schema, chiave) -> None`: legge l'obbligazione; nessuna partita → la crea (origine MODULO, quote da `titolari` se presenti con `manuale=False`, altrimenti `quote_partita`); partita esistente con dati diversi da quelli dell'obbligazione (vedi Global Constraints) → se senza abbinamenti e non `modificata_a_mano` aggiorna tutto e azzera `differenza_origine`, altrimenti salva `differenza_origine = importo nuovo` se l'importo differisce (importo e quote invariati; gli altri campi descrittivi si aggiornano comunque); dati uguali → nulla; `annullata` → `annulla_partita` se senza abbinamenti, altrimenti lascia la partita e mette in `note` "Annullata dal modulo: verificare" (una volta sola).
  - `riallinea(db, tenant_schema, user_id) -> dict` (`{"create": n, "aggiornate": n, "pagamenti_importati": n, "conflitti": [chiavi]}`): per ogni modulo di `moduli_con_obbligazioni` → `elenca` → `ricevi` su ognuna; poi, per ogni obbligazione con `pagato_importo > 0` la cui partita **non** ha abbinamenti, `movimenti.registra` sul `conto_tecnico` con importo `pagato_importo` e data `pagato_il` (o `data_scadenza` se assente); se la partita ha già abbinamenti con totale diverso → chiave in `conflitti`, nulla toccato.
  - `accetta_differenza(db, partita, user_id) -> Partita`: applica `differenza_origine` all'importo, ricalcola quote non manuali, azzera la differenza; 409 se il nuovo importo è minore del già abbinato.
  - Installazione del modulo: `seed_tenant` chiama `riallinea` (anche senza esempi).
- [ ] **Step 1: Test** con modulo finto (provider e esito come nel Task 1): `test_cambiata_crea_partita`, `test_dati_cambiati_aggiornano_se_libera`, `test_importo_cambiato_su_partita_pagata_salva_differenza`, `test_accetta_differenza`, `test_annullata_con_abbinamenti_resta_segnalata`, `test_riallinea_idempotente` (due esecuzioni → stessi conteggi di `cont_partite` e `cont_movimenti`), `test_riallinea_importa_pagamento_semplice` (obbligazione con `pagato_importo=100` → movimento +100 sul conto tecnico e partita PAGATA), `test_scadenza_propria_non_duplicata`.
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_integrazione.py -v` → FAIL.
- [ ] **Step 3:** Implementare; applicare la migrazione nuova ai tenant di sviluppo (`venv/bin/python scripts/sync_modules.py`).
- [ ] **Step 4:** Stesso comando → PASS; poi tutto `tests/integration/test_modules/test_contabilita` → PASS.
- [ ] **Step 5: Commit** `feat(contabilita): receive module obligations and realign on install`

### Task 8: Immobili espone le spese ricorrenti

**Files:**
- Create: `backend/modules/immobili/economia.py`
- Modify: `backend/modules/immobili/__manifest__.py` (`obbligazioni_economiche`, `voci_economiche` vuoto: le voci IMU/TARI/utenze sono già tra le base), `backend/modules/immobili/routes/spese_ricorrenti.py` (avvisi e blocco), `backend/modules/immobili/schemas` (campo `pagamento_gestito_da: Optional[str]` nella risposta)
- Test: `backend/tests/integration/test_modules/test_immobili/test_spese_ricorrenti_obbligazioni.py`

**Interfaces:**
- Consumes: `obbligazioni.cambiata/gestore`, tipi `Obbligazione`, `BeneImporto`, `Esito`.
- Produces:
  - Tipo `{"tipo": "spesa_ricorrente", "nome": "Spesa ricorrente", "scadenza_propria": True}`; chiave `immobili:spesa_ricorrente:<id>`.
  - `obbligazioni(db, tenant_schema, chiave)`: solo spese con `bene_id` (quelle di condominio escluse, spec scelta 2); `direzione="USCITA"`, `voce` = `tipo_spesa` se è un codice voce noto (`IMU`, `TARI`, `UTENZA_LUCE`, `UTENZA_GAS`, `UTENZA_ACQUA`) altrimenti `ALTRO_COSTO`; `descrizione` = `"{tipo_spesa} {periodo}" + (" " + rata se c'è)`; `beni=(BeneImporto(bene_id, importo),)`; `titolari=None`; `pagato_importo` = importo se `pagato` altrimenti 0; `pagato_il` = `data_pagamento`; `link=f"/beni/{bene_id}"`; cancellazione: la rotta chiama `cambiata` **dopo** il delete; per una chiave di spesa inesistente il provider restituisce `[Obbligazione(chiave, annullata=True, importo=Decimal("0"), ...)]` (con `elenca` le cancellate semplicemente non compaiono: le partite già create restano finché il gestore non riceve la chiave).
  - `applica_esito(db, tenant_schema, e)`: `PAGATA` → `pagato=True`, `data_pagamento=e.data_ultimo_pagamento`, scadenza completata come in `segna_pagato`; altri stati → `pagato=False`, `data_pagamento=None`, scadenza riaperta se era completata.
  - Rotte: create/update/duplica/delete chiamano `cambiata` (solo spese su bene); `segna-pagato` con gestore attivo → 409 "Il pagamento si registra in Contabilità"; ogni risposta porta `pagamento_gestito_da = gestore(...)`.
- [ ] **Step 1: Test** (pattern di `test_spese_ricorrenti.py`, chiamate dirette alle rotte): `test_senza_contabilita_tutto_come_prima` (nessun gestore: segna-pagato funziona, `cont_partite` invariata), `test_provider_espone_spesa_su_bene`, `test_provider_esclude_spesa_condominio`, `test_con_gestore_segna_pagato_409` (gestore finto), `test_esito_pagata_aggiorna_spesa`, `test_cancellazione_annulla`.
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_immobili/test_spese_ricorrenti_obbligazioni.py tests/integration/test_modules/test_immobili/test_spese_ricorrenti.py -v` → i nuovi FAIL, i vecchi PASS.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → tutto PASS. Poi un test di filiera con la contabilità vera: `test_filiera_spesa_ricorrente` in `tests/integration/test_modules/test_contabilita/test_filiera_immobili.py` (tenant con contabilità attiva: crea spesa → partita USCITA con quote dei titolari; pagamento registrato in contabilità con `movimenti.registra` → spesa `pagato=True`).
- [ ] **Step 5: Commit** `feat(immobili): recurring expenses exposed as economic obligations`

### Task 9: API delle partite e dei movimenti, con permessi

**Files:**
- Create: `backend/modules/contabilita/routes/partite.py`, `routes/movimenti.py`, `services/permessi.py`
- Test: `backend/tests/integration/test_modules/test_contabilita/test_partite_api.py`

**Interfaces:**
- Consumes: servizi dei Task 4-7.
- Produces (prefisso `/api/v1/contabilita`):
  - `GET /partite?stato=&in_ritardo=&direzione=&bene_id=&soggetto_id=&voce=&anno=&origine=&quote_da_completare=&offset=0&limit=50` → `{voci: [PartitaOut], totale, totali: {entrate_aperte, uscite_aperte}}`; `anno` = anno di `competenza_dal` o, se nulla, di `data_scadenza`. `PartitaOut` con `beni[{bene_id, codice, importo}]`, `quote[{soggetto_id, nome, ruolo, quota "a/b", importo, manuale}]`, `residuo`, `in_ritardo`, `differenza_origine`, `link_origine`, `modulo`.
  - `GET /partite/{id}` (con `abbinamenti[{movimento_id, conto, data, importo}]`), `POST /partite`, `PUT /partite/{id}`, `POST /partite/{id}/annulla`, `POST /partite/{id}/accetta-differenza`, `POST /riallinea` (`contabilita.edit`).
  - `GET /conti/{id}/movimenti?dal=&al=`, `POST /movimenti` (`{conto_id, data, importo, descrizione, controparte_testo?, abbinamenti: [{partita_id, importo}]}`), `DELETE /movimenti/{id}`, `POST /movimenti/{id}/abbinamenti`, `DELETE /abbinamenti/{id}`.
  - `permessi.filtra_partite(query, permessi: set[str]) -> query`: esclude le partite con almeno un bene di tipo non visibile (`NOT EXISTS` su `cont_partite_beni` join `immo_beni` con `tipo_bene` non visibile); superuser o `"*"` → nessun filtro. Su `GET /partite/{id}` di partita non visibile → 404.
- [ ] **Step 1: Test**: `test_elenco_filtri_e_in_ritardo`, `test_totali_solo_visibili` (utente con solo `terreno.view` non vede la partita su unità né la conta), `test_dettaglio_non_visibile_404`, `test_registra_movimento_api`, `test_permesso_create_richiesto` (403 senza `contabilita.create`).
- [ ] **Step 2:** `venv/bin/python -m pytest tests/integration/test_modules/test_contabilita/test_partite_api.py -v` → FAIL.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(contabilita): partite and movements API with per-bene visibility`

### Task 10: Frontend — estensioni dai manifest locali e spese ricorrenti

**Files:**
- Modify: `frontend/src/core/modules/useModuleLoader.js` (passare `extension_points: manifest.extensionPoints || []` per i moduli locali; `component` può essere un componente React lazy)
- Modify: il componente delle spese ricorrenti in `frontend/src/modules/immobili/` (cercare `segna-pagato` / `segnaPagato` in `services/immobiliAPI.js` e il componente che lo usa)
- Test: `frontend/src/core/modules/useModuleLoader.test.js` (o accanto a ExtensionPoint), test del componente spese ricorrenti

**Interfaces:**
- Produces: un manifest locale con `extensionPoints: [{ point: 'immobile.detail.sections', component: LazyComp, order: 50 }]` viene registrato in `moduleRegistry`.
- Spese ricorrenti: se la risposta ha `pagamento_gestito_da`, al posto di "Segna pagato" compare il testo "Pagamento registrato in Contabilità" (e lo stato pagato in sola lettura).
- [ ] **Step 1: Test**: `registra le estensioni dei moduli locali`; `spesa ricorrente con pagamento gestito non mostra Segna pagato`.
- [ ] **Step 2:** `cd frontend && npx vitest run src/core/modules src/modules/immobili` → FAIL.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → PASS.
- [ ] **Step 5: Commit** `feat(frontend): extension points from local manifests; read-only paid state`

### Task 11: Frontend — modulo Contabilità (Partite, Conti, Registra incasso, sezione del bene)

**Files:**
- Create: `frontend/src/modules/contabilita/{manifest.js,index.js,services/contabilitaAPI.js}`
- Create: `frontend/src/modules/contabilita/pages/{PartitePage.jsx,ContiPage.jsx,ContoScheda.jsx}`
- Create: `frontend/src/modules/contabilita/components/{PartitaForm.jsx,RegistraMovimentoDialog.jsx,SezioneBene.jsx,StatoPartita.jsx}` + `.css` + test accanto
- Test: `PartitePage.test.jsx`, `RegistraMovimentoDialog.test.jsx`, `SezioneBene.test.jsx`

**Interfaces:**
- Consumes: rotte dei Task 3, 4, 9; `SelettoreBeni` da `modules/immobili` con `cosa="beni"`; componenti `components/UI` e `core/components` (DataTable, FormModal), token di `styles/tokens.css`.
- Produces:
  - Manifest: `id 'contabilita'`, rotte `/contabilita/partite` (`PartitePage`), `/contabilita/conti` (`ContiPage`), `/contabilita/conti/:id` (`ContoScheda`); menu come nel backend; `extensionPoints: [{ point: 'immobile.detail.sections', component: SezioneBene, order: 50 }]`.
  - `RegistraMovimentoDialog({ partite, onSalvato })`: conto (solo attivi), data (oggi), importo proposto = somma dei residui, righe per partita con importo modificabile (proposto = residuo), errore del backend mostrato nel dialogo.
  - `SezioneBene({ immobileId })`: chiama `GET /contabilita/partite?bene_id=`; su 403 (modulo non attivo nel tenant) o 404 non mostra nulla; altrimenti tabella per anno con stato, residuo, "Registra incasso/pagamento" sulle selezionate.
  - `PartitePage`: filtri della rotta, badge "In ritardo", "Quote da completare", "Differenza dal modulo" con "Accetta", "Nuova partita" (`PartitaForm` con `SelettoreBeni`), "Riallinea" (solo con `contabilita.edit`).
  - Date mostrate e inviate come date locali (`YYYY-MM-DD` senza conversione UTC).
- [ ] **Step 1: Test**: `PartitePage mostra in ritardo e totale`, `RegistraMovimentoDialog propone i residui e invia gli abbinamenti`, `SezioneBene non mostra nulla se il modulo non è attivo (403)`.
- [ ] **Step 2:** `cd frontend && npx vitest run src/modules/contabilita` → FAIL.
- [ ] **Step 3:** Implementare.
- [ ] **Step 4:** Stesso comando → PASS; `npm run build` → OK.
- [ ] **Step 5: Commit** `feat(contabilita): partite, accounts and receipt dialog in the frontend`

### Task 12: Documentazione e chiusura

**Files:**
- Create: `docs/modules/contabilita.md` (requisiti, regole, comportamento, limiti: niente posizioni/giroconti fino alla 1b, niente import banca)
- Modify: `docs/piattaforma.md` (sezione "Obbligazioni economiche": manifest, funzioni, regola del pagamento in un solo posto), `docs/modules/immobili.md` (spese ricorrenti esposte, 409 con gestore), `docs/superpowers/specs/2026-12-13-contabilita-design.md` (stato: 1a implementata)
- [ ] **Step 1:** Scrivere i documenti.
- [ ] **Step 2:** `revisione-ux` sui file frontend dei Task 10-11; correggere.
- [ ] **Step 3:** Revisione del codice (Sonnet) sull'intero branch; correggere.
- [ ] **Step 4:** `verifica-test` → `ESITO: VERDE` (anche `tenant_prova.py evolutivo`: installa contabilità con esempi senza perdite).
- [ ] **Step 5: Commit** `docs(contabilita): module and platform documentation for phase 1a`, poi `rilascio`.
