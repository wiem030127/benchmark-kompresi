"""
Benchmark kompresi: Gzip vs Zstandard vs LZ4  (UAS Statistik, Topik 05)
Peran: Anggota 1 - System & Benchmarking Engineer

Pemasangan : pip install zstandard lz4 psutil
Menjalankan: python benchmark_kompresi.py
Opsi       : python benchmark_kompresi.py --file log_saya.txt --n 30 --size-mb 50

Luaran:
  - log_uji.txt            (file uji sintetis, identik untuk semua anggota karena seed tetap)
  - hasil_benchmark.csv    (data mentah, satu baris per pengukuran)
  - spesifikasi.txt        (spesifikasi hardware/software untuk laporan)
"""
import argparse
import csv
import gc
import gzip
import os
import platform
import random
import sys
import time

import lz4.frame
import zstandard

SEED = 42


def buat_file_log(path, size_mb, seed=SEED):
    """Buat file log teks sintetis berukuran ~size_mb MB (deterministik)."""
    rng = random.Random(seed)
    levels = ["INFO", "INFO", "INFO", "WARN", "ERROR", "DEBUG"]
    modul = ["auth", "db", "api", "cache", "scheduler", "payment"]
    pesan = [
        "request processed successfully",
        "connection timeout while contacting upstream",
        "user session refreshed",
        "query executed",
        "cache miss for key",
        "retrying operation",
    ]
    target = size_mb * 1024 * 1024
    ukuran = 0
    with open(path, "w", encoding="utf-8") as f:
        while ukuran < target:
            baris = (
                f"2026-12-{rng.randint(1, 28):02d} "
                f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d} "
                f"{rng.choice(levels)} [{rng.choice(modul)}] {rng.choice(pesan)} "
                f"user_id={rng.randint(1, 99999)} latency={rng.randint(1, 2000)}ms\n"
            )
            f.write(baris)
            ukuran += len(baris)


def siapkan_kompresor():
    cctx = zstandard.ZstdCompressor(level=3)
    dctx = zstandard.ZstdDecompressor()
    return {
        "gzip": (lambda d: gzip.compress(d, compresslevel=6), gzip.decompress),
        "zstd": (cctx.compress, dctx.decompress),
        "lz4": (lz4.frame.compress, lz4.frame.decompress),
    }


def ukur(fungsi, data):
    gc.collect()
    t0 = time.perf_counter()
    hasil = fungsi(data)
    t1 = time.perf_counter()
    return hasil, (t1 - t0) * 1000  # ms


def simpan_spesifikasi(path, file_uji, n, warmup):
    try:
        import psutil
        ram = f"{psutil.virtual_memory().total / 1024**3:.1f} GB"
    except ImportError:
        ram = "(isi manual / pasang psutil)"
    baris = [
        f"OS            : {platform.platform()}",
        f"CPU           : {platform.processor() or '(isi manual)'}",
        f"Jumlah core   : {os.cpu_count()}",
        f"RAM           : {ram}",
        "Penyimpanan   : (isi manual: SSD/HDD)",
        f"Python        : {sys.version.split()[0]}",
        f"zstandard     : {zstandard.__version__}",
        f"lz4           : {lz4.__version__}",
        "gzip          : modul bawaan Python, compresslevel=6",
        "zstd level    : 3 | lz4: default",
        f"File uji      : {file_uji} ({os.path.getsize(file_uji) / 1024**2:.1f} MB)",
        f"Pengulangan   : n={n}, warm-up={warmup}, seed={SEED}",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(baris) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="log_uji.txt")
    ap.add_argument("--size-mb", type=int, default=50)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--out", default="hasil_benchmark.csv")
    a = ap.parse_args()

    if not os.path.exists(a.file):
        print(f"Membuat file uji {a.size_mb} MB ...")
        buat_file_log(a.file, a.size_mb)
    with open(a.file, "rb") as f:
        data = f.read()  # dibaca sekali ke RAM -> mengurangi noise I/O disk

    algos = siapkan_kompresor()

    # Validasi: hasil dekompresi harus sama dengan data asli
    for nama, (k, d) in algos.items():
        assert d(k(data)) == data, f"Round-trip gagal untuk {nama}"

    # Warm-up (hasil dibuang)
    print(f"Warm-up {a.warmup}x ...")
    for _ in range(a.warmup):
        for k, d in algos.values():
            d(k(data))

    rng = random.Random(SEED)
    asli = len(data)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iterasi", "algoritma", "waktu_kompresi_ms",
                    "waktu_dekompresi_ms", "ukuran_asli_byte",
                    "ukuran_kompresi_byte", "rasio_kompresi"])
        for i in range(1, a.n + 1):
            urutan = list(algos)
            rng.shuffle(urutan)  # acak urutan agar drift CPU tidak bias ke satu algoritma
            for nama in urutan:
                k, d = algos[nama]
                terkompresi, t_k = ukur(k, data)
                _, t_d = ukur(d, terkompresi)
                w.writerow([i, nama, round(t_k, 3), round(t_d, 3), asli,
                            len(terkompresi), round(asli / len(terkompresi), 4)])
            print(f"Iterasi {i}/{a.n} selesai")

    simpan_spesifikasi("spesifikasi.txt", a.file, a.n, a.warmup)
    print(f"Selesai. Data: {a.out} | Spesifikasi: spesifikasi.txt")


if __name__ == "__main__":
    main()
