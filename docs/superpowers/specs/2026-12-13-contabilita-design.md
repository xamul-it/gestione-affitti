# Contabilità (fase 1) e obbligazioni economiche dei moduli — design

Data: 2026-12-13 · Stato: **fase 1a implementata il 2026-12-14** (piano
`docs/superpowers/plans/2026-12-14-contabilita-fase1a.md`, documento vivo
`docs/modules/contabilita.md`); fase 1b da fare. Progetto 1 della
mappa `2026-12-13-architettura-economica-design.md`. Riprende i contenuti di
`2026-11-12-costi-ricavi-design.md` (voci, nature, quote, chi anticipa e chi
sostiene), che non va più in immobili.

## Perché

L'utente vuole sapere, bene per bene e persona per persona, cosa deve
incassare e pagare, cosa ha incassato e pagato, su quale conto, e chi deve
girare quanto a chi tra contitolari (canone di un bene in comproprietà
arrivato sul conto di uno solo; IMU pagata da uno per tutti). Più avanti
la stessa contabilità riceverà gli estratti conto (progetto 5).

Vincolo dell'utente: **la contabilità è facoltativa**. Affitti lungo, affitti
brevi, condominio, immobili devono funzionare senza; se la contabilità è
attiva, la parte economica si registra anche lì. Scelta (strada 1): **la
contabilità aggiunge funzioni agli altri moduli**, che non contengono codice
della contabilità.

## Obiettivi

1. **Contratto di piattaforma "obbligazioni economiche"** (core): un modulo
   dichiara nel manifest le obbligazioni che produce (rate di canone, imposte,
   spese ricorrenti…), le espone con un *provider*, avvisa il core quando
   cambiano e riceve l'esito del pagamento. Nessun modulo importa l'altro.
2. **Modulo `contabilita`** (facoltativo): conti, partite (crediti e debiti
   attesi), movimenti di denaro registrati a mano, abbinamenti
   movimento↔partita con pagamenti parziali, quote per soggetto,
   **posizioni tra soggetti e giroconti**, scadenze.
3. Permettere di **sviluppare `affitti_lungo` (progetti 2-4) anche prima o
   senza la contabilità**: gli basta il contratto del punto 1.

## Non obiettivi (fase 1)

- Import estratti conto, riconciliazione, PSD2 (progetto 5).
- Condominio: spese del condominio, millesimi, rate (progetto 6).
- Calcoli fiscali (registro, cedolare, IMU…): restano nei moduli di dominio.
- Riepilogo dichiarativo per soggetto e anno (dopo; i dati per farlo ci
  sono: quote per soggetto, competenza, natura).
- Fatturazione, pagamenti online, partita doppia, bilanci.

## Anti-obiettivi

- Un modulo di dominio che si rompe o perde funzioni se la contabilità manca.
- Lo stesso pagamento registrato in due posti.
- Un ricalcolo del modulo che sovrascrive ciò che è pagato o corretto a mano.
- Nascondere il proprietario quando la spesa è del conduttore (risponde in
  solido): le quote mostrano chi sostiene, la partita resta sul bene.

## 1. Contratto "obbligazioni economiche" (core)

Vive in `app/core/platform_services/obbligazioni.py` (servizio core, accesso
diretto come scadenzario e relazioni).

### Dichiarazione nel manifest

```python
"obbligazioni_economiche": {
    "provider": "affitti_lungo.economia:obbligazioni",   # elenca / legge
    "esito": "affitti_lungo.economia:applica_esito",      # riceve lo stato
    "tipi": [
        {"tipo": "rata_canone", "nome": "Rata di canone", "voce": "CANONE_LOCAZIONE"},
        {"tipo": "imposta_registro", "nome": "Imposta di registro", "voce": "IMPOSTA_REGISTRO"},
    ],
},
"voci_economiche": [ {"codice": "CANONE_LOCAZIONE", "nome": "Canone di locazione",
                      "tipo": "RICAVO", "natura": "RICAVO_GODIMENTO"} , ... ],
```

### Forma di un'obbligazione

