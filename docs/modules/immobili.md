# Modulo Immobili — documento tecnico-funzionale

Stato al 2026-11-13. Descrive **com'è il modulo oggi**: requisiti, regole di
dominio, funzioni e limiti. Per la piattaforma (tenant, permessi, documenti,
relazioni, lettura automatica) vedi `docs/piattaforma.md`. L'analisi
funzionale originale è in `backend/modules/immobili/Gestione immobiliare.md`
(gennaio 2026, in parte superata da questo documento).

Regola: chi modifica il comportamento del modulo aggiorna questo documento
nello stesso commit.

- Codice: `backend/modules/immobili/`, `frontend/src/modules/immobili/`
- Dipende da: `anagrafica_italiana`. Ne dipendono: `affitti_lungo`, `contabilita`.
- Permessi (`risorsa.azione`): `immobile`, `condominio`, `terreno`,
  `certificato_energetico`, `spesa_ricorrente`, con azioni
  view/create/edit/delete. I permessi `proprietario.*` e `conduttore.*` non
  esistono più (dalla fase 3 dei beni, migrazione core `2026112503`): proprietari
  e conduttori sono relazioni sul bene e si vedono con il permesso del bene
  (`immobile.*` per le unità, `terreno.*` per i terreni) più `soggetto.view`
  per i nomi, `soggetto.edit` per modificarle.

## 1. Regole di dominio (dall'utente)

- Un immobile può essere in piena proprietà o in comproprietà per quote.
- Molti immobili fanno parte di complessi, palazzine o condomini.
- **Proprietario**: chi ha un diritto reale (proprietà, quota, usufrutto…).
- **Conduttore**: chi occupa o usa l'immobile, **indipendentemente** da un
  contratto di locazione (comodato, usufrutto, proprietario che ci abita).
  Il modulo affitti gestisce solo la parte contrattuale.
- Proprietario e conduttore possono coincidere ma si registrano come ruoli
  distinti; un soggetto può avere ruoli diversi su immobili diversi.
- Spese ordinarie → conduttore; straordinarie o legate alla proprietà →
  proprietario, che resta comunque responsabile in solido.
- Utenze centralizzate (contratto del condominio) si tracciano sul
  condominio, non sull'unità.
