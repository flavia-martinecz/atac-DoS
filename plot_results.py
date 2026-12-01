#!/usr/bin/env python3
"""
plot_results.py - Compara grafic rezultatele clientului intre scenarii
si genereaza imaginea Rezultate/comparatie.png.

Exemplu (CSV-urile se afla in folderul Rezultate):
  python plot_results.py vulnerabil=Rezultate\rezultate_atac.csv aparat=Rezultate\rezultate_aparat.csv

Se pot da 1..N perechi eticheta=fisier.csv (ex. si "normal=Rezultate\rezultate_normal.csv").
Necesita matplotlib:  pip install matplotlib
"""

import csv
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def load(path):
    idx, lat, ok = [], [], []
    with open(path) as f:
        for row in csv.DictReader(f):
            idx.append(int(row["index"]))
            lat.append(float(row["latency_ms"]))
            ok.append(row["status"] == "OK")
    return idx, lat, ok


def main():
    if len(sys.argv) < 2:
        print("Utilizare: python plot_results.py eticheta=fisier.csv [eticheta2=fisier2.csv ...]")
        return

    datasets = []
    for arg in sys.argv[1:]:
        label, path = arg.split("=", 1)
        datasets.append((label, load(path)))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    # Stanga: timpul de asteptare pe parcursul testului (cererile expirate
    # apar la plafonul de timeout = deadline-ul operatorului)
    for label, (idx, lat, ok) in datasets:
        ax1.plot(idx, lat, marker=".", label=label)
    ax1.set_title("Timpul de raspuns al clientului legitim, cerere cu cerere")
    ax1.set_xlabel("Numar cerere")
    ax1.set_ylabel("Timp de raspuns (ms)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # Dreapta: timp mediu de asteptare (peste TOATE cererile, inclusiv cele
    # expirate) + rata de succes (cereri ajunse in deadline)
    labels, avg_lat, succ = [], [], []
    for label, (idx, lat, ok) in datasets:
        labels.append(label)
        avg_lat.append(sum(lat) / len(lat) if lat else 0)
        succ.append(100 * sum(ok) / len(ok) if ok else 0)

    x = list(range(len(labels)))
    ax2b = ax2.twinx()
    ax2.bar([i - 0.2 for i in x], avg_lat, width=0.4,
            color="tab:red", label="Timp mediu de asteptare (ms)")
    ax2b.bar([i + 0.2 for i in x], succ, width=0.4,
             color="tab:green", label="Succes in deadline (%)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylabel("Timp mediu de asteptare (ms)")
    ax2b.set_ylabel("Succes in deadline (%)")
    ax2b.set_ylim(0, 105)
    ax2.set_title("Comparatie: timp mediu de asteptare si rata de succes")

    fig.tight_layout()
    os.makedirs("Rezultate", exist_ok=True)
    fig.savefig("Rezultate/comparatie.png", dpi=120)
    print("Grafic salvat: Rezultate/comparatie.png")


if __name__ == "__main__":
    main()
