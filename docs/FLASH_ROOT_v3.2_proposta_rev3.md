# FLASH/QUAX — ROOT v3.2 proposta

**Specifiche scientifiche e tecniche per il nuovo formato production compact**  
**Data:** 11 dicembre 2026 (revisione 3)  
**Stato:** decisioni progettuali consolidate; implementazione e validazione sui pilot da effettuare.  
**Repository:** `FLASH-HFGW/analysis`, branch `experimental/root-v32`.

## 1. Obiettivi e perimetro

Produrre un ROOT per run, indicativamente inferiore a **250 MB** (MB decimali), che conservi le informazioni scientifiche necessarie per la ricerca di burst HFGW, la caratterizzazione del rumore e il monitoraggio dell'esperimento. Il RAW MIDAS rimane il riferimento originale per analisi che richiedano la serie temporale completa.

La proposta parte dalla v3.2 production compact v2 dei pilot, preserva i prodotti non spettrali nativi v3.1 e i cataloghi scientifici compact v3.2, salvo le modifiche esplicite elencate qui. Non introduce un nuovo algoritmo di ricerca, ma aggiorna il template del matched filter sulla base delle misure VNA e razionalizza i prodotti archiviati.

### Riepilogo delle decisioni

| Componente | Configurazione proposta |
|---|---|
| Metadati, ODB, VNA, temperature, timing, data quality, provenance | Invariati rispetto ai prodotti esistenti |
| Statistiche e anomalie native v3.1 | Conservate |
| Spettro medio globale | PSD bilaterale a 10 Hz, tre modi |
| Spettri intermedi e PSD per finestra | Eliminati dal prodotto archiviato, eccetto diagnostica del matched filter |
| Cataloghi burst v3.2 | Policy production compact v2, invariata nella logica di retention |
| Event ADC snippets | Sei canali int16 simultanei; pre 16 µs, post 24 µs; merging invariato |
| Random noise ADC snippets | Uno al secondo, durata 1 ms; nessun quiet sample separato |
| Nuove distribuzioni statistiche | I, Q, ampiezza AC, fase, costellazioni I/Q, differenze di fase tra modi |
| Covarianza | Matrice 6 × 6 per i sei canali, oltre alle statistiche native |
| Matched filter | Un template per modo; τ_A = 0,8 / 0,8 / 0,4 µs |
| Soglia matched filter | SNR complesso ≥ 6, da rivalidare |
| Coincidenze | Finestre di 1, 2 e 3 µs; primaria 2 µs |
| Configurazione | File JSON versionato; parametri scientifici e operativi non hard-coded; snapshot effettivo nel ROOT |
| VNA online dal run 06753 | Conservazione fit e risposte; diagnostica e warning soltanto, nessun autotuning |
| Dimensione obiettivo | < 250 MB/run, da verificare sui 15 pilot |

## 2. Informazioni native v3.1 da preservare

- Identità del run, BOR/EOR, configurazione di acquisizione, ODB, misure VNA archiviate, temperature e configurazione RF disponibile.
- Frequenza di campionamento, mapping dei canali, conversione ADC count → volt, convenzione I/Q e provenance della calibrazione.
- Timing MIDAS, ordinali dei campioni ricevuti, segmenti continui, informazioni PPS, anomalie e qualità dell'acquisizione. Non attribuire una precisione UTC o una misura di perdite hardware non certificata.
- Statistiche globali e per finestre temporali: media I/Q, RMS e AC RMS, media e deviazione standard dell'ampiezza, momenti terzo e quarto, varianze I/Q, covarianza intra-modo, pseudo-covarianza complessa normalizzata, massimo, clipping e diagnostica Parseval ove applicabile.
- Istogramma nativo dell'ampiezza |z|, 512 bin per modo, con assi e conteggi.
- Cataloghi e statistiche delle anomalie native v3.1, con definizioni originali (centering e RMS locali alla finestra), senza confonderle con gli episodi BurstV32 basati sul RMS globale.
- Provenance RAW, checksum, identità del software/configurazione, schema, policy e validazione.

