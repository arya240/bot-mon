# Bot Telegram Pencatat Keuangan (AI + Voice)

Catat pemasukan & pengeluaran lewat chat atau voice note Telegram. Ditenagai
OpenAI (Whisper untuk voice, GPT untuk membaca transaksi), data disimpan di
SQLite (satu file, gampang dibackup).

## Alur

```mermaid
flowchart LR
    A[Pengguna kirim teks / voice note] --> B[Telegram Bot API]
    B --> C[Bot aiogram - long polling]
    C -->|voice| D[Whisper API: voice jadi teks]
    C -->|teks| E[GPT: ekstrak transaksi ke JSON]
    D --> E
    E --> F[Validasi & simpan ke SQLite]
    F --> G[Balasan: kartu ringkas + tombol Hapus]
    C -->|/hari_ini /minggu_ini /bulan_ini| H[Rekap teks + grafik PNG]
    H --> A
```

## Contoh pakai

| Kamu kirim                       | Bot catat                          |
|----------------------------------|------------------------------------|
| `beli kopi 25rb`                 | 🔴 Pengeluaran Rp25.000 · makan    |
| `gajian 5jt`                     | 🟢 Pemasukan Rp5.000.000 · gaji    |
| 🎙 voice: "isi bensin lima puluh ribu" | 🔴 Pengeluaran Rp50.000 · transportasi |

Perintah rekap: `/hari_ini`, `/minggu_ini`, `/bulan_ini` (dengan grafik), `/bantu`.

## Monitoring dana bangun rumah

Fitur proyek ada di bot yang sama:

```text
/proyek Rumah 200000000      → buat proyek + anggaran
beli semen 25rb #rumah       → catat ke proyek (teks ATAU voice note)
/proyek                      → laporan: terpakai, sisa, rincian per kategori
```

Laporan `/proyek`:

> 🏗 **Proyek Rumah**
> Anggaran: Rp200.000.000
> Terpakai: Rp37.500.000 (18%)
> Sisa: **Rp162.500.000**
>
> **Per kategori**
> • material: Rp25.000.000
> • upah tukang: Rp10.000.000
> • lainnya: Rp2.500.000

## Menjalankan di Rocky Linux 9

### Siapkan

1. Buat bot di [@BotFather](https://t.me/BotFather) → `/newbot` → simpan token.
2. Kunci OpenAI untuk voice + parsing (kalau kosong, bot jalan tapi voice
   tidak bisa dan parsing pakai mode cadangan sederhana).

### Cara A: Docker (paling gampang)

```bash
sudo dnf install -y docker-ce docker-compose-plugin   # atau podman + podman-compose
sudo systemctl enable --now docker
git clone <repo-kamu> /opt/expensebot && cd /opt/expensebot
cp .env.example .env    # isi BOT_TOKEN & GEMINI_API_KEY (atau OPENAI_API_KEY)
docker compose up -d --build
```

### Cara B: systemd + venv

```bash
sudo dnf install -y python3.12 python3-pip git
sudo git clone <repo-kamu> /opt/expensebot && cd /opt/expensebot
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env && vi .env           # isi BOT_TOKEN & GEMINI_API_KEY (atau OPENAI_API_KEY)
sudo cp deploy/expensebot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now expensebot
journalctl -u expensebot -f                # lihat log
```

### Firewall

Bot memakai **outbound** long polling ke Telegram, jadi tidak perlu buka port
masuk. Pastikan server boleh akses keluar:

```bash
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --reload
```

### Backup

Data ada di `data/keuangan.db` — cukup file itu yang dibackup (cron + rsync).

## Variabel lingkungan

| Variabel         | Wajib | Keterangan                          |
|------------------|-------|-------------------------------------|
| `BOT_TOKEN`      | ya    | Token dari BotFather                |
| `GEMINI_API_KEY` | tidak | Voice & parsing AI pakai Google Gemini (dipakai lebih dulu jika diisi). Kunci gratis di aistudio.google.com |
| `OPENAI_API_KEY` | tidak | Alternatif AI via OpenAI (Whisper + GPT), dipakai kalau `GEMINI_API_KEY` kosong |
| `DB_PATH`        | tidak | Lokasi SQLite (default `data/keuangan.db`) |
