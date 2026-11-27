import asyncio
import base64
import json
import re

import httpx

from . import config

SYSTEM_PROMPT = (
    "Kamu asisten pencatat keuangan. Ekstrak transaksi dari pesan pengguna "
    "Bahasa Indonesia. Jawaban HANYA JSON tanpa penjelasan, dengan bentuk: "
    '{"jenis": "pemasukan"|"pengeluaran", "jumlah": <bilangan bulat rupiah>, '
    '"kategori": salah satu dari [gaji, makan, transportasi, tagihan, belanja, '
    "hiburan, kesehatan, pendidikan, lainnya], "
    '"catatan": "<ringkas, maks 60 karakter>"} . '
    "Uang masuk (gaji, terima, di transfer, bonus, di bayar, lunas) = pemasukan. "
    "Uang keluar (beli, bayar, jajan, isi, tagihan) = pengeluaran. "
    "'rb'/'ribu' = x1000, 'jt'/'juta' = x1000000. "
    "Angka bisa tertulis sebagai kata, misal 'dua puluh lima ribu' = 25000, "
    "'lima juta' = 5000000; ubah selalu ke bilangan bulat rupiah. "
    "Jika pesan bukan transaksi, kembalikan {\"jenis\": \"bukan_transaksi\"}."
)


GEMINI_TRANSCRIBE_PROMPT = (
    "Transkrip audio ini ke Bahasa Indonesia. Jawab HANYA isi transkripnya, "
    "tanpa penjelasan apa pun. Ini voice note pencatatan keuangan, misal: "
    "'beli kopi dua puluh lima ribu' atau 'gajian lima juta'."
)


async def transcribe_voice(file_bytes: bytes, filename: str = "voice.ogg") -> str:
    """Ubah voice note Telegram jadi teks (Gemini, atau Whisper kalau pakai OpenAI)."""
    if config.GEMINI_API_KEY:
        return await _transcribe_gemini(file_bytes)
    if config.OPENAI_API_KEY:
        return await _transcribe_openai(file_bytes, filename)
    raise RuntimeError("GEMINI_API_KEY / OPENAI_API_KEY belum diisi, voice tidak bisa diproses")


async def _gemini_post(url: str, payload: dict) -> dict:
    """POST ke Gemini dengan retry untuk 429 (quota/rate limit)."""
    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in range(4):
            r = await client.post(url, params={"key": config.GEMINI_API_KEY}, json=payload)
            if r.status_code == 429 and attempt < 3:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()


async def _transcribe_gemini(file_bytes: bytes) -> str:
    url = f"{config.GEMINI_BASE}/{config.GEMINI_TRANSCRIBE_MODEL}:generateContent"
    payload = {
        "contents": [{
            "parts": [
                {"text": GEMINI_TRANSCRIBE_PROMPT},
                {"inline_data": {"mime_type": "audio/ogg", "data": base64.b64encode(file_bytes).decode()}},
            ],
        }],
    }
    data = await _gemini_post(url, payload)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


async def _transcribe_openai(file_bytes: bytes, filename: str) -> str:
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            files={"file": (filename, file_bytes, "audio/ogg")},
            data={"model": config.TRANSCRIBE_MODEL, "language": "id"},
        )
        r.raise_for_status()
        return r.json()["text"]


async def ekstrak_teks(teks: str) -> dict | None:
    """Pesan teks -> dict transaksi. None kalau bukan transaksi."""
    hasil = None
    if config.GEMINI_API_KEY:
        try:
            hasil = await _ekstrak_gemini(teks)
        except Exception:
            hasil = None
    if hasil is None and config.OPENAI_API_KEY:
        try:
            hasil = await _ekstrak_openai(teks)
        except Exception:
            hasil = None
    if hasil is None:
        hasil = _ekstrak_regex(teks)
    if hasil.get("jenis") == "bukan_transaksi":
        return None
    if isinstance(hasil.get("jumlah"), int) and hasil["jumlah"] < 1000:
        kata = _angka_kata(teks)
        if kata and kata > hasil["jumlah"]:
            hasil["jumlah"] = kata  # "dua puluh lima ribu" tidak boleh jadi Rp2
    if not isinstance(hasil.get("jumlah"), int) or hasil["jumlah"] <= 0:
        return None
    return hasil


