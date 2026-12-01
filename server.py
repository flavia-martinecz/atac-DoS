#!/usr/bin/env python3
"""
server.py - Server care imita un PLC (Tema 8: Demonstrarea unui atac DoS)

Doua moduri de rulare:
  python server.py            -> mod VULNERABIL (procesare seriala, fara control de admitere)
  python server.py --defend   -> mod APARAT (rate limiting + coada de procesare cu workeri)

Protocol (text, inspirat din Modbus, o cerere per conexiune TCP):
  Cerere:  READ|<reg>|<label>          sau  WRITE|<reg>|<val>|<label>
  Raspuns: OK|<valoare>                sau  ERR|<motiv>

Serverul simuleaza un proces industrial: registrul 1 = temperatura unui cuptor
cu arc electric dintr-o otelarie (grade Celsius), care se modifica in timp.
Clientul legitim (HMI) o citeste periodic, ca un operator care supravegheaza
cuptorul. Toate evenimentele importante sunt scrise in fisierul Rezultate/plc_server.log.
"""

import argparse
import logging
import os
import queue
import socket
import threading
import time
from collections import deque

HOST = "127.0.0.1"
PORT = 5020
PROCESS_DELAY = 0.02        # 20 ms: simuleaza ciclul de scanare al unui PLC

# --- Parametri de aparare (folositi doar in modul --defend) ---
NUM_WORKERS = 8             # numar fix de fire care proceseaza cereri (coada)
QUEUE_MAX = 100             # cate conexiuni pot astepta in coada
RATE_MAX = 50               # cereri/secunda permise de la un singur IP
RATE_WINDOW = 1.0           # fereastra pentru rate limiting (secunde)

# --- Stare simulata a procesului condus de PLC ---
registers = {1: 700.0, 2: 0.0}  # reg1 = temperatura cuptor (grade C), reg2 = stare arc
TEMP_MIN = 400.0                # temperatura minima simulata (grade C)
TEMP_MAX = 1600.0               # temperatura maxima simulata (otel topit ~1600 C)
TEMP_STEP = 40.0                # cu cat se modifica temperatura la fiecare pas
reg_lock = threading.Lock()

# --- Statistici globale ---
stat_lock = threading.Lock()
stats = {"received": 0, "served": 0, "rejected": 0}
attack_flagged = False

# --- Rate limiting: istoricul cererilor pe fiecare IP ---
req_times = {}
rate_lock = threading.Lock()


def process_request(raw: bytes) -> bytes:
    """Interpreteaza o cerere si returneaza raspunsul (bytes)."""
    try:
        parts = raw.decode(errors="ignore").strip().split("|")
        cmd = parts[0].upper()
        if cmd == "READ":
            reg = int(parts[1])
            if reg not in registers:
                return b"ERR|BAD_REG\n"
            with reg_lock:
                val = registers[reg]
            return f"OK|{val:.1f}\n".encode()
        elif cmd == "WRITE":
            reg = int(parts[1])
            val = float(parts[2])
            if reg not in registers:
                return b"ERR|BAD_REG\n"
            with reg_lock:
                registers[reg] = val
            return f"OK|{val:.1f}\n".encode()
        else:
            return b"ERR|BAD_CMD\n"
    except Exception:
        return b"ERR|BAD_FORMAT\n"


def handle_conn(conn, addr):
    """Trateaza o conexiune: citeste cererea, simuleaza procesarea, raspunde."""
    with stat_lock:
        stats["received"] += 1
    label = ""
    try:
        conn.settimeout(2.0)
        raw = conn.recv(1024)
        if not raw:
            return
        label = raw.decode(errors="ignore").strip().split("|")[-1]
        time.sleep(PROCESS_DELAY)          # simuleaza munca PLC-ului
        resp = process_request(raw)
        conn.sendall(resp)
        with stat_lock:
            stats["served"] += 1
        # logam individual doar cererile legitime (volum mic, lizibil)
        if label == "HMI":
            logging.info("Cerere legitima (HMI) de la %s -> %s",
                         addr[0], resp.decode().strip())
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def reject(conn, addr, reason):
    """Respinge rapid o conexiune (folosit in modul aparat)."""
    global attack_flagged
    try:
        conn.sendall(f"ERR|{reason}\n".encode())
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass
    with stat_lock:
        stats["rejected"] += 1
    if not attack_flagged:
        attack_flagged = True
        logging.warning("IP suspect / posibil atac DoS detectat de la %s (motiv=%s)",
                        addr[0], reason)