La conservazione delle informazioni native si riferisce ai dataset effettivamente presenti nella baseline compact validata; l'inventario finale e le dipendenze dei reader devono essere verificati oggetto per oggetto. L'unica famiglia esplicitamente autorizzata alla riduzione qui è quella degli spettri di monitoraggio indicata nella sezione 3.

## 3. Prodotti spettrali

Per i tre modi TM010, TM011 e TM012 conservare una PSD media bilaterale da FFT complessa I/Q, espressa in V²/Hz al piano ADC. La convenzione del codice è z = I − i Q_hardware.

| Parametro | Valore |
|---|---|
| Frequenza di campionamento | 5 MHz |
| Banda digitale | 5 MHz, bilaterale, in ordine fftshift |
| Granularità archiviata | 10 Hz |
| Bin per modo | 500.000 |
| Tipo proposto | float32, con accumulo e rebinning in float64 |
| Payload dei valori | 6.000.000 byte per tre modi, non compressi |

Calcolare la media incoerente delle PSD, non la media dei coefficienti complessi. Il rebinning da 1 Hz a 10 Hz deve essere conservativo in potenza: per bin uniformi, media dei dieci valori di densità; per bin non uniformi, media pesata sulle larghezze. Verificare che Σ PSD × Δf sia conservata entro la tolleranza numerica dichiarata.

Conservare unità, origine/edges dei bin, larghezza, normalizzazione, numero di finestre e campioni effettivamente utilizzati. Non duplicare inutilmente l'asse delle frequenze. Preservare la convenzione di binning della baseline; verificare esplicitamente i bordi e la separazione delle sideband in eventuali macro di rebinning.

**Copertura temporale:** l'implementazione v3.1 della mean PSD usa finestre complete da 1 s. Un run tipico di 209,7152 s comprende 209 finestre complete; l'eventuale residuo non contribuisce alla stessa media. Dichiarare questa copertura nel prodotto e non cambiare silenziosamente la definizione. L'eventuale inclusione dei residui con una diversa stima spettrale richiederebbe una decisione separata.

Eliminare dalla proposta di archivio:

- mean PSD a 1 Hz (sostituita dalla mean PSD a 10 Hz);
- window PSD a 100 Hz per singola finestra;
- short PSD globali Hann e rectangular, ed eventuali prodotti spettrali intermedi non richiesti, dopo verifica dell'inventario.

La perdita delle short PSD significa che non è possibile ricostruire esattamente i corrispondenti spettri medi dell'intero run dai soli snippet. Gli snippet permettono invece analisi locali. Rimangono le statistiche scalari per finestra. **Non eliminare le PSD di training o i kernel utilizzati dal matched filter.**

Il possibile salvataggio di coefficienti complessi ad alta risoluzione in una banda ristretta attorno alle risonanze resta fuori dalla configurazione base, in attesa del parere di Tomas e della definizione degli obiettivi CW. Non è necessario per il rebinning della PSD, ma sarebbe rilevante per analisi coerenti a lungo termine.

## 4. Cataloghi scientifici BurstV32

Conservare la semantica della production compact v2, senza reintrodurre il catalogo completo degli episodi isolati a 3 RMS. Mantenere conteggi e statistiche aggregate a 3/5/7 RMS, gli episodi individuali a 5 e 7 RMS e i riferimenti/antenati a 3 RMS necessari alle associazioni mantenute. Non alterare gli episodi nativi v3.1.

I trigger threshold v3.2 usano |z − mean_run(z)| e il complex AC RMS globale del run; gli episodi non attraversano discontinuità di acquisizione. Gli episodi sopra soglia sono intervalli contigui, con stop esclusivo e picco identificato secondo le regole del codice.

Conservare, secondo la policy compact già validata:

- catalogo threshold: modo, segmento, soglia RMS, inizio/stop/picco, ampiezza di picco e riferimento ADC;
- catalogo matched: segmento, modo, arrival index, SNR, ampiezza complessa (reale e immaginaria), fase, neighbor residual e riferimento ADC;
- tag, coincidenze a due e tre modi, associazioni threshold–matched e lag;
- relazioni gerarchiche tra soglie, cluster temporali, coincidenze multithreshold e background da time shifts, con le finestre di 1/2/3 µs e primaria di 2 µs;
- schema, definizioni, metadati e diagnostica scientifica del filtro.