async def _ekstrak_gemini(teks: str) -> dict:
    url = f"{config.GEMINI_BASE}/{config.GEMINI_CHAT_MODEL}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": teks}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    data = await _gemini_post(url, payload)
    return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])


async def _ekstrak_openai(teks: str) -> dict:
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={
                "model": config.CHAT_MODEL,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": teks},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
        )
        r.raise_for_status()
        return json.loads(r.json()["choices"][0]["message"]["content"])


KATA_MASUK = ("gajian", "gaji", "terima", "diterima", "d transfer", "ditransfer",
              "di transfer", "dibayar", "di bayar", "di bayarkan", "bonus",
              "masuk", "lunas", "refund", "penjualan")
KATA_KELUAR = ("beli", "bayar", "jajan", "isi", "isi ulang", "top up", "topup",
               "keluar", "belanja", "parkir", "bensin", "ppob", "tiket", "makan")


def _kata_ada(daftar, t: str) -> bool:
    # \b supaya "pembayaran" tidak dihitung sebagai kata "bayar" (uang keluar)
    return any(re.search(rf"\b{re.escape(k)}\b", t) for k in daftar)


KATA_ANGKA = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6,
              "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10, "sebelas": 11,
              "seratus": 100, "seribu": 1000}


def _angka_kata(t: str) -> int | None:
    """Baca angka kata Bahasa Indonesia: 'dua puluh lima ribu', 'lima juta', 'dua ratus ribu'."""
    ANGKA = "|".join(KATA_ANGKA)
    m = re.search(
        rf"({ANGKA})(?:\s+(belas|puluh|ratus))?(?:\s+({ANGKA}))?(?:\s+(ribu|juta))?", t)
    if not m:
        return None
    v = KATA_ANGKA[m.group(1)]
    if m.group(2) == "belas":
        v += 10  # lima belas -> 15
    elif m.group(2) == "puluh":
        v = v * 10 + (KATA_ANGKA[m.group(3)] if m.group(3) else 0)  # dua puluh lima -> 25
    elif m.group(2) == "ratus":
        v *= 100
    if m.group(4):
        v *= 1_000_000 if m.group(4) == "juta" else 1_000
    return v


def _angka_idr(s: str) -> int | None:
    s = s.lower().strip()
    # angka + satuan (25rb, 1.5jt, 50 ribu): desimal dibaca benar
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(jt|juta|rb|ribu|k)", s)
    if m:
        n = float(m.group(1).replace(",", "."))
        if re.search(r"(jt|juta)$", m.group(2)):
            n *= 1_000_000
        else:
            n *= 1000
        return int(n) if n > 0 else None
    # angka polos, titik dianggap pemisah ribuan (50.000 -> 50000)
    m = re.search(r"(\d[\d.,]*)", s)
    if not m:
        return None
    n = int(re.sub(r"[^\d]", "", m.group(1)) or 0)
    return n if n > 0 else None


def _ekstrak_regex(teks: str) -> dict:
    """Cadangan tanpa API: pola 'beli/masuk <jumlah> <kata>'."""
    t = teks.lower()
    jumlah = _angka_idr(t) or _angka_kata(t)
    if jumlah is None:
        return {"jenis": "bukan_transaksi"}
    masuk = _kata_ada(KATA_MASUK, t)
    keluar = _kata_ada(KATA_KELUAR, t)
    if masuk and not keluar:
        jenis = "pemasukan"
    else:
        jenis = "pengeluaran"
    kategori = "gaji" if "gaji" in t else "lainnya"
    return {"jenis": jenis, "jumlah": jumlah, "kategori": kategori, "catatan": teks[:60]}
