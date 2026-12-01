# Import visure: diritti superati, terreni, ruralità — piano (fase 5 dei beni, anticipata alla 4c)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Stato:** approvato il 2026-12-01, esecuzione in sessione con una revisione Sonnet per rilascio. La parte A (formato compatto, controllo dei totali) è un rilascio a sé, precedente.

**Goal:** importare un fondo intero da una visura (D/10 e terreni coi loro intestatari) e mantenere corretti i diritti quando si caricano visure di date diverse, in qualunque ordine.

**Architecture:** si estende il flusso attuale (`parse_visura` → `build_proposal` → revisione → `merge_client_choices` → `apply_proposal`), senza un secondo flusso. I terreni sono una seconda lista di beni in `VisuraParsed` e nella proposta; diritti, documento e ricerca del bene diventano comuni a unità e terreni. Nessuna tabella nuova e nessuna migrazione di schema.

**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL, React + Vite, pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-10-beni-catastali-design.md` ("Import visure", "Relazione unica", fase 5) e `2026-10-30-import-visure-catastali-design.md`. Selettore unico e "applica a tutti" (vecchia 4c) diventano la fase successiva: aggiornare "Piano a fasi" nel primo commit della 4c-1.

## Rilasci

| Rilascio | Contenuto | Perché da solo |
|---|---|---|
| **4c-1** | Diritti: ordine delle visure, chiusura proposta, più righe dello stesso soggetto, persona senza CF | Corregge un errore sui dati reali che si stanno per caricare; non dipende dai terreni |
| **4c-2** | Terreni: lettura compatta, porzioni, proposta, scrittura, interfaccia | È la parte grande; usa i diritti della 4c-1 |
| **4c-3** | Ruralità dalla visura e proposta `FABBRICATO_SU_PARTICELLA` | Dipende dai terreni già presenti; piccola |

**Consiglio di caricamento finché la 4c-1 non è rilasciata:** caricare per Bologna solo la visura più recente, non quella del 2017.

## Cosa si è verificato

- **Ordine di caricamento** (simulato, transazione annullata). Vecchia poi nuova: l'import avvisa ("presente a sistema ma non in visura") ma il vecchio usufrutto resta aperto. Nuova poi vecchia: i campi catastali sono deselezionati, il **vecchio usufrutto invece è selezionato e viene creato**. Gli avvisi quindi ci sono, ma non impediscono i due usufrutti 1/1.
- **Stesso soggetto, stesso diritto su due righe** (es. 1/2 + 1/2 per titoli diversi): oggi la seconda riga viene scartata in silenzio in scrittura (`apply_proposal`, controllo `esistenti`). La spec vuole una sola relazione con la quota totale.
- **Proprietario senza CF** (caso di Bologna): il proprietario senza CF è davvero un ente pubblico, quindi la proposta è giusta. Il difetto resta per una persona senza CF: la visura ne porta la nascita, un ente no.
- **Date**: il titolo si legge solo nei formati con la causale (colonna destra dell'analitica, riga "DATI DERIVANTI DA"). Il formato compatto non ha date. La data della voltura non è quella dell'atto.
- **Forlì**: le somme dei redditi e delle superfici dei 22 terreni coincidono coi due totali parziali e col totale generale, porzioni AA/AB comprese: gli stessi controlli della parte A valgono per i terreni. La particella del D/10 non è tra i 22 terreni (al catasto terreni è ente urbano).
- **Collaudo**: in `tenant_produzione` 0 beni e 0 relazioni al 2026-12-01; i comuni in `public` sono 84, senza codice catastale e senza Castiglione della Pescaia né Pré-Saint-Didier: l'abbinamento oggi è per nome e l'import avvisa "comune non trovato".

### Ruralità (Archivio Fiscale)

- [Circ. AdE 7/E del 17/3/2022](https://docsgpt.ilz.it/docs/agenzia-entrate/circolari/files/2022/2022-03-17_Circolare_7_Modalita_e_termini_per_la_rettifica_della_rendita_catastale_proposta_e_relative_annotazioni_negli_atti_del_catasto_-_eff__4b33fac6ba.pdf): le annotazioni distinguono "Richiesta ruralità – …" (**nessuna valutazione ancora fatta**), "… – ruralità accertata" e "… – richiesta di ruralità respinta".
- [DM 26/7/2012](https://docsgpt.ilz.it/docs/normativa/decreto/files/2012/2012-07-26_Min._Economia_e_Finanze_Individuazione_delle_modalita_di_inserimento_negli_atti_catastali_della_sussistenza_del_requisito_della_ruralita__d6d87d2085.html): l'annotazione serve solo ai fabbricati **diversi** dai D/10 (art. 1 c. 2); gli atti menzionano l'avvenuta presentazione della domanda (art. 5 c. 1); il mancato riconoscimento è un provvedimento motivato, annotato (art. 5 c. 2). Lo stesso decreto fa produrre effetti a domanda e annotazione, salvo quel diniego.
- [CTR Friuli-Venezia Giulia 319/2015](https://docsgpt.ilz.it/docs/giurisprudenza/sentenza/files/2015/2015-08-25_Sentenza_319_Comm._Trib._Reg._Friuli_Venezia_Giulia_Testo_non_disponibile__403c78f01c.pdf): "Dichiarata sussistenza… con domanda" attesta solo che il contribuente l'ha dichiarata. [Cass. 13619/2023](https://docsgpt.ilz.it/docs/giurisprudenza/ordinanza/files/2023/2023-05-17_Ordinanza_13619_Corte_di_Cassazione_Rimborso_ICI_-_Esenzione_-_Ruralita_fabbricato__387471fd29.html) (ICI): conta il classamento A/6 o D/10. Per l'IMU la [Circ. MEF 3/DF/2012](https://docsgpt.ilz.it/docs/ministero-finanze/circolari/files/2012/2012-05-18_Circolare_3_Imposta_municipale_propria_IMU._Anticipazione_sperimentale._Art._13_del_D.L._6_dicembre_2011_n._201_convertito_dalla_leg__b47327e642.pdf) ammette la strumentalità anche fuori da D/10.

**Regola:** la "richiesta" si registra e si mostra, ma non valorizza `ruralita`. Vale il caso di prova: su un **D/10** il campo resta vuoto comunque, perché è già rurale per categoria; "classamento e rendita validati" senza "ruralità accertata" riguarda la rendita. La valutazione fiscale resta al professionista.

## Global Constraints

- PDF reali di `docs/visure` mai committati né nei test; fixture inventate con lo stesso impaginato (`tests/fixtures/visure/*.txt`, lette con `parse_testo`). Mai `git add docs`: solo percorsi singoli.
- Nessuna scrittura diretta su `tenant_produzione`; conteggi riletti prima di ogni rilascio. Sottoagenti solo Sonnet o Haiku.
- Nulla si chiude, si crea o si collega senza una riga selezionabile nella revisione; i valori vengono sempre dal PDF riletto lato server, dal client solo selezioni e campi modificabili.
- Una chiusura richiede una **data**; nessuna data inventata. `data_fine` non può superare la data della visura.
- Quote come scritte in visura, mai ridotte; confronti e somme con `Fraction`.
- Solo relazioni della famiglia `diritti_reali` proprie del bene: mai godimenti, incarichi, relazioni ereditate da un ramo.
- Chiave del bene: comune + sezione + foglio + particella + denominatore + subalterno, zeri iniziali ignorati; comune per `comune_codice` quando entrambi l'hanno, altrimenti per nome normalizzato. Sezione confrontata solo se valorizzata da entrambe le parti. Unità e terreno con la stessa chiave sono **due beni distinti** (il D/10 e la sua particella).
- Permessi: per scrivere diritti o terreni valgono anche quelli del bene (`immobile.create/edit`, `terreno.create/edit`), oggi non richiesti dall'import. Sui documenti resta il limite della issue #3. Codice in inglese, testi a video in italiano. Documentazione nello stesso commit.

## Review Focus

1. Visura vecchia ricaricata dopo la nuova → nessun diritto riaperto o creato aperto (Task 1).
2. Visura nuova in cui un soggetto passa da nuda a piena proprietà → chiusura della nuda e creazione della piena insieme, o nessuna delle due (Task 2).
3. Diritto inserito a mano con `data_inizio` successiva alla visura → nessuna proposta di chiusura, solo avviso (Task 2).
4. Terreno già creato a mano con particella "0025" e superficie diversa → aggiornato, non duplicato (Task 5).
5. Stesso foglio e particella in due sezioni o due comuni → beni diversi (Task 5).

---

## 4c-1 — Diritti

### Task 1: Diritti e ordine delle visure

**Files:** Modify `services/visura_import_service.py`, `schemas/visura_import.py`; Test `tests/integration/test_modules/test_immobili/test_visura_diritti.py` (nuovo), `tests/unit/test_modules/test_immobili_visura/`.

**Interfaces:** Produces `DirittoProposta.data_fine: Optional[date]` (modificabile) e `superato: bool`; `_unisci_intestati(intestati) -> List[IntestatoParsed]`; `_data_visura_corrente(db, bene_id)` per qualunque bene.

- [ ] Test che falliscono:
  - `test_visura_vecchia_dopo_la_nuova`: i diritti della vecchia assenti a sistema hanno `superato=True`, `selezionato=False`; applicando senza toccare nulla resta un solo usufrutto aperto.
  - `test_diritto_superato_come_storico`: selezionandolo con `data_fine` nasce una relazione chiusa; senza `data_fine` → 422 "Indica la data di fine del diritto superato".
  - `test_visura_vecchia_non_avvisa_sui_diritti_nuovi`: i diritti più recenti non danno l'avviso "presente a sistema ma non in visura".
  - `test_stesso_soggetto_due_righe`: 1/2 + 1/4 di proprietà → una riga 3/4, testi di entrambe in `note`; denominatori uguali sommati sul denominatore comune, altrimenti sul minimo comune multiplo.
  - `test_persona_senza_cf`: con data di nascita → `PERSONA_FISICA`, abbinata per cognome + nome + data di nascita (più candidati → avviso, azione "crea" deselezionata); senza nascita → ente come oggi.
- [ ] Eseguirli (FAIL), implementare, PASS, `./run_tests.sh module immobili`; documentare in `docs/modules/immobili.md` §4.1; commit `feat(immobili): visura rights respect the age of the visura`.

### Task 2: Chiusura proposta dei diritti superati

**Files:** come Task 1; `services/visura/models.py`, `parser_analitica.py`, `parser_sintetica.py`, `parser_immobile.py`.

**Interfaces:** Produces `IntestatoParsed.atto_data: Optional[date]`, `atto_testo: Optional[str]`; `ChiusuraProposta(relazione_id, nominativo, tipo, quota, data_fine: Optional[date], motivo: "assente" | "quota_cambiata", selezionato: bool)` in `UnitaProposta.chiusure`; `ImportResult.diritti_chiusi`.

- [ ] Test che falliscono:
  - `test_atto_letto`: analitica → data dell'atto citato da "(deriva dall'atto N)"; sintetica e tabellare → "DATI DERIVANTI DA … del gg/mm/aaaa"; compatta → `None`.
  - `test_visura_nuova_propone_chiusura`: usufrutto a sistema assente dalla visura → una `ChiusuraProposta`, `data_fine` = data dell'atto del nuovo diritto dello stesso tipo, selezionata se la data c'è, altrimenti deselezionata e con data da scrivere.
  - `test_chiusura_senza_data` → 422 "Indica la data di fine per …"; `test_data_fine_dopo_la_visura` → 422.
  - `test_quota_cambiata`: motivo `quota_cambiata`, chiusura + nuova relazione selezionate o deselezionate insieme (la chiave dei duplicati del core rifiuta le due aperte).
  - `test_consolidamento_nuda_in_piena` (Review Focus 2) e `test_diritto_manuale_piu_recente` (Review Focus 3).
  - `test_chiusura_prima_della_creazione`: la chiusura si esegue prima della creazione; un errore annulla tutto.
  - `test_chiusura_cambiata_dopo_anteprima`: relazione già chiusa o modificata → `STALE_MSG`.
  - `test_permessi_chiusura`: senza `immobile.edit` → 403.
- [ ] Implementare con `RelazioneService.aggiorna(relazione_id, data_fine=…)`; docs; commit `feat(immobili): propose closing rights superseded by a newer visura`.

### Task 3: Interfaccia dei diritti

**Files:** `frontend/src/modules/immobili/components/ImportVisura/ImportVisuraModal.jsx` e `.test.jsx`, CSS.

- [ ] Test Vitest: blocco "Diritti da chiudere" con casella e data; "Importa" disabilitato se una chiusura selezionata non ha data; diritti superati deselezionati con l'etichetta "superato dalla visura del …"; esito con "Diritti chiusi: N".
- [ ] Implementare con `Button` e campi del design system; `revisione-ux`, revisione, `verifica-test`, rilascio 4c-1.

## 4c-2 — Terreni

### Task 4: Lettura dei terreni (compatta)

**Files:** Create `services/visura/parser_terreni.py`; Modify `models.py`, `impaginazione_compatta.py`, `parser_analitica.py`, `totali.py`; Test `test_visura_terreni.py` e `tests/fixtures/visure/compatta_fondo.txt` (inventata: particella intera, divisa in AA/AB, con qualità su due righe, senza deduzioni, con lire).

**Interfaces:** Produces `PorzioneParsed(porzione, qualita, classe, superficie_mq: int, reddito_dominicale: Decimal, reddito_agrario: Decimal, deduzioni)`; `TerrenoParsed(comune, codice_catastale_comune, provincia, sezione, foglio, particella, denominatore, subalterno, partita, porzioni, intestati)`; `VisuraParsed.terreni: List[TerrenoParsed]` (`terreni_count` resta il numero di blocchi trovati).

- [ ] Test che falliscono: particella intera (`porzione None`, qualità "SEMINATIVO", classe "3"; classe "U" ammessa); AA/AB con "BOSCO CEDUO" e "PASCOLO" distinti per colonna; deduzioni `AFb) CF3c) AMd)` → `"AF, AM, CF3"` (lettera di nota tolta, ordinate: l'ordine in visura varia); importi in lire ignorati; particella "30/2" → denominatore "2"; redditi e superficie di AA+AB diversi dal totale della particella → terreno non interpretabile; intestati diversi per gruppi di terreni; totali di redditi e superficie per il totale generale; pagina che taglia un blocco; due colonne con terreni → contati, avviso, nessun terreno importato (nessun campione).
- [ ] Le colonne delle porzioni si ricavano dalle posizioni della riga "Porzione", quindi i blocchi dei terreni si leggono dal testo **prima** della compressione degli spazi. Un terreno illeggibile non blocca i fabbricati: avviso col numero e nessun import dei terreni di quella visura (tutti o nessuno). Visura di soli terreni → ora si importa.
- [ ] Commit `feat(immobili): read land parcels from compact visure`.

### Task 5: Proposta e scrittura dei terreni

**Files:** `visura_import_service.py` (diviso: `visura_import_comune.py` per soggetti, diritti, documento, chiave; `visura_import_terreni.py`), `codice_generator_service.py`, `variazioni_catastali.py`, `schemas/visura_import.py`, `routes/visura_import.py`; Test `test_visura_import_terreni.py`.

**Interfaces:** Produces `TerrenoProposta` (come `UnitaProposta` senza tipo/categoria, con `porzioni`, `diritti`, `chiusure`, `modifiche`), `VisuraProposta.terreni`, `ImportResult.terreni_creati`, `terreni_aggiornati`; `chiave_bene(tipo_bene, …) -> tuple`.

- [ ] Test che falliscono: fondo completo (1 D/10 e 22 terreni, due gruppi di intestati, un ente tra gli intestati con P.IVA = CF) → conteggi, diritti, documento su ogni bene; reimport → nessuna modifica; terreno esistente scritto "0025" (Review Focus 4); sezioni e comuni diversi (Review Focus 5); unità e terreno con la stessa chiave non si confondono; porzioni cambiate = una sola modifica "porzioni", sostituite in blocco con variazione della superficie; visura vecchia → modifiche deselezionate; codici unici tra **tutti** i beni (generatore su `Bene`, chiude il limite FC00003 di `immobili.md` §5); `comune_codice` scritto anche sulle unità nuove; campi dell'utente (tipologia, edificabile, esente IMU, servitù, nome, note) mai toccati; rollback con file cancellati; 403 senza `terreno.create/edit`, e con soli fabbricati selezionati non servono.
- [ ] Un solo file fisico per bene come oggi (23 copie per Forlì: accettato, PDF da 100 KB). Niente N+1: beni esistenti e diritti caricati in una query ciascuno.
- [ ] `docs/modules/immobili.md` §4.1 e §5; commit `feat(immobili): import land parcels from visure`.

### Task 6: Interfaccia dei terreni e rilascio

- [ ] Vitest: sezioni "Terreni da aggiungere/aggiornare" con riga compatta (foglio/particella, qualità, superficie in ha/a/ca, redditi), "Seleziona tutti", intestatari del gruppo mostrati una volta; esito coi conteggi. Stessa modale raggiungibile anche da `/terreni`.
- [ ] Simulazione del fondo reale con transazione annullata (solo conteggi nel resoconto) e sulla replica; `revisione-ux`, revisione, `verifica-test`, rilascio 4c-2.

## 4c-3 — Ruralità e fabbricato su particella

### Task 7: Annotazione di ruralità

**Interfaces:** `FabbricatoParsed.annotazione_ruralita: Optional[Literal["ACCERTATA", "RICHIESTA", "RESPINTA"]]`, `annotazione_testo: Optional[str]`; modifica `ruralita` in `UnitaProposta.modifiche`.

| Annotazione | Unità non D/10 | D/10 |
|---|---|---|
| "ruralità accertata" | propone `ABITATIVA` (gruppo A, tranne A/10) o `STRUMENTALE`, modificabile | nessun campo: già rurale |
| "Richiesta ruralità…", "Dichiarata sussistenza… con domanda" | nessun valore; avviso col testo e "non prova il requisito" | solo testo nelle note |
| "richiesta di ruralità respinta" | se `ruralita` è valorizzata propone di svuotarla, deselezionata; avviso | avviso: classamento da verificare |
| testo con "ruralità" non riconosciuto | nessun valore; avviso col testo | idem |

- [ ] Un test per cella, più: annotazione nei quattro formati (compatta sulla riga del classamento, analitica a destra, sintetica e tabellare in "Annotazione"); testo nel blocco "Dati catastali" delle note; visura vecchia deselezionata; valore messo a mano mai sovrascritto senza selezione.
- [ ] Commit `feat(immobili): read the rurality annotation from visure`.

### Task 8: Proposta `FABBRICATO_SU_PARTICELLA` e rilascio

**Interfaces:** `FabbricatoParsed.particelle_terreni: List[Tuple[codice_comune, foglio, particella]]`; `VisuraProposta.collegamenti: List[CollegamentoProposta(key, unita_key, terreno_id | terreno_key, selezionato)]`.

- [ ] Test: particella corrispondente già presente o creata nella stessa visura → proposta selezionata e creata con `crea_collegamento` (senza data d'inizio: la visura non la dà); assente → avviso "particella F/P (ente urbano o non importata) non presente", nessun terreno inventato; collegamento già aperto → nulla; terreno deselezionato → collegamento deselezionato; più particelle → più righe; formati senza "Particelle corrispondenti" → nessuna proposta.
- [ ] Interfaccia, docs, revisioni, `verifica-test`, rilascio 4c-3.

## Fuori dal piano

Creazione automatica del raggruppamento `FONDO`; lettura dei terreni in sintetica e analitica a due colonne (nessun campione); date d'inizio retroattive sui diritti già presenti; issue #2, #3, #7.

## Decisioni per l'utente

1. **Enti urbani** (la particella del D/10) — **deciso 2026-12-01: non si creano** (opzione A, avviso in import). Motivo: non crearli come terreni, sono il sedime del fabbricato, senza redditi né intestati. Conseguenza: per il fondo il collegamento `FABBRICATO_SU_PARTICELLA` non viene proposto finché la particella non esiste come terreno.
2. **Visure del fondo del 2016** — **deciso 2026-12-01: non si leggono**. Motivo: non leggerle (situazione superata, due su tre senza intestati), con errore chiaro. Conseguenza: i diritti superati non entrano nello storico; si possono registrare a mano.
