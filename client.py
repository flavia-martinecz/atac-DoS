#!/usr/bin/env python3
"""
client.py - Client legitim (HMI) care citeste periodic temperatura cuptorului
de la serverul-PLC si masoara latenta fiecarei cereri.
La final afiseaza un rezumat si salveaza rezultatele intr-un fisier CSV.

Exemple:
  python client.py --count 60 --interval 0.5 --out rezultate_normal.csv
  python client.py --count 60 --interval 0.5 --out rezultate_atac.csv
Fisierul CSV este salvat automat in folderul Rezultate/.
"""

import argparse
import csv
import os
import socket
import statistics
import time

HOST, PORT = "127.0.0.1", 5020


def one_request(timeout):
    """Trimite o cerere READ si returneaza (ok, latenta_ms, raspuns)."""
    t0 = time.time()
    try:
        s = socket.create_connection((HOST, PORT), timeout=timeout)
        s.settimeout(timeout)
        s.sendall(b"READ|1|HMI\n")
        resp = s.recv(1024).decode(errors="ignore").strip()
        s.close()
        latency = (time.time() - t0) * 1000.0
        return resp.startswith("OK"), latency, resp
    except Exception as e:
        latency = (time.time() - t0) * 1000.0
        return False, latency, f"FAIL:{type(e).__name__}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=60, help="numar de cereri")
    ap.add_argument("--interval", type=float, default=0.5, help="pauza intre cereri (s)")
    ap.add_argument("--timeout", type=float, default=2.0, help="timeout per cerere (s)")
    ap.add_argument("--out", default="rezultate.csv", help="fisier CSV de iesire")
    args = ap.parse_args()
    os.makedirs("Rezultate", exist_ok=True)
    args.out = os.path.join("Rezultate", os.path.basename(args.out))

    rows = []
    print("=" * 66)
    print(" HMI OPERATOR - supraveghere cuptor cu arc electric (Otelaria)")
    print("=" * 66)
    print(f" Operatorul citeste temperatura cuptorului de {args.count} ori, "
          f"la fiecare {args.interval}s.")
    print(f" O citire e valida doar daca ajunge in {args.timeout}s "
          f"(deadline); altfel valoarea e deja depasita.\n")
    for i in range(args.count):
        ok, lat, resp = one_request(args.timeout)
        rows.append((i, round(lat, 1), "OK" if ok else "FAIL", resp))
        n = f"Citirea {i + 1:2d}/{args.count}"
        if ok:
            temp = resp.split("|")[1]
            print(f" [OK]     {n}: cuptor = {float(temp):6.0f} C   "
                  f"(raspuns in {lat:5.0f} ms)")
        elif resp.startswith("ERR"):
            print(f" [RESPINS] {n}: serverul a refuzat cererea ({resp}) "
                  f"- nu vedem cuptorul")
        else:
            print(f" [EXPIRAT] {n}: niciun raspuns in {args.timeout}s "
                  f"- operatorul NU vede cuptorul")
        time.sleep(args.interval)

    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["index", "latency_ms", "status", "response"])
        w.writerows(rows)

    lats = [r[1] for r in rows if r[2] == "OK"]
    succ = sum(1 for r in rows if r[2] == "OK")
    print("\n========== REZUMAT ==========")
    print(f"Cereri reusite : {succ}/{len(rows)}  ({100 * succ / len(rows):.0f}%)")
    if lats:
        print(f"Latenta medie  : {statistics.mean(lats):.1f} ms")
        print(f"Latenta mediana: {statistics.median(lats):.1f} ms")
        print(f"Latenta maxima : {max(lats):.1f} ms")
    print(f"Rezultate salvate in: {args.out}")


if __name__ == "__main__":
    main()
