import datetime
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from aiogram import Router, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message)

from . import ai, db

router = Router()

SELAMAT_DATANG = (
    "Halo! Saya asisten catat keuanganmu.\n\n"
    "<b>Cara pakai:</b> kirim saja teks atau voice note, misalnya:\n"
    "• <i>beli kopi 25rb</i>\n"
    "• <i>gajian 5jt</i>\n"
    "• <i>isi bensin 50 ribu</i>\n"
    "• <i>terima pembayaran invoice klien 1jt</i>\n\n"
    "Saya balas dengan kartu ringkas + tombol koreksi kalau salah.\n\n"
    "<b>Perintah:</b>\n"
    "/hari_ini – rekap hari ini\n"
    "/minggu_ini – rekap minggu ini\n"
    "/bulan_ini – rekap bulan ini + grafik\n"
    "/bantu – cara pakai\n\n"
    "🏗 <b>Bangun rumah?</b>\n"
    "/proyek Rumah 200000000 – set anggaran proyek\n"
    "Lalu catat dengan tag: <i>beli semen 25rb #rumah</i>\n"
    "/proyek – laporan terpakai vs sisa anggaran"
)


@router.message(CommandStart())
async def start(m: Message):
    await m.answer(SELAMAT_DATANG, disable_web_page_preview=True)


@router.message(Command("bantu"))
async def bantu(m: Message):
    await m.answer(SELAMAT_DATANG, disable_web_page_preview=True)


def _hari(mulai_hari_ini=True):
    tz = datetime.datetime.now().astimezone().tzinfo
    now = datetime.datetime.now(tz)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now


@router.message(Command("hari_ini"))
async def hari_ini(m: Message):
    mulai, sampai = _hari()
    await m.answer(teks_rekap(m.from_user.id, mulai, sampai, "Hari ini"))


@router.message(Command("minggu_ini"))
async def minggu_ini(m: Message):
    mulai, sampai = _hari()
    mulai -= datetime.timedelta(days=mulai.weekday())
    await m.answer(teks_rekap(m.from_user.id, mulai, sampai, "Minggu ini"))


@router.message(Command("bulan_ini"))
async def bulan_ini(m: Message):
    mulai, sampai = _hari()
    mulai = mulai.replace(day=1)
    teks = teks_rekap(m.from_user.id, mulai, sampai, "Bulan ini")
    grafik = grafik_bulanan(m.from_user.id, mulai, sampai)
    if grafik:
        await m.answer_photo(grafik, caption=teks)
    else:
        await m.answer(teks)


def _rp(n: int) -> str:
    return f"Rp{n:,.0f}".replace(",", ".")


def teks_rekap(user_id: int, mulai, sampai, judul: str) -> str:
    r = db.rekap(user_id, mulai, sampai)
    sisa = r["pemasukan"] - r["pengeluaran"]
    baris = [
        f"<b>{judul}</b>",
        f"🟢 Pemasukan: {_rp(r['pemasukan'])}",
        f"🔴 Pengeluaran: {_rp(r['pengeluaran'])}",
        f"💰 Sisa: <b>{_rp(sisa)}</b>",
    ]
    if r["rincian"]:
        baris.append("\n<b>Transaksi terakhir</b>")
        for t in r["rincian"][:10]:
            ikon = "🟢" if t["jenis"] == "pemasukan" else "🔴"
            proyek = f" 🏗 {t['proyek']}" if t.get("proyek") else ""
            baris.append(f"{ikon} {_rp(t['jumlah'])} · {t['kategori']} · {t['catatan'] or '-'}{proyek}")
    else:
        baris.append("\nBelum ada transaksi di periode ini.")
    return "\n".join(baris)


def grafik_bulanan(user_id: int, mulai, sampai):
    r = db.rekap(user_id, mulai, sampai)
    if not r["rincian"]:
        return None
    per_hari = {}
    for t in r["rincian"]:
        d = t["dibuat_pada"][:10]
        per_hari.setdefault(d, {"pemasukan": 0, "pengeluaran": 0})
        per_hari[d][t["jenis"]] += t["jumlah"]
    hari = sorted(per_hari)
    masuk = [per_hari[h]["pemasukan"] / 1000 for h in hari]
    keluar = [per_hari[h]["pengeluaran"] / 1000 for h in hari]
    fig, ax = plt.subplots(figsize=(7, 3.5), dpi=110)
    ax.bar(hari, masuk, label="Pemasukan (rb)", color="#2e9e5b")
    ax.bar(hari, keluar, label="Pengeluaran (rb)", color="#d64545")
    ax.set_title(f"Pemasukan vs Pengeluaran {mulai:%B %Y}")
    ax.legend()
    plt.xticks(rotation=45, ha="right", fontsize=7)
    plt.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return BufferedInputFile(buf.read(), filename="rekap.png")


