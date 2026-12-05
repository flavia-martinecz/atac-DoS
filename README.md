# Tema 8 - Demonstrarea unui Atac DoS asupra unui PLC simulat

## Cerinta temei

**8. Demonstrarea unui Atac DoS**

Sarcini:

1. Construiti un server simplu care imita un PLC.
2. Creati un client normal care trimite cereri legitime.
3. Creati un atacator care "inunda" serverul cu pachete.
4. Observati degradarea performantei sau caderea sistemului.
5. Implementati solutii (rate limiting, cozi de procesare).
6. Retestati si comparati rezultatele.

(Maparea fiecarei sarcini pe cod este in sectiunea 6.)

## Povestea din spatele proiectului

La o **hidrocentrala** (precum **Portile de Fier** de pe Dunare), apa este
retinuta intr-un **lac de acumulare** in spatele unui baraj. Nivelul apei este
citit in permanenta de un **PLC** (automatul industrial care controleaza
procesul), iar un operator il urmareste pe un ecran **HMI** (interfata
om-masina). Daca operatorul nu mai vede nivelul la timp, nu mai poate interveni
la timp: exista riscul de deversare peste baraj sau de golire a rezervorului.

> Proiectul este un model didactic simplificat, nu o copie a sistemului real de
> la Portile de Fier: instalatiile adevarate folosesc protocoale industriale
> (Modbus, IEC 60870-5-104, DNP3) si retele SCADA izolate de internet.

Acest proiect simuleaza acel scenariu, local, pe un singur calculator:

- `server.py` = PLC-ul, cu nivelul apei din rezervor in registrul 1.
- `client.py` = operatorul (HMI), care citeste nivelul periodic.
- `attacker.py` = un atac DoS care incearca sa blocheze PLC-ul, ca operatorul
  sa nu mai primeasca citiri la timp.
- `server.py --defend` = acelasi PLC, dar cu aparare (rate limiting + coada),
  care tine operatorul conectat in ciuda atacului.

> Nota etica: atacul se foloseste DOAR impotriva propriului server, pe
> localhost. Nu se ruleaza niciodata impotriva altor sisteme.

---

## 1. Fisierele proiectului

| Fisier                                     | Rol                                                            |
| ------------------------------------------ | -------------------------------------------------------------- |
| `server.py`                                | PLC-ul simulat. Doua moduri: vulnerabil si aparat.             |
| `client.py`                                | Operatorul (HMI): citeste periodic, masoara timpul de raspuns. |
| `attacker.py`                              | Atacul: inunda serverul cu conexiuni (flood DoS).              |
| `plot_results.py`                          | Genereaza graficul comparativ din CSV-uri.                     |
| `Rezultate/plc_server.log`                 | Jurnalul serverului (dovada evenimentelor).                    |
| `Rezultate/rezultate_*.csv`                | Masuratorile operatorului, pentru fiecare scenariu.            |
| `Rezultate/comparatie.png`                 | Graficul comparativ generat de `plot_results.py`.              |
| `Documentatie/Atac-DoS.pptx`               | Prezentarea proiectului (16 slide-uri).                        |
| `Documentatie/Discurs_Prezentare_DoS.docx` | Discursul, slide cu slide (~14 minute).                        |

## 2. Cerinte

- Python 3 (testat pe 3.13), fara biblioteci externe pentru rulare.
- `matplotlib` doar pentru grafic: `pip install matplotlib`

## 3. Protocolul (inspirat din Modbus)

O cerere pe conexiune TCP, text simplu, usor de urmarit in Wireshark:

```
Cerere:  READ|<reg>|<label>            ex: READ|1|HMI
         WRITE|<reg>|<valoare>|<label> ex: WRITE|1|1500|HMI
Raspuns: OK|<valoare>                  ex: OK|900.0
         ERR|<motiv>                   ex: ERR|RATE_LIMIT
```

Registrul 1 = nivelul apei din rezervor (cm). Urca si coboara in timp, ca
intr-un ciclu real de umplere si golire.

---

## 4. Cum se ruleaza

Minim 2 terminale (3 cand ataci). Pe Windows foloseste `python`.

Fiecare script spune clar, in consola, ce se intampla cu rezervorul:

- `client.py` afiseaza fiecare citire (`[OK] nivel = ... cm`) sau, cand o
  citire nu ajunge la timp, `[EXPIRAT] ... operatorul NU vede nivelul`. La
  final arata rata de succes si latenta (medie, mediana, maxima).
- `attacker.py` afiseaza tinta si scopul atacului, progresul lui, si la final
  un rezumat.
- `server.py` afiseaza la oprire (Ctrl+C) cate cereri a primit, servit si
  respins.

### Scenariul A - functionare normala (referinta)

Terminal 1:

```
python server.py
```

Terminal 2:

```
python client.py --count 20 --interval 0.5 --timeout 0.5 --out rezultate_normal.csv
```

Rezultat: latenta mica (~25 ms), 100% succes.

> De ce `--timeout 0.5`: operatorul are nevoie de o citire proaspata rapid.
> Daca raspunsul nu vine in 0.5s, valoarea e deja inutila - o numim "citire
> ratata". Acest prag (deadline) transforma latenta intr-un rezultat simplu:
> rata de succes.

