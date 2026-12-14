# Modulo Contabilità — documento tecnico-funzionale

Stato al 2026-12-14 (fase 1a). Descrive **com'è il modulo oggi**. Progetto:
`docs/superpowers/specs/2026-12-13-contabilita-design.md`; mappa dei moduli
economici: `2026-12-13-architettura-economica-design.md`; piano eseguito:
`docs/superpowers/plans/2026-12-14-contabilita-fase1a.md`.

Regola: chi modifica il comportamento del modulo aggiorna questo documento
nello stesso commit.

- Codice: `backend/modules/contabilita/`, `frontend/src/modules/contabilita/`
- Dipende da: `anagrafica_italiana`, `immobili`. Nessun modulo dipende da lui.
- Tabelle di tenant `cont_*`, migrazioni in `alembic_version_cont`.
- Permessi: `contabilita.view`, `.create`, `.edit`, `.delete`.

## 1. A cosa serve

Sapere, bene per bene e persona per persona, cosa c'è da incassare e da
pagare, cosa è stato incassato e pagato e su quale conto.

**È facoltativo.** Gli altri moduli funzionano anche senza: tengono un loro
"pagato" semplice. Se la contabilità è attiva nel tenant, diventa il
**gestore** delle obbligazioni economiche dei moduli (contratto del core,
`docs/piattaforma.md` §8 bis): il pagamento si registra solo qui e il modulo
lo mostra in sola lettura.

## 2. Entità