```
Obbligazione
  chiave          "affitti_lungo:rata_canone:123"  (modulo:tipo:id, stabile)
  direzione       ENTRATA | USCITA   (dal punto di vista dei titolari)
  voce            codice voce
  descrizione     "Canone dicembre 2026 — contratto AL-0007"
  importo         Decimal (>= 0), EUR
  data_scadenza   date
  competenza_dal, competenza_al   date | None
  beni            [(bene_id, importo)]   somma = importo; può essere vuota
  controparte     soggetto_id | None, controparte_testo | None
                  (chi paga un'entrata / chi riceve un'uscita: conduttore,
                   Agenzia Entrate, fornitore)
  titolari        [(soggetto_id, ruolo, frazione)] | None
                  (a chi spetta l'entrata / chi sostiene l'uscita; None =
                   lo calcola la contabilità dai ruoli dei beni e dalla voce)
  annullata       bool  (il modulo l'ha tolta: contratto risolto, rata ricalcolata)
  link            percorso UI dell'oggetto di origine ("/contratti/7")
```

### Funzioni del core

- `obbligazioni.cambiata(db, chiave)`: il modulo la chiama dopo aver creato,
  modificato o annullato un'obbligazione (nella stessa transazione). Il core
  la inoltra ai **gestori** attivi nel tenant (oggi solo `contabilita`).
  Senza gestore non fa nulla.
- `obbligazioni.leggi(db, chiave)` / `obbligazioni.elenca(db, modulo, dal=None)`:
  il core chiama il provider del modulo proprietario. Usato dal gestore
  (modello *pull*: l'avviso porta solo la chiave, i dati si rileggono; così
  ripetere un avviso non fa danni).
- `obbligazioni.esito(db, chiave, stato, importo_pagato, data_ultimo_pagamento)`:
  il gestore comunica lo stato; il core chiama la funzione `esito` del
  modulo proprietario. Stati: `APERTA`, `PARZIALE`, `PAGATA`, `ANNULLATA`.
- `obbligazioni.gestore(db)`: nome del modulo che gestisce i pagamenti nel
  tenant, o `None`. Serve ai moduli per sapere **dove si registra il
  pagamento** (vedi sotto) e alla UI per mostrare o no "Segna pagata".
- Un gestore si registra dichiarando nel manifest
  `"gestore_obbligazioni": "contabilita.integrazione:ricevi"`.
- Chiamate solo per moduli **attivi nel tenant** (`moduli_attivi`); un
  provider di un modulo disattivato non viene chiamato.

### Regola del pagamento in un solo posto

- **Senza gestore**: il modulo tiene sul suo oggetto un pagamento semplice
  (pagata il, importo pagato) e lo modifica dalla sua UI.
- **Con gestore**: il pagamento si registra solo nella contabilità; il
  modulo lo riceve da `esito` e lo mostra in sola lettura, con il link alla
  partita.
- **Attivazione della contabilità dopo**: all'attivazione (e da un comando
  "riallinea") il gestore chiama `elenca` di ogni modulo e crea le partite
  mancanti; i pagamenti semplici già segnati dai moduli diventano movimenti
  su un conto tecnico "Pagamenti registrati prima della contabilità" (da
  riassegnare a mano), così nulla risulta di nuovo aperto.
- **Disattivazione**: i moduli riprendono a usare il pagamento semplice,
  partendo dall'ultimo esito ricevuto.

## 2. Modulo `contabilita`

Dipende da `anagrafica_italiana` e `immobili` (ruoli dei beni per le quote,
`immobili.services.ruoli_bene.ruoli_alla_data`). Tabelle di tenant con
prefisso `cont_`. Nessun altro modulo dipende da lui.

### Voci

Catalogo come in costi/ricavi: `codice`, `nome`, `tipo` (COSTO | RICAVO),
`natura`, ripartizione predefinita, `modulo` che la dichiara, `attivo`.
Seminato dalla contabilità (voci generiche: IMU, TARI, condominio ordinario e
straordinario, manutenzione, assicurazione, utenze, canone…) e sincronizzato
dai `voci_economiche` dei manifest, come le tipologie documentali.