### Scenariul B - PLC VULNERABIL sub atac

Terminal 1:

```
python server.py
```

Terminal 2 (atacul):

```
python attacker.py --threads 200 --duration 30
```

Terminal 3 (operatorul, in timpul atacului):

```
python client.py --count 20 --interval 0.5 --timeout 0.5 --out rezultate_atac.csv
```

Rezultat (testul nostru): 0% succes (0/20), toate citirile expira (~512 ms,
adica timeout-ul). PLC-ul vulnerabil proceseaza serial, fara control de
admitere, asa ca atacul il satureaza si operatorul asteapta la coada pana
depaseste deadline-ul. Cifrele variaza de la o rulare la alta; ruleaza de
2-3 ori.

### Scenariul C - PLC APARAT sub acelasi atac

Terminal 1:

```
python server.py --defend
```

Terminal 2 (vezi nota despre `--source` mai jos):

```
python attacker.py --threads 200 --duration 30 --source 127.0.0.2
```

Terminal 3:

```
python client.py --count 20 --interval 0.5 --timeout 0.5 --out rezultate_aparat.csv
```

Rezultat (testul nostru): succesul revine la 100% (20/20), latenta ~102 ms in
medie (max ~183 ms), sub deadline. Atacul primeste `ERR|RATE_LIMIT`; in
consola serverului, `respinse/s` creste mult (~3000), dar `servite/s`
ramane mic si stabil (~50/s).

### Graficul comparativ

```
python plot_results.py vulnerabil=Rezultate\rezultate_atac.csv aparat=Rezultate\rezultate_aparat.csv
```

Rezulta `Rezultate/comparatie.png`.

---

## 5. De ce conteaza `--source` (cheia demo-ului)

Pe localhost, operatorul si atacul au in mod normal acelasi IP (127.0.0.1),
deci rate limiting-ul pe IP nu i-ar putea deosebi. De aceea atacul se poate
lega la un IP de loopback separat (`127.0.0.2`), ca apararea sa blocheze doar
atacul, nu si operatorul legitim.

- **Windows**: adauga o data un alias de loopback (CMD ca
  administrator):
  ```
  netsh interface ipv4 add address "Loopback Pseudo-Interface 1" 127.0.0.2 255.0.0.0
  ```
  apoi foloseste `--source 127.0.0.2`. (Se sterge cu
  `netsh interface ipv4 delete address "Loopback Pseudo-Interface 1" 127.0.0.2`.)

Daca atacul si operatorul au acelasi IP, rate limiting-ul ii blocheaza pe
amandoi. E o limitare reala, de mentionat in raport: filtrarea pe IP
functioneaza doar cand atacul vine de la adrese diferite de cele legitime.

---

## 6. Maparea pe cerintele temei

| #   | Cerinta                         | Unde se rezolva                                                                    |
| --- | ------------------------------- | ---------------------------------------------------------------------------------- |
| 1   | PLC simulat                     | `server.py` - raspunde READ/WRITE, simuleaza nivelul apei din rezervor             |
| 2   | Client legitim                  | `client.py` - citeste periodic, masoara latenta                                    |
| 3   | Atac care inunda serverul       | `attacker.py` - 200 fire deschid conexiuni cat de repede pot                       |
| 4   | Observarea degradarii           | Scenariul B: 0% succes, ~512 ms (fata de ~25 ms fara atac)                         |
| 5   | Solutii (rate limiting + coada) | `server.py --defend`: rate limiting per IP + coada marginita + pool fix de workeri |
| 6   | Retestare si comparatie         | Scenariul C + `plot_results.py` + tabelul din sectiunea 7                          |

## 7. Rezultate obtinute (deadline = 0.5s)

O citire e "reusita" doar daca raspunsul ajunge in 0.5s. Restul sunt expirate,
deci inutile pentru operator.

| Scenariu           | Succes       | Timp mediu de raspuns |
| ------------------ | ------------ | --------------------- |
| Normal (fara atac) | 100% (20/20) | ~25 ms                |
| Vulnerabil + atac  | 0% (0/20)    | ~512 ms (= timeout)   |
| Aparat + atac      | 100% (20/20) | ~102 ms (max ~183 ms) |

Sub atac, operatorul nu mai vede deloc nivelul apei din rezervor (0% succes).
Cu apararea activa, toate citirile ajung la timp; latenta e putin mai mare
decat in modul normal (cererile asteapta in coada), dar ramane mult sub
deadline. Cifrele difera usor de la o rulare la alta; ruleaza de 2-3 ori -
concluzia e mereu aceeasi.

## 8. De observat in `Rezultate/plc_server.log`

- Linii `INFO`: citirile legitime (HMI) si valorile citite.
- `WARNING | IP suspect / posibil atac DoS detectat de la 127.0.0.2` -
  momentul detectiei.
- `WARNING | Trafic anormal: primite/s=..., respinse/s=...` - atacul in
  desfasurare.

Prezentare: `findstr WARNING Rezultate\plc_server.log` (Windows).

## 9. Wireshark

Captureaza pe interfata loopback, filtru `tcp.port == 5020`. Vei vedea
cererile `READ|1|HMI` si raspunsurile `OK|...`, iar in timpul atacului un
val masiv de conexiuni TCP - semnatura clara a unui flood.