- **I dati dell'immobile sono l'aggregazione dei campi dei suoi documenti**
  (es. la classe energetica è dell'APE in vigore).

## 2. Entità e funzioni

**Bene catastale** (`immo_beni`, dal 2026-11-12): la parte comune di unità e
terreni — codice, comune (e codice catastale), provincia, indirizzo, CAP,
sezione, foglio, particella, denominatore, subalterno, partita, descrizione,
note, attivo — con `tipo_bene` `UNITA` o `TERRENO`. L'unità immobiliare è una
specializzazione con **lo stesso id** del bene (`immo_unita_immobiliari.id`
→ `immo_beni.id`, ereditarietà a tabelle collegate); `citta` dell'unità è il
`comune` del bene. Diritti, assegnazioni dei conduttori, variazioni
catastali e spese ricorrenti puntano al bene (`bene_id`); certificati
energetici, millesimi, affitti brevi e contratti restano sull'unità. I
documenti `IMMOBILE` usano l'id del bene.

Dal 2026-11-13 (fase 2a, migrazione `2026111301_terreni_beni`) anche il
**terreno** è un bene (`tipo_bene = TERRENO`, `immo_terreni.id` →
`immo_beni.id`): ha diritti, conduttori, documenti, variazioni, spese e
scadenze come l'unità. Il **codice è unico tra tutti i beni**: un codice già
usato da un'unità o da un terreno dà 400 "Codice 'X' già usato da un altro
bene". Spec `2026-11-10-beni-catastali-design.md`.

| Area | Cosa fa | API (`/api/v1/…`) |
|---|---|---|
| Beni | Elenco comune di unità e terreni (`tipo_bene`, ricerca `q` su codice, indirizzo, comune o "foglio/particella" come `40/154`, zeri iniziali ignorati; `attivo`), dettaglio, variazioni catastali `GET /beni/{id}/variazioni-catastali`. Le unità si vedono con `immobile.view`, i terreni con `terreno.view` (un bene di un tipo non visibile è un 404). **Scheda** `/beni/:id` per entrambi; `/unita-immobiliari/:id` e `/terreni/:id` vi rimandano. | `beni` |
| Selettore unico | Dal 2026-12-12 (fase 5a): un solo componente `SelettoreBeni` (`components/Selettore/`, esportato da `modules/immobili`) per scegliere beni e/o raggruppamenti, con ricerca paginata. `GET /beni/cerca?q=&cosa=beni\|rami\|tutti&tipo_bene=&escludi_ramo=&solo_attivi=&offset=&limit=` (limit massimo 100) restituisce `{voci, totale, altri}`; ogni voce ha `genere` (`BENE`/`RAGGRUPPAMENTO`), `id`, `tipo_bene` o `tipo_raggruppamento`, `codice`, `etichetta` (bene: `codice · descrizione o indirizzo`; raggruppamento: nome) e `percorso` (nomi dalla radice separati da ` › `). Prima i raggruppamenti per percorso, poi i beni per codice; la paginazione è sull'elenco unito. I beni si filtrano come in `GET /beni` e per i tipi visibili (403 se nessuno); i raggruppamenti per nome, solo attivi, con uno dei due `.view`; `escludi_ramo` toglie anche quelli sotto. Lo usano il form "Collega" (solo beni del tipo giusto, senza il bene stesso), lo spostamento in un raggruppamento (bene o raggruppamento: solo raggruppamenti, prima pagina subito visibile, "Nessun raggruppamento" come prima voce) e il caricamento documenti (solo unità, con le proposte dell'abbinamento come suggerimenti; l'analisi porta ora l'unità scelta in `unita`). In costi/ricavi e contratti si sceglieranno solo beni (`cosa="beni"`). | `GET /beni/cerca` |
| Applica a tutti | Dal 2026-12-12 (fase 5b, `services/applica_a_tutti.py`): dalla scheda del raggruppamento, "Applica un diritto a tutti i beni" crea lo stesso diritto reale (famiglia `diritti_reali`: soggetto, tipo, quota, date, note) su ogni bene sotto il raggruppamento, sotto-raggruppamenti archiviati compresi. Prima l'anteprima: per ogni bene "si crea" o "si salta" col motivo, nell'ordine: **non attivo**; il soggetto **ha già quel diritto** in un periodo che si sovrappone (estremi vuoti = illimitati); le quote dello stesso tipo valide alla data di inizio (oggi se manca) più la nuova **supererebbero l'intero** (frazioni esatte, es. 7/6; tipi diversi non si sommano, issue #1). La conferma manda gli id visti (`beni_attesi`): se i beni da creare sono cambiati → 409 "I beni del raggruppamento sono cambiati: rifai l'anteprima" e il form rifà l'anteprima; nessun bene → 400 "Nessun bene a cui applicare il diritto"; un errore su un bene → 400 col codice del bene e nulla creato. Cambiare un campo annulla l'anteprima. Permessi: `immobile.edit` o `terreno.edit` + `soggetto.view`/`soggetto.edit` + il `.edit` di ogni tipo di bene contenuto (come le relazioni del raggruppamento). Le relazioni create sono normali relazioni dei beni (`entity_type` IMMOBILE), senza legame col raggruppamento. Regole rivedibili dopo l'uso (decisioni del 2026-12-12). | `POST /raggruppamenti/{id}/applica-diritto/anteprima`, `POST /raggruppamenti/{id}/applica-diritto` |
| Beni collegati | `immo_beni_collegamenti` (dal 2026-11-25, migrazione `2026111401_collegamenti_beni`): principale → collegato, con tipo, periodo (`data_inizio`, `data_fine`: chiuso = con data di fine) e note. Tipi: **PERTINENZA** abitazione (categoria A tranne A/10) → unità C/2, C/6 o C/7; **FABBRICATO_SU_PARTICELLA** terreno → unità costruita sopra. (Il vecchio **PARTE_DI_FONDO** terreno → terreno è diventato un raggruppamento `FONDO` con la fase 4a.) Una pertinenza appartiene a una sola abitazione per volta (400 "'BOX' è già pertinenza di 'APP'"); la stessa coppia ha un solo collegamento aperto per tipo; un collegamento chiuso si può riaprire o ricreare. **Avvisi** (non bloccano): più pertinenze della stessa categoria sulla stessa abitazione (IMU abitazione principale, L. 160/2019 c. 741); titolari di una pertinenza diversi da quelli dell'abitazione (confrontati solo se entrambi hanno diritti alla data). Il collegamento non sposta diritti né conduttori. Cancellando un bene i suoi collegamenti spariscono (`ON DELETE CASCADE`). Lettura come la scheda del bene, scrittura con `immobile.edit`/`terreno.edit` sul bene della scheda più la visibilità dell'altro; i collegamenti con un bene non visibile non compaiono. La lista unità ha `ruolo_pertinenza` (`PERTINENZA`/`CON_PERTINENZE`) e mostra un'icona. Il tipo è un elenco in Python (`services/collegamenti_beni.TIPI_COLLEGAMENTO`), non un CHECK del DB. | `GET/POST /beni/{id}/collegamenti` (`?storico=true` anche i chiusi), `PUT/DELETE /beni/{id}/collegamenti/{cid}` |
| Raggruppamenti | `immo_raggruppamenti` (dal 2026-11-27, migrazione `2026112502_raggruppamenti`): rami ad **albero puro** (un ramo ha al più un padre `padre_id`, un bene al più un ramo `immo_beni.raggruppamento_id`). Tipi in Python (`services/raggruppamenti.TIPI_RAGGRUPPAMENTO`): `COMPLESSO`, `EDIFICIO`, `FONDO`, `ALTRO`. Niente cicli (422 "Un raggruppamento non può stare dentro se stesso o un suo sottoraggruppamento"). **Niente date** sull'appartenenza: l'albero è quello di oggi (limite noto: spostare un bene o un ramo cambia anche le relazioni ereditate nei periodi passati). **Archiviare** (`attivo = false`, reversibile) è l'azione normale: il ramo sparisce dall'albero e dalla lista ma tiene figli e relazioni; nulla si crea o si sposta dentro un ramo archiviato o sotto un antenato archiviato (422 "Il raggruppamento è archiviato"). **Cancellare** solo un ramo senza relazioni (anche chiuse), documenti (anche sostituiti) né scadenze non annullate (409 "Il raggruppamento ha relazioni, documenti o scadenze: archivialo"); i figli salgono al padre. Permessi: vista con `immobile.view` o `terreno.view`, scrittura con `immobile.edit` o `terreno.edit`; dentro un ramo si vedono solo i beni dei tipi visibili. Gli spostamenti di rami si fanno uno alla volta per tenant (lock consultivo); il dettaglio porta `cancellabile` e, per un `FONDO`, `avvisi`: le unità del sotto-albero che non risultano rurali in catasto, cioè né in D/10 né con `ruralita` (solo a chi vede le unità; avviso, non blocco). Scrivere le relazioni del ramo (anche da `/relazioni`), spostarlo o cancellarlo cambia ciò che ereditano i beni sotto: serve il `.edit` di **ogni** tipo di bene nel suo sotto-albero (hook `object_edit_permissions`, `permessi_modifica_raggruppamenti`). Limite noto: su un raggruppamento ancora vuoto basta uno dei due `.edit`; chi poi vi sposta un bene deve avere il `.edit` di quel bene. Le relazioni di un raggruppamento compaiono anche nell'elenco ruoli dell'anagrafica, col nome del raggruppamento e il link alla sua scheda. `GET /raggruppamenti/{id}/relazioni` dà le relazioni proprie e quelle dei raggruppamenti superiori (con `provenienza`, sola lettura; di ogni superiore solo se l'utente può leggerne le relazioni). La pertinenza resta un collegamento (non un ramo). | `GET /raggruppamenti/?vista=albero\|piatta&tipo=&includi_archiviati=`, `GET/PUT/DELETE /raggruppamenti/{id}`, `POST /raggruppamenti/`, `POST /raggruppamenti/{id}/sposta`, `GET/POST /raggruppamenti/{id}/relazioni`, `PATCH /beni/{id}/raggruppamento`; `GET /beni/{id}` porta `raggruppamento_id` e `percorso` |
| Chi paga cosa | Riepilogo alla data (default oggi) di a chi spetta ciascuna voce, senza importi, ricavato dalle relazioni del bene valide quel giorno (`core_relazioni`, famiglie diritti reali e godimento; gli incarichi non contano; `services/ruoli_bene.py`; il registro costi e ricavi riusa `ruoli_alla_data`, `RuoliBene`, `Soggetto`, `voci_riepilogo` e ripartisce con `Soggetto.quota_esatta`, la frazione esatta: `quota` è la percentuale arrotondata a 2 decimali, solo per la presentazione, 3 × 33,33 = 99,99, e non va mai sommata né moltiplicata). Titolari del godimento = usufrutto, uso, abitazione, enfiteusi, superficie se c'è, altrimenti piena proprietà; i pieni proprietari restano titolari della loro quota se i diritti stanno su quote distinte (somma delle quote ≤ 100%, es. usufrutto del coniuge su metà e comproprietario dell'altra metà); proprietari = nuda e piena proprietà. Voci: rendita / reddito dominicale, reddito agrario (solo terreni: a chi conduce il fondo e ne raccoglie i frutti, cioè affittuario agrario, comodatario o godimento non specificato, anche se contitolare, TUIR artt. 32, 33; senza di loro ai titolari. Per un terreno con un semplice conduttore (locazione) la voce resta ai titolari con avviso "Terreno locato…" (registra il conduttore come affittuario agrario se l'uso è agricolo); per `godimento_altro` avviso "Titolo di godimento non specificato…"), IMU, spese ordinarie (chi ha un godimento personale aperto: conduttore, affittuario agrario, comodatario, godimento altro; altrimenti titolari), spese straordinarie (ai proprietari con usufrutto, uso o abitazione; all'enfiteuta o al superficiario; altrimenti ai titolari), canone. Quote dal diritto (100 se unico soggetto senza quota); avvisi per quote mancanti, somma diversa da 100, diritto reale altro, nessun titolare. Si vede con il permesso di vista del bene (`immobile.view` per le unità, `terreno.view` per i terreni) più `soggetto.view` (mostra i nomi, come le relazioni del bene), altrimenti 403. | `GET /beni/{id}/riepilogo?data=YYYY-MM-DD` |
| Unità immobiliari | `ruralita` (dal 2026-12, migrazione `2026120101_ruralita_unita`): annotazione di ruralità in catasto inserita a mano, vuota, `ABITATIVA` o `STRUMENTALE` (422 "Ruralità non valida"); una D/10 è rurale senza annotazione, A/6 no (DM 26/7/2012 art. 1 c. 2). Non entra nelle variazioni catastali; dalle visure si propone solo con l'annotazione "ruralità accertata" (§ 4.1). Cancellare un'unità toglie anche documenti, relazioni e scadenze aperte del bene (i file restano nello storage). Anagrafica dell'unità: codice, tipo, indirizzo, città, CAP, provincia, piano, locali, superficie, dati catastali (foglio, particella, subalterno, categoria, rendita), condominio (`condominio_id`, oggi non impostabile dal form). Non ci sono ancora comune catastale, sezione, classe, consistenza e interno. Lista `/unita-immobiliari`: la colonna "Dati catastali" riporta foglio, particella, subalterno e categoria (`Fg. 7 · Part. 154 · Sub. 3 · D/10`, i dati mancanti si saltano). | `unita-immobiliari` |
| Terreni | Dati comuni del bene (comune, provincia, indirizzo o località, sezione `sezione_catastale`, foglio, particella, subalterno) più nome facoltativo, tipologia, nazione, **edificabile**, **esente IMU montano** (scelta manuale), **servitù** (nota) e una o più **porzioni** (`immo_terreni_porzioni`: porzione es. AA, qualità, classe, superficie m², reddito dominicale e agrario, deduzioni). Almeno una porzione; create/update le mandano tutte e sostituiscono le esistenti. `superficie_mq` = somma delle porzioni, calcolata dal server; la risposta ha anche i redditi totali. A video la superficie è in ettari, are e centiare (`9 ha 18 a 96 ca`). `DELETE` cancella davvero (bene, porzioni, diritti, assegnazioni, spese, variazioni, e inoltre documenti, relazioni e scadenze aperte del bene; i file dei documenti restano nello storage, come per l'unità); "Disattiva/Ripristina" usano `attivo`. Le modifiche manuali di sezione, foglio, particella, subalterno, indirizzo e superficie finiscono nello storico delle variazioni catastali. Lista `/terreni` con il codice che apre la scheda. | `terreni`, `tipologie-terreno` |
| Diritti e conduttori | Non sono più tabelle del modulo (`immo_proprietari`, `immo_diritti_immobile`, `immo_conduttori`, `immo_assegnazioni_conduttore` eliminate dalla migrazione `2026112501_relazione_unica`): diritti reali, godimento e incarichi sono relazioni del bene in `core_relazioni` (vedi 3). I dati di esempio (`seeds/seed_tenant.py`) le creano con `crea_relazione_bene`, quote come frazioni, idempotenti. | `beni/{id}/relazioni` |
| Condomini | Condominio/complesso, tabelle millesimali e millesimi per unità; amministratore come relazione. | `condomini`, `tabelle-millesimali`, `millesimi-immobile` |
| Spese ricorrenti | Spese periodiche del bene (`bene_id`) o del condominio. | `spese-ricorrenti` |
| Categorie catastali | Catalogo (schema `public`). | `categorie-catastali` |
| Certificati energetici | Sola lettura, ricavati dagli APE (vedi 4). | `certificati-energetici` |

Dashboard del modulo (`/immobili`): widget Immobili (unità, titolari di
diritti = soggetti distinti con un diritto reale in corso, condomini;
**occupate** = unità con un godimento in corso, libere le altre; i link
portano alla lista `/unita-immobiliari`) e widget Certificati in scadenza.
I conteggi vengono dalle relazioni (`GET /relazioni/?famiglia=…`), quindi
servono `soggetto.view`: senza, i conteggi dei soggetti restano a 0.

**Interfaccia dei soggetti del bene** (dalla fase 3):

- la scheda del bene (`/beni/:id`) ha una sola sezione **Soggetti** con tre
  blocchi, "Diritti reali", "Godimento", "Incarichi" (famiglie delle
  relazioni). Ogni riga: anagrafica (link a `/anagrafiche/:id`), tipo, quota
  come frazione (solo diritti reali), periodo e azioni Modifica, Chiudi
  (data di fine), Documenti (pannello documenti della relazione,
  `entityType="RELAZIONE"`) ed Elimina con conferma. L'interruttore "Mostra
  chiuse" ricarica con `solo_correnti=false` (di default solo le correnti);
- "Aggiungi" apre il form con i tipi di quella famiglia
  (`GET /relazioni/tipi?entity_type=IMMOBILE&famiglia=…`) e il selettore
  dell'anagrafica. Il campo quota (testo `n/d`, validato come il server: 0 < n
  <= d, spazi attorno alla `/` ammessi) compare solo per i tipi con
  `ammette_quota`; per `comodatario` compaiono data, ufficio e numero di
  registrazione (`dati.registrazione_*`). Gli avvisi della risposta (es. quote
  oltre il 100%) sono mostrati come avvisi (toast) e non bloccano. I pulsanti
  di scrittura sono sempre visibili come per le altre sezioni della scheda: il
  server risponde 403 senza i permessi di modifica del bene;
- dopo ogni modifica la scheda ricarica "Chi paga cosa";
- le voci di menu e le pagine `/proprietari` e `/conduttori` si chiamano
  **Titolari di diritti** (famiglia `diritti_reali`: proprietari,
  usufruttuari, nudi proprietari, superficiari…, con colonna "Diritto" e
  quota) e **Godimento** (famiglia `godimento`, colonna "Tipo"): una riga per
  relazione, con anagrafica e immobile collegati e interruttore "Mostra
  cessate". Si leggono soltanto: le relazioni si aggiungono dalla scheda del
  bene.

## 3. Relazioni (ruoli)

Tipi dichiarati dal modulo (`relation_types`), vedi `docs/piattaforma.md` §5.
Tutti sono CORE (tabella `core_relazioni`), su `IMMOBILE` (unità e terreni);
godimento e incarichi anche su `RAGGRUPPAMENTO` (i diritti reali solo sui
beni), con `permesso_oggetto` `immobile.view`; per i beni la visibilità effettiva
dipende dal tipo del bene (hook `object_permissions`,
`services/relazioni_bene.py:permessi_vista`): `immobile.view` per le unità,
`terreno.view` per i terreni; per scrivere serve il corrispondente `.edit`
(`immobile.edit` / `terreno.edit`), anche sull'API generica `/relazioni`.

| Famiglia | Quota | Tipi |
|---|---|---|
| `diritti_reali` (solo beni) | sì, frazione `n/d` | `proprieta`, `nuda_proprieta`, `usufrutto`, `uso`, `abitazione`, `superficie`, `enfiteusi`, `diritto_reale_altro` |
| `godimento` | no | `conduttore`, `affittuario_agrario`, `comodatario`, `godimento_altro` |
| `incarichi` | no | `manutentore`, `terzo_responsabile_impianto`, `responsabile_impianto`, `tecnico_incaricato`, `incarico_altro` |

| Tipo | Oggetto | Fonte |
|---|---|---|
| `amministratore_condominio` | CONDOMINIO | CORE, scadenza 12 mesi da `data_inizio` (art. 1129 c.c., rinnovo tacito con "rinnova") |

**Eredità** (fase 4a): una relazione su un ramo vale per tutto ciò che il ramo
contiene, anche nei sotto-rami. `services/relazioni_bene.relazioni_effettive(db,
bene_id, d=None)` è l'unico punto che somma le relazioni del bene e quelle dei
rami antenati (con `d`, solo quelle valide quel giorno); la usano la scheda e
"chi paga cosa". Nessuna regola di precedenza: valgono tutte così come sono.
Le relazioni di un ramo archiviato continuano a valere. Hook di visibilità dei
rami: `permessi_vista_raggruppamenti`: le relazioni di un raggruppamento si
leggono (anche da `/relazioni`) col `.view` di almeno un tipo di bene che
contiene nel sotto-albero; un raggruppamento vuoto con uno qualsiasi dei due
(correzione del 2026-11-27 dopo la revisione di sicurezza).

Rotte del bene: `GET /beni/{id}/relazioni?solo_correnti=` (raggruppate per
famiglia, proprie ed ereditate: le ereditate hanno `provenienza` =
`{raggruppamento_id, nome, tipo}`, le proprie `null`) e `POST /beni/{id}/relazioni` (`soggetto_id`, `tipo`, `quota`,
`data_inizio`, `data_fine`, `note`, `dati`) che restituisce la relazione e gli
avvisi. Come l'API generica, la lettura richiede anche `soggetto.view` e la
scrittura `soggetto.edit`. Modifica, chiusura ed eliminazione restano su `/relazioni/{id}`. I
dati non validi danno 422. Se la somma delle quote aperte di uno stesso tipo
supera l'intero (somma esatta, mai arrotondata) la relazione viene creata e
la risposta porta l'avviso. Il comodatario salva gli estremi di registrazione
in `dati`: `registrazione_data` (ISO), `registrazione_ufficio`,
`registrazione_numero`.

I tipi `proprietario` e `conduttore` con fonte MODULO (da `immo_proprietari`,
`immo_diritti_immobile`, `immo_conduttori`, `immo_assegnazioni_conduttore`)
non esistono più: `conduttore` mantiene il codice ma è ora CORE; modelli,
rotte (`/proprietari`, `/diritti-immobile`, `/conduttori`,
`/assegnazioni-conduttore`) e provider `immobili/relations.py` sono stati
tolti. La migrazione core `2026112503_permessi_proprietario_conduttore` dà
`immobile.view` e `terreno.view` ai ruoli utente che avevano `proprietario.view`
o `conduttore.view`, `immobile.edit` e `terreno.edit` a chi aveva
create/edit/delete delle due risorse, poi toglie le otto voci. È un
allargamento voluto (chi vedeva solo i proprietari ora vede tutti i beni e le
loro relazioni), idempotente, e stampa i ruoli toccati; prima del rilascio
contare in produzione i ruoli che avevano le vecchie voci.

Se il modulo viene disattivato nel tenant, l'amministratore di condominio
resta salvato ma nascosto e le sue scadenze vengono annullate; alla
riattivazione tornano. Il modulo non si può disattivare mentre
`affitti_lungo` è attivo.

## 4. Documenti dell'immobile

Tipologie dichiarate nel manifest (spec
`2026-11-09-tipologie-documentali-moduli-design.md`):

| Codice | Regime | Scadenza | Form / lettura |
|---|---|---|---|
| `VISURA_CATASTALE` | sostitutivo | — | import visure (lettura automatica) |
| `PLANIMETRIA_CATASTALE` | sostitutivo | — | — |
| `VARIAZIONE_CATASTALE` | cumulativo | — | sottotipi DOCFA, voltura, frazionamento, fusione, tipo mappale |
| `APE` | sostitutivo | 10 anni dall'emissione | form `immobili.ape`: classe, EPgl,nren, codice, tecnico, decadenza |
| `ATTO_PROVENIENZA` | cumulativo | — | sottotipi compravendita, successione, donazione; anche su RELAZIONE |
| `CONFORMITA_IMPIANTO` | sostitutivo per sottotipo | — | elettrico, gas, termico, idrico; anche su RAGGRUPPAMENTO |
| `LIBRETTO_IMPIANTO` | cumulativo | manuale | anche su RAGGRUPPAMENTO |
| `AGIBILITA` | sostitutivo | — | anche su RAGGRUPPAMENTO |
| `TITOLO_EDILIZIO` | cumulativo | — | anche su RAGGRUPPAMENTO |
| `POLIZZA_FABBRICATO` | sostitutivo | manuale | anche su RAGGRUPPAMENTO |
| `ESTRATTO_MAPPA` | sostitutivo | — | terreni; anche su RAGGRUPPAMENTO |
| `CDU` | sostitutivo | 12 mesi dal rilascio (L. 47/1985 art. 18), promemoria a 30 giorni | certificato di destinazione urbanistica; anche su RAGGRUPPAMENTO |
| `CONTRATTO_AFFITTO_AGRARIO` | cumulativo | — | anche su RELAZIONE |
| `CONTRATTO_COMODATO` | cumulativo | — | solo su RELAZIONE |
| `DELEGA_TERZO_RESPONSABILE` | cumulativo | — | solo su RELAZIONE (impianto termico) |
| `ALTRO_IMMOBILE` | cumulativo | — | anche su RAGGRUPPAMENTO |

- Oggetto `RAGGRUPPAMENTO` (dal 2026-12): documenti delle parti comuni
  (caldaia centralizzata, titoli edilizi dell'edificio, estratto di mappa del
  fondo…). Le tipologie non si filtrano per tipo di raggruppamento. Le scadenze
  nascono sul raggruppamento; l'etichetta è `nome (tipo)`. Visura, planimetria,
  variazioni e APE restano solo sul bene. Limite noto: come per i beni, i
  documenti chiedono solo i permessi `documenti.*` (issue #3).
  La scheda del raggruppamento ha documenti e scadenze propri; la scheda del
  bene mostra in sola lettura quelli dei raggruppamenti superiori (anche
  archiviati), dal più vicino; `/immobili/documenti` li elenca con quelli dei
  beni. Nell'albero i raggruppamenti si comprimono (ricordato nel browser).
- Oggetto `RELAZIONE`: un documento può essere collegato a una relazione del
  core (`entity_id` = `core_relazioni.id`), per esempio un diritto o un
  affitto. Una tipologia non ammessa per l'oggetto viene rifiutata dall'upload
  (HTTP 422, come ogni altra regola di tipologia). Eliminando la relazione si
  eliminano anche i suoi documenti; i file restano nello storage, come per
  l'eliminazione di un bene.
- Per i sostitutivi è in vigore il documento con la data di riferimento più
  recente; un documento più vecchio caricato dopo va direttamente in storico.
- APE: la vecchia tabella `immo_certificati_energetici` è stata migrata a
  documenti ed è in sola lettura. La classe energetica dell'unità è quella
  dell'APE in vigore.
- Pagina di tutti i documenti del modulo: `/immobili/documenti`, filtri per
  tipo, storico e scadenza.

### 4.1 Import visure catastali

Spec: `2026-10-30-import-visure-catastali-design.md`.

- Da "Carica da documento" (lista unità) o caricando un documento di tipo
  visura. Formati: visura per soggetto **sintetica** e **analitica**, visura
  **per immobile**; PDF con testo (niente OCR). L'analitica si legge in due
  impaginazioni: a due colonne (con le causali di aggiornamento a destra) e
  **compatta**, senza causali, con etichette e valori sulla stessa riga
  (`impaginazione_compatta.py` la riscrive come quella a due colonne).
- **Totali dichiarati** (`totali.py`): numero di fabbricati, rendita totale e
  numero di intestati scritti nella visura si confrontano con quanto letto; se
  non coincidono l'import si ferma con un errore che dice cosa manca (422
  "Lettura incompleta…"), senza importare nulla. Un totale non scritto in
  visura non si controlla. Nessun immobile letto è sempre un errore.
- **Terreni** (`parser_terreni.py`): si leggono dall'analitica compatta
  (l'unica con un campione); nelle altre impaginazioni sono solo contati con
  un avviso. Particella intera (qualità, classe, superficie, redditi in euro,
  lire ignorate, deduzioni) o divisa in porzioni (tabella a colonne: le
  colonne si ricavano dalle posizioni della riga "Porzione", la qualità di
  più parole va a capo sopra e sotto l'etichetta). Deduzioni senza la lettera
  della legenda e ordinate (`AF, AM, CF3`); particella `30/2` → denominatore
  `2`. Controlli: porzioni contro i totali della particella, numero di
  terreni, redditi e superficie contro il "Totale generale", intestati per
  gruppo di terreni. **Tutti o nessuno**: un terreno illeggibile o un totale
  diverso lascia fuori i terreni di quella visura con un avviso ("I terreni di
  questa visura non vengono importati"), i fabbricati si importano lo stesso.
  Una visura di soli terreni si legge; se i terreni non si leggono è un
  errore.
- **Import dei terreni** (`visura_import_terreni.py`; soggetti, diritti,
  documento e chiave del bene in `visura_import_comune.py`): sezione
  "Terreni" della proposta, con le stesse regole dei diritti delle unità
  (visura vecchia, chiusure, righe unite). Un terreno a sistema si aggiorna
  solo in partita e porzioni: le porzioni si confrontano come dati (zeri,
  maiuscole e ordine delle deduzioni non contano) e, se cambiano, sono una
  sola modifica "porzioni" che le sostituisce in blocco e registra la
  variazione della superficie. Nome, tipologia, edificabile, esente IMU,
  servitù e note restano dell'utente. Gli **enti urbani** non si creano
  (avviso; si leggono anche senza redditi) e i loro soli intestatari non sono
  proposti. Valori più lunghi delle colonne rendono il terreno non
  interpretabile. Un bene a sistema con un `comune_codice` diverso da quello
  della visura (es. dopo una fusione di comuni) non viene abbinato. I terreni con gli stessi intestati hanno lo stesso `gruppo`.
  Chi non ha `terreno.view` non vede i terreni nella proposta (avviso) e non
  li importa.
- **Annotazioni e ruralità** (4c-3): le annotazioni di
  un'unità si leggono in tutti i formati (compatta: dopo il classamento o la
  superficie, o con l'etichetta "Annotazioni:"; analitica a due colonne:
  "Annotazioni:" nella colonna delle causali; sintetica: righe "Immobile N:
  Annotazione:" sotto la tabella; per immobile: riga "Annotazioni") e vanno
  nel blocco "Dati catastali" delle note (`Annotazioni: …`).
  `text.classifica_ruralita` distingue (Circ. AdE 7/E 2022): "ruralità
  accertata" → si propone `ruralita` (`ABITATIVA` per il gruppo A tranne
  A/10, altrimenti `STRUMENTALE`, modificabile nella revisione); "richiesta
  ruralità…" o "dichiarata sussistenza… con domanda" → nessun valore, avviso
  "è solo una richiesta, non un riconoscimento"; "…respinta" → se l'unità ha `ruralita` si propone
  di svuotarla, deselezionato, con avviso; altro testo con "ruralità" →
  avviso col testo. Su una **D/10** (rurale per categoria) nessun campo: la
  richiesta resta solo nelle note, la respinta dà l'avviso "classamento D/10
  da verificare". Un valore a sistema diverso da quello proposto non cambia
  senza selezione; con una visura più vecchia la modifica è deselezionata. Il
  client può solo scegliere fra i valori ammessi quando il server ne propone
  uno.
- **Fabbricato su particella** (4c-3, `visura_import_collegamenti.py`): le
  "Particelle corrispondenti al catasto terreni" di un'unità (analitica in
  entrambe le impaginazioni, per immobile; "Mappali Terreni Correlati" nella
  tabellare; la sintetica non le ha) diventano una riga "Fabbricati sulle
  particelle" (`collegamenti` della proposta): collegamento
  `FABBRICATO_SU_PARTICELLA` terreno → unità, senza data d'inizio, se il
  terreno è a sistema o creato dalla stessa visura; segue la selezione
  dell'unità e del terreno nuovo. Nessun terreno inventato: particella
  assente (es. ente urbano) → avviso "Particella F/P non trovata tra i
  terreni (ente urbano o non importata)", dato solo se la visura contiene terreni (per un
  appartamento di città la particella è sempre un ente urbano). Collegamento
  già aperto → nulla. Senza `terreno.view` niente proposta; con un'unità già a
  sistema serve `immobile.edit`.
- Proposta di modifiche da confermare: anagrafiche da aggiungere, unità da
  aggiungere o aggiornare (campo per campo), diritti da aggiungere.
- **Tipo delle unità nuove** (obbligatorio, testo libero con suggerimenti):
  proposto dall'abbinamento tipo ↔ categoria inserito dall'utente, poi
  "Appartamento" per le abitazioni, i valori brevi di A/10, C/1, C/2, C/6,
  C/7 e infine la tabella della scheda unità per ogni categoria
  (`services/tipo_immobile_default.py`, da tenere allineata a
  `UnitaImmobiliareForm`; D/10 → "Fabbricato agricolo"). I suggerimenti
  (`tipi_suggeriti` della proposta) sono i tipi comuni più quelli già usati
  nelle unità del tenant.
- Abbinamento: soggetto per codice fiscale; senza CF, una riga con la data
  di nascita è una persona fisica, abbinata per cognome + nome + data di
  nascita (con più anagrafiche uguali nessuna è abbinata: avviso e creazione
  deselezionata), una riga senza nascita è un ente, abbinato per ragione
  sociale; unità per comune + foglio + particella + subalterno (zeri
  iniziali ignorati); bene per comune (codice catastale se l'hanno
  entrambi, altrimenti nome) + sezione (solo se l'hanno entrambi) + foglio +
  particella + denominatore + subalterno, zeri iniziali ignorati: un'unità e
  un terreno con gli stessi dati sono due beni (il D/10 e la sua particella);
  più beni corrispondenti → nessuno abbinato, avviso, creazione
  deselezionata; diritto per bene + soggetto + tipo di relazione. I beni
  nuovi ricevono il `comune_codice` della visura e un codice unico fra tutti i
  beni.
- Stesso soggetto con lo stesso diritto su più righe (es. 1/2 e 1/4 per
  titoli diversi): una sola relazione con la somma delle quote sul
  denominatore comune (minimo comune multiplo se diversi, mai ridotta), i
  testi di tutte le righe nelle note e un avviso.
- **Visura più vecchia** di quella corrente del bene (ordine di caricamento
  qualunque): i diritti che non sono a sistema sono "superati", deselezionati;
  selezionandoli si registrano come storico, con una data di fine
  obbligatoria tra la data di questa visura e quella più recente. I diritti
  più recenti non danno l'avviso "presente a sistema ma non in visura".
  Un'anagrafica da creare che compare solo in diritti superati parte
  deselezionata e si seleziona da sé scegliendo uno di quei diritti (non se
  è ambigua: più anagrafiche con lo stesso nome e nascita; i suoi diritti
  partono deselezionati e selezionarli senza crearla è un errore). La data
  di fine di un diritto superato deve precedere oggi (chiuso oggi
  risulterebbe ancora aperto). Un diritto già registrato come storico (stesso
  soggetto e tipo, chiuso) non viene riproposto.
- Righe unite: la data dell'atto resta solo se tutte le righe ne hanno una
  sola uguale; 1/2 + 1/2 di comproprietà diventa proprietà 2/2.
- I diritti entrano come relazioni dei diritti reali (`core_relazioni`), non
  più come proprietari: comproprietario e proprietario sono entrambi
  `proprieta`, con la quota. La quota è quella scritta in visura come
  frazione, non ridotta (2/4 resta 2/4). Alla riesecuzione dell'import una
  relazione aperta dello stesso soggetto e tipo non viene ricreata; se la
  quota differisce (confronto tra frazioni: 2/4 = 1/2) compare l'avviso
  "Quota diversa" e, se la visura è la più recente del bene, si propone di
  chiudere la vecchia quota e creare la nuova.
- **Chiusura proposta** (visura più recente o uguale a quella del bene): i
  diritti reali aperti che la visura non elenca più, o elenca con un'altra
  quota, compaiono in "Diritti da chiudere" con una data di fine. La data è
  quella dell'atto da cui deriva il nuovo diritto (colonna degli atti
  nell'analitica, riga "DATI DERIVANTI DA" in sintetica e tabellare): prima
  il nuovo diritto dello stesso soggetto, poi quelli dello stesso tipo, poi
  tutti se hanno una sola data. Frazionamenti, variazioni, costituzioni,
  impianto meccanografico non spostano diritti e non danno date; il formato
  compatto non ha atti. Senza data la chiusura è deselezionata e la data si
  scrive a mano; selezionata, la data è obbligatoria, non successiva alla
  visura e non anteriore all'inizio del diritto. La chiusura di un soggetto
  che riceve un nuovo diritto nella stessa visura (quota cambiata, nuda
  proprietà che diventa piena) segue la selezione del nuovo diritto: tutte e
  due o nessuna, e la sua data di fine deve precedere oggi. Un diritto iniziato dopo la data della visura (inserito a
  mano) non si chiude: solo un avviso. Le chiusure si eseguono prima delle
  creazioni, nella stessa transazione, con una proposta ancora valida (le
  relazioni cambiate dall'anteprima danno "ricarica la visura"). Nella
  revisione stanno sotto l'immobile in "Diritti da chiudere", con casella,
  data di fine e l'atto da cui viene la data; "Importa" resta disabilitato
  finché manca una data di fine. L'esito conta i "Diritti chiusi".
- **Permessi**: anteprima e conferma chiedono `documenti.write`,
  `soggetto.view`, `soggetto.create`, `soggetto.edit` e `immobile.view` (anche dal caricamento
  unico dei documenti); alla conferma servono inoltre i permessi dei beni
  scritti, come dalle loro pagine: `immobile.create` per creare un immobile,
  `immobile.edit` per aggiornarlo, aggiungere o chiudere diritti, e allo
  stesso modo `terreno.create` / `terreno.edit` per i terreni (403
  "Permessi insufficienti per questo import").
- Alla conferma tutto in una transazione; il PDF viene riletto lato server e
  allegato a ogni unità creata o aggiornata.
- Le modifiche ai campi catastali (da visura o a mano) vanno nel registro
  `immo_variazioni_catastali`, consultabile nella scheda immobile.

Limiti noti: nomi tutti
maiuscoli; sezione urbana delle unità non scritta (usata solo se il bene a
sistema ce l'ha); terreni letti solo dall'analitica compatta; riepilogo
IMU/TASI non supportato.

### 4.2 Caricamento unico dei documenti

Spec: `2026-11-10-caricamento-unico-documenti-immobili-design.md`.

- In testa alla pagina `/immobili/documenti`: si trascinano uno o più file,
  una riga per file con il suo stato (Letto, In lettura, Scegli il tipo,
  Scegli l'immobile, Già presente, Scartato, Errore, Visura, Caricato).
- **Riconoscimento del tipo** dal testo con i lettori del modulo
  (`services/lettura_documenti/lettori.py`): frasi che devono comparire tutte
  + un'espressione per campo. Oggi: APE (formato regionale con la tabella
  Cod. Comune/Sezione/Foglio/Particella/Subalterno), planimetria catastale,
  visura (rimanda all'import visure), ricevuta RLI12 (scartata: "caricala dal
  contratto, nel modulo Affitti"). Tipo non riconosciuto → lo sceglie
  l'utente.
- **Abbinamento dell'unità**: comune (codice catastale o nome) + foglio +
  particella + subalterno; altrimenti l'utente sceglie, con proposte (stesso
  foglio e particella, poi stesso indirizzo). L'abbinamento si conferma
  sempre.
- **Differenze**: indirizzo, piano, foglio, particella, subalterno letti
  diversi da quelli dell'unità vengono proposti come aggiornamenti
  selezionabili; quelli scelti vengono applicati e registrati in
  `immo_variazioni_catastali` con origine `DOCUMENTO`.
- **APE**: letti EPgl,nren, data di rilascio e validità; la classe, nel
  formato Emilia-Romagna disegnata come grafico, si indica a mano ed è
  obbligatoria. Un APE più vecchio di quello in vigore va in storico, con
  avviso.
- **Duplicati**: lo stesso file (stessa impronta sha256) già allegato
  all'unità → "Già presente"; si può caricare comunque.
- **Scansioni** (PDF senza testo, immagini): lettura asincrona con il
  servizio esterno in modalità OCR testo (vedi `docs/piattaforma.md` §7); la
  riga si aggiorna da sola; alla conferma l'attività "Documento immobile
  letto" si chiude.
- API: `/api/v1/unita-immobiliari/caricamento-documenti/` `analizza`,
  `analizza/{token}`, `rianalizza`, `conferma`; permessi `documenti.write` +
  `immobile.edit`. Il file resta in un upload temporaneo (24 h) ed è riletto
  lato server alla conferma.
- La **classe energetica** mostrata sull'unità è quella dell'APE in vigore
  (`services/ape.py`); il campo non è più nel form dell'unità.

## 5. Limiti e attività note

- Le validazioni specifiche dei beni (formato della data di registrazione del
  comodato, avviso quote oltre 1) girano solo alla creazione con
  `POST /beni/{id}/relazioni`; le modifiche con `PUT /relazioni/{id}` non le
  eseguono (tracciato come issue #2 di xamul-it/gestione-affitti).
- I documenti allegati a una relazione (`entity_type` RELAZIONE), come quelli
  su IMMOBILE, sono protetti solo dai permessi `documenti.*`, non dalla
  visibilita' della relazione o del bene (tracciato come issue #3 di xamul-it/gestione-affitti).

Revisione UI/UX e funzionale del 2026-11-10: corretti icone non registrate,
link della dashboard, icone dei documenti schiacciate e pulsanti dei form
(ora `Button` del design system), nome del conduttore nella scheda, errori
`CanceledError` nelle liste. Restano da fare (interventi medi):

- dalle pagine Titolari di diritti e Godimento non si aggiunge una relazione
  (si può solo dalla scheda del bene);
- il form dell'unità non permette di scegliere il condominio;
- mancano comune catastale, sezione, classe, consistenza, interno;
- i condomini non hanno una scheda; tabelle millesimali e millesimi non sono
  nel menu;
- la sezione Spese della scheda è nello stile vecchio (`window.confirm`,
  `alert`) e il form dell'unità la ripete;
- pagine vecchie `/immobili/home` e `/old-home`;
- beni catastali (spec `2026-11-10-beni-catastali-design.md`): fatte la
  fase 1, la 2a (terreni come beni), la 2b (collegamenti tra beni e "chi
  paga cosa"), la 3, la 4 (raggruppamenti, import visure di terreni e
  ruralità) e la 5 (selettore unico, "applica a tutti", 2026-12-12); restano
  i contratti con più beni e la proposta delle pertinenze. Oggi un terreno
  non si può ancora mettere in un contratto;
- caricamento documenti: si scelgono solo unità (l'analisi è costruita
  sulle unità: APE, differenze sui campi dell'unità); terreni e
  raggruppamenti restano da decidere (issue #10);
- cancellando un'unità le sue spese ricorrenti spariscono ma la scadenza
  collegata nello scadenzario resta attiva;
- **spese ricorrenti e contabilità** (dal 2026-12-14): le spese su un bene
  sono obbligazioni economiche (`immobili.economia`, tipo `spesa_ricorrente`,
  chiave `immobili:spesa_ricorrente:<id>`, uscita, voce = tipo di spesa se
  IMU/TARI/UTENZA_* altrimenti ALTRO_COSTO, titolari calcolati dalla
  contabilità, promemoria proprio). Ogni scrittura avvisa il gestore. Con la
  contabilità attiva "Segna pagato" risponde 409 ("Il pagamento si registra in
  Contabilità"), le risposte portano `pagamento_gestito_da` e l'interfaccia
  mostra il pagato in sola lettura; il pagato arriva dall'esito (PAGATA →
  pagata e promemoria completato; altrimenti da pagare e promemoria
  riaperto). Le spese di condominio restano fuori fino al modulo condominio;
- **eliminare un bene con la contabilità attiva**: le sue spese ricorrenti si
  cancellano passando dal gestore (le partite non pagate vengono tolte); se
  restano partite con incassi o pagamenti o inserite a mano, l'eliminazione di
  unità e terreni risponde 409. Le spese di condominio tengono il loro
  "pagato" anche con la contabilità attiva.

Azzeramento del 2026-11-12 (scelta dell'utente, fase 1 dei beni): la
migrazione `2026111201_beni` ha svuotato unità, terreni, condomini,
proprietari, conduttori, diritti, spese, contratti e affitti brevi, e
documenti/scadenze/relazioni di quegli oggetti; i file dei documenti sono
rimasti nello storage. I dati si ricaricano dalle visure.

- La colonna `classe_energetica` dell'unità resta nel DB ma non è più letta
  né scritta.
- Planimetrie scansionate: l'OCR legge poco (sono disegni), quindi di solito
  l'immobile va scelto a mano.
- Nuovi formati di APE (altre regioni) richiedono di aggiungere le loro
  espressioni al lettore APE.
- Calcolo IMU/TARI: fuori ambito per ora.

Problemi minori del caricamento unico (revisione finale del 2026-11-10, non
corretti):

- un `meta.json` dell'upload temporaneo rovinato dà errore 500 invece di 404;
- il file temporaneo inviato all'OCR per le scansioni resta duplicato;
- il token dell'upload temporaneo non è legato all'utente che l'ha creato;
- l'abbinamento per indirizzo carica tutte le unità del tenant;
- un lavoro OCR fallito lascia aperta la sua attività;
- due conferme contemporanee dello stesso file possono creare un doppione
  (il pulsante è disattivato durante il salvataggio);
- il servizio OCR cerca i campi pagina per pagina, il backend sul testo
  intero: un'etichetta a cavallo di due pagine si legge solo sui PDF con testo;
- `/testo` del servizio OCR non ha autenticazione (ascolta solo su
  127.0.0.1) e le espressioni sono limitate in numero e lunghezza, non rese
  immuni da backtracking;
- interfaccia: stile delle caselle da spuntare da allineare al design system;
  la riga "Caricato" resta raggiungibile da tastiera ma non fa nulla.

### Migrazione dei raggruppamenti (2026112502_raggruppamenti)

Crea `immo_raggruppamenti` e `immo_beni.raggruppamento_id` (idempotente; su un tenant nuovo li crea già la migrazione iniziale, che crea `immo_raggruppamenti` prima di `immo_beni`). Poi ogni terreno principale con collegamenti `PARTE_DI_FONDO` aperti diventa un ramo `FONDO` con nome = codice del terreno, che contiene il principale e le particelle; i `PARTE_DI_FONDO` vengono eliminati, `PERTINENZA` e `FABBRICATO_SU_PARTICELLA` restano. Si ferma senza scrivere ed elenca i casi dubbi: `PARTE_DI_FONDO` chiusi (si perderebbero), una particella in più fondi, un terreno sia principale sia parte di un altro fondo, un terreno già in un raggruppamento. Se un tenant ha `PARTE_DI_FONDO`, `immo_beni_collegamenti` perde righe: rilasciare con `PROMOTE_PERDITA_CONSENTITA="immo_beni_collegamenti"`.

### Migrazione diritti e conduttori nella relazione unica (2026112501_relazione_unica)

La migrazione di modulo sposta `immo_diritti_immobile`/`immo_proprietari` e `immo_assegnazioni_conduttore`/`immo_conduttori` in `core_relazioni` (entity_type `IMMOBILE`) e poi elimina le quattro tabelle; il ritorno e' dal backup (`downgrade` non supportato). Tipi secondo la mappa `tipo_diritto` (PROPRIETARIO/COMPROPRIETARIO -> `proprieta`, ...); le quote percentuali diventano frazioni (denominatore massimo 24, altrimenti `p*100/10000` con riga "quota da ricontrollare" nel log); `note_proprietario` va in `dati.note_ruolo`; i documenti `PROPRIETARIO` passano al soggetto. Si ferma senza scrivere se trova due diritti aperti (stesso soggetto+tipo+bene dopo la mappatura, anche con `data_fine` futura) o date non `YYYY-MM-DD`. Va eseguita solo tramite `scripts/sync_modules.py` dopo `alembic -x schema=all upgrade head` (servono colonne quota e tipi di relazione sincronizzati).

**Rilascio di questa fase.** La migrazione elimina quattro tabelle in ogni schema tenant e cancella righe da `core_permissions`/`core_role_permissions`: il controllo di `promote.sh` le segnalerebbe come perdite. Rilasciare con:

```bash
PROMOTE_PERDITA_CONSENTITA="immo_proprietari immo_diritti_immobile immo_conduttori immo_assegnazioni_conduttore core_permissions core_role_permissions" scripts/promote.sh
```