La modifica del template cambierà legittimamente il catalogo matched e le associazioni/background che ne dipendono. Non richiedere uguaglianza dei candidati matched rispetto al vecchio template a 2 µs. I prodotti threshold indipendenti dal matched filter devono invece rimanere invariati a parità di input e definizioni.

## 5. Event ADC snippets

Conservare la policy compact corrente: waveform dei candidati matched e degli episodi a 5/7 RMS, con intervalli condivisi quando sovrapposti o adiacenti nello stesso segmento.

| Parametro | Valore |
|---|---|
| Canali | 6 int16 originali simultanei (3 coppie I/Q) |
| Sample rate | 5 MHz (200 ns per campione) |
| Pre-peak / arrival | 16 µs = 80 campioni |
| Post-peak / arrival | 24 µs = 120 campioni |
| Campione centrale | Incluso |
| Lunghezza nominale | 201 campioni, N/fs = 40,2 µs |
| Payload nominale | 2.412 byte non compressi |
| Separazione FFT nominale | 24,8756 kHz |

Mantenere estensione fino allo stop dell'episodio se necessario, merging degli intervalli e clipping ai bordi dei segmenti. Gli snippet non hanno durata fissa: quelli estesi o uniti consentono bin FFT più stretti, quelli clipped possono avere bin più larghi. Conservare indici start, stop esclusivo, segmento e ADC offset, con integrità dei riferimenti e nessuna duplicazione dei campioni quando condivisi.

## 6. Random noise ADC snippets — nuovo prodotto

