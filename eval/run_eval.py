"""Jalankan set evaluasi ekstraksi transaksi.

Pemakaian:
    python3 eval/run_eval.py                     # mode cadangan regex (tanpa API key)
    GEMINI_API_KEY=... python3 eval/run_eval.py  # plus jalur Gemini (panggilan sungguhan)

Mencetak akurasi per kategori dan daftar kasus yang gagal. Exit code 1 kalau
akurasi regex < 100% (regex itu deterministik, harus sempurna).
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("BOT_TOKEN", "0:eval")
if os.environ.get("GEMINI_API_KEY") is None:
    os.environ.pop("OPENAI_API_KEY", None)  # paksa regex kalau Gemini tidak ada

from bot import ai, config  # noqa: E402

GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_set.json")


async def main() -> int:
    with open(GOLDEN) as f:
        set_data = json.load(f)

    benar = salah = 0
    gagal = []
    for kasus in set_data["kasus"]:
        d = await ai.ekstrak_teks(kasus["teks"])
        ok = d is not None and d.get("jenis") == kasus["jenis"] and d.get("jumlah") == kasus["jumlah"]
        if ok:
            benar += 1
        else:
            salah += 1
            gagal.append((kasus["teks"], kasus["jenis"], kasus["jumlah"], d))

    non_benar = non_salah = 0
    for teks in set_data["bukan_transaksi"]:
        d = await ai.ekstrak_teks(teks)
        if d is None:
            non_benar += 1
        else:
            non_salah += 1
            gagal.append((teks, "bukan_transaksi", None, d))

    total = benar + salah + non_benar + non_salah
    print(f"Akurasi transaksi : {benar}/{benar + salah}")
    print(f"Akurasi non-transaksi: {non_benar}/{non_benar + non_salah}")
    print(f"Akurasi total     : {benar + non_benar}/{total} ({100 * (benar + non_benar) / total:.0f}%)")
    print(f"Jalur aktif       : {'gemini' if config.GEMINI_API_KEY else 'openai' if config.OPENAI_API_KEY else 'regex (cadangan)'}")
    for teks, jenis, jumlah, d in gagal:
        print(f"  GAGAL: {teks!r} -> harap {jenis} {jumlah}, dapat {d}")

    if config.GEMINI_API_KEY and salah:
        print("Catatan: kasus salah pada jalur AI bukan kegagalan keras (model nondeterministik).")
        return 0
    return 0 if not salah else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