| Entità | Tabella | Note |
|---|---|---|
| Voce | `cont_voci` | Catalogo: codice, nome, COSTO/RICAVO, natura, modulo che la dichiara. Voci di base + `voci_economiche` dei manifest dei moduli attivi (`post_sync`, installazione). Una voce non più dichiarata si disattiva, non si cancella. |
| Conto | `cont_conti`, `cont_conti_intestatari` | Banca, contanti, carta, altro; IBAN controllato nel formato; intestatari con quota esatta (vuote = parti uguali, altrimenti devono sommare 1). Saldo = saldo iniziale + movimenti dalla data del saldo iniziale. Si elimina solo senza movimenti (409, "archivialo"). |
| Partita | `cont_partite`, `cont_partite_beni`, `cont_partite_quote` | Somma attesa da incassare (ENTRATA) o pagare (USCITA): voce, importo ≥ 0, scadenza, competenza, controparte, zero o più beni con il loro importo (devono sommare l'importo), quote per soggetto. Origine MANUALE o MODULO (`chiave_origine` = `<modulo>:<tipo>:<id>`, unica). |
| Movimento | `cont_movimenti` | Denaro entrato (+) o uscito (−) da un conto; solo qui l'importo ha segno. |
| Abbinamento | `cont_abbinamenti` | Parte di un movimento che paga una partita (un movimento su più partite, una partita su più movimenti). |

## 3. Regole

- **Stato della partita** dagli abbinamenti: niente → APERTA, in parte →
  PARZIALE, tutto → PAGATA; ANNULLATA se annullata. "In ritardo" è una vista
  (aperta o parziale con scadenza passata). Una partita con importo 0 e niente
  pagato resta APERTA.
- **Abbinamenti**: mai oltre quanto resta della partita né oltre la parte non
  abbinata del movimento (400, nessun movimento creato); un movimento non può
  incassare e pagare insieme; senza partite va indicato se è un incasso o un
  pagamento. Eliminare un movimento riapre le partite che pagava.
- **Quote** (frazioni esatte, importi al centesimo con il resto sulla quota
  maggiore): date a mano (devono sommare 1, non si ricalcolano più), date dal
  modulo (`titolari`), oppure calcolate dalla natura della voce e dai ruoli di
  ogni bene alla data di inizio competenza (o di scadenza), pesate per
  l'importo del bene:

  | Natura | Chi |
  |---|---|
  | IMPOSTA_BENE, RICAVO_GODIMENTO | titolari del godimento (usufruttuario o proprietari) |
  | ORDINARIA, PICCOLA_MANUTENZIONE | conduttori se il bene è condotto, altrimenti titolari |
  | STRAORDINARIA | proprietari se c'è usufrutto (uso, abitazione), altrimenti titolari |
  | IMPOSTA_SOGGETTO, ALTRO | a mano |

  Se un bene ha avvisi sui ruoli, nessun soggetto, una quota sconosciuta o la
  somma non fa 1, la partita nasce lo stesso con "quote da completare".
- **Scadenze**: una partita aperta con scadenza ha il suo promemoria nello
  scadenzario (`entity_type` PARTITA); pagata lo completa, annullata lo
  cancella. Le partite di un modulo che ha già il suo promemoria
  (`scadenza_propria`) non ne creano un altro.
- **Visibilità**: una partita con beni si vede solo con il `.view` del tipo di
  **ogni** bene (`immobile.view` per le unità, `terreno.view` per i terreni);
  i totali contano solo le partite visibili. Non si crea una partita su un
  bene che non si vede (403); non si registra un movimento su una partita
  non visibile né si elimina un movimento che la paga (404); nell'elenco dei
  movimenti un abbinamento su una partita non visibile mostra solo l'importo, e
  di quel movimento si nascondono descrizione, controparte e note.
  Conti e movimenti si vedono con `contabilita.view`.
- **Eliminare un bene**: immobili cancella prima le sue spese ricorrenti
  passando dal gestore, così le loro partite non pagate vengono tolte; restano a bloccare (409) solo le partite con incassi o
  pagamenti e quelle inserite a mano (vincolo sul database).

## 4. Gestore delle obbligazioni dei moduli

`contabilita.integrazione:ricevi` è il gestore dichiarato nel manifest.

- Ogni avviso (`obbligazioni.cambiata`) rilegge l'obbligazione dal modulo e
  la confronta **sui dati** con la partita (niente numero di versione):
  uguali → niente; partita libera (nessun abbinamento, mai modificata a mano)
  → aggiornata; altrimenti **non si sovrascrive nulla**: l'importo nuovo resta
  in `differenza_origine`, gli altri dati diversi (beni, date, descrizione,
  quote) accendono `dati_origine_diversi` (migrazione `2026121403`), e tutto
  si applica con **Accetta** (409 se il nuovo importo è minore del già
  pagato). Se il modulo torna ai dati della partita, i segnali si spengono.
  Le voci sconosciute diventano ALTRO_COSTO / ALTRO_RICAVO.
- Obbligazione annullata: la partita senza abbinamenti viene tolta (il suo
  promemoria cancellato), così non trattiene il bene e non diventa visibile a
  chi non vede i suoi beni; con abbinamenti resta e riceve la nota "Annullata dal modulo:
  verificare" (una volta). Una partita di modulo annullata a mano resta
  annullata (il modulo non la aggiorna più).
- Ogni cambio di stato (e ogni ricalcolo di una partita parziale) torna al
  modulo con `obbligazioni.esito`.
- **Riallinea** (all'installazione del modulo e dal pulsante "Aggiorna dai
  moduli" in Partite, `contabilita.edit`): crea o aggiorna le partite di tutte
  le obbligazioni dei moduli attivi, toglie (o segnala, se pagate) quelle la cui obbligazione non
  esiste più (cancellata mentre la contabilità era spenta); i pagamenti semplici già segnati nei moduli diventano
  movimenti sul conto tecnico **"Pagamenti registrati prima della
  contabilità"** (da riassegnare a mano); se la partita ha già abbinamenti di
  importo diverso la chiave finisce tra i conflitti e non si tocca nulla; se
  il modulo crede non pagata una partita pagata, riceve di nuovo l'esito
  (prevale la contabilità). Ripeterlo non crea doppioni.

## 5. Interfaccia

- **Partite** (`/contabilita/partite`): filtri (stato, entrate/uscite, anno di
  competenza, solo in ritardo, quote da completare; `?bene_id=` dalla scheda
  del bene), totali da incassare e da pagare, segnali "In ritardo", "Quote da
  completare", differenze dal modulo di origine con "Accetta", "Nuova
  partita", "Registra incasso/pagamento" sulle partite scelte (stessa
  direzione), "Aggiorna dai moduli". Stati a video: Da saldare, Saldata in
  parte, Saldata, Annullata. Su telefono le righe diventano schede.
- **Conti** (`/contabilita/conti`) e scheda del conto: saldo, intestatari,
  movimenti con le partite che pagano, eliminazione di un movimento.
- **Registra incasso/pagamento**: dialogo unico (conto, data, importo
  proposto = somma di quanto resta, ripartizione per partita, errori del
  server nel dialogo, avviso dell'importo non abbinato; il conto tecnico non
  è proposto). Date sempre come giorni locali (`YYYY-MM-DD`).
- **Scheda del bene**: sezione "Entrate e uscite" (punto di estensione
  `immobile.detail.sections`, registrato dal manifest locale) con le partite
  del bene per anno; non compare se il modulo non è attivo nel tenant (403)
  o il bene non è visibile (404); gli altri errori si vedono con "Riprova".
- Nell'interfaccia si dice partita, conto, incasso, pagamento, quote; mai
  "obbligazione".

## 6. Dati di esempio

Con `seed_test_data`: conto "CONT-ESEMPIO Conto corrente" di un soggetto di
esempio, unità `CONT-ESEMPIO-U1`, partita di canone 500 € incassata per
300 € (PARZIALE). Idempotente.

## 7. Limiti e attività note

- Fase 1b non ancora fatta: posizioni tra contitolari e giroconti, pagina "Tra
  contitolari", anteprima delle posizioni nel dialogo di incasso.
- Niente import di estratti conto né riconciliazione (progetto 5).
- Le quote a mano si danno solo dall'API (`quote` nella partita); il modulo
  non ha ancora la loro modifica nell'interfaccia.
- Modifica e annullamento di una partita esistono nell'API, non ancora
  nell'interfaccia.
- Unico modulo collegato oggi: le spese ricorrenti di immobili su un bene
  (quelle di condominio aspettano il modulo condominio).