- Un intervallo casuale di **1 ms (5.000 campioni)** per ogni secondo completo di acquisizione, indipendentemente da threshold e matched filter. Circa 209 intervalli per il run tipico.
- Tutti e sei i canali int16 originali simultanei, lossless. Risoluzione FFT locale di 1 kHz.
- Selezione riproducibile con seed deterministico associato al run e alla versione della policy; distribuire il campionamento lungo il run senza scegliere in base all'ampiezza.
- Non attraversare discontinuità; registrare secondi non eleggibili e policy per i residui. La selezione deve essere uniforme tra gli start validi nello strato temporale, senza veto sugli eventi.
- Per ciascun intervallo: segmento, start, stop, riferimento ADC (e offset interno se l'intervallo appartiene a un blocco merged), RMS dei tre modi, conteggi/flag di episodi 3/5/7 RMS sovrapposti e presenza di candidati matched. Calcolare questi metadati prima della compattazione dei cataloghi, per non perdere le informazioni a 3 RMS.
- Non produrre una seconda popolazione di quiet snippets. Una selezione quiet può essere effettuata a posteriori sulla popolazione random; il numero di finestre quiet non è garantito.
- Preferire il riuso della struttura ADC e del meccanismo di merging già esistente, con un catalogo random dedicato e riferimenti esatti.

Payload nominale: 209 × 5.000 × 6 × 2 = **12,54 MB/run non compressi**, prima di merging, compressione e metadati. I campioni di rumore assenti nei ROOT attuali devono essere estratti durante l'accesso al RAW; non possono essere ricostruiti dal solo file compact.

## 7. Nuovi istogrammi e correlazioni sull'intero run

Preservare tutte le statistiche native v3.1, inclusi istogramma |z| a 512 bin e covarianza I/Q intra-modo. Aggiungere i seguenti prodotti usando la popolazione completa di campioni validi, non soltanto gli snippet.

| Nuovo prodotto | Binning indicativo | Payload contatori int64, tre modi |
|---|---|---:|
| Istogrammi separati I e Q | 1.024 bin per componente | 49.152 B |
| Istogramma ampiezza AC | 1.024 bin per modo | 24.576 B |
| Istogramma fase | 360 bin per modo | 8.640 B |
| Costellazione I/Q 2D | 256 × 256 bin per modo | 1.572.864 B |
| Differenze di fase | 360 bin per ciascuna delle 3 coppie di modi | 8.640 B |
| Matrice covarianza sei canali | 6 × 6, float64 | 288 B |
| **Totale indicativo** | | **1.664.160 B (~1,66 MB)** |

Usare conteggi interi a 64 bit, assi espliciti o descritti mediante metadati, unità, regole di underflow/overflow e numero totale dei campioni. Conservare o rendere derivabile la matrice di correlazione normalizzata dalla covarianza.

**Convenzioni da fissare nell'implementazione (proposta):** istogrammi I/Q e costellazioni sui valori originali convertiti in volt, così da conservare anche il DC offset; ampiezza AC e fase sul segnale centrato rispetto alla media globale del run, coerentemente con BurstV32. Definire l'esclusione/contabilizzazione dei campioni a fase indefinita. Per le differenze di fase usare arg(z_i,c × conj(z_j,c)), con ordine delle coppie esplicito, wrapping e riferimento I/Q dichiarati. Le differenze di fase sono diagnostiche al piano ADC; non implicano coerenza fisica RF calibrata tra i modi.

Il binning effettivo e gli intervalli degli assi devono essere scelti e documentati per non perdere le code o rendere inutilmente grossolana la regione del rumore. Il centering globale richiede che la media finale sia disponibile; verificare come sfruttare il passaggio/deferred spool esistente o una statistica equivalente, senza introdurre un secondo passaggio RAW o memoria eccessiva senza autorizzazione. Non sostituire le distribuzioni esatte con un'approssimazione locale non dichiarata.

## 8. Matched filter — nuova configurazione

### 8.1 Motivazione e template

Usare un solo template esponenziale complesso causale per modo, pesato per lo spettro del rumore:

`h_m(t) = Θ(t) exp(−t/τ_A,m) exp(i 2π f_IF,m t)`.

La costante di decadimento dell'ampiezza della cavità è `τ_A = Q_L / (π f_0)`; quella dell'energia è τ_A/2. Le medie VNA recenti recuperate (19 novembre–3 dicembre, 42 fit/sessioni) motivano la scelta di valori fissi rappresentativi per ciascun modo, non un template bank e non una calibrazione automaticamente distinta per ogni run.

| Modo | Misure | Media τ_A ± dispersione [µs] | Intervallo osservato [µs] | **τ_A scelto [µs]** |
|---|---:|---:|---:|---:|
| TM010 | 16 | 0,781 ± 0,090 | 0,618–0,919 | **0,8** |
| TM011 | 14 | 0,809 ± 0,063 | 0,691–0,889 | **0,8** |
| TM012 | 12 | 0,396 ± 0,027 | 0,366–0,449 | **0,4** |

Si tratta di medie aritmetiche non pesate sui fit disponibili; la dispersione non è un errore sistematico di calibrazione. L'archivio VNA Phase C completo non è stato riesaminato in questa sessione e alcuni fit hanno criticità o associazioni di run non certificate. I parametri sono motivati dai dati, non una misura end-to-end certificata della risposta impulsiva al piano ADC.

**Valori approvati per la proposta:**

```json
{
  "decay_times_s": {
    "TM010": 8e-7,
    "TM011": 8e-7,
    "TM012": 4e-7
  }
}
```

Questi valori sono letti dal file di configurazione, non definiti nel sorgente.

Sostituire il default provvisorio uniforme a 2 µs con questi valori. Mantenere la frequenza digitale IF specifica di run e modo derivata dalla configurazione RF/LO e dalla convenzione I/Q del codice, senza imporre 1,25 MHz indiscriminatamente. I fit VNA online non possono modificare né il centro IF né le costanti di decadimento o altri parametri della ricostruzione. Qualsiasi modifica richiede una nuova configurazione esplicitamente approvata.

### 8.2 Parametri del filtro

| Parametro | TM010 | TM011 | TM012 |
|---|---:|---:|---:|
| τ_A [µs] | 0,8 | 0,8 | 0,4 |
| Supporto nominale template 8τ [µs] | 6,4 | 6,4 | 3,2 |
| Campioni nominali template (ceil(8τ fs)) | 32 | 32 | 16 |
| Coefficienti nominali kernel (2N+1) | 65 | 65 | 33 |
| Soglia SNR complesso | 6 | 6 | 6 |

Mantenere il metodo già implementato:

- Stima del rumore Welch bilaterale, Hann, overlap 50%, detrending costante, griglia 8.192 bin (610,3515625 Hz a 5 MHz). Di norma training sulla prima metà del primo evento digitizer del segmento continuo; nel run 01429 erano 524.288 campioni (104,8576 ms). Non fissare questa lunghezza per tutti i run.
- PSD floor = 10⁻⁴ della mediana della PSD; kernel a supporto finito ottenuto dalla IFFT del template pesato per la PSD, con normalizzazione ad ampiezza complessa unitaria per un'iniezione allineata.
- Stima dell'ampiezza complessa per convoluzione e SNR = |â| / sqrt(E[|â_noise|²]). La soglia 6 è una statistica complessa, non una significatività gaussiana di 6σ.
- Massimo locale entro un raggio di 8 µs (40 campioni); non è un dead time hardware. Mantenere le regole di parità dei picchi, i guard ai confini e l'esclusione del training secondo il codice. Ricalcolare il guard in funzione della nuova lunghezza dei kernel (nominalmente max(N_template)+40+1 = 73 campioni per 5 MHz, contro 121 del template precedente), senza fissare il valore storico.
- Coincidenze, cataloghi, finestra ADC pre/post e retention invariati. Non adottare una banca di template.
- Eventuali PSD ereditate da un predecessore devono superare la verifica di compatibilità con il nuovo template; non riusare kernel o normalizzazioni del template a 2 µs. La normale configurazione usa il rumore del run stesso.

Nel ROOT conservare identità/versione del template, τ, frequenza IF, frequenza di campionamento, numero effettivo di campioni del template, PSD di training, kernel complesso, floor, RMS del filtro, origine/intervallo del training, parametri di ricerca, policy e provenienza della scelta VNA. Conservare i parametri esatti effettivamente utilizzati, non solo i valori nominali della tabella.

**Non ci sono altri cambiamenti algoritmici concordati.** La soglia SNR 6, il raggio di massimo locale, le finestre di coincidenza e la strategia di stima del rumore restano quelli esistenti. Resta necessaria la validazione della risposta del nuovo filtro e del false alarm rate, inclusa la limitazione del modello di rumore ordinario complesso (non modella esplicitamente la covarianza complementare).

## 9. Configurazione esterna — requisito di produzione (11 dicembre)

Tutti i parametri scientifici e operativi modificabili devono risiedere in un file di input JSON versionato, ad esempio `config/root_v32_production.json`. Non mantenere default scientifici nascosti o duplicati nei diversi script. Le costanti matematiche e gli invarianti del formato non sono parametri di tuning. Distinguere le impostazioni di analisi dalle grandezze fisiche misurate/registrate in MIDAS (sample rate, mapping ADC, RF/LO, BOR/EOR): queste ultime rimangono dati di acquisizione, con relativa provenienza e controlli di coerenza.

Inventariare i parametri in tutti gli script della pipeline, non soltanto nel matched filter. Sezioni minime: `spectra`, `threshold`, `matched_filter`, `coincidences`, `event_snippets`, `noise_snippets`, `histograms`, `vna_validation`, `output`, `processing`, oltre a versione e schema di configurazione. Includere granularità e finestre PSD, soglie, decay time, moltiplicatore del supporto, Welch (lunghezza, overlap, detrending, training), floor, massimo locale, coincidenze, numero e regole dei time shifts, retention, binning e assi, strategia seed, compressione, chunk size e limiti operativi. I valori derivati (numero campioni, kernel, guard, centro IF da configurazione RF/LO) si calcolano a partire dagli input, senza duplicazione manuale.

- Validare schema, tipi, unità esplicite, intervalli e compatibilità prima di elaborare. Parametri obbligatori assenti o incoerenti: errore esplicito, non fallback silenzioso.
- Producer, reader (tramite metadati incorporati), validator e job wrapper devono condividere il contratto di configurazione. Il validator verifica i parametri realmente applicati, senza ricorrere ai vecchi default.
- Congelare una configurazione per ogni campagna/attempt. Salvare nel ROOT il JSON di input e la configurazione effettiva risolta (inclusi valori derivati, fonti MIDAS e eventuali override autorizzati), digest SHA-256, versione schema, commit software e identificativo della policy. Definire la serializzazione usata per il digest; riportare il digest anche nei receipt.
- Separare i segreti e le credenziali dalla configurazione archiviata. Non scrivere token o password nel ROOT.

## 10. Fit VNA online e warning diagnostici — requisito dal run 06753

Run di riferimento indicato dall'utente: **6753, QUAX Run3 SubRun70 axion, 11 Dec 2026 — 120 min**. Da questo run sono attesi nell'ODB VNA tre fit online, con parametri di fitting utilizzati e risposte. Prima di implementare l'estrattore, ispezionare in sola lettura il RAW/ODB effettivo del run 06753, sia BOR che EOR (ed eventuali aggiornamenti presenti nel flusso MIDAS). I percorsi ODB dei tre risultati sono stati forniti dall'utente:

| Record ODB | Modo atteso (mapping da verificare sui record) |
|---|---|
| `/Equipment/VNA/Fit/Result_mode1` | TM010 |
| `/Equipment/VNA/Fit/Result_mode2` | TM011 |
| `/Equipment/VNA/Fit/Result_mode3` | TM012 |

Registrare questi percorsi nel JSON di configurazione. Il mapping proposto segue l'ordine nominale dei modi e deve essere verificato attraverso i metadati e le frequenze dei fit reali. Lo schema interno e i valori dei tre record non sono ancora stati ispezionati direttamente; non inventare le sottochiavi, i tipi o le unità. Leggere integralmente ciascun record e gli eventuali parametri di input correlati nell'albero `/Equipment/VNA/Fit`, dopo averne identificato la struttura. Conservare timestamp, unità, configurazione di fit, valori iniziali/limiti se presenti, risultati e relative incertezze, stato del fit e residui, frequenze e risposte misurate/fitted (incluse componenti complesse ove presenti). Conservare la rappresentazione ODB originale e una vista normalizzata per la diagnostica; non duplicare le tracce senza necessità. Non attribuire un fit BOR/EOR a tutto il run se il suo intervallo di validità non è noto.

**Policy vincolante: diagnostic only.** I fit online non impostano automaticamente tau, frequenza IF, soglie, kernel o qualsiasi altro parametro di analisi. I tau del filtro restano 0,8 / 0,8 / 0,4 µs, letti dalla configurazione approvata; il centro IF resta derivato dalla configurazione RF/LO prevista. Un fit anomalo genera un warning, non modifica o interrompe la ricostruzione per il solo scostamento. Nessun veto implicito sui candidati. Un eventuale autotuning richiederebbe una decisione separata e una nuova policy.

Per ciascun fit valido calcolare tau_VNA = Q_L/(pi f0), distinguendo il decadimento di ampiezza da quello di energia. Se è disponibile un tau diretto, verificare definizione e unità prima del confronto. Calcolare delta_tau_rel = (tau_VNA - tau_config)/tau_config. Valutare anche f0 rispetto a un riferimento RF esplicitamente definito e compatibile con il modo (non confrontare direttamente RF e IF); se disponibile, confrontare Q_L con un riferimento documentato. Non inventare riferimenti in loro assenza. Valutare la qualità del fit secondo le metriche effettivamente presenti, distinguendo errore numerico, fit non convergente e dato mancante da un vero scostamento.

**Proposta iniziale di tolleranza, non ancora approvata:** warning se |delta_tau_rel| > 25%. Equivale a intervalli [0,60; 1,00] µs per TM010/TM011 e [0,30; 0,50] µs per TM012. La tolleranza deve essere nel JSON, modificabile per modo se necessario. Per frequenza, Q e qualità del fit definire eventuali soglie dopo aver ispezionato i nuovi record e i riferimenti; non fissare valori arbitrari. Esempio illustrativo (non configurazione completa eseguibile):

```json
{
  "matched_filter": {
    "decay_times_s": {"TM010": 8e-7, "TM011": 8e-7, "TM012": 4e-7},
    "template_decay_multiples": 8,
    "snr_threshold": 6,
    "local_max_radius_s": 8e-6,
    "welch_nfft": 8192,
    "welch_window": "hann",
    "welch_overlap_fraction": 0.5,
    "psd_floor_relative_to_median": 0.0001
  },
  "vna_validation": {
    "first_expected_run": 6753,
    "fit_result_paths": {
      "TM010": "/Equipment/VNA/Fit/Result_mode1",
      "TM011": "/Equipment/VNA/Fit/Result_mode2",
      "TM012": "/Equipment/VNA/Fit/Result_mode3"
    },
    "policy": "diagnostic_only",
    "tau_relative_warning_fraction": 0.25
  }
}
```

Persistenza: warning strutturato nel ROOT (run, modo, snapshot, fit ID/timestamp, quantità, valore configurato, valore osservato, scostamento, soglia, stato fit, motivo, severity), log di ricostruzione e riepilogo run/receipt. Distinguere `OK`, `WARNING`, `INVALID_FIT`, `MISSING`, `NOT_APPLICABLE` e `NOT_EVALUATED` per confronti privi di riferimento valido. Per run precedenti al 06753 la mancanza dei nuovi fit è attesa; da quel run segnalare l'assenza o l'incompletezza senza interrompere per questo motivo. I criteri di integrità RAW preesistenti restano invariati.

Test dedicati: estrarre i tre fit reali del 06753, verificare corrispondenza mode/risposte/unità e provenance BOR/EOR, generare warning con fit sintetici sopra/sotto soglia e mancanti/non validi; dimostrare che modificare esclusivamente i fit diagnostici non modifica parametri applicati, kernel, soglie, cataloghi matched o selezione ADC a parità di dati e configurazione di analisi. Il run 06753 è un test diagnostico mirato, non autorizza estensione del batch dei 15 pilot. Misurare separatamente il payload VNA, particolarmente per il run di 120 minuti; il target e la stima del run tipico di 209,7 s non si possono estrapolare direttamente a una durata così diversa.

## 11. Storage — stima preliminare

| Voce | Stima |
|---|---:|
| Baseline compact senza le vecchie PSD (stima precedente sul 05003) | ~195,54 MB |
| PSD media a 10 Hz | 6,00 MB non compressi |
| Random noise snippets | 12,54 MB non compressi |
| Nuovi istogrammi/covarianza | 1,66 MB non compressi, esclusi assi/metadati |
| **Totale indicativo** | **~216 MB/run** |
| Margine indicativo rispetto a 250 MB | ~34 MB |

La precedente ripartizione dei byte del 05003 non è stata ricertificata direttamente sui file binari in questa sessione. Il totale combina stime di oggetti compressi esistenti e payload non compressi nuovi; non è una misura del ROOT risultante né un limite superiore garantito. Compressione, overhead, distribuzione degli eventi e nuovi candidati matched possono modificare sensibilmente la dimensione. Non modificare la retention scientifica per rispettare il target senza esplicita decisione.

## 12. Validazione prima della produzione

La specifica è approvata come proposta, non costituisce un'autorizzazione alla pubblicazione o alla campagna massiva. Implementare e testare su file separati; non modificare i ROOT pilot originali.

1. Inventario oggetto-per-oggetto della baseline v3.2 compact v2 e nuova policy/schema versionata, con reader e validator aggiornati. Verificare la conservazione dei dataset nativi non spettrali e dei cataloghi threshold/retention. Gestire in modo esplicito l'incompatibilità dei reader che si aspettano mean PSD a 1 Hz o window PSD.
2. Verifica PSD: unità, coverage, asse bilaterale, normalizzazione e conservazione della potenza rispetto alla baseline. Verificare rebinning 10→100/300 Hz e gestione dei bordi.
3. Verifica istogrammi: conteggi, assi e overflow, popolazione, DC centering, fasi e covarianza, confronto con calcolo indipendente sui RAW. Misurare il costo computazionale, non solo la dimensione.
4. Verifica random snippets: riproducibilità, selezione indipendente dai trigger, copertura temporale, assenza di crossing dei gap, corrispondenza bitwise ADC↔RAW, integrità dei riferimenti e accuratezza dei flag eventi.
5. Verifica matched filter: confronti con iniezioni sintetiche in rumore reale, recupero SNR, ampiezza, fase, arrival time, efficienza, falsi trigger e coincidenze accidentali; confronto con il riferimento a 2 µs senza pretendere identità degli output matched. Rivalidare la soglia 6 e la compatibilità del modello di rumore.
6. Misurare dimensioni effettive compresse per oggetto/run, RSS, CPU/wall time e spazio temporaneo. Obiettivo <250 MB/run e RSS indicativamente ≤3–4 GB. Conservare il processing chunked e limitare le nuove dipendenze. Prima dei 15 pilot effettuare un test singolo; nessuna estensione oltre il perimetro pilot senza validazione e approvazione.
7. Verificare la riproducibilità tramite checksum, manifest e record di validazione; non pubblicare prodotti canonici prima dell'approvazione e della verifica del contratto di promozione.
8. Audit dei parametri hard-coded, validazione del JSON e confronto tra configurazione risolta e ROOT; test dei warning VNA e prova di invarianza della ricostruzione rispetto alle sole informazioni di fit online (sezioni 9–10).

## 13. Punti aperti e stato

- Conferma di Tomas sull'adeguatezza della PSD a 10 Hz e sull'eventuale prodotto complesso in banda ristretta; quest'ultimo non incluso nella configurazione base.
- Definizione tecnica degli assi/binning e della gestione del centering globale dei nuovi istogrammi, nonché del catalogo random e dei suoi riferimenti.
- Validazione scientifica del matched filter con i nuovi τ e verifica della risposta RF→ADC; il template resta un modello fisicamente motivato, non una calibrazione assoluta.
- Verifica sperimentale di dimensioni e prestazioni, aggiornamento dello schema, dei reader, del validator e della procedura di pubblicazione.
- Inventario dei parametri dei codici e definizione del contratto JSON. Ispezione del contenuto dei tre record ODB del run 06753 (percorsi già identificati) e approvazione delle tolleranze dei warning; il 25% è una proposta iniziale, non un valore già concordato.

Nessuna modifica al codice, ai ROOT o al repository è stata eseguita per redigere questo documento.

## Riferimenti tecnici

- [Codice native v3.1 — analyze_midas_iq_v3.py](https://github.com/FLASH-HFGW/analysis/blob/main/examples/analyze_midas_iq_v3.py)
- [Gestione spettri v3.1 — iq_compact_spectra.py](https://github.com/FLASH-HFGW/analysis/blob/main/examples/iq_compact_spectra.py)
- [Design ROOT v3.2](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/docs/ROOT_V3_2_DESIGN.md)
- [Implementazione matched filter](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/examples/iq_burst_filter.py)
- [Scansione e retention v3.2](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/examples/reconstruct_iq_v32.py)
- [Ricostruzione single-pass v3.2](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/examples/reconstruct_iq_v32_single.py)
- [Generatore delle configurazioni dei run](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/campaign/root_v32/inventory.py)
- [Matched-filter calibration and provenance](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/docs/ROOT_V3_2_MATCHED_FILTER_CALIBRATION.md)
- [Campagna 05000–05205 e misure VNA del 3 dicembre](https://github.com/FLASH-HFGW/analysis/blob/experimental/root-v32/docs/ROOT_V3_2_CAMPAIGN_05000_05205.md)
- Presentazione *FLASH/QUAX — VNA Calibration and Cavity Characterization*, 25 novembre 2026, slide 13–16, file `flash_quax_vna_calibration (3).pptx`.


### Stage 1 amendment — native anomaly population trees

The Stage 1 production-compact policy is `3.2-production-revision3-compact-v2-no-native-population`. It excludes only `TM010/Anomalies/population`, `TM011/Anomalies/population` and `TM012/Anomalies/population`. The native `Anomalies/episodes` catalogs remain mandatory and are preserved unchanged. This is an explicit output-schema/policy change; readers requiring the legacy population catalogs must declare incompatibility or be adapted.


### Stage 2 amendment — remove native v3.1 anomaly catalogs and computation

The Stage 2 production-compact policy is `3.2-production-revision3-compact-v3-no-native-anomalies`. It excludes `TM010/Anomalies/episodes`, `TM011/Anomalies/episodes`, `TM012/Anomalies/episodes` and the corresponding three `population` trees. Revision 3 production sets `processing.native_anomalies=false`, disabling the legacy local-window anomaly calculation while preserving shared statistics and all BurstV32 products. Historical v3.1 production remains enabled and compatible by default. Readers requiring the removed catalogs must report explicit schema incompatibility.