| Natura | Sostiene / spetta (predefinito) |
|---|---|
| `IMPOSTA_BENE` | titolare del godimento (usufruttuario o proprietario), per quota |
| `ORDINARIA` | conduttore se il bene è condotto da altri, altrimenti titolare del godimento |
| `STRAORDINARIA` | nudo proprietario se c'è usufrutto, altrimenti proprietario |
| `PICCOLA_MANUTENZIONE` | conduttore |
| `RICAVO_GODIMENTO` | chi concede il godimento: usufruttuario o proprietario, per quota |
| `IMPOSTA_SOGGETTO` | indicato dal modulo (es. cedolare del locatore) |
| `ALTRO` | a mano |

### Tabelle

```
cont_conti
  id, nome, tipo BANCA|CASSA|CARTA|ALTRO, iban, banca, saldo_iniziale,
  data_saldo_iniziale, tecnico bool, attivo, note
cont_conti_intestatari
  conto_id, soggetto_id, frazione (num/den; predefinito parti uguali)

cont_partite
  id, direzione ENTRATA|USCITA, voce_codice, descrizione, importo,
  data_scadenza, competenza_dal, competenza_al,
  controparte_soggetto_id, controparte_testo,
  origine MANUALE|MODULO, chiave_origine (unica, nulla se manuale),
  link_origine, modificata_a_mano bool,
  differenza_origine (importo proposto dal modulo se diverso),
  annullata bool, stato APERTA|PARZIALE|PAGATA|ANNULLATA (derivato),
  scadenza_id, documento_id, note, timestamp
cont_partite_beni
  partita_id, bene_id, importo
cont_partite_quote
  partita_id, soggetto_id, ruolo, numeratore, denominatore, importo,
  manuale bool

cont_movimenti
  id, conto_id, data, importo (con segno: + entrata, − uscita), descrizione,
  controparte_testo, origine MANUALE|IMPORT (IMPORT dal progetto 5),
  giroconto_id, note, timestamp
cont_abbinamenti
  movimento_id, partita_id, importo   (un movimento su più partite e una
                                       partita su più movimenti)

cont_posizioni
  id, da_soggetto_id, a_soggetto_id, importo, causale
  ABBINAMENTO|GIROCONTO|RETTIFICA, abbinamento_id | giroconto_id, data
cont_giroconti
  id, data, da_soggetto_id, a_soggetto_id, importo,
  movimento_uscita_id | None, movimento_entrata_id | None, note
```

Importi `Numeric(12,2)`; frazioni come nei diritti reali (numeratore e
denominatore non ridotti); arrotondamento al centesimo con il resto sulla
quota maggiore.

### Regole

- **Stato della partita** = somma degli abbinamenti rispetto all'importo:
  0 → APERTA, parziale → PARZIALE, pari → PAGATA. Un abbinamento oltre il
  residuo è rifiutato. "In ritardo" è una vista (aperta o parziale con
  scadenza passata), non uno stato. Ogni cambio di stato di una partita
  d'origine MODULO chiama `obbligazioni.esito`.
- **Quote**: dai `titolari` dell'obbligazione se il modulo li dà, altrimenti
  dalla natura della voce e da `ruoli_alla_data` di ciascun bene alla data
  di inizio competenza (o di scadenza), pesate per l'importo del bene. Una
  quota corretta a mano non si ricalcola. Partita senza beni e senza titolari
  → quote obbligatorie a mano.