def rate_limited(ip) -> bool:
    """True daca IP-ul a depasit RATE_MAX cereri in ultima secunda."""
    now = time.time()
    with rate_lock:
        dq = req_times.setdefault(ip, deque())
        while dq and now - dq[0] > RATE_WINDOW:
            dq.popleft()
        if len(dq) >= RATE_MAX:
            return True
        dq.append(now)
        return False


def process_sim():
    """Simuleaza procesul: temperatura cuptorului urca si coboara ciclic,
    intre TEMP_MIN si TEMP_MAX (ca intr-o sarja de topire)."""
    rising = True
    while True:
        time.sleep(0.5)
        with reg_lock:
            if rising:
                registers[1] += TEMP_STEP
                if registers[1] >= TEMP_MAX:
                    rising = False
            else:
                registers[1] -= TEMP_STEP
                if registers[1] <= TEMP_MIN:
                    rising = True
            # limitare: temperatura ramane mereu in intervalul fizic [MIN, MAX]
            registers[1] = max(TEMP_MIN, min(TEMP_MAX, registers[1]))


def stats_printer():
    """Afiseaza in consola, in fiecare secunda, un rezumat al traficului."""
    with stat_lock:
        prev = dict(stats)
    while True:
        time.sleep(1.0)
        with stat_lock:
            cur = dict(stats)
        d_recv = cur["received"] - prev["received"]
        d_serv = cur["served"] - prev["served"]
        d_rej = cur["rejected"] - prev["rejected"]
        prev = cur
        with reg_lock:
            level = registers[1]
        print(f"[{time.strftime('%H:%M:%S')}] primite/s={d_recv:6d}  "
              f"servite/s={d_serv:6d}  respinse/s={d_rej:6d}  "
              f"temperatura={level:6.0f} C", flush=True)
        if d_rej > 0:
            logging.warning("Trafic anormal: primite/s=%d, respinse/s=%d", d_recv, d_rej)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--defend", action="store_true",
                    help="activeaza apararea (rate limiting + coada de procesare)")
    args = ap.parse_args()

    os.makedirs("Rezultate", exist_ok=True)
    logging.basicConfig(
        filename="Rezultate/plc_server.log",
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    mode = "APARAT" if args.defend else "VULNERABIL"
    logging.info("Server PLC pornit pe %s:%d | mod=%s", HOST, PORT, mode)
    print(f"Server PLC [{mode}] pe {HOST}:{PORT}. Apasa Ctrl+C pentru oprire.\n")

    threading.Thread(target=process_sim, daemon=True).start()
    threading.Thread(target=stats_printer, daemon=True).start()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(128)

    work_q = None
    if args.defend:
        work_q = queue.Queue(maxsize=QUEUE_MAX)

        def worker():
            while True:
                conn, addr = work_q.get()
                handle_conn(conn, addr)
                work_q.task_done()

        for _ in range(NUM_WORKERS):
            threading.Thread(target=worker, daemon=True).start()

    try:
        while True:
            conn, addr = srv.accept()
            if args.defend:
                # Aparare 1: rate limiting per IP
                if rate_limited(addr[0]):
                    reject(conn, addr, "RATE_LIMIT")
                    continue
                # Aparare 2: coada marginita + pool fix de workeri
                try:
                    work_q.put_nowait((conn, addr))
                except queue.Full:
                    reject(conn, addr, "BUSY")
            else:
                # Mod vulnerabil: niciun control de admitere. PLC-ul are capacitate
                # limitata (procesare seriala, un ciclu de scanare pe rand), asa ca
                # sub flood cererile se aglomereaza si clientul legitim e infometat.
                handle_conn(conn, addr)
    except KeyboardInterrupt:
        pass
    finally:
        with stat_lock:
            s = dict(stats)
        logging.info("Server oprit. Total: primite=%d, servite=%d, respinse=%d",
                     s["received"], s["served"], s["rejected"])
        print("\n" + "=" * 66)
        print(" Server PLC (cuptor cu arc electric, Otelaria) oprit")
        print("=" * 66)
        print(f" Mod               : {mode}")
        print(f" Cereri primite    : {s['received']}")
        print(f" Cereri servite    : {s['served']}")
        print(f" Cereri respinse   : {s['rejected']}")
        if attack_flagged:
            print(" Trafic anormal / posibil atac DoS a fost detectat in timpul rularii.")
        print(f" Jurnal detaliat   : Rezultate/plc_server.log")


if __name__ == "__main__":
    main()
