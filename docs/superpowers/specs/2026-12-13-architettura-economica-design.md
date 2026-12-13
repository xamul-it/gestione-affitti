# Architettura economica: contabilità, affitti, condominio — mappa

Data: 2026-12-13 · Stato: **decisa con l'utente** (punto di partenza per le
spec dei singoli moduli). Quadro normativo:
`2026-12-13-affitti-lungo-quadro-normativo.md`.

## Perché

L'utente vuole che `affitti_lungo` calcoli le imposte (registro, bollo,
cedolare, ISTAT con arretrati) e prepari i dati per RLI e F24, e che gli
incassi si seguano anche dalla banca (estratto conto caricato, poi forse
collegamento diretto) con riconciliazione. Gli stessi soldi passano anche da
`affitti_brevi` (soggiorni, commissioni, tassa di soggiorno) e da un futuro
modulo `condominio` (millesimi, rate). Un estratto conto contiene tutto:
la riconciliazione non può stare in un modulo di dominio.

## Decisione: modulo `contabilita` unico (strada A)

| Modulo | Possiede | Scrive in contabilità | Legge da contabilità |
|---|---|---|---|
| `contabilita` (nuovo) | titolari, conti, partite (crediti/debiti attesi con bene, soggetti, quote), movimenti (cassa/banca), riconciliazione, catalogo voci | — | — |
| `affitti_lungo` | contratti (parti, beni, tipologia, regime), canone, ISTAT, oneri accessori, calcolo imposte, dati RLI/F24 | canoni, acconti spese, conguagli, imposte da pagare | stato pagamento di canone e spese |
| `affitti_brevi` | prenotazioni, soggiorni, tassa di soggiorno | incassi soggiorni, commissioni, tassa da versare | stato pagamenti |
| `condominio` (nuovo) | condomini, tabelle millesimali, preventivo/consuntivo, riparto | rate dei condomini | rate pagate, morosità |
| `immobili` | solo beni e relazioni | — | — |

Regole:
- **Ogni conto e ogni partita ha un titolare = soggetto anagrafico** (persona,
  società, condominio). Così reggono più locatori (quote), usufrutto e i conti
  del condominio.
- I moduli di dominio **scrivono e leggono solo tramite il servizio** di
  contabilità (principio di `2026-09-14-module-communication-architecture`);
  la contabilità non conosce i moduli che la usano. Ricalcolo idempotente con
  chiave di calcolo; mai sovrascrivere ciò che è pagato o corretto a mano.
- **Non** è partita doppia: per i locatori azienda la contabilità vera è del
  commercialista; qui al più un'esportazione.
- In `affitti_lungo` serve almeno sapere **se canone e spese sono stati
  pagati**: rate con stato (aperta, parziale, pagata, in ritardo) e "Registra
  incasso" dalla scheda del contratto, senza aprire la contabilità.
- Banca: prima **import file** (CSV/Excel con mappatura per banca, poi CBI e
  CAMT.053), riconciliazione proposta (importo, data, IBAN/nome, causale) e
  confermata a mano; collegamento PSD2 più avanti (servizi esterni, consenso
  ogni 90 giorni) → issue.
- Calcoli fiscali **di contratto** in `affitti_lungo`; il riepilogo annuo della
  cedolare per soggetto è una vista; file telematici RLI/F24 secondo specifiche
  tecniche = passo successivo ai dati quadro per quadro.

Questa decisione **supera la collocazione** di
`2026-11-12-costi-ricavi-design.md` (registro costi/ricavi in immobili, mai
implementato): voci, nature, chi anticipa/chi sostiene, quote per soggetto,
riaddebiti e `registra_calcolato` si spostano nel modulo `contabilita`.

Pulizia prevista: millesimi, tabelle millesimali e condomini da `immobili` a
`condominio`; spese e ripartizioni di `affitti_lungo` eliminate (vuote in
collaudo); tecnici di `affitti_lungo` eliminati (ci sono gli incarichi sul
bene); spese ricorrenti di immobili → partite.

## Ordine dei progetti (ognuno con la sua spec)

1. **Contabilità fase 1**: titolari, conti, voci, partite con quote,
   inserimento manuale, incasso/pagamento manuale, scadenze.
2. **Affitti — modello del contratto**: parti (più locatori e conduttori,
   natura), più beni con proposta pertinenze (`SelettoreBeni`), tipologie,
   regime; relazione conduttore sul bene dal contratto; via i tecnici.
3. **Affitti — canone, ISTAT, oneri accessori** → partite, stato pagato.
4. **Affitti — imposte, dati RLI e F24** → partite da pagare.
5. **Contabilità — import estratti conto e riconciliazione**.
6. **Condominio** (millesimi, preventivo/consuntivo, rate).
7. **Affitti brevi** sulla contabilità; agrario (denuncia annuale), concordato
   Bologna (fasce); eventuale PSD2.

## Domande aperte

- Modulo condominio: per gli edifici dell'utente senza amministratore
  (riparto tra proprietari) o anche per un amministratore professionista con
  più condomini e rendiconti? Da decidere prima del progetto 6.
- Punti normativi da verificare: §6 del quadro normativo.
