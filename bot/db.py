import sqlite3
import datetime
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS transaksi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    jenis TEXT NOT NULL CHECK (jenis IN ('pemasukan', 'pengeluaran')),
    jumlah INTEGER NOT NULL,
    kategori TEXT NOT NULL DEFAULT 'lainnya',
    catatan TEXT NOT NULL DEFAULT '',
    dibuat_pada TEXT NOT NULL,
    proyek TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_transaksi_user_waktu
    ON transaksi (user_id, dibuat_pada);
CREATE TABLE IF NOT EXISTS proyek (
    user_id INTEGER PRIMARY KEY,
    nama TEXT NOT NULL,
    anggaran INTEGER NOT NULL
);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    import pathlib

    pathlib.Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        try:
            c.execute("ALTER TABLE transaksi ADD COLUMN proyek TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass  # DB lama: kolom sudah ada
        c.executescript(SCHEMA)


def simpan(user_id: int, jenis: str, jumlah: int, kategori: str, catatan: str,
           proyek: str = ""):
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with connect() as c:
        c.execute(
            "INSERT INTO transaksi (user_id, jenis, jumlah, kategori, catatan, dibuat_pada, proyek)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, jenis, jumlah, kategori, catatan, now, proyek),
        )


def set_proyek(user_id: int, nama: str, anggaran: int):
    with connect() as c:
        c.execute(
            "INSERT INTO proyek (user_id, nama, anggaran) VALUES (?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET nama = excluded.nama,"
            " anggaran = excluded.anggaran",
            (user_id, nama, anggaran),
        )


def get_proyek(user_id: int) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT nama, anggaran FROM proyek WHERE user_id = ?",
                        (user_id,)).fetchone()
    return dict(row) if row else None


def laporan_proyek(user_id: int) -> dict | None:
    """{'nama','anggaran','terpakai','per_kategori': [(kategori, total)]}."""
    p = get_proyek(user_id)
    if not p:
        return None
    with connect() as c:
        total = c.execute(
            "SELECT COALESCE(SUM(jumlah), 0) AS t FROM transaksi"
            " WHERE user_id = ? AND jenis = 'pengeluaran' AND proyek != ''",
            (user_id,),
        ).fetchone()["t"]
        per_kategori = c.execute(
            "SELECT kategori, SUM(jumlah) AS total FROM transaksi"
            " WHERE user_id = ? AND jenis = 'pengeluaran' AND proyek != ''"
            " GROUP BY kategori ORDER BY total DESC",
            (user_id,),
        ).fetchall()
    return {
        "nama": p["nama"],
        "anggaran": p["anggaran"],
        "terpakai": total or 0,
        "per_kategori": [(r["kategori"], r["total"]) for r in per_kategori],
    }


def hapus_terakhir(user_id: int):
    with connect() as c:
        row = c.execute(
            "SELECT id FROM transaksi WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if row:
            c.execute("DELETE FROM transaksi WHERE id = ?", (row["id"],))


def rekap(user_id: int, mulai: datetime.datetime, sampai: datetime.datetime) -> dict:
    """Return {'pemasukan': total, 'pengeluaran': total, 'rincian': [rows]}."""
    with connect() as c:
        rows = c.execute(
            "SELECT jenis, SUM(jumlah) AS total FROM transaksi"
            " WHERE user_id = ? AND dibuat_pada >= ? AND dibuat_pada < ?"
            " GROUP BY jenis",
            (user_id, mulai.isoformat(), sampai.isoformat()),
        ).fetchall()
        rincian = c.execute(
            "SELECT jenis, jumlah, kategori, catatan, dibuat_pada, proyek FROM transaksi"
            " WHERE user_id = ? AND dibuat_pada >= ? AND dibuat_pada < ?"
            " ORDER BY dibuat_pada DESC LIMIT 30",
            (user_id, mulai.isoformat(), sampai.isoformat()),
        ).fetchall()
    total = {r["jenis"]: r["total"] or 0 for r in rows}
    return {
        "pemasukan": total.get("pemasukan", 0),
        "pengeluaran": total.get("pengeluaran", 0),
        "rincian": [dict(r) for r in rincian],
    }