@router.message(Command("proyek"))
async def proyek(m: Message, command: CommandObject | None = None):
    """Format:
    /proyek Rumah 200000000 – set anggaran
    /proyek – lihat laporan
    """
    arg = (command.args or "").strip() if command else ""
    if not arg:
        l = db.laporan_proyek(m.from_user.id)
        if not l:
            await m.answer(
                "🏗 Belum ada proyek.\nBuat dengan: <i>/proyek Rumah 200000000</i>\n"
                "Lalu catat: <i>beli semen 25rb #rumah</i>")
            return
        sisa = l["anggaran"] - l["terpakai"]
        persen = l["terpakai"] * 100 // l["anggaran"] if l["anggaran"] else 0
        baris = [
            f"🏗 <b>Proyek {l['nama']}</b>",
            f"Anggaran: {_rp(l['anggaran'])}",
            f"Terpakai: {_rp(l['terpakai'])} ({persen}%)",
            f"Sisa: <b>{_rp(sisa)}</b>",
            "\n<b>Per kategori</b>",
        ]
        for kategori, total in l["per_kategori"]:
            baris.append(f"• {kategori}: {_rp(total)}")
        await m.answer("\n".join(baris))
        return
    bagian = arg.rsplit(" ", 1)
    nama = bagian[0] if len(bagian) == 2 else arg
    angka = ai._angka_idr(bagian[1]) if len(bagian) == 2 else None
    if angka is None:
        await m.answer("Format: <i>/proyek Rumah 200000000</i>")
        return
    db.set_proyek(m.from_user.id, nama, angka)
    await m.answer(f"🏗 Proyek <b>{nama}</b> dibuat.\nAnggaran: <b>{_rp(angka)}</b>\n\n"
                   "Catat pengeluaran proyek dengan tambah #rumah (atau nama proyekmu), "
                   "misal: <i>beli semen 25rb #rumah</i>")


KONFIRMASI = (
    "{ikon} <b>{jenis}</b> tercatat\n"
    "Jumlah: <b>{jumlah}</b>\n"
    "Kategori: {kategori}\n"
    "Catatan: {catatan}"
)


@router.message(F.voice)
async def terima_voice(m: Message, bot=None):
    pesan = "⏳ Mendengarkan voice note..."
    status = await (bot or m.bot).send_message(m.chat.id, pesan)
    try:
        berkas = await m.bot.download(m.voice.file_id)
        teks = await ai.transcribe_voice(berkas.read())
        await status.edit_text(f"🎙 <i>{teks}</i>\n⏳ Memproses...")
        await proses_transaksi(m, teks)
    except RuntimeError as e:
        await status.edit_text(f"⚠️ {e}")
    except Exception:
        await status.edit_text("⚠️ Gagal memproses voice note, coba lagi ya.")


@router.message(F.text & ~F.text.startswith("/"))
async def terima_teks(m: Message):
    status = await m.answer("⏳ Memproses...")
    await proses_transaksi(m, m.text, status=status)


async def proses_transaksi(m: Message, teks: str, status: Message | None = None):
    data = await ai.ekstrak_teks(teks)
    if data is None:
        balasan = (
            "🤔 Sepertinya bukan transaksi.\n"
            "Coba format seperti: <i>beli kopi 25rb</i> atau <i>gajian 5jt</i>."
        )
        if status:
            await status.edit_text(balasan)
        else:
            await m.answer(balasan)
        return
    # #tag pada teks/voice = pengeluaran proyek (mis. #rumah)
    tag = ""
    for kata in teks.split():
        if kata.startswith("#") and len(kata) > 1:
            tag = kata[1:].lower()
            break
    db.simpan(m.from_user.id, data["jenis"], data["jumlah"],
              data.get("kategori", "lainnya"), data.get("catatan", ""), proyek=tag)
    ikon = "🟢" if data["jenis"] == "pemasukan" else "🔴"
    kartu = KONFIRMASI.format(
        ikon=ikon, jenis=data["jenis"].capitalize(), jumlah=_rp(data["jumlah"]),
        kategori=data.get("kategori", "lainnya"), catatan=data.get("catatan") or "-",
    )
    if tag:
        kartu += f"\n🏗 Proyek: {tag}"
    tombol = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Hapus terakhir", callback_data="hapus_terakhir")
    ]])
    if status:
        await status.edit_text(kartu, reply_markup=tombol)
    else:
        await m.answer(kartu, reply_markup=tombol)


@router.callback_query(F.data == "hapus_terakhir")
async def hapus_terakhir(q: CallbackQuery):
    db.hapus_terakhir(q.from_user.id)
    await q.message.edit_reply_markup(reply_markup=None)
    await q.answer("Transaksi terakhir dihapus ✅")