- **Ricalcolo da modulo**: arrivano dati diversi da quelli salvati (niente
  numero di versione: si confrontano i dati, deciso nel piano 1a) → si aggiorna la partita
  se non ha abbinamenti e non è `modificata_a_mano`; altrimenti si salva
  `differenza_origine` e la scheda la mostra ("il modulo indica 412 €,
  registrati 400 €"), con "accetta" a mano. Obbligazione annullata con
  abbinamenti → la partita resta e si segnala.
- **Posizioni tra soggetti** (giroconti e riaddebiti nello stesso registro):
  a ogni abbinamento, per ogni soggetto con quota sulla partita, la parte
  incassata o pagata dagli intestatari del conto (per la loro frazione) si
  confronta con la quota:
  - entrata da 1.000 € spettante ½ Mario e ½ Lucia, arrivata sul conto di
    Mario → posizione "Mario deve 500 € a Lucia";
  - uscita IMU 800 € sostenuta ½ e ½, pagata dal conto di Mario →
    posizione "Lucia deve 400 € a Mario";
  - il saldo tra due soggetti è la somma (qui Mario deve 100 € a Lucia).
  Un **giroconto** registrato chiude il dovuto (posizione di segno opposto),
  con i movimenti sui conti se sono tra i conti gestiti (uscita dal conto di
  Mario, entrata su quello di Lucia), altrimenti solo come annotazione.
  Le quote del **conduttore** su un costo anticipato dal locatore (oneri
  accessori) diventano posizioni conduttore→locatore; la richiesta al
  conduttore e il conguaglio sono del progetto 3 (affitti lungo li espone
  come obbligazioni di entrata, che chiudono le posizioni).
- **Scadenze**: una partita aperta con scadenza ha il suo promemoria nello
  scadenzario (`scadenze_collegate.apri_o_aggiorna`); pagata o annullata lo
  chiude. Per le partite d'origine MODULO la scadenza la crea la
  contabilità, non il modulo, solo se il modulo non ne ha già una propria
  sullo stesso oggetto (il modulo lo dichiara nel tipo:
  `"scadenza_propria": true`).
- **Permessi**: `contabilita.view/create/edit/delete`; in più una partita con
  beni si vede solo con il `.view` del tipo di ciascun bene (hook
  `object_permissions` come per le relazioni); conti e posizioni li vede chi
  ha `contabilita.view`.

## 3. Interfaccia

- **Menu Contabilità**:
  - *Partite*: elenco filtrabile (aperte, in ritardo, pagate; entrate/uscite;
    bene, soggetto, voce, anno di competenza, origine), "Nuova partita",
    "Registra incasso/pagamento" su una o più partite selezionate.
  - *Conti*: elenco con saldo calcolato (iniziale + movimenti), scheda del
    conto con i movimenti e gli abbinamenti, "Nuovo movimento".
  - *Tra contitolari*: saldi per coppia di soggetti, dettaglio delle
    posizioni, "Registra giroconto".
- **Registra incasso/pagamento** (dialogo unico, usato ovunque): conto, data,
  importo (proposto = residuo delle partite scelte), ripartizione
  sull'elenco delle partite, anteprima delle posizioni che nascono.
- **Scheda del bene**: sezione "Entrate e uscite" tramite il punto di
  estensione `immobile.detail.sections` (esiste già): partite del bene per
  anno, stato, quote.
- **Schede dei moduli**: ogni modulo che espone obbligazioni prevede un
  punto di estensione sulla sua scheda (es. `contratto.detail.sections` in
  affitti lungo, progetto 2); la contabilità ci mette le partite
  dell'oggetto con "Registra incasso". Senza contabilità resta la UI
  semplice del modulo.

## 4. Primo uso del contratto: spese ricorrenti di immobili

Per provare il contratto con un modulo vero già esistente, **immobili espone
le spese ricorrenti** come obbligazioni di uscita (tipo `spesa_ricorrente`,
voce dal tipo di spesa, beni = il bene, titolari = None). Immobili tiene il
suo "pagato" semplice come oggi quando la contabilità manca. Tabelle vuote
in tutti i tenant di collaudo al 2026-12-13.

Affitti lungo userà lo stesso contratto dal progetto 2-3; le vecchie spese e
ripartizioni di affitti lungo spariscono lì.

## 5. Fasi proposte

- **1a — Contratto e partite**: servizio core obbligazioni (manifest,
  avviso, provider, esito, gestore), modulo contabilità con voci, conti,
  partite, quote, movimenti manuali, abbinamenti, scadenze; spese ricorrenti
  di immobili come primo provider; pagine Partite e Conti, sezione sulla
  scheda del bene.
- **1b — Tra contitolari**: posizioni, giroconti, pagina Tra contitolari,
  anteprima delle posizioni nel dialogo di incasso.

## Approcci considerati

| | Strada | Esito |
|---|---|---|
| 1 | La contabilità aggiunge funzioni agli altri moduli: i moduli espongono obbligazioni tramite contratto di piattaforma; la contabilità le riceve e restituisce l'esito | **Scelta** dall'utente: moduli indipendenti, stesso aggancio per affitti lungo, brevi, condominio, immobili, futuri moduli di calcolo (IMU) |
| 2 | I moduli controllano se c'è la contabilità e la chiamano | Scartata: codice "se c'è la contabilità" in ogni modulo, accoppiamento, contro la regola di comunicazione tra moduli del 2026-09-14 |
| — | Registro in immobili (spec 2026-11-12), `registra_calcolato` | Superato: i moduli di calcolo (IMU…) espongono obbligazioni come gli altri |

## Scelte di dettaglio (proposte di Claude, da controllare)

Dal controllo di un revisore, risolte senza cambiare l'impianto:

1. **Quote incomplete**: se `ruoli_alla_data` dà avvisi o nessun titolare,
   la partita nasce comunque con le quote calcolabili e il segno "quote da
   completare" (filtro nell'elenco); non si rifiuta mai un'obbligazione.
   Le posizioni tra soggetti non nascono finché le quote non sommano 1.
2. **Spese ricorrenti di un condominio** (`condominio_id` invece di
   `bene_id`): fuori dal contratto fino al progetto 6; si espongono solo
   quelle su un bene.
3. **Immobili con gestore attivo**: i campi "pagato" delle spese ricorrenti
   diventano di sola lettura (aggiornati da `esito`); la loro `scadenza_id`
   vale come `"scadenza_propria": true`, quindi la contabilità non ne crea
   un'altra.
4. **Transazioni**: `cambiata` ed `esito` sono sincroni nella transazione del
   chiamante; se il modulo destinatario fallisce, fallisce tutta
   l'operazione (stesso DB, nessuna coda). `elenca` restituisce tutte le
   obbligazioni del modulo, comprese le annullate, senza paginazione (volumi
   di un tenant); il riallineamento è idempotente sulla `chiave`.
5. **Pagamenti semplici al riallineamento**: un movimento per obbligazione
   sul conto tecnico, importo = `importo_pagato`, data =
   `data_ultimo_pagamento`; non si crea se la partita ha già abbinamenti
   (nessun doppione ripetendo).
6. **Posizioni**: derivate e salvate per partita; ogni modifica di
   abbinamenti o quote di una partita **ricalcola** le posizioni
   `ABBINAMENTO` di quella partita (cancella e ricrea). `RETTIFICA` è solo
   manuale. Conto con più intestatari: ciascuno ha incassato/pagato per la
   sua frazione del conto. Intestatario senza quota sulla partita: deve
   tutto ai soggetti con quota (o gli è dovuto tutto, per le uscite).
7. **Permessi**: una partita si vede solo con il `.view` del tipo di **ogni**
   suo bene (fail closed, come per scrivere sui raggruppamenti); totali e
   saldi contano solo le partite visibili.
8. **Importi**: solo EUR; importi di partite e abbinamenti mai negativi;
   rimborsi e note di credito = partita di direzione opposta; il segno sta
   solo nei movimenti.
9. **Disattivazione e riattivazione del gestore**: alla riattivazione
   prevale la contabilità; un pagamento semplice registrato dal modulo nel
   frattempo diventa un movimento sul conto tecnico, e se contrasta con
   abbinamenti esistenti si segnala senza toccare nulla.

## Lasciato a chi costruisce

- Meccanismo interno dell'inoltro (registro in memoria + controllo dei moduli
  attivi per tenant, oppure tabella degli abbonamenti); deve funzionare dentro
  la transazione del chiamante e non fare commit.
- Nome e posizione del conto tecnico, testi dell'interfaccia (con
  `revisione-ux`), paginazione, ordinamenti.
- Dati di esempio della contabilità (conto `CONT-ESEMPIO`, una partita
  manuale, un movimento, un giroconto) creati dal modulo stesso.
